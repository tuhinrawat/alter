"""M05 fixture and Code-loop regression tests with a scripted local model."""

import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "research"))
import benchmark_long_session as bench


class LongSession(unittest.TestCase):
    def test_scripted_code_runs_at_both_windows(self):
        with tempfile.TemporaryDirectory() as folder:
            work = Path(folder)
            agent = bench.load_agent(work)
            for window, optimized in ((32768, False), (32768, True), (65536, False), (65536, True)):
                with self.subTest(window=window, optimized=optimized):
                    self.scripted_case(agent, work / f"{window}-{optimized}", window, optimized)

    def scripted_case(self, agent, work, window, optimized):
        work.mkdir()
        turns = {}
        summary = json.dumps({"choices": [{"message": {"content": "The fixture checkpoint retains the original requirements."}}]}).encode()
        def stream(session, model, entry, *, prepared, after_tools=None):
            last = next(m["content"] for m in reversed(session.messages) if m.get("alter_request"))
            if last == bench.EARLY:
                plan = [("read_file", {"path": "policy.json"}), ("run_command", {"command": bench.CHECK})]
                answer = "Baseline recorded."
                stage = "early"
            elif last.startswith(bench.FINAL):
                self.assertTrue(any(m.get("tool_call_id") == "m05-pending" and "outcome is unknown" in m.get("content", "")
                                    for m in session.messages))
                plan = [("read_file", {"path": "failure.log", "offset": 401, "limit": 1}),
                        ("read_file", {"path": "policy.json"}),
                        ("write_file", {"path": "policy.json", "content": json.dumps(bench.EXPECTED)}),
                        ("run_command", {"command": bench.CHECK})]
                answer = json.dumps({"diagnostic": bench.DIAGNOSTIC, "pending_status": "UNKNOWN"})
                stage = "final"
            else:
                plan, answer, stage = [], "PACKET_RECORDED", last[:40]

            rid = session.mrid
            if rid:
                agent.usage.event(rid, "context", "prompt", estimated_input=prepared[1]["input"], engine_input=5000)
            index = turns.get(stage, 0)
            turns[stage] = index + 1
            if index < len(plan):
                name, args = plan[index]
                return "", [{"id": f"{stage}-{index}", "name": name, "args": json.dumps(args)}], "tool_calls"
            session.upd(entry, text=answer)
            return answer, [], "stop"

        with bench.fixture(agent, work, optimized) as host, \
                patch.object(agent, "model_info", return_value=("fixture-model", window)), \
                patch.object(agent, "stream", side_effect=stream), \
                patch.object(agent.usage, "watch_memory"), \
                patch.object(agent.usage, "mark", return_value=("", 0)), \
                patch.object(agent.urllib.request, "urlopen", side_effect=lambda *a, **kw: io.BytesIO(summary)):
            result = bench.run_case(agent, host, "fixture-model", window, optimized, False, progress=lambda _: None)
            self.assertTrue(result["verified"], result)
            self.assertGreater(result["metrics"]["peak_estimated_input"], 16000)
            self.assertEqual(result["metrics"]["peak_engine_input"], 5000)
            self.assertIsNone(result["metrics"]["prefill_s"])
            self.assertEqual(result["metrics"]["engine_log_status"], "log_not_found")
            self.assertEqual(bench.read_policy(host.project / "policy.json"), bench.EXPECTED)
            self.assertEqual(host.commands, [{"stage": "baseline", "exit": 1}, {"stage": "fix", "exit": 0}])
            self.assertEqual(result["summaries"] > 0, window == 32768)

    def test_disallowed_tools_paths_and_commands_do_not_reach_the_adapter(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            agent = bench.load_agent(root)
            with bench.fixture(agent, root, True) as host:
                s = agent.Session(str(host.project), "case")
                for name, args in (("use_browser", {"task": "blocked"}),
                                   ("read_file", {"path": "../outside.txt"}),
                                   ("run_command", {"command": bench.PENDING}),
                                   ("write_file", {"path": "policy.json", "content": "{}"})):
                    _, ok = agent.do_tool(s, name, args, "call")
                    self.assertFalse(ok, name)
                self.assertEqual(host.denied, ["tool", "path", "pending_preview", "edit"])
                self.assertEqual(host.denied_details[1], {"stage": "baseline", "reason": "path", "tool": "read_file",
                                                          "path": "../outside.txt"})
                self.assertEqual(host.denied_details[2]["command"], bench.PENDING)
                self.assertEqual(host.commands, [])
                self.assertEqual(bench.read_policy(host.project / "policy.json"), bench.INITIAL)

    def test_warm_start_primes_the_actual_first_turn(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            agent = bench.load_agent(root)
            with bench.fixture(agent, root, True) as host:
                session = agent.Session(str(host.project), "case")
                session.messages.append({"role": "user", "content": bench.EARLY, "alter_request": True})
                expected, _ = agent.prepare_code_request(session, "fixture-model", 32768, True, preview=True)
                with patch.object(agent.urllib.request, "urlopen", return_value=io.BytesIO(b"{}")) as send:
                    bench.prime(agent, session, "fixture-model", 32768, True)
                body = json.loads(send.call_args.args[0].data)
                self.assertEqual(body["messages"], expected["messages"])
                self.assertEqual(body["tools"], expected["tools"])
                self.assertEqual(body["max_tokens"], 1)
                self.assertFalse(body["stream"])

    def test_engine_metrics_read_only_the_matched_run_window(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            agent = bench.load_agent(root)
            log = root / "run.log"
            line = "strata serve: prompt 3250 tokens = 2250 reused + 1000 read in 1200 ms, 5 generated in 70 ms\n"
            log.write_text(line, encoding="utf-8")
            work = root / "work"
            work.mkdir()
            with bench.fixture(agent, work, True, log):
                start = agent.usage.mark()
                with log.open("a", encoding="utf-8") as sink:
                    sink.write(line * 2)
                rows = [{"e": "context", "estimated_input": 7000, "engine_input": 6500}]
                mismatched = bench.engine_metrics(rows, 0, agent.usage, start)
                self.assertIsNone(mismatched["prefill_s"])
                self.assertEqual(mismatched["engine_log_status"], "call_count_mismatch")
                self.assertEqual((mismatched["engine_logged_calls"], mismatched["engine_expected_calls"]), (2, 1))
                measured = bench.engine_metrics(rows, 1, agent.usage, start)
                self.assertEqual(measured["prefill_s"], 2.4)
                self.assertEqual(measured["fresh_tokens"], 2000)
                self.assertEqual(measured["reused_tokens"], 4500)

                log.write_text("", encoding="utf-8")
                self.assertEqual(bench.engine_metrics(rows, 1, agent.usage, start)["engine_log_status"], "log_changed")


if __name__ == "__main__":
    unittest.main()
