"""M01 regression tests and an offline comparison with the b3ae5a7 Git revision."""

import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import threading
import types
import unittest
from unittest.mock import patch
import zipfile


ROOT = Path(__file__).resolve().parents[3]
BASELINE = "b3ae5a72e154045d538d12358c790dc55da8c872"
TABLE = "| cards |   17 | verified  |"
DIAGNOSTIC = r"src\total.ts(14,7): error TS2322: Expected a number."
DETAIL = "    Expected a numeric total rather than a string."
FILLER = "    padding row with columns and repeated context " + "x" * 55
HIDDEN_LOG = "table row: cards | 17 | verified"


def load(root):
    sys.path[:0] = [str(root / "shell-tool"), str(root)]
    frontier = types.ModuleType("frontier")
    frontier.DIR = str(root)
    sys.modules["frontier"] = frontier     # these local fixtures run without frontier providers or credentials
    import agent
    import command_output
    return agent, command_output


def seed(root):
    content = "\n".join([FILLER] * 200 + [TABLE] + [FILLER] * 200) + "\n"
    (root / "report.md").write_text(content, encoding="utf-8")
    (root / "copy.md").write_text(content, encoding="utf-8")


def terminal_case(module, failed):
    transcript = module.Transcript(threading.RLock())
    run_id = "failure" if failed else "success"
    entry = transcript.add(id=run_id)
    noise = FILLER.lstrip()
    log = "\n".join([noise] * 400 + [HIDDEN_LOG] + ([DIAGNOSTIC, DETAIL] if failed else []) + [noise] * 750)
    outcome = transcript.complete(entry, log, 7 if failed else 0, 0, False, 1, "fixture", "case")
    display = module.result_text(log, outcome, 30000, compact=True)
    result = module.model_result(display, log, outcome) if hasattr(module, "model_result") else display
    return transcript, run_id, result


def sample(root):
    agent, terminal = load(root)
    render = getattr(agent, "prompt_tool_result", agent.short)
    with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {"ALTER_TOOL_OBSERVATIONS": "on"}):
        project = Path(folder)
        seed(project)
        session = agent.Session(str(project), "case")
        def read(name, args):
            result, ok = agent.do_tool(session, name, args, "call")
            assert ok, result
            return render(result)

        first = read("read_file", {"path": "report.md"})
        repeat = read("read_file", {"path": "report.md"})
        batch = read("read_files", {"files": [{"path": "report.md"}, {"path": "copy.md"}]})
        revision = re.search(r'revision "([a-f0-9]{64})"', first)
        args = {"path": "report.md", "offset": 201, "limit": 1}
        if revision:
            args["revision"] = revision[1]
        source = read("read_file", args)
        lengths = {"file_read_twice": len(first) + len(repeat), "batch_read": len(batch), "source_followup": len(source)}
        checks = {"exact_source_row": source == f"  201\t{TABLE}\n[lines 201-201 of 401; read on with offset=202]"}
        for failed in (False, True):
            transcript, run_id, result = terminal_case(terminal, failed)
            try:
                host = types.SimpleNamespace(run_tool_with_outcome=lambda *a, **kw: (result, failed, None),
                                             transcript=transcript)
                with patch.object(agent, "H", host), patch.object(agent, "terminal", return_value=None):
                    message, ok = agent.do_tool(session, "run_command", {"command": "fixture"}, "call")
                    assert ok == (not failed), message
                    followup = read("read_output", {"run_id": run_id, "start_line": 401, "lines": 1})
                prompt = render(message)
                lengths["failed_command" if failed else "successful_command"] = len(prompt)
                lengths["failed_log_followup" if failed else "successful_log_followup"] = len(followup)
                checks[f"{run_id}_exact_log_row"] = followup == f"401: {HIDDEN_LOG}"
                if failed:
                    checks["original_diagnostic_and_exit"] = all(t in prompt for t in (DIAGNOSTIC, DETAIL, "exit code 7", "402–403"))
            finally:
                transcript.clear()
    return {"history_characters": lengths, "total_characters": sum(lengths.values()), "checks": checks}


class Observations(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.agent, cls.command = load(ROOT)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        seed(self.root)
        self.session = self.agent.Session(str(self.root), "case")

    def tool(self, name, args):
        return self.agent.do_tool(self.session, name, args, "fixture")

    def test_pilot_bounds_visible_ranges_and_legacy_fallback(self):
        with patch.dict(os.environ, {"ALTER_TOOL_OBSERVATIONS": "off"}):
            legacy, _ = self.tool("read_file", {"path": "report.md"})
        with patch.dict(os.environ, {"ALTER_TOOL_OBSERVATIONS": "on"}):
            candidate, ok = self.tool("read_file", {"path": "report.md"})
            prompt = self.agent.prompt_tool_result(candidate)
            self.assertTrue(ok)
            self.assertEqual(candidate, legacy)
            self.assertLessEqual(len(prompt), 3200)
            self.assertIn("omitted original lines", prompt)
            revision = re.search(r'revision "([a-f0-9]{64})"', prompt)[1]
            exact, ok = self.tool("read_file", {"path": "report.md", "revision": revision, "offset": 201, "limit": 1})
            self.assertTrue(ok)
            self.assertIn(f"  201\t{TABLE}", exact)
            wrong, ok = self.tool("read_file", {"path": "copy.md", "revision": revision, "offset": 201, "limit": 1})
            self.assertFalse(ok)
            self.assertIn("stale or belongs to another", wrong)
            other_root = self.root / "other-worktree"
            other_root.mkdir()
            seed(other_root)
            other = self.agent.Session(str(other_root), "other")
            wrong, ok = self.agent.do_tool(other, "read_file", {"path": "report.md", "revision": revision}, "fixture")
            self.assertFalse(ok)
            self.assertIn("stale or belongs to another", wrong)
            invalid, ok = self.tool("read_file", {"path": "../outside.md", "revision": revision})
            self.assertFalse(ok)
            self.assertIn("outside the project folder", invalid)

    def test_changed_file_with_identical_mtime_invalidates_reference_and_edit(self):
        with patch.dict(os.environ, {"ALTER_TOOL_OBSERVATIONS": "on"}):
            result, _ = self.tool("read_file", {"path": "report.md"})
            revision = re.search(r'revision "([a-f0-9]{64})"', self.agent.prompt_tool_result(result))[1]
            file = self.root / "report.md"
            stat = file.stat()
            file.write_text(file.read_text(encoding="utf-8").replace("17", "31"), encoding="utf-8")
            os.utime(file, ns=(stat.st_atime_ns, stat.st_mtime_ns))
            stale, ok = self.tool("read_file", {"path": "report.md", "revision": revision, "offset": 201, "limit": 1})
            self.assertFalse(ok)
            self.assertIn("stale", stale)
            edit, ok = self.tool("edit_file", {"path": "report.md", "old_text": "verified", "new_text": "edited"})
            self.assertFalse(ok)
            self.assertIn("changed since you read", edit)
            live, ok = self.tool("read_file", {"path": "report.md", "offset": 201, "limit": 1})
            self.assertTrue(ok)
            self.assertIn("|   31 |", live)

    def test_edit_refuses_changes_after_diff_preparation(self):
        with patch.dict(os.environ, {"ALTER_TOOL_OBSERVATIONS": "on"}):
            file = self.root / "report.md"
            patch_data = self.agent.T.prepare_edit(self.session.root, "report.md", "verified", "edited")
            file.write_text("intervening change", encoding="utf-8")
            with self.assertRaisesRegex(self.agent.T.ToolError, "after this edit was prepared"):
                self.agent.record_change(self.session, patch_data)
            self.assertEqual(file.read_text(encoding="utf-8"), "intervening change")

    def test_terminal_receipt_respects_scope_and_retention(self):
        with patch.dict(os.environ, {"ALTER_TOOL_OBSERVATIONS": "on"}):
            transcript, run_id, result = terminal_case(self.command, True)
            self.addCleanup(transcript.clear)
            prompt = self.agent.prompt_tool_result(result)
            self.assertLessEqual(len(prompt), 3800)
            self.assertIn(DIAGNOSTIC, prompt)
            self.assertIn("omitted original lines", prompt)
            self.assertTrue(transcript.available(run_id, "case"))
            self.assertFalse(transcript.available(run_id, "other"))
            self.assertIsNone(transcript.read(run_id, owner="other"))
            self.assertEqual(transcript.read(run_id, owner="case", start_line=401, count=1), HIDDEN_LOG + "\n")
            transcript.clear()
            self.assertFalse(transcript.available(run_id, "case"))
            self.assertIsNone(transcript.read(run_id, owner="case"))

    def test_terminal_falls_back_when_pilot_is_off_or_output_is_unavailable(self):
        with patch.dict(os.environ, {"ALTER_TOOL_OBSERVATIONS": "off"}):
            transcript, run_id, display = terminal_case(self.command, False)
            self.addCleanup(transcript.clear)
            outcome = transcript.entries[-1]["outcome"]
            text = transcript.read(run_id, owner="case")
            self.assertIs(self.command.model_result(display, text, outcome), display)
        with patch.dict(os.environ, {"ALTER_TOOL_OBSERVATIONS": "on"}):
            unavailable = {**outcome, "transcript_id": None}
            self.assertIs(self.command.model_result(display, text, unavailable), display)


def compare():
    with tempfile.TemporaryDirectory() as folder:
        snapshot = Path(folder)
        archive = subprocess.check_output(["git", "archive", "--format=zip", BASELINE, "shell-tool", "alter_paths.py"], cwd=ROOT)
        with zipfile.ZipFile(io.BytesIO(archive)) as source:
            source.extractall(snapshot)
        def run(root):
            data = subprocess.check_output([sys.executable, "-I", "-B", str(Path(__file__).resolve()), "--sample", str(root)])
            return json.loads(data)

        baseline, candidate = run(snapshot), run(ROOT)
    reduction = 100 * (1 - candidate["total_characters"] / baseline["total_characters"])
    print(json.dumps({"baseline_commit": BASELINE, "baseline": baseline, "candidate": candidate,
                      "tool_history_character_reduction_pct": round(reduction, 2)}, indent=2))
    return not (all(baseline["checks"].values()) and candidate["checks"] == baseline["checks"] and reduction >= 50)


if __name__ == "__main__":
    if sys.argv[1:] == ["--compare"]:
        raise SystemExit(compare())
    if len(sys.argv) == 3 and sys.argv[1] == "--sample":
        print(json.dumps(sample(Path(sys.argv[2]))))
    else:
        unittest.main()
