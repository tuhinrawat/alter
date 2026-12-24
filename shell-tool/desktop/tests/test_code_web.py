"""Run public web calls through a real Code turn with recorded protocol responses."""

from io import BytesIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "research"))
from benchmark_long_session import load_agent

URL = "https://docs.example.org/asyncio#tasks"
RESULT = f"Title: Task groups\nURL: {URL}\nTask groups wait for their tasks."


class Reply(BytesIO):
    def __init__(self, value, *, sse=False, status=200, session=None):
        payload = f"data: {json.dumps(value)}\n\n" if sse else json.dumps(value)
        super().__init__(payload.encode())
        self.status = status
        self.headers = {"Content-Type": "text/event-stream" if sse else "application/json"}
        if session:
            self.headers["Mcp-Session-Id"] = session


class CodeWeb(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.agent = a = load_agent(self.root)
        self.session = a.Session(str(self.root))
        self.approve = Mock(return_value=("allow", None))
        self.enterContext(patch.multiple(a, DATA=str(self.root / "sessions"),
                                        H=SimpleNamespace(log=lambda _: None, ask=self.approve),
                                        lessons_fired=lambda _: None, lessons_prompt=lambda *_: "", triage=lambda *_: {"name": "fixture"},
                                        check_ready=lambda _: False, plan_wanted=lambda *_: (False, ""),
                                        against_request=lambda *_args, **_kwargs: False, decide_log=lambda *_: None,
                                        record_run=lambda *_: None, model_info=lambda: ("fixture", 32768)))
        self.enterContext(patch.object(a, "usage", Mock()))
        a.usage.begin.return_value = ""

    def test_search_and_fetch_are_exposed_and_run_in_the_code_loop(self):
        a = self.agent
        for engine in ("strata", "polystrata"):
            with self.subTest(engine=engine):
                session = a.Session(str(self.root))
                session.mode = "plan"
                model_calls = []
                exa_calls = []
                model_base = a.model_backend.Engine(engine).base

                def respond(req, timeout):
                    body = json.loads(req.data)
                    if req.full_url == model_base + a.model_backend.COMPLETIONS:
                        model_calls.append(body)
                        step = len(model_calls)
                        names = {t["function"]["name"] for t in body["tools"]}
                        self.assertTrue(a.exa_tools.NAMES <= names)
                        self.assertNotIn("run_command", names)
                        if step == 1:
                            tool, args = a.exa_tools.SEARCH, {"query": "Python asyncio task groups"}
                        elif step == 2:
                            self.assertIn(RESULT, body["messages"][-1]["content"])
                            tool, args = a.exa_tools.FETCH, {"urls": [URL]}
                        else:
                            self.assertIn(RESULT, body["messages"][-1]["content"])
                            return Reply({"choices": [{"delta": {"content": f"[Task groups]({URL})"}, "finish_reason": "stop"}]}, sse=True)
                        call = {"index": 0, "id": f"call-{step}", "function": {"name": tool, "arguments": json.dumps(args)}}
                        return Reply({"choices": [{"delta": {"tool_calls": [call]}, "finish_reason": "tool_calls"}]}, sse=True)
                    self.assertEqual(req.full_url, a.exa_tools.EXA_MCP_URL)
                    exa_calls.append(body)
                    method = body["method"]
                    if method == "initialize":
                        return Reply({"id": body["id"], "result": {"protocolVersion": "2025-06-18"}}, session="fixture-mcp")
                    self.assertEqual(req.get_header("Mcp-session-id"), "fixture-mcp")
                    self.assertEqual(req.get_header("Mcp-protocol-version"), "2025-06-18")
                    if method == "notifications/initialized":
                        return Reply({}, status=202)
                    self.assertEqual(method, "tools/call")
                    return Reply({"id": body["id"], "result": {"content": [{"type": "text", "text": RESULT}]}}, sse=True)

                with a.model_backend.using(a.model_backend.Engine(engine)), patch.object(a.urllib.request, "urlopen", side_effect=respond):
                    a.run(session, f"Search for Python asyncio task groups and read {URL}")
                self.assertEqual(len(model_calls), 3, session.entries)
                calls = [x["params"] for x in exa_calls if x["method"] == "tools/call"]
                self.assertEqual(calls, [{"name": a.exa_tools.SEARCH, "arguments": {"query": "Python asyncio task groups", "numResults": 5}},
                                         {"name": a.exa_tools.FETCH, "arguments": {"urls": [URL], "maxCharacters": 4500}}])
                self.assertTrue(any(e["kind"] == "assistant" and URL in e["text"] for e in session.entries))
                self.approve.assert_not_called()

    def test_a_chat_cannot_approve_terms_from_a_code_project(self):
        a = self.agent
        self.session.add(kind="user", text="Find the Python docs")
        self.approve.return_value = ("deny", None)
        with patch.dict(a.outbound.state), patch.object(a.exa_tools, "call") as send:
            a.outbound.said("Find private_supplier_code", False)
            result, ok = a.do_tool(self.session, a.exa_tools.SEARCH, {"query": "private_supplier_code"}, "test-call")
        self.assertFalse(ok)
        self.assertIn("did not allow", result)
        extra = self.approve.call_args.kwargs["extra"]
        self.assertEqual((extra["kind"], extra["session"]), ("outbound", self.session.id))
        send.assert_not_called()

    def test_approved_web_request_sends_only_validated_arguments(self):
        a = self.agent
        self.session.add(kind="user", text="Find the Python docs")
        with patch.object(a.exa_tools, "call", return_value=RESULT) as send:
            result, ok = a.do_tool(self.session, a.exa_tools.SEARCH, {"query": "asyncio", "extra": "private file"}, "test-call")
        self.assertTrue(ok)
        self.assertEqual(result, RESULT)
        self.assertIn("asyncio", self.approve.call_args.args[0])
        self.assertEqual(send.call_args.args[:2], (a.exa_tools.SEARCH, {"query": "asyncio"}))

    def test_a_tool_error_is_reported_as_a_failed_web_step(self):
        a = self.agent
        self.session.add(kind="user", text="Find the Python docs")
        with patch.object(a.exa_tools, "call", side_effect=RuntimeError("Exa is temporarily unavailable")):
            result, ok = a.do_tool(self.session, a.exa_tools.SEARCH, {"query": "Python docs"}, "test-call")
        self.assertFalse(ok)
        self.assertIn("Exa is temporarily unavailable", result)


if __name__ == "__main__":
    unittest.main()
