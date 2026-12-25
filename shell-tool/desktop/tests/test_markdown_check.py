"""Markdown diagnostics and Code's approval/recheck flow, using the pinned linter."""

import json
from pathlib import Path
import shutil
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "shell-tool"), str(ROOT / "research")]

import markdown_check
from benchmark_long_session import load_agent


class MarkdownAvailability(unittest.TestCase):
    def test_missing_checker_is_a_skip_with_setup_detail(self):
        with tempfile.TemporaryDirectory() as directory:
            document = Path(directory) / "notes.md"
            document.write_text("# Title\n", encoding="utf-8")
            with patch.object(markdown_check.shutil, "which", return_value=None):
                check, proposal = markdown_check.inspect(document)
            self.assertEqual(check["status"], "not_run")
            self.assertIn("Node.js 22", check["detail"])
            self.assertIsNone(proposal)


@unittest.skipUnless(shutil.which("node") and (markdown_check.TOOLS / "node_modules" / "markdownlint").is_dir(),
                     "Install the Alter Markdown tools to run these integration tests.")
class MarkdownVerification(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.project = self.root / "docs project"
        self.project.mkdir()
        self.agent = load_agent(self.root)
        self.session = self.agent.Session(str(self.project))
        self.enterContext(patch.object(self.agent, "DATA", str(self.root / "sessions-data")))
        self.enterContext(patch.dict(self.agent.sessions, {self.session.id: self.session}, clear=True))
        self.document = self.project / "Design & UI.md"
        self.original = (
            "# Design\r\n\r\n"
            "See the [missing section](#missing).   \r\n\r\n"
            "Last paragraph without a final newline."
        ).encode()
        self.document.write_bytes(self.original)
        self.card = self.session.add(kind="verification", files=[{"path": self.document.name, "checks": []}],
                                     tests=[], review={"status": "reviewed"})

    def request(self, action, **overrides):
        body = {"session": self.session.id, "project": str(self.project), "path": self.document.name,
                "card": self.card["id"], "action": action, **overrides}
        return self.agent.handle("POST", "/agent/markdown-check", {}, body)

    def run_action(self, action, *, approval):
        host = SimpleNamespace(ask=Mock(side_effect=approval))
        with patch.object(self.agent, "H", host), patch.object(self.agent, "terminal", return_value=object()), \
                patch.object(self.agent.threading, "Thread") as worker:
            self.assertEqual(self.request(action)[0], 200)
            call = worker.call_args.kwargs
            call["target"](*call["args"])
        self.assertFalse(self.session.running)
        return host.ask

    def test_an_agent_edit_records_exact_diagnostic_lines_without_fixing(self):
        detail, checks = self.agent.editcheck.inspect_edit(str(self.project), str(self.document), self.document.name)
        self.assertEqual(checks[0]["status"], "failed")
        self.assertIn("Line 3 (MD051)", detail)
        self.assertEqual([(item["line"], item["rule"]) for item in checks[0]["issues"]],
                         [(3, "MD009"), (3, "MD051"), (5, "MD047")])
        self.assertTrue(checks[0]["fixable"])
        self.assertEqual(self.document.read_bytes(), self.original)

    def test_old_verification_card_can_check_without_approval_or_editing(self):
        ask = self.run_action("check", approval=AssertionError("read-only check requested approval"))
        ask.assert_not_called()
        self.assertEqual(self.card["files"][0]["checks"][0]["status"], "failed")
        self.assertEqual(self.document.read_bytes(), self.original)

    def test_fix_requires_explicit_approval_even_in_accept_mode_and_rechecks(self):
        self.session.mode = "accept"
        self.card["tests"] = [{"status": "passed"}]

        def approve(*args):
            extra = args[-1]
            self.assertTrue(extra["require_approval"])
            self.assertEqual(extra["kind"], "edit")
            self.assertIn(r"\ No newline at end of file", extra["diff"])
            self.assertEqual(self.document.read_bytes(), self.original)
            return "allow", None

        ask = self.run_action("fix", approval=approve)
        ask.assert_called_once()
        expected = self.original.replace(b"missing).   ", b"missing).") + b"\r\n"
        self.assertEqual(self.document.read_bytes(), expected)
        check = self.card["files"][0]["checks"][0]
        self.assertEqual([item["rule"] for item in check["issues"]], ["MD051"])
        self.assertFalse(check["fixable"])
        self.assertTrue(self.card["awaits_rerun"])
        self.assertEqual(self.card["review"]["status"], "earlier")
        self.assertEqual(len(self.session.changes), 1)
        self.assertEqual(self.session.entries[-1]["change"], self.session.changes[0]["id"])

    def test_decline_preserves_file_and_does_not_change_the_result(self):
        self.run_action("fix", approval=lambda *_: ("deny", None))
        self.assertEqual(self.document.read_bytes(), self.original)
        self.assertEqual(self.card["files"][0]["checks"], [])
        self.assertEqual(self.session.changes, [])

    def test_approved_stale_diff_preserves_newer_edit(self):
        def approve(*_args):
            self.document.write_bytes(b"# New content\n")
            return "allow", None

        self.run_action("fix", approval=approve)
        self.assertEqual(self.document.read_bytes(), b"# New content\n")
        self.assertEqual(self.session.entries[-1]["status"], "error")
        self.assertIn("changed while the diff was open", self.session.entries[-1]["result"])
        self.assertEqual(self.session.changes, [])

    def test_unrecorded_files_plan_mode_and_other_projects_are_rejected(self):
        self.assertEqual(self.request("fix", path="other.md")[0], 404)
        self.assertEqual(self.request("fix", project=str(self.root))[0], 409)
        self.session.mode = "plan"
        self.assertEqual(self.request("fix")[0], 409)

    def test_linter_uses_alter_rules_and_preserves_examples(self):
        (self.project / ".markdownlint.json").write_text(json.dumps({"default": False}), encoding="utf-8")
        self.document.write_bytes(b"---\nname: test\n---\n\n# Example\n\nFirst line.  \nNext line.\n\n"
                                  b"```text\nliteral spaces   \n```\n\n[Missing link](#missing)\n")
        check, proposal = markdown_check.inspect(self.document, preview=True)
        self.assertEqual([item["rule"] for item in check["issues"]], ["MD051"])
        self.assertIsNone(proposal)


if __name__ == "__main__":
    unittest.main()
