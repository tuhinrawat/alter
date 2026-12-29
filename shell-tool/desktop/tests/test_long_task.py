"""test_long_task.py - one long request: it is summarised in the middle, goes on past the step limit while it moves, and ends with no open task.

    python -I test_long_task.py
The real agent loop runs; the model and the tools are stand-ins.
"""
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_context_budget import ROOT, load, user     # noqa: E402

agent = load(ROOT)
import long_task as L                                # noqa: E402


def call(n, text="result ", size=40, name="read_file"):
    return [{"role": "assistant", "content": f"step {n}", "tool_calls": [{"id": f"c{n}", "type": "function", "function": {"name": name, "arguments": "{}"}}]},
            {"role": "tool", "tool_call_id": f"c{n}", "content": text * size}]


def complete(messages):
    """Every tool result directly follows the reply that called it."""
    open_calls = set()
    for m in messages:
        if m["role"] == "tool":
            if m["tool_call_id"] not in open_calls:
                return False
            open_calls.discard(m["tool_call_id"])
        else:
            if open_calls:
                return False
            open_calls = {c["id"] for c in m.get("tool_calls") or []}
    return not open_calls


class Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.s = agent.Session(folder.name, "long-task")
        for p in (patch.object(agent, "lessons_prompt", return_value=""), patch.object(self.s, "save")):
            p.start()
            self.addCleanup(p.stop)


class Compaction(Base):
    def shrink(self, text="What was done so far"):
        reply = io.BytesIO(json.dumps({"choices": [{"message": {"content": text}, "finish_reason": "stop"}]}).encode())
        with patch.object(agent.urllib.request, "urlopen", return_value=reply) as send:
            return agent.compact(self.s, "model", 32768), json.loads(send.call_args.args[0].data) if send.called else None

    def test_one_long_request_is_summarised_and_continues(self):
        request = user("Refactor the ledger. Keep the tag AUDIT-7.")
        steps = [m for n in range(60) for m in call(n, size=300)]
        self.s.messages, self.s.reads = [request, *steps], {"a": 1}
        self.s.todos = [{"text": "write tests", "status": "pending"}]
        self.s.changes = [{"id": "x", "path": "ledger.py", "undone": False, "time": 5}]
        before = agent.prepare_code_request(self.s, "model", 32768, False)[1]
        self.assertTrue(before["over_limit"])
        done, sent = self.shrink()
        self.assertEqual(done["strategy"], "current-request")
        self.assertIn("AUDIT-7", str(sent["messages"]))
        self.assertEqual(self.s.messages[0], request)
        note = self.s.messages[1]["content"]
        for words in ("ledger.py", "write tests", "What was done so far"):
            self.assertIn(words, note)
        self.assertEqual(self.s.messages[-1], steps[-1])
        self.assertTrue(complete(self.s.messages))
        self.assertEqual(self.s.reads, {})
        body, after = agent.prepare_code_request(self.s, "model", 32768, True)
        self.assertLess(after["input"], after["summary_at"])
        self.assertNotIn("alter_progress", str(body))

    def test_a_second_summary_folds_in_the_first(self):
        self.s.messages = [user("Go."), *[m for n in range(60) for m in call(n, size=300)]]
        self.shrink("FIRST NOTES")
        self.s.messages += [m for n in range(100, 160) for m in call(n, size=300)]
        done, sent = self.shrink("SECOND NOTES")
        self.assertTrue(done)
        self.assertIn("FIRST NOTES", str(sent["messages"]))
        self.assertEqual(sum(bool(m.get("alter_progress")) for m in self.s.messages), 1)
        self.assertTrue(complete(self.s.messages))

    def test_nothing_old_enough_is_left_alone(self):
        self.s.messages = [user("Go."), *call(1)]
        kept = list(self.s.messages)
        self.assertFalse(self.shrink()[0])
        self.assertEqual(self.s.messages, kept)


class Loop(Base):
    def go(self, reply, tool, steps=3):
        from types import SimpleNamespace
        quiet = dict(track_acceptance=lambda *_: None, maybe_rescue=lambda *_: None, maybe_critic=lambda *_: None, check_ready=lambda _s: None,
                     against_request=lambda *a, **k: False, lessons_fired=lambda *_: None, triage=lambda *_: {"difficulty": "easy", "risk": "low"},
                     plan_wanted=lambda *_: (False, ""), decide_log=lambda *_: None, record_run=lambda *_: None, record_verification=lambda *_: None,
                     MAX_STEPS=steps, model_info=lambda: ("model", 262144), H=SimpleNamespace(log=lambda *_: None))
        self.n = 0

        def stream(*_a, **_k):
            self.n += 1
            return reply(self.n)
        frontier = patch.object(agent.F, "ledger", return_value=[], create=True)
        with patch.multiple(agent, **quiet), frontier, patch.object(agent, "stream", side_effect=stream), patch.object(agent, "measured_tool", side_effect=tool), \
                patch.object(agent.model_backend, "active", return_value=agent.model_backend.DEFAULT):
            agent.run(self.s, "Do the long job.")
        self.errors = [e["text"] for e in self.s.entries if e["kind"] == "error"]

    @staticmethod
    def edit(s, name, args, _id, entry):
        s.last_change = "c"
        return "ok", True

    def test_goes_on_past_the_limit_while_files_change(self):
        self.go(lambda n: ("", [{"id": f"t{n}", "name": "edit_file", "args": json.dumps({"path": f"{n}.py"})}], "tool_calls") if n <= 8 else ("Done", [], "stop"), self.edit)
        self.assertEqual((self.n, self.errors), (9, []))
        self.assertTrue(complete(self.s.messages))

    def test_stops_when_nothing_new_happens(self):
        self.go(lambda n: ("", [{"id": f"t{n}", "name": "search_files", "args": '{"q": "same"}'}], "tool_calls"), lambda *_: ("none", True))
        self.assertEqual(self.n, 3)
        self.assertIn("nothing new", self.errors[0])

    def test_never_runs_without_end(self):
        self.go(lambda n: ("", [{"id": f"t{n}", "name": "edit_file", "args": json.dumps({"n": n})}], "tool_calls"), self.edit)
        self.assertEqual(self.n, 3 * L.SEGMENTS)
        self.assertEqual(len(self.errors), 1)

    def todo(self, status):
        def tool(s, name, args, _id, entry):
            s.todos = [{"text": "run the tests", "status": status(self.n)}]
            return "Task list updated", True
        return tool

    def test_open_tasks_send_it_back_and_then_it_ends(self):
        self.go(lambda n: ("", [{"id": f"t{n}", "name": "update_todos", "args": "{}"}], "tool_calls") if n in (1, 3) else ("Done", [], "stop"),
                self.todo(lambda n: "pending" if n == 1 else "done"))
        self.assertEqual((self.n, self.errors), (4, []))
        self.assertEqual(sum("still has open tasks" in str(m["content"]) for m in self.s.messages), 1)

    def test_open_tasks_are_mentioned_at_most_twice(self):
        self.go(lambda n: ("", [{"id": f"t{n}", "name": "update_todos", "args": "{}"}], "tool_calls") if n == 1 else ("Done", [], "stop"), self.todo(lambda _n: "pending"))
        self.assertEqual(self.n, 2 + L.NUDGES)


class Pieces(unittest.TestCase):
    def test_a_declined_card_ends_the_reminders(self):
        tools = [{"kind": "tool", "name": "update_todos"}, {"kind": "tool", "name": "run_command", "result": "error: The person declined to run this command."}]
        todos = [{"text": "deploy", "status": "pending"}]
        self.assertEqual(L.unfinished(todos, tools), [])
        self.assertEqual(L.unfinished(todos, tools[:1]), ["deploy"])
        self.assertEqual(L.unfinished(todos, []), [])          # an old list from another request

    def test_long_chat_keeps_new_results_and_sources(self):
        messages = [{"role": "user", "content": "Research it"}, *[m for n in range(40) for m in call(n, "see https://example.com/a fact ", 200)]]
        out = L.shorten(messages, 32768)
        self.assertLess(sum(map(L.tokens, out)), sum(map(L.tokens, messages)))
        self.assertEqual(out[-16:], messages[-16:])
        self.assertIn("https://example.com/a", out[2]["content"][-200:])
        self.assertTrue(complete(out))
        self.assertIs(L.shorten(messages, None), messages)
        self.assertIs(L.shorten(messages[:3], 262144)[0], messages[0])


if __name__ == "__main__":
    unittest.main(verbosity=1)
