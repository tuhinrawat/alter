"""Early Code failures expose the user's original prompt without retrying it."""

from contextlib import nullcontext
from io import BytesIO
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "research"))
from benchmark_long_session import load_agent


class RequestRecovery(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.agent = load_agent(root)
        self.session = self.agent.Session(str(root))
        self.enterContext(patch.multiple(self.agent, DATA=str(root / "sessions"), H=SimpleNamespace(log=lambda _: None),
                                        sessions={self.session.id: self.session}, record_verification=lambda *_: None,
                                        run_facts=lambda *_: {"files": 0, "changed_lines": 0, "tests_passed": False},
                                        record_run=lambda *_: None, check_ready=lambda _: False, lessons_fired=lambda _: None,
                                        triage=lambda *_: {}, plan_wanted=lambda *_: (False, ""), decide_log=lambda *_: None))
        self.enterContext(patch.object(self.agent.code_lane, "slot", return_value=nullcontext()))

    def start(self, **attachments):
        with patch.object(self.agent.threading, "Thread") as worker:
            status, _ = self.agent.handle("POST", "/agent/send", {}, {
                "session": self.session.id, "message": "Explain the reorder floor.", **attachments,
            })
        self.assertEqual(status, 200)
        args = worker.call_args.kwargs
        args["target"](*args["args"], **args.get("kwargs", {}))
        self.assertFalse(self.session.running)
        return next(e for e in self.session.entries if e["kind"] == "error")

    def model(self):
        return patch.multiple(self.agent, model_info=lambda: ("fixture", 32768),
                              prepare_code_request=lambda *_: ({}, {"input": 0, "summary_at": 100, "over_limit": False}))

    def test_no_model_marks_original_prompt_and_saves_it(self):
        with patch.object(self.agent, "model_info", return_value=(None, None)):
            error = self.start()
        user = self.session.entries[0]
        self.assertEqual(user["text"], "Explain the reorder floor.")
        self.assertEqual(error["restore_request"], user["id"])
        restored = self.agent.Session.load(self.session.root, self.session.id)
        self.assertEqual(restored.entries[-1]["restore_request"], user["id"])

    def test_attachments_are_not_reconstructed_as_plain_text(self):
        with patch.object(self.agent, "model_info", return_value=(None, None)):
            error = self.start(files=[{"name": "policy.txt", "text": "Reorder floor: 18"}])
        self.assertNotIn("restore_request", error)

    def test_explicit_stream_error_marks_a_failure(self):
        error_packet = {"error": {"message": "Model rejected the request"}}
        wire = f"data: {json.dumps(error_packet)}\n\n".encode()
        with self.model(), patch.object(self.agent.urllib.request, "urlopen", return_value=BytesIO(wire)):
            error = self.start()
        self.assertIn("Model rejected the request", error["text"])
        self.assertIn("restore_request", error)

    def test_output_already_started_disables_restore(self):
        packets = [{"choices": [{"delta": {"content": "There are"}}]}, {"error": "Model stopped streaming"}]
        wire = "".join(f"data: {json.dumps(packet)}\n\n" for packet in packets).encode()
        with self.model(), patch.object(self.agent.urllib.request, "urlopen", return_value=BytesIO(wire)):
            error = self.start()
        self.assertNotIn("restore_request", error)
        self.assertEqual(next(e for e in self.session.entries if e["kind"] == "assistant")["text"], "There are")

    def test_tool_output_prevents_restore(self):
        def failed_after_tool(session, *_args, **_kwargs):
            session.add(kind="tool", name="read_file", status="done")
            raise self.agent.ModelReplyError("Model stopped after the tool")

        with self.model(), patch.object(self.agent, "stream", side_effect=failed_after_tool):
            error = self.start()
        self.assertNotIn("restore_request", error)


if __name__ == "__main__":
    unittest.main()
