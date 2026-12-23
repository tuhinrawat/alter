"""test_metrics.py - the records behind the Analytics panel: no words of anybody, the engine's numbers per request, and the rules that find problems.

    python -I test_metrics.py
"""
import json
import os
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

HERE = os.path.dirname(os.path.abspath(__file__))
SHELL = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [SHELL, os.path.join(SHELL, "pylib")]
import metrics as M                 # noqa: E402

LOG = "strata serve: prompt {} tokens = {} reused + {} read in {} ms (1 tok/s), {} generated in {} ms (1 tok/s), drafts accepted 1 of 2, 1 checkpoints\n"


class Base(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        old = M.DIR, M.ENGINE, M.ON
        self.addCleanup(lambda: (setattr(M, "DIR", old[0]), setattr(M, "ENGINE", old[1]), setattr(M, "ON", old[2]), M.active.clear()))
        M.ON = True
        M.DIR, M.ENGINE = os.path.join(t.name, "metrics"), t.name
        self.log = os.path.join(t.name, "x-compact.engine.log")
        with open(self.log, "w", encoding="utf-8") as f:
            f.write("[strata] started\n" + LOG.format(500, 0, 500, 100, 50, 500))

    def engine(self, *lines):
        with open(self.log, "a", encoding="utf-8") as f:
            for x in lines:
                f.write(LOG.format(*x))

    def records(self):
        return M.rows(1)


class Recording(Base):
    def test_no_words_get_in(self):
        rid = M.begin("chat", goal=True, note="Dear Ms Rao, your order 5521 is late.\\nKind regards")
        M.event(rid, "tool", "use_apps", secs=3, ok=True, app="Order form - Cafe Office", text="x" * 200, path="C:\\Users\\Someone\\secret.txt")
        M.end(rid, "checked")
        raw = open(os.path.join(M.DIR, os.listdir(M.DIR)[0]), encoding="utf-8").read()
        for word in ("Rao", "5521", "secret", "Someone", "x" * 90):
            self.assertNotIn(word, raw)
        self.assertIn("Order form - Cafe Office", raw)                 # names of apps stay: they are needed to find a problem

    def test_the_engine_numbers_belong_to_the_request(self):
        rid = M.begin("code")
        self.engine((1200, 1000, 200, 300, 400, 4000), (20000, 1000, 19000, 9000, 50, 600))
        M.end(rid, "done")
        e = [r for r in self.records() if r["e"] == "end"][0]
        self.assertEqual((e["calls"], e["read_tokens"], e["written_tokens"], e["rereads"], e["read_s"], e["write_s"], e["reread_s"]), (2, 19200, 450, 1, 9.3, 4.6, 9.0))
        self.assertEqual(e["outcome"], "done")

    def test_a_new_engine_log_is_read_from_its_start(self):
        rid = M.begin("chat")
        with open(self.log, "w", encoding="utf-8") as f:                  # the engine was started again
            f.write(LOG.format(10, 0, 10, 5, 5, 50))
        M.end(rid, "plain")
        self.assertEqual([r for r in self.records() if r["e"] == "end"][0]["calls"], 1)

    def test_current_and_unknown(self):
        a = M.begin("chat")
        time.sleep(.01)
        b = M.begin("chat")
        self.assertEqual((M.current("chat"), M.current("code")), (b, ""))
        M.end("nothing", "done")                                     # never begun: no record, no error
        self.assertEqual(sum(r["e"] == "end" for r in self.records()), 0)
        M.end(a, "done")

    def test_overlapping_windows_are_not_double_counted(self):
        first = M.begin("chat")
        self.assertEqual(M.sole("chat"), first)
        second = M.begin("chat")
        self.assertEqual(M.sole("chat"), "")
        self.engine((1200, 1000, 200, 300, 400, 4000))
        M.end(second, "done")
        self.assertEqual(M.sole("chat"), first)
        M.end(first, "done")
        ends = [r for r in self.records() if r["e"] == "end"]
        self.assertEqual([(r["engine_scope"], r["calls"], r["read_tokens"]) for r in ends], [("shared", 0, 0)] * 2)
        self.assertEqual(M.summary(1)["engine_shared"], 2)

    def test_engine_window_stops_at_the_measured_offset(self):
        mark = M.mark()
        self.engine((1200, 1000, 200, 300, 400, 4000))
        stop = os.path.getsize(self.log)
        self.engine((40, 0, 40, 20, 8, 10))
        self.assertEqual(M.engine_since(mark, stop)["calls"], 1)
        self.assertEqual(M.engine_since(mark, stop)["reused_tokens"], 1000)

    def test_task_scope_and_numeric_phases(self):
        rid = M.begin("computer")
        with M.attributed(rid):
            M.visual_call()
            with M.attributed(""):
                M.visual_call()
            self.assertEqual(M.request_id.get(), rid)
        self.assertEqual(M.request_id.get(), "")
        M.event(rid, "queue", "apps", secs=1.22)
        M.event(rid, "card", "desktop", secs=3.14)
        M.event(rid, "check", "request", secs=2.25)
        M.end(rid, "checked")
        record = M.timeline(M.requests(self.records())[rid])
        self.assertEqual(record["phases"], {"queue": 1.22, "card": 3.14, "check": 2.25})
        self.assertEqual(record["model"]["visual_calls"], 1)
        self.assertEqual(record["model"]["engine_scope"], "unavailable")

    def test_result_of(self):
        self.assertEqual([M.result_of(t) for t in ("error: no such file", "PRIVATE. SAID TO BE DONE, but the check could not confirm it: x", "PRIVATE. NOT DONE.", "The person declined to run this command.", "Saved as report.docx", None)],
                         ["error", "unconfirmed", "not_done", "declined", "done", "done"])

    def test_old_records_go(self):
        os.makedirs(M.DIR)
        old = os.path.join(M.DIR, "2020-01-01.jsonl")
        open(old, "w").close()
        os.utime(old, (0, 0))
        M.pruned[0] = ""
        M.begin("chat")
        self.assertFalse(os.path.exists(old))

    def test_nothing_is_written_outside_the_host(self):
        M.ON = False
        with patch.object(M, "mark", side_effect=AssertionError("disabled metrics read the log")):
            self.assertEqual(M.begin("chat"), "")
        self.assertFalse(M.active)
        self.assertFalse(os.path.exists(M.DIR))

    def test_a_record_that_cannot_be_written_holds_nothing_up(self):
        M.DIR = os.path.join(self.log, "not-a-folder")
        M.end(M.begin("chat"), "done")


class Problems(Base):
    def run_one(self, outcome="checked", tools=(), cards=(), checks=(), secs=None):
        rid = M.begin("chat")
        for name, result in tools:
            M.event(rid, "tool", name, secs=2, ok=result == "done", result=result)
        for decision, wait in cards:
            M.event(rid, "card", "command", secs=wait, decision=decision)
        for kinds in checks:
            M.event(rid, "check", "request", found=len(kinds), kinds=kinds)
        M.end(rid, outcome)
        if secs:
            M.active.clear()
        return rid

    def titles(self):
        return [p["title"] for p in M.summary(1)["problems"]]

    def test_quiet_when_all_is_well(self):
        for _ in range(6):
            self.run_one(tools=[("use_browser", "done"), ("run_command", "done")], cards=[("allow", 4)], checks=[[]])
        self.assertEqual(self.titles(), [])

    def test_a_tool_that_fails_often(self):
        for r in ("error", "error", "done", "not_done"):
            self.run_one(tools=[("use_apps", r)])
        self.assertTrue(any(t.startswith("use_apps fails often: 3 of 4") for t in self.titles()))

    def test_unconfirmed_timeouts_limits_and_repeated_findings(self):
        for n in range(4):
            self.run_one(tools=[("use_browser", "unconfirmed" if n < 2 else "done")], cards=[("timeout", 300)] if n < 2 else [], checks=[["stand_in"]] if n < 3 else [], outcome="limit" if n == 0 else "checked")
        t = " | ".join(self.titles())
        for part in ("often ends unconfirmed: 2 of 4", "ran out of time: 2", "step limit: 1", "same kind of mistake (stand in): 3"):
            self.assertIn(part, t)

    def test_rereads_only_when_they_matter(self):
        rid = M.begin("chat")
        self.engine((30000, 100, 29900, 40000, 10, 100))
        M.end(rid, "checked")
        self.assertTrue(any("read again from the start: 40 s" in t for t in self.titles()))

    def test_review_receives_aggregate_measurements_only(self):
        rid = self.run_one(outcome="error", tools=[("private.tool", "error")])
        self.run_one(outcome="error", tools=[("private.tool", "error")])
        self.run_one(tools=[("private.tool", "done")])
        response = {"suggestions": [{"kind": "instruction", "text": "Check each requirement.", "reason": "2 errors."},
                                    {"kind": "apply", "text": "Run something.", "reason": "No."}]}
        ask = Mock(return_value=json.dumps(response))
        with patch.dict(sys.modules, frontier=SimpleNamespace(local_ask=ask)):
            status, review = M.handle("POST", "/metrics/review", lambda k: "1", {"prompt": "private instructions"})
        self.assertEqual(status, 200)
        self.assertEqual(review["suggestions"], response["suggestions"][:1])
        prompt = ask.call_args.args[0]
        for private in (rid, "private.tool", "private instructions"):
            self.assertNotIn(private, prompt)
        self.assertIn('"error_requests": 2', prompt)
        self.assertIn('"tool failures": 2', prompt)
        issues = M.summary(1)["problems"]
        self.assertIn(rid, {r["rid"] for p in issues for r in p["examples"]})
        self.assertTrue(all(r["at"] and "steps" not in r for p in issues for r in p["examples"]))

    def test_review_empty_unavailable_and_malformed(self):
        ask = Mock()
        with patch.dict(sys.modules, frontier=SimpleNamespace(local_ask=ask)):
            self.assertEqual(M.handle("POST", "/metrics/review", lambda k: "1", {})[0], 400)
            ask.assert_not_called()
            self.run_one()
            for reply, status in (("", 503), ("Try changing the settings.", 502),
                                  ('{"suggestions":[]}', 200)):
                with self.subTest(reply=reply):
                    ask.return_value = reply
                    self.assertEqual(M.handle("POST", "/metrics/review", lambda k: "1", {})[0], status)

    def test_summary_and_the_page(self):
        rid = self.run_one(tools=[("run_command", "done")], cards=[("allow", 2), ("deny", 1)], checks=[["requirement"]])
        s = M.summary(1)
        self.assertEqual((s["requests"], s["finished"], s["outcomes"], s["cards"]["declined"], s["checks"]["final_check_found"]), (1, 1, {"checked": 1}, 1, 1))
        self.assertIn("Tool: run_command", s["stages"])
        self.assertEqual(M.handle("GET", "/metrics/request", lambda k: rid if k == "id" else "", {})[1]["rid"], rid)
        self.assertEqual(M.handle("GET", "/metrics/request", lambda k: "nope", {})[0], 404)
        self.assertEqual(M.handle("GET", "/metrics/summary", lambda k: "abc", {})[1]["days"], 7)
        json.dumps(s)


class Names(unittest.TestCase):
    def test_code_mode_reaches_the_records(self):
        """Code mode has a function called metrics(); the records module must not be hidden behind it (it was, and every Code request failed)."""
        import agent
        import metrics as records
        self.assertIs(agent.usage, records)
        for f in ("begin", "event", "end", "result_of"):
            self.assertTrue(callable(getattr(agent.usage, f)), f)
        self.assertTrue(callable(agent.metrics))
        import ast
        tree = ast.parse(open(agent.__file__, encoding="utf-8").read())
        bad = [n.lineno for n in ast.walk(tree) if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == "metrics"]
        self.assertEqual(bad, [], "metrics.<something> in agent.py means the function, not the records module")


if __name__ == "__main__":
    unittest.main(verbosity=1)
