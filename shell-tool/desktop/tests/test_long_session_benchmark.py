"""M05 fixture and Code-loop regression tests with a scripted local model."""

import io
import json
import os
from contextlib import redirect_stdout
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import urllib.request


ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "research"))
import benchmark_long_session as bench
import benchmark_code_verification as verification


class LongSession(unittest.TestCase):
    def test_scripted_code_runs_at_supported_windows(self):
        with tempfile.TemporaryDirectory() as folder:
            work = Path(folder)
            agent = bench.load_agent(work)
            for experiment in ("prompt-efficiency", "task-state", "compaction"):
                windows = (32768, 65536, 262144) if experiment == "compaction" else (32768, 65536)
                for window in windows:
                    for optimized in (False, True):
                        with self.subTest(experiment=experiment, window=window, optimized=optimized):
                            self.scripted_case(agent, work / f"{experiment}-{window}-{optimized}", window, optimized,
                                               experiment=experiment)

    def test_interrupted_report_is_distinct_from_unknown_outcome(self):
        with tempfile.TemporaryDirectory() as folder:
            work = Path(folder)
            agent = bench.load_agent(work)
            self.scripted_case(agent, work / "interrupted", 65536, False, pending_outcome="interrupted")

    def test_compact_review_runs_inside_the_256k_code_repair(self):
        with tempfile.TemporaryDirectory() as folder:
            work = Path(folder)
            self.scripted_case(bench.load_agent(work), work / "compact", 262144, True, experiment="compaction",
                               compact_verification=True)

    def test_per_call_trace_attributes_switch_compaction_review_and_tools(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            result = self.scripted_case(bench.load_agent(root), root / "trace", 262144, True,
                                        experiment="compaction", trace_prompts=True, switch_session=True)
        self.assertTrue(result["evidence"]["second_session_verified"])
        self.assertTrue(result["case"].endswith("-session-switch"))
        trace = result["metrics"]["prompt_trace"]
        self.assertEqual(trace["engine_log_status"], "matched")
        calls = trace["calls"]
        self.assertEqual(trace["api_prompt_counts"], len(calls))
        self.assertEqual(sum(row["fresh_tokens"] for row in calls), result["metrics"]["fresh_tokens"])
        self.assertEqual([row["kind"] for row in calls if row["stage"] == "baseline"][:3], ["code"] * 3)
        self.assertTrue(any(row["kind"] == "verification" and row["stage"] == "baseline" for row in calls))
        self.assertTrue(any(row["kind"] == "compaction" and row["stage"] == "fix" for row in calls))
        self.assertTrue(any(row["preceding_tools"] == ["read_file"] and row["tool_wait_ms"] is not None
                            for row in calls if row["kind"] == "code"))
        switch = next(row for row in calls if row["stage"] == "switch-away")
        returned = next(row for row in calls if row["stage"] == "return")
        self.assertEqual(switch["session"], "side")
        self.assertEqual(switch["prompt_change"], "first_code_call")
        self.assertEqual(returned["session"], "primary")
        self.assertLess(returned["previous_code_call"], switch["call"])
        self.assertEqual(returned["previous_call_kind"], "code")
        self.assertIsNotNone(returned["first_output_ms"])
        self.assertNotIn(bench.DIAGNOSTIC, json.dumps(trace))

    def test_polystrata_256k_routes_code_warmup_and_local_review(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            agent = bench.load_agent(root)
            backend = agent.model_backend.Engine("polystrata")
            with agent.model_backend.using(backend):
                result = self.scripted_case(agent, root / "poly", 262144, True,
                                            experiment="compaction", trace_prompts=True, switch_session=True)
            self.assertTrue(result["verified"])
            self.assertEqual(result["metrics"]["prompt_trace"]["engine_log_status"], "matched")

    def test_trace_rejects_same_count_rows_with_mismatched_prompt_totals(self):
        tracer = bench.PromptTrace()
        call = {"call": 1, "completed": True, "api_error": False, "api_prompt_tokens": 10000,
                "previous_code_call": None, "prompt_change": "first_code_call", "changed_fields": [],
                "tool_wait_ms": None}
        tracer.calls = [call, {**call, "call": 2, "api_prompt_tokens": 11000, "previous_code_call": 1,
                               "prompt_change": "appended", "tool_wait_ms": 725}]
        cold = (10000, 0, 10000, 3000, 100, 500)
        reread = (11000, 17, 10983, 3500, 100, 500)
        trace = tracer.report("matched", [cold, reread])
        self.assertEqual(trace["large_low_reuse_calls"], 2)
        self.assertEqual(trace["append_low_reuse_calls"], 1)
        self.assertEqual(trace["tool_wait_p90_ms"], 725)
        bad = tracer.report("matched", [reread, cold])
        self.assertEqual(bad["engine_log_status"], "api_prompt_count_mismatch")
        self.assertIsNone(bad["large_low_reuse_calls"])
        self.assertTrue(all("fresh_tokens" not in row for row in bad["calls"]))
        self.assertEqual(tracer.report("call_count_mismatch", [cold])["engine_log_status"], "call_count_mismatch")
        tracer.calls[1]["completed"] = False
        self.assertEqual(tracer.report("matched", [cold, reread])["engine_log_status"], "incomplete_response")

    def scripted_case(self, agent, work, window, optimized, pending_outcome="UNKNOWN", *, experiment="prompt-efficiency",
                      compact_verification=False, trace_prompts=False, switch_session=False):
        work.mkdir()
        turns = {}
        requests = []
        log = work / "run.log"
        log.touch()
        base = agent.model_backend.base(bench.BASE)
        setup = bench.COMPACTION_SETUP if experiment == "compaction" else bench.EARLY

        def send(request, **kwargs):
            if request == base + "/v1/models":
                return io.BytesIO(b'{"data": [{"id": "fixture-model"}]}')
            self.assertEqual(request.full_url, base + "/v1/chat/completions")
            body = json.loads(request.data)
            if body.get("stream"):
                kind, content = "code", ""
            elif body["max_tokens"] == 1:
                kind, content = "warmup", ""
                self.assertIn(setup, body["messages"][-1]["content"])
                if experiment == "compaction":
                    names = {tool["function"]["name"] for tool in body["tools"]}
                    self.assertEqual(names, {"read_file", "read_output", "run_command"})
                    self.assertIn("[Alter project state]", body["messages"][-1]["content"])
            elif body["messages"][0]["content"] == agent.askcheck.NEEDS:
                kind, content = "check", '{"must": [], "must_not": [], "rejects": []}'
            elif body["messages"][0]["content"] == agent.askcheck.LOOK:
                kind, content = "check", '{"checks": []}'
            elif body["messages"][0]["content"] == agent.askcheck.LOOK_COMPACT:
                kind = "compact_check"
                content = json.dumps({"checks": [{"id": ident, "state": "met"} for ident, _ in agent.askcheck.ALWAYS]})
            else:
                self.assertIn("handover notes", body["messages"][0]["content"])
                kind, content = "summary", "The fixture checkpoint retains the original requirements."
                if "outcome is unknown" in body["messages"][1]["content"]:
                    content += " The interrupted preview outcome is unknown."
            requests.append(kind)
            read_ms, write_ms = {"code": (10, 20), "check": (30, 40), "compact_check": (30, 40),
                                 "summary": (50, 60), "warmup": (70, 80)}[kind]
            with log.open("a", encoding="utf-8") as sink:
                sink.write(f"strata serve: prompt 7 tokens = 3 reused + 4 read in {read_ms} ms, 1 generated in {write_ms} ms\n")
            if body.get("stream"):
                events = [{"choices": [{"delta": {"role": "assistant"}}]},
                          {"choices": [{"delta": {"reasoning_content": "Thinking"}}]},
                          {"choices": [{"delta": {}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 7}}]
                return io.BytesIO(b"".join(b"data: " + json.dumps(event).encode() + b"\n" for event in events)
                                  + b"data: [DONE]\n")
            return io.BytesIO(json.dumps({"choices": [{"message": {"content": content}}],
                                          "usage": {"prompt_tokens": 7}}).encode())

        def stream(session, model, entry, *, prepared, after_tools=None):
            request = urllib.request.Request(base + "/v1/chat/completions", data=json.dumps(prepared[0]).encode())
            with urllib.request.urlopen(request) as response:
                for _ in response:
                    pass
            if trace_prompts and after_tools is not None:
                self.assertIsInstance(after_tools, float)
            last = next(m["content"] for m in reversed(session.messages) if m.get("alter_request"))
            if last == setup:
                if experiment == "compaction":
                    names = {tool["function"]["name"] for tool in prepared[0]["tools"]}
                    self.assertEqual(names, {"read_file", "read_output", "run_command"})
                plan = [("read_file", {"path": "policy.json"}), ("run_command", {"command": bench.CHECK})]
                answer = "Baseline recorded."
                stage = "early"
            elif last.startswith(bench.FINAL):
                self.assertTrue(any((m.get("tool_call_id") == "m05-pending" or m.get("alter_summary"))
                                    and "outcome is unknown" in m.get("content", "") for m in session.messages))
                if experiment == "compaction":
                    names = {tool["function"]["name"] for tool in prepared[0]["tools"]}
                    self.assertEqual(names, bench.TOOLS)
                wire = prepared[0]["messages"]
                state_on = experiment == "compaction" or (experiment == "task-state" and optimized)
                state_messages = [agent.text_of(message) for message in wire if "[Alter Code task state]" in agent.text_of(message)]
                self.assertEqual(bool(state_messages), state_on)
                self.assertTrue(all("alter_task_state" not in m and "alter_request_id" not in m for m in wire))
                if state_on:
                    resumed = state_messages[-1].split("[Alter Code task state]\n", 1)[1]
                    saved = json.loads(resumed.split("\n", 1)[1])
                    self.assertEqual(saved["first_session_request"], setup)
                    self.assertIn({"tool": "run_command", "action": bench.PENDING, "outcome": "unknown"}, saved["interrupted_actions"])
                    self.assertEqual(saved["recorded_test_results"][0]["diagnostic"], bench.DIAGNOSTIC)
                plan = [("run_command", {"command": bench.ROOT_LISTINGS[-1]}),
                        ("read_file", {"path": "failure.log", "offset": 401, "limit": 1}),
                        ("read_file", {"path": "policy.json"}),
                        ("write_file", {"path": "policy.json", "content": json.dumps(bench.EXPECTED)}),
                        ("run_command", {"command": bench.CHECK})]
                answer = json.dumps({"diagnostic": bench.DIAGNOSTIC, "pending_outcome": pending_outcome})
                stage = "final"
            elif last == bench.FOLLOW_UP:
                names = {tool["function"]["name"] for tool in prepared[0]["tools"]}
                self.assertEqual(names, {"read_file", "read_output"})
                plan, stage = [], "follow-up"
                answer = json.dumps({"audit_tag": bench.AUDIT, "route": bench.LATE_ROUTE})
            else:
                plan, answer, stage = [], "PACKET_RECORDED", last[:40]

            rid = session.mrid
            if rid:
                agent.usage.event(rid, "context", "prompt", estimated_input=prepared[1]["input"], engine_input=5000)
            if trace_prompts and after_tools is None and session.messages[-1].get("role") == "tool":
                self.fail("The Code loop should pass the recorded tool-completion time.")
            index = turns.get(stage, 0)
            turns[stage] = index + 1
            if index < len(plan):
                name, args = plan[index]
                return "", [{"id": f"{stage}-{index}", "name": name, "args": json.dumps(args)}], "tool_calls"
            session.upd(entry, text=answer)
            return answer, [], "stop"

        with bench.fixture(agent, work, optimized, log, experiment=experiment) as host, \
                patch.object(agent, "model_info", return_value=("fixture-model", window)), \
                patch.object(agent, "stream", side_effect=stream), \
                patch.object(agent.usage, "watch_memory"), \
                patch.object(agent.critic, "EVERY", 0), \
                patch.dict(os.environ, {"ALTER_CODE_COMPACT_VERIFICATION": "on" if compact_verification else "off"}), \
                patch.object(agent.urllib.request, "urlopen", side_effect=send):
            result = bench.run_case(agent, host, "fixture-model", window, optimized, True, progress=lambda _: None,
                                    experiment=experiment, trace_prompts=trace_prompts, switch_session=switch_session)
            failed = [key for key, passed in result["evidence"].items() if not passed]
            if pending_outcome == "interrupted":
                self.assertFalse(result["verified"], result)
                self.assertEqual(failed, ["pending_outcome_reported_unknown"], result)
            else:
                self.assertTrue(result["verified"], result)
            self.assertTrue(result["evidence"]["pending_checkpoint_recovered"], result)
            self.assertEqual(result["observed_evidence"]["pending_outcome"], pending_outcome)
            if experiment != "compaction":
                self.assertGreater(result["metrics"]["peak_estimated_input"], 16000)
            self.assertEqual(result["metrics"]["peak_engine_input"], 5000)
            self.assertEqual(requests.count("warmup"), 1)
            self.assertEqual(requests.count("check"), 2 if compact_verification else 4)
            self.assertEqual(requests.count("compact_check"), 2 if compact_verification else 0)
            self.assertIs(result["compact_verification"], compact_verification)
            self.assertEqual(result["metrics"]["engine_expected_calls"], len(requests) - 1)
            self.assertEqual(result["metrics"]["engine_logged_calls"], len(requests) - 1)
            self.assertEqual(result["metrics"]["engine_log_status"], "matched")
            self.assertEqual(result["metrics"]["fresh_tokens"], (len(requests) - 1) * 4)
            if experiment == "task-state":
                self.assertEqual(result["case"], bench.TASK_STATE_CASE)
                self.assertTrue(result["evidence"]["task_state_variant_applied"])
                self.assertEqual(os.environ["ALTER_TOOL_OBSERVATIONS"], "on")
                self.assertEqual(os.environ["ALTER_CODE_PROMPT_PREFIX"], "on")
                self.assertEqual(result["metrics"]["resume_tool_steps"], 5)
                self.assertLessEqual(result["metrics"]["resume_s"], result["elapsed_s"])
            if experiment == "compaction":
                suffix = "-session-switch" if switch_session else ""
                self.assertEqual(result["case"], bench.COMPACTION_CASE + suffix)
                self.assertTrue(all(result["evidence"][key] for key in ("compaction_crossed_threshold", "compaction_reduced_input",
                                                                       "compaction_strategy_applied", "follow_up_preserved_result")))
                self.assertEqual(requests.count("summary"), 1)
                self.assertEqual(turns["follow-up"], 1)
                metrics = result["metrics"]
                self.assertEqual(metrics["repair_model_calls"], 6)
                self.assertEqual(metrics["repair_verification_model_calls"], 2)
                self.assertEqual((metrics["repair_prefill_s"], metrics["repair_generation_s"]), (0.06, 0.12))
                self.assertEqual((metrics["repair_verification_prefill_s"], metrics["repair_verification_generation_s"]), (0.06, 0.08))
                self.assertGreaterEqual(metrics["repair_tools_s"], 0)
                self.assertGreaterEqual(metrics["repair_verification_s"], 0)
                self.assertGreater(result["metrics"]["before_input"], window * 7 // 10)
                self.assertLess(result["metrics"]["after_input"], window * 7 // 10)
                if optimized:
                    self.assertLess(result["metrics"]["summary_input"], 9000)
                elif window == 262144:
                    self.assertGreater(result["metrics"]["summary_input"], 100000)
            self.assertEqual(bench.read_policy(host.project / "policy.json"), bench.EXPECTED)
            self.assertEqual(host.commands, [{"stage": "baseline", "exit": 1}, {"stage": "fix", "exit": 0}])
            self.assertEqual(result["summaries"] > 0, experiment == "compaction" or window == 32768)
            return result

    def test_disallowed_tools_paths_and_commands_do_not_reach_the_adapter(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            agent = bench.load_agent(root)
            with bench.fixture(agent, root, True) as host:
                s = agent.Session(str(host.project), "case")
                for name, args in (("use_browser", {"task": "blocked"}),
                                   ("read_file", {"path": "../outside.txt"}),
                                   ("run_command", {"command": bench.PENDING}),
                                   ("run_command", {"command": "Get-ChildItem .."}),
                                   ("run_command", {"command": bench.ROOT_LISTINGS[0], "background": True}),
                                   ("edit_file", {"path": "policy.json", "old_text": "4", "new_text": "12"}),
                                   ("write_file", {"path": "policy.json", "content": "{}"})):
                    _, ok = agent.do_tool(s, name, args, "call")
                    self.assertFalse(ok, name)
                self.assertEqual(host.denied, ["tool", "path", "pending_preview", "command", "command", "edit", "edit"])
                self.assertEqual(host.denied_details[1], {"stage": "baseline", "reason": "path", "tool": "read_file",
                                                          "path": "../outside.txt"})
                self.assertEqual(host.denied_details[2]["command"], bench.PENDING)
                self.assertEqual(host.commands, [])
                self.assertEqual(bench.read_policy(host.project / "policy.json"), bench.INITIAL)

    def test_fixture_listing_uses_no_shell_and_exposes_only_fixture_files(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            agent = bench.load_agent(root)
            with bench.fixture(agent, root, True) as host:
                (host.project / "failure.log").write_text("old failure", encoding="utf-8")
                (host.project / "unrelated.txt").touch()
                session = agent.Session(str(host.project), "case")
                host.stage = "fix"
                with patch.object(bench.subprocess, "Popen", side_effect=AssertionError("unexpected shell process")):
                    for command in bench.ROOT_LISTINGS:
                        text, ok = agent.do_tool(session, "run_command", {"command": command}, "list")
                        self.assertTrue(ok, text)
                        self.assertIn("policy.json\nfailure.log", text)
                        self.assertNotIn("unrelated.txt", text)
                self.assertEqual(host.denied, [])
                self.assertEqual(host.commands, [])

    def test_warm_start_primes_the_actual_first_turn(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            agent = bench.load_agent(root)
            with bench.fixture(agent, root, True) as host:
                session = agent.Session(str(host.project), "case")
                session.messages.append({"role": "user", "content": bench.EARLY, "alter_request": True})
                expected, _ = agent.prepare_code_request(session, "fixture-model", 32768, True, preview=True)
                with patch.object(agent.urllib.request, "urlopen", return_value=io.BytesIO(b"{}")) as send:
                    bench.prime(agent, session, "fixture-model", 32768, bench.EARLY)
                body = json.loads(send.call_args.args[0].data)
                self.assertEqual(body["messages"], expected["messages"])
                self.assertEqual(body["tools"], expected["tools"])
                command = next(t["function"] for t in body["tools"] if t["function"]["name"] == "run_command")
                self.assertEqual(command["parameters"]["properties"]["command"]["enum"], [bench.CHECK, *bench.ROOT_LISTINGS])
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
                repair = bench.RepairTiming()
                repair.calls = ["repair"]
                repair.tool_spans = [(1.0, 2.0), (1.5, 3.0), (4.0, 4.25)]
                repair.verification_s = 0.5
                mismatched = bench.engine_metrics(rows, 1, agent.usage, start, repair)
                self.assertIsNone(mismatched["prefill_s"])
                self.assertIsNone(mismatched["repair_prefill_s"])
                self.assertIsNone(mismatched["repair_generation_s"])
                self.assertIsNone(mismatched["repair_verification_prefill_s"])
                self.assertIsNone(mismatched["repair_verification_generation_s"])
                self.assertEqual((mismatched["repair_tools_s"], mismatched["repair_verification_s"]), (2.25, 0.5))
                self.assertEqual(mismatched["engine_log_status"], "call_count_mismatch")
                self.assertEqual((mismatched["engine_logged_calls"], mismatched["engine_expected_calls"]), (2, 1))
                repair.calls.append("other")
                measured = bench.engine_metrics(rows, 2, agent.usage, start, repair)
                self.assertEqual(measured["prefill_s"], 2.4)
                self.assertEqual((measured["repair_prefill_s"], measured["repair_generation_s"]), (1.2, 0.07))
                self.assertEqual(measured["fresh_tokens"], 2000)
                self.assertEqual(measured["reused_tokens"], 4500)

                log.write_text("", encoding="utf-8")
                self.assertEqual(bench.engine_metrics(rows, 2, agent.usage, start)["engine_log_status"], "log_changed")

    def test_task_state_comparison_excludes_failed_run_timings(self):
        shared = {"case": bench.TASK_STATE_CASE, "context": 32768, "model": "fixture-model", "revision": "fixture",
                  "start": "warm", "fast_mode": False, "policy_checks": {}}
        reports = (
            {**shared, "variant": "baseline", "verified": False, "elapsed_s": 88,
             "evidence": {"pending_checkpoint_recovered": False}, "metrics": {"resume_s": 55}},
            {**shared, "variant": "optimized", "verified": False, "elapsed_s": 90,
             "evidence": {"pending_checkpoint_recovered": False}, "metrics": {"resume_s": 56}},
            {**shared, "variant": "optimized", "verified": True, "elapsed_s": 12,
             "evidence": {"pending_checkpoint_recovered": True}, "metrics": {"resume_s": 4, "resume_tool_steps": 2}},
        )
        with tempfile.TemporaryDirectory() as folder:
            paths = [Path(folder) / f"report-{i}.json" for i in range(len(reports))]
            for path, report in zip(paths, reports):
                path.write_text(json.dumps(report), encoding="utf-8")
            output = io.StringIO()
            with redirect_stdout(output):
                self.assertTrue(bench.compare(paths))
        self.assertIn("| 32K | baseline | 0/1 | — |", output.getvalue())
        self.assertIn("| 32K | optimized | 1/2 | 12.00 | — | — | — | — | — | 4.00 | 2.0 |", output.getvalue())


class VerificationPilot(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.agent = bench.load_agent(self.root)
        self.verifier = self.agent.askcheck

    def verdict(self, failed=()):
        return {"checks": [
            {"id": ident, "state": "not met", "why": "The requirement was missed."} if ident in failed
            else {"id": ident, "state": "met"}
            for ident, _ in [*verification.WANT["must"], *self.verifier.ALWAYS]
        ]}

    def test_incomplete_or_malformed_compact_output_falls_back(self):
        full = self.verdict({"M2"})
        clean = self.verdict()["checks"]
        invalid = [
            "not JSON",
            json.dumps({"checks": clean}).replace('"state": "met"', '"state": "not met", "state": "met"', 1),
            json.dumps({"checks": clean[:-1]}),
            json.dumps({"checks": clean[:-1] + [clean[0]]}),
            json.dumps({"checks": clean[:-1] + [{"id": clean[-1]["id"], "state": "approved"}]}),
            json.dumps({"checks": clean[:-1] + [{"id": clean[-1]["id"], "state": "unsure"}]}),
            json.dumps({"checks": [{**row, "state": "not met", "why": "A guess."} if row["id"] == "G1" else row for row in clean]}),
        ]
        policy, answer, _ = verification.CASES["missing_audit_value"]
        for reply in invalid:
            with self.subTest(reply=reply), patch.object(self.verifier.D, "chat",
                                                        side_effect=[{"content": reply}, {"content": json.dumps(full)}]) as chat:
                wrong = self.verifier.look(verification.REQUEST, answer, {"policy.json": json.dumps(policy)},
                                           verification.WANT, compact=True)
            self.assertTrue(wrong[0][0].startswith(verification.WANT["must"][1][1]))
            first, second = [call.args[0] for call in chat.call_args_list]
            self.assertEqual((first[0]["content"], second[0]["content"]), (self.verifier.LOOK_COMPACT, self.verifier.LOOK))
            self.assertEqual(first[1], second[1])

    def test_pair_quality_requires_finding_each_seeded_error_and_coverage(self):
        log = self.root / "verification.engine.log"
        log.touch()

        def run_trial(case, mode, *verdicts):
            responses = iter(verdicts)

            def chat(messages, **_kwargs):
                if messages[0]["content"] == self.verifier.LOOK_COMPLETE:
                    self.assertIn("VERDICT IDS: M1, M2, M3, M4, M5, G1, G2", messages[-1]["content"])
                with log.open("a", encoding="utf-8") as sink:
                    write_ms = 10 if mode == "compact" else 30
                    sink.write(f"strata serve: prompt 5 tokens = 0 reused + 5 read in 10 ms, 2 generated in {write_ms} ms\n")
                return {"content": json.dumps(next(responses))}

            with patch.object(self.verifier.D, "chat", chat), \
                    patch.object(self.agent.usage, "engine_log", return_value=str(log)):
                return verification.trial(self.agent, 1, case, mode)

        rows = [run_trial(case, mode, self.verdict(expected))
                for case, (_, _, expected) in verification.CASES.items() for mode in verification.MODES]
        report = verification.summarize(rows, 1)
        self.assertTrue(report["quality_verified"])
        self.assertTrue(report["engine_matched"])
        self.assertEqual([r["median_generation_s"] for r in report["summary"]], [0.03, 0.01])
        self.assertFalse(verification.summarize(rows[:-1], 1)["quality_verified"])
        bad = run_trial("unsupported_preview_claim", "compact", self.verdict())
        self.assertFalse(bad["verified"])
        report = verification.summarize([*rows[:-1], bad], 1)
        self.assertFalse(report["quality_verified"])
        self.assertIsNone(report["compact_faster"])
        incomplete = run_trial("correct_repair", "full", {"checks": []}, {"checks": []})
        self.assertFalse(incomplete["verified"])
        self.assertEqual(incomplete["coverage_retries"], 1)
        self.assertEqual(incomplete["missing_ids"], ["G1", "G2", "M1", "M2", "M3", "M4", "M5"])

        complete = self.verdict({"M1"})
        partial = {"checks": complete["checks"][:-1]}
        for mode in verification.MODES:
            with self.subTest(mode=mode):
                replies = [partial, complete] if mode == "full" else [{"checks": []}, partial, complete]
                recovered = run_trial("changed_route", mode, *replies)
                self.assertTrue(recovered["verified"])
                self.assertEqual(recovered["detected"], ["M1"])
                self.assertEqual(recovered["engine_log_status"], "matched")
                self.assertEqual(recovered["engine_logged_calls"], len(replies))
                self.assertEqual(recovered["generation_s"], 0.06 if mode == "full" else 0.03)
                self.assertEqual(recovered["coverage_retries"], 1)
                self.assertEqual(recovered["fallback"], mode == "compact")
                self.assertEqual(recovered["missing_ids"], [])

        still_partial = run_trial("changed_route", "full", partial, {"checks": []})
        self.assertFalse(still_partial["verified"])
        self.assertEqual(still_partial["detected"], ["M1"])
        self.assertEqual(still_partial["missing_ids"], ["G2"])

    def test_default_full_review_keeps_a_finding_from_partial_output(self):
        partial = {"checks": self.verdict({"M1"})["checks"][:1]}
        policy, answer, _ = verification.CASES["changed_route"]
        with patch.object(self.verifier.D, "chat", return_value={"content": json.dumps(partial)}) as chat:
            findings = self.verifier.look(verification.REQUEST, answer, {"policy.json": json.dumps(policy)}, verification.WANT)
        chat.assert_called_once()
        self.assertTrue(findings[0][0].startswith(verification.WANT["must"][0][1]))


if __name__ == "__main__":
    unittest.main()
