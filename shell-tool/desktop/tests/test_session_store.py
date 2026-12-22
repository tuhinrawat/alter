"""Checkpoint ordering and interrupted tool turns without a running host."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import session_store as S                         # noqa: E402


class Checkpoints(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "session.json"
        self.store = S.Checkpoint()

    def test_late_write_cannot_replace_newer_snapshot(self):
        older = self.store.snapshot({"notes": ["first"]})
        newer = self.store.snapshot({"notes": ["second"]})
        self.store.write(self.path, *newer)
        self.store.write(self.path, *older)
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8")), {"notes": ["second"]})
        self.assertEqual(list(self.path.parent.glob("*.tmp")), [])

    def test_failed_replace_retains_previous_checkpoint_and_can_retry(self):
        self.store.write(self.path, *self.store.snapshot({"step": 1}))
        next_snapshot = self.store.snapshot({"step": 2})
        with patch.object(S.os, "replace", side_effect=PermissionError("test denial")):
            with self.assertRaises(PermissionError):
                self.store.write(self.path, *next_snapshot)
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8")), {"step": 1})
        self.assertEqual(list(self.path.parent.glob("*.tmp")), [])
        self.store.write(self.path, *next_snapshot)
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8")), {"step": 2})

    def test_snapshot_does_not_pick_up_later_mutations(self):
        data = {"entries": [{"status": "waiting"}]}
        snapshot = self.store.snapshot(data)
        data["entries"][0]["status"] = "done"
        self.store.write(self.path, *snapshot)
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8"))["entries"], [{"status": "waiting"}])


class Recovery(unittest.TestCase):
    def test_missing_results_are_filled_once_before_next_turn(self):
        history = [{"role": "assistant", "tool_calls": [{"id": "observe"}, {"id": "apply"}]},
                   {"role": "tool", "tool_call_id": "observe", "content": "read"},
                   {"role": "user", "content": "check current work"}]
        recovered = S.recover_messages(history)
        self.assertEqual(recovered[1], history[1])
        self.assertEqual(recovered[2]["tool_call_id"], "apply")
        self.assertIn("outcome is unknown", recovered[2]["content"])
        self.assertEqual(recovered[3], history[2])
        self.assertEqual(S.recover_messages(recovered), recovered)
        self.assertEqual(len(history), 3)

    def test_complete_history_and_incomplete_last_turn(self):
        messages = [{"role": "user", "content": "hello"}, {"role": "assistant", "content": "hi"}]
        self.assertEqual(S.recover_messages(messages), messages)
        messages.append({"role": "assistant", "tool_calls": [{"id": "unfinished"}]})
        self.assertEqual(S.recover_messages(messages)[-1]["tool_call_id"], "unfinished")


if __name__ == "__main__":
    unittest.main(verbosity=1)
