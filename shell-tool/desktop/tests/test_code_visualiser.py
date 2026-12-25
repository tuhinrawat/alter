"""Exercise the real Code loop and trace endpoints with a scripted local model."""
from io import BytesIO
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "research"))
from benchmark_long_session import load_agent


class Response(BytesIO):
    status = 200

    def __init__(self, body, *, stream=True):
        data = json.dumps(body)
        super().__init__((f"data: {data}\n\n" if stream else data).encode())


class CodeVisualiser(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.agent = a = load_agent(self.root)
        self.session = a.Session(str(self.root))
        self.session.mode = "plan"
        self.enterContext(patch.multiple(
            a, DATA=str(self.root / "sessions"), traces={}, sessions={self.session.id: self.session},
            H=SimpleNamespace(log=lambda _: None), lessons_fired=lambda _: None, lessons_prompt=lambda *_: "",
            triage=lambda *_: {}, check_ready=lambda _: False, plan_wanted=lambda *_: (False, ""),
            decide_log=lambda *_: None, record_run=lambda *_: None, model_info=lambda: ("fixture", 32768)))
        self.enterContext(patch.object(a, "usage", Mock()))
        a.usage.begin.return_value = ""
        a.usage.read_metrics.return_value = {
            "hardware": {"ram_used": 123},
            "conversation_cache": {"enabled": True, "parked": 1, "bytes": 1048576},
        }
        self.enterContext(patch.object(a.kv_cache, "reported_placement",
                                       return_value={"mode": "streaming", "gpu_cells": 32768, "ram_gib": 2.58}))
        self.enterContext(patch.object(a.model_backend, "active", return_value=a.model_backend.DEFAULT))

    def send(self, capture):
        status, result = self.agent.handle("POST", "/agent/send", {}, {"session": self.session.id,
            "message": "Read the sample and explain it.", "visualise": True, "capture_payloads": capture})
        self.assertEqual(status, 200, result)
        return {"id": result["trace_id"], "trace_key": result["trace_key"]}

    def get_trace(self, access, after=0):
        status, result = self.agent.handle("POST", "/agent/trace", {}, {**access, "after": after})
        self.assertEqual(status, 200, result)
        return result

    def test_live_parallel_tools_and_exact_model_exchange(self):
        a = self.agent
        model_requests = []
        second_call, release = Event(), Event()
        self.addCleanup(release.set)

        def respond(request, timeout):
            model_requests.append(json.loads(request.data))
            if len(model_requests) == 1:
                tools = [{"index": i, "id": f"tool-{i}", "function": {"name": "read_file",
                          "arguments": json.dumps({"path": path})}} for i, path in enumerate(("a.txt", "b.txt"))]
                return Response({"choices": [{"delta": {"tool_calls": tools}, "finish_reason": "tool_calls"}]})
            second_call.set()
            release.wait(5)
            return Response({"choices": [{"delta": {"content": "Both files read."}, "finish_reason": "stop"}],
                             "usage": {"prompt_tokens": 250, "completion_tokens": 12,
                                       "prompt_tokens_details": {"cached_tokens": 220}}, "timings": {"prompt_ms": 13}})

        def tool(_session, _name, args, *_):
            return a.observations.with_prompt("full result for " + args["path"], "bounded " + args["path"]), True

        with patch.object(a.urllib.request, "urlopen", side_effect=respond), patch.object(a, "do_tool", side_effect=tool):
            access = self.send(True)
            try:
                self.assertTrue(second_call.wait(5))
                live = self.get_trace(access)
                self.assertFalse(live["done"])
                self.assertEqual(live["memory"], {"ram_used": 123})
                self.assertEqual(live["kv_cache"], {"mode": "streaming", "gpu_cells": 32768, "ram_gib": 2.58,
                                                    "parked_count": 1, "parked_ram_bytes": 1048576})
                code, _ = a.handle("POST", "/agent/trace", {}, {**access, "trace_key": "wrong"})
                self.assertEqual(code, 404)
                events = live["events"]
                self.assertEqual([event["call"] for event in events if event["kind"] == "request"], [1, 2])
                requests = [json.loads(event["payload"]) for event in events if event["kind"] == "request"]
                self.assertEqual(requests, model_requests)
                tool_calls = {event["detail"]["tool_id"]: json.loads(event["payload"])["arguments"]
                              for event in events if event["kind"] == "tool_call"}
                self.assertEqual(tool_calls, {"tool-0": {"path": "a.txt"}, "tool-1": {"path": "b.txt"}})
                results = [event for event in events if event["kind"] == "tool_result"]
                expected = {message["tool_call_id"]: message["content"] for message in requests[1]["messages"]
                            if message["role"] == "tool"}
                self.assertEqual({json.loads(event["payload"])["id"]: json.loads(event["payload"])["to_model"]
                                  for event in results}, expected)
                self.assertTrue(all(event["call"] == 1 and event["detail"]["elapsed_ms"] >= 0 for event in results))
                self.assertTrue(all(json.loads(event["payload"])["tool_output"].startswith("full ") for event in results))
            finally:
                release.set()
            result = self.await_finished(access, after=len(events))
            self.assertFalse(any(event["kind"] == "tool_call" for event in result["events"]))
            output, = [event for event in result["events"] if event["kind"] == "output"]
            self.assertEqual(output["detail"]["cached_tokens"], 220)
            self.assertEqual(output["detail"]["prompt_ms"], 13)
            self.assertEqual(json.loads(output["payload"]), {"content": "Both files read."})
            self.assertEqual(result["events"][-1]["detail"]["outcome"], "done")

    def await_finished(self, access, after=0):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            result = self.get_trace(access, after=after)
            if result["done"]:
                return result
            time.sleep(0.01)
        self.fail("Code trace did not finish")

    def test_opt_out_and_summary_and_local_review_calls(self):
        a = self.agent

        def respond(request, timeout):
            if isinstance(request, str):
                return Response({"data": [{"id": "fixture"}]}, stream=False)
            body = json.loads(request.data)
            if body.get("stream"):
                return Response({"choices": [{"delta": {"content": "Visible"}, "finish_reason": "stop"}]})
            return Response({"choices": [{"message": {"content": "private fixture", "reasoning_content": "hidden"}}]}, stream=False)

        with patch.object(a.urllib.request, "urlopen", side_effect=respond):
            result = self.await_finished(self.send(False))
            self.assertFalse(result["raw"])
            self.assertFalse(any("payload" in event for event in result["events"]))
            self.assertIsNone(self.session.trace)

            self.session.trace = a.code_trace.CodeTrace(True)
            summary, _ = a.request_handover(self.session, "fixture", [{"role": "user", "content": "old context"}], 32768, 1000)
            with a.code_lane.check_scope(self.session):
                review = a.askcheck.D.chat([{"role": "user", "content": "check required"}])
            self.assertEqual(summary["message"]["content"], review["content"])
            timeline = self.session.trace.snapshot(self.session.trace.key)["events"]
            self.assertEqual([event["detail"]["name"] for event in timeline if event["kind"] == "request"],
                             ["Context summary", "Local request review"])
            for event in timeline:
                self.assertNotIn("reasoning_content", event.get("payload", ""))
