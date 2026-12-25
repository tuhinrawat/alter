"""Chat Markdown checks use artifact IDs and one-time approval of the exact proposed diff."""

from pathlib import Path
import shutil
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

SHELL = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SHELL))

import artifacts
import chat_markdown
import markdown_check


@unittest.skipUnless(shutil.which("node") and (markdown_check.TOOLS / "node_modules" / "markdownlint").is_dir(),
                     "Install the Alter Markdown tools to run these integration tests.")
class ChatMarkdown(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(artifacts, "INDEX", self.root / "artifacts.json"))
        self.enterContext(patch.object(chat_markdown, "proposals", {}))
        self.document = self.root / "design.markdown"
        self.original = b"# Design\r\n\r\n[Missing](#missing)"
        self.document.write_bytes(self.original)
        self.artifact = artifacts.record(self.document)["id"]

    def request(self, action, **payload):
        return chat_markdown.handle("POST", "/chat-markdown", lambda _: "",
                                    {"id": self.artifact, "action": action, **payload})

    def preview(self):
        status, data = self.request("preview")
        self.assertEqual(status, 200)
        self.assertIn(r"\ No newline at end of file", data["diff"])
        self.assertEqual(self.document.read_bytes(), self.original)
        return data["proposal"]

    def test_reply_diagnostics_include_source_and_cannot_edit_a_file(self):
        status, data = self.request("reply", text=self.original.decode())
        self.assertEqual(status, 200)
        self.assertFalse(data["check"]["fixable"])
        self.assertEqual({issue["line"] for issue in data["check"]["issues"]}, {3})
        self.assertEqual([issue["rule"] for issue in data["check"]["issues"]], ["MD051"])
        self.assertEqual(data["check"]["issues"][0]["source"], "[Missing](#missing)")
        self.assertEqual(self.document.read_bytes(), self.original)

    def test_check_and_preview_do_not_write_then_apply_rechecks(self):
        _, data = self.request("check")
        self.assertTrue(data["check"]["fixable"])
        self.assertNotIn("proposal", data)
        token = self.preview()
        status, applied = self.request("apply", proposal=token)
        self.assertEqual(status, 200)
        self.assertTrue(applied["applied"])
        self.assertEqual(self.document.read_bytes(), self.original + b"\r\n")
        self.assertEqual([issue["rule"] for issue in applied["check"]["issues"]], ["MD051"])
        self.assertEqual(self.request("apply", proposal=token)[0], 409)

    def test_changed_file_survives_a_stale_approval(self):
        token = self.preview()
        self.document.write_bytes(b"# Another edit\n")
        self.assertEqual(self.request("apply", proposal=token)[0], 409)
        self.assertEqual(self.document.read_bytes(), b"# Another edit\n")
        self.assertEqual(list(self.root.glob(".alter-markdown-*")), [])

    def test_tokens_cannot_be_used_on_a_different_file_or_after_expiry(self):
        token = self.preview()
        other = self.root / "other.md"
        other.write_bytes(self.original)
        self.assertEqual(self.request("apply", id=artifacts.record(other)["id"], proposal=token)[0], 409)
        with patch.object(chat_markdown.time, "monotonic", return_value=time.monotonic() + chat_markdown.TTL_SECONDS):
            self.assertEqual(self.request("apply", proposal=token)[0], 409)
        self.assertEqual(other.read_bytes(), self.original)
        self.assertEqual(self.document.read_bytes(), self.original)

    def test_only_registered_markdown_artifacts_are_available(self):
        self.assertEqual(self.request("check", id=str(self.document))[0], 404)
        self.assertEqual(self.request("check", id="0" * 32)[0], 404)
        other = self.root / "other.txt"
        other.write_bytes(self.original)
        self.assertEqual(self.request("preview", id=artifacts.record(other)["id"])[0], 404)


if __name__ == "__main__":
    unittest.main()
