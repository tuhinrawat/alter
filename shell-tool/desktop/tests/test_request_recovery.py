"""Draft recovery and continuation from a saved interrupted Code request."""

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

    def test_checkpoint_before_command_recovers_edit_and_unknown_result(self):
        running = self.session
        command = "python -B -m unittest -v"
        calls = [{"id": "edit", "name": "edit_file", "args": '{"path": "orders.py"}'},
                 {"id": "test", "name": "run_command", "args": json.dumps({"command": command})}]
        responses = [("", calls, "tool_calls"), ("Done", [], "stop")]
        reloaded = None

        def execute(session, name, args, _call, entry):
            nonlocal reloaded
            if name == "edit_file":
                session.changes.append({"id": "edit", "path": args["path"], "undone": False, "created": False,
                                        "time": entry["time"]})
            else:
                reloaded = self.agent.Session.load(session.root, session.id)
                session.upd(entry, outcome={"exit_code": 0})
            return "OK", True

        running.context_budget = {"input": 0, "summary_at": 100, "over_limit": False}
        with self.model(), patch.multiple(self.agent, track_acceptance=lambda *_: None, maybe_rescue=lambda *_: None,
                                          maybe_critic=lambda *_: None, against_request=lambda *args, **kwargs: False), \
                patch.object(self.agent, "stream", side_effect=responses), patch.object(self.agent, "measured_tool", side_effect=execute):
            self.agent.run(running, "Change orders.py and run the tests.")
        self.assertIsNotNone(reloaded)
        card = reloaded.entries[-1]
        self.assertEqual(card["kind"], "interruption")
        self.assertEqual(card["edits"], ["orders.py"])
        self.assertEqual(card["actions"], [{"tool": "run_command", "action": command, "outcome": "unknown"}])
        self.assertTrue(next(e for e in reloaded.entries if e.get("name") == "run_command")["outcome_unknown"])
        self.assertIn("outcome is unknown", reloaded.messages[-1]["content"])
        self.assertFalse(any(e["kind"] == "interruption" for e in self.agent.Session.load(running.root, running.id).entries))

        cursor = str(reloaded.rev)
        self.agent.sessions[running.id] = reloaded
        query = {"id": [running.id], "since": [cursor], "instance": [running.instance]}
        status, snapshot = self.agent.handle("GET", "/agent/session", query, {})
        self.assertEqual(status, 200)
        self.assertEqual(snapshot["instance"], reloaded.instance)
        self.assertEqual(snapshot["entries"][0]["kind"], "user")
        self.assertEqual(snapshot["entries"][-1], card)
        query["instance"] = [reloaded.instance]
        self.assertEqual(self.agent.handle("GET", "/agent/session", query, {})[1]["entries"], [])

    def test_resume_is_explicit_and_requires_a_fresh_command_approval(self):
        original = self.session.add(kind="user", text="Keep the operator’s latest route. Run the unit tests.")
        self.session.active_request = original["id"]
        self.session.reads["old path"] = "old revision"
        self.session.save()
        recovered = self.agent.Session.load(self.session.root, self.session.id)
        self.agent.sessions[recovered.id] = recovered
        card = recovered.entries[-1]
        body = {"session": recovered.id, "project": recovered.root, "interruption": card["id"]}
        handle = lambda: self.agent.handle("POST", "/agent/resume", {}, body)
        with patch.object(self.agent.threading, "Thread") as worker:
            self.assertEqual(handle()[0], 200)
            self.assertEqual(handle()[0], 409)
            worker.assert_called_once()
        self.assertEqual(recovered.reads, {})
        args = worker.call_args.kwargs
        command = {"command": "python -B -m unittest -v"}
        with patch.object(self.agent, "allowed", return_value=[command["command"]]), \
                patch.object(self.agent, "terminal", return_value=None), \
                patch.object(self.agent.H, "run_tool_with_outcome", return_value=("OK", False, {}), create=True) as executed:
            self.agent.do_tool(recovered, "run_command", command, "run-id")
            self.assertTrue(executed.call_args.args[3]["require_approval"])

        # A model outage leaves the card available to try again when the model is loaded.
        with patch.object(self.agent, "model_info", return_value=(None, None)):
            args["target"](*args["args"], **args.get("kwargs", {}))
        self.assertEqual(card["status"], "open")
        message = recovered.messages[-1]
        self.assertIn("Re-read current project files", message["content"])
        self.assertIn(original["text"], message["content"])
        self.assertFalse(recovered.recovering)
        with patch.object(self.agent.threading, "Thread") as worker:
            self.assertEqual(handle()[0], 200)
        args = worker.call_args.kwargs
        def answered(session, _model, entry, **_kwargs):
            session.upd(entry, text="Continued")
            return "Continued", [], "stop"

        with self.model(), patch.object(self.agent, "stream", side_effect=answered), \
                patch.object(self.agent, "against_request", return_value=False):
            args["target"](*args["args"], **args.get("kwargs", {}))
        self.assertEqual(card["status"], "resumed")
        self.assertEqual(handle()[0], 409)
        self.assertFalse(recovered.recovering)

    def test_manual_project_command_does_not_become_a_resumable_model_request(self):
        self.session.add(kind="user", text="Completed earlier request")
        self.session.add(kind="assistant", status="done", text="Done")
        self.session.add(kind="tool", name="run_command", status="running", project_command=True, args={"command": "unittest"})
        self.session.save()
        recovered = self.agent.Session.load(self.session.root, self.session.id)
        self.assertEqual(recovered.entries[-1]["status"], "stopped")
        self.assertFalse(any(e["kind"] == "interruption" for e in recovered.entries))


if __name__ == "__main__":
    unittest.main()
