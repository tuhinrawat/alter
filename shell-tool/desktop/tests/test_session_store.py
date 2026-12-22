"""Checkpoint ordering and interrupted tool turns without a running host."""

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import session_store as S                         # noqa: E402
import task_state                                 # noqa: E402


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


class TaskState(unittest.TestCase):
    def test_projection_uses_history_and_recorded_results_from_the_checkpoint(self):
        entries = [
            {"kind": "user", "text": "Keep the original tag.\n\n[Attached file: sheet.txt]\nprivate fixture body"},
            {"kind": "user", "text": "Use the operator's new route."},
            {"kind": "user", "text": "Undelivered instruction", "queued": True},
            {"kind": "user", "id": "resume", "text": "Continue the task."},
            {"kind": "tool", "name": "run_command", "args": {"command": "unittest"},
             "outcome": {"exit_code": 1, "failed": True, "diagnostics": [{"text": "FAIL: route missing", "start_line": 8}]}},
            {"kind": "tool", "name": "run_command", "args": {"command": "unittest --background"}, "status": "done"},
            {"kind": "tool", "name": "run_command", "args": {"command": "export-preview"}, "outcome_unknown": True},
        ]
        changes = [{"path": "current.json", "undone": False}, {"path": "reverted.json", "undone": True}]
        state = task_state.capture(entries, changes, [{"text": "Test the route", "status": "pending"}], re.compile("unittest"),
                                   request_id="resume")
        self.assertEqual(state["first_session_request"], "Keep the original tag.")
        self.assertEqual(state["recent_prior_requests"], ["Use the operator's new route."])
        self.assertEqual(state["recorded_edit_paths"], ["current.json"])
        self.assertEqual(state["recorded_todos"], [{"text": "Test the route", "status": "pending"}])
        self.assertEqual(state["recorded_test_results"], [{"command": "unittest", "exit_code": 1, "result": "failed",
                                                          "diagnostic": "FAIL: route missing", "output_line": 8}])
        self.assertEqual(state["interrupted_actions"], [{"tool": "run_command", "action": "export-preview", "outcome": "unknown"}])


if __name__ == "__main__":
    unittest.main(verbosity=1)
