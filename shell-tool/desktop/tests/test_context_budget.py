"""M04 request, headroom and metrics fixtures, plus a comparison with 34af6e2."""

import base64
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch
import zipfile


ROOT = Path(__file__).resolve().parents[3]
BASELINE = "34af6e282e8728c2ba9199bd8b0dc041a24b9126"


def load(root):
    sys.path[:0] = [str(root / "shell-tool"), str(root)]
    frontier = types.ModuleType("frontier")
    frontier.DIR = str(root)
    with patch.dict(sys.modules, {"frontier": frontier}):
        import agent
    return agent


def png(width, height, padding=0):
    header = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
    data = header + width.to_bytes(4, "big") + height.to_bytes(4, "big") + b"\x00" * padding
    return "data:image/png;base64," + base64.b64encode(data).decode()


def user(text):
    return {"role": "user", "content": text, "alter_request": True}


def sample(root):
    agent = load(root)
    session = agent.Session(str(ROOT), "context-a-b")
    results = {}
    with patch.object(agent, "lessons_prompt", return_value=""), patch.object(agent.T, "git_info", return_value=None):
        for name, messages in (
            ("short", [user("Read the project instructions.")]),
            ("attachments", [user([{"type": "text", "text": "Explain the following file.\n" + "alpha beta " * 2200},
                                    {"type": "image_url", "image_url": {"url": png(1920, 1080)}}])]),
            ("long", [user("Earlier task."), {"role": "assistant", "content": "Earlier detail. " * 3300}, user("Continue.")]),
            ("over_limit", [user("Earlier task."), {"role": "assistant", "content": "Earlier detail. " * 4000}, user("Continue.")]),
        ):
            session.messages = messages
            if hasattr(agent, "prepare_code_request"):
                _, budget = agent.prepare_code_request(session, "fixture-model", 32768, False)
                results[name] = {k: budget[k] for k in ("input", "system", "tools", "history", "images", "reply_reserve", "remaining", "over_limit")}
            else:
                results[name] = {"history_meter": round(agent.weight(session.messages) / 3.2), "reply_cap": 16384}
    return results


class ContextBudget(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.agent = load(ROOT)

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.session = self.agent.Session(folder.name, "context-fixture")
        patcher = patch.object(self.agent, "lessons_prompt", return_value="")
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_prepared_request_budget_includes_instructions_tools_text_and_images(self):
        agent = self.agent
        self.session.messages = [user("Hi.")]
        body, before = agent.prepare_code_request(self.session, "model", 32768, True, preview=True)
        self.assertNotIn("alter_project_state", self.session.messages[0])
        self.assertGreater(before["system"], 0)
        self.assertGreater(before["tools"], 0)
        self.assertEqual(before["reply_reserve"], body["max_tokens"])
        self.assertEqual(before["remaining"], 32768 - before["input"] - body["max_tokens"])
        self.session.messages.append(user([{"type": "text", "text": "an attached file\n" + "line " * 1000},
                                           {"type": "image_url", "image_url": {"url": png(1280, 900)}}]))
        _, after = agent.prepare_code_request(self.session, "model", 32768, True)
        self.assertGreater(after["history"], before["history"])
        self.assertGreater(after["images"], 0)
        self.assertEqual(after["input"], sum(after[k] for k in ("system", "tools", "history", "images", "framing")))
        budget = agent.context_budget
        self.assertEqual(budget.image_tokens(png(1280, 900)), budget.image_tokens(png(1280, 900, 100000)))
        self.assertGreater(budget.image_tokens(png(1280, 900)), budget.image_tokens(png(320, 200)))

    def test_summary_is_exposed_as_part_of_history(self):
        agent = self.agent
        summary = "[Summary of earlier Code turns]\nThe test fixture uses an exact case."
        self.session.messages = [{"role": "user", "content": summary, "alter_summary": True}, user("Continue.")]
        body, budget = agent.prepare_code_request(self.session, "model", 262144, True, preview=True)
        self.assertEqual(body["messages"][1], {"role": "user", "content": summary})
        self.assertEqual(budget["summary"], agent.context_budget.text_tokens(summary))
        self.assertLess(budget["summary"], budget["history"])
        self.assertEqual(budget["input"], sum(budget[k] for k in ("system", "tools", "history", "images", "framing")))

    def test_oversized_turn_with_no_older_history_is_kept_and_never_dispatched(self):
        agent = self.agent
        message = user("one large document " * 11000)
        self.session.messages = [message]
        prepared = agent.prepare_code_request(self.session, "model", 32768, False)
        self.assertTrue(prepared[1]["over_limit"])
        with patch.object(agent.urllib.request, "urlopen") as send:
            self.assertFalse(agent.compact(self.session, "model", 32768))
            self.assertEqual(self.session.messages, [message])
            with self.assertRaisesRegex(ValueError, "too little room"):
                agent.stream(self.session, "model", {}, prepared=prepared)
            send.assert_not_called()

    def test_optional_task_state_yields_to_the_user_prompt_when_space_is_tight(self):
        agent = self.agent
        message = user("Read the current file before resuming.")
        self.session.messages = [message]
        original, budget = agent.prepare_code_request(self.session, "model", 32768, False, preview=True)
        window = (4 * budget["input"] + 2) // 3
        message["alter_task_state"] = {"first_session_request": "Earlier request."}
        with patch.dict(agent.os.environ, {"ALTER_CODE_TASK_STATE": "on"}):
            full = agent.code_messages(self.session, False, preview=True)
            self.assertIn("Earlier request.", full[-1]["content"])
            self.assertTrue(agent.context_budget.estimate(full, original["tools"], window)["over_limit"])
            body, fitted = agent.prepare_code_request(self.session, "model", window, False, preview=True)
        self.assertFalse(fitted["over_limit"])
        self.assertEqual(body["messages"], original["messages"])
        self.assertEqual(message["alter_task_state"]["first_session_request"], "Earlier request.")

    def test_summary_preserves_the_current_request_and_its_attachment(self):
        agent = self.agent
        current = user([{"type": "text", "text": "Keep these exact words."},
                        {"type": "image_url", "image_url": {"url": png(620, 400)}}])
        edit = {"role": "tool", "tool_call_id": "call_1", "content": "Keep this tool result."}
        self.session.messages = [user("old request"), {"role": "assistant", "content": "old answer"}, current,
                                 {"role": "assistant", "content": "", "tool_calls": [{"id": "call_1"}]}, edit,
                                 {"role": "user", "content": "[Alter verification note]"}]
        original = self.session.messages[2:]
        reply = io.BytesIO(json.dumps({"choices": [{"message": {"content": "earlier summary"}}]}).encode())
        with patch.object(agent.urllib.request, "urlopen", return_value=reply) as send, patch.object(self.session, "save"):
            self.assertTrue(agent.compact(self.session, "model", 32768))
        recap = json.loads(send.call_args.args[0].data)
        self.assertNotIn("Keep these exact words", str(recap))
        self.assertEqual(self.session.messages[1:], original)
        wire, _ = agent.prepare_code_request(self.session, "model", 32768, True)
        self.assertNotIn("alter_request", str(wire))
        self.assertNotIn("alter_summary", str(wire))

    def test_bounded_compaction_keeps_current_turn_and_retries_an_incomplete_handover(self):
        agent = self.agent
        image = png(620, 400)
        goal = self.session.add(kind="user", text="Preserve the original audit tag.")
        active = self.session.add(kind="user", text="Use the latest route.")
        current = {**user([{"type": "text", "text": active["text"]},
                          {"type": "image_url", "image_url": {"url": image}}]), "alter_request_id": active["id"]}
        history = [{**user(goal["text"]), "alter_request_id": goal["id"]},
                   {"role": "assistant", "content": "archived detail " * 8000}, current]

        def response(text, finish):
            return io.BytesIO(json.dumps({"choices": [{"message": {"content": text}, "finish_reason": finish}]}).encode())

        for finish, strategy, expected_calls in (("stop", "task-state", 1), ("length", "legacy-fallback", 2)):
            with self.subTest(finish=finish):
                self.session.messages = list(history)
                self.session.reads = {"old_path": "old_revision"}
                replies = [response("Short handover", finish), response("Complete legacy handover", "stop")]
                with patch.dict(agent.os.environ, {"ALTER_CODE_TASK_STATE": "on", "ALTER_CODE_COMPACTION": "on"}), \
                        patch.object(agent.urllib.request, "urlopen", side_effect=replies) as send, patch.object(self.session, "save"):
                    result = agent.compact(self.session, "model", 262144)
                self.assertEqual(result["strategy"], strategy)
                self.assertEqual(send.call_count, expected_calls)
                bounded = json.loads(send.call_args_list[0].args[0].data)
                self.assertEqual(bounded["max_tokens"], 1200)
                self.assertIn(goal["text"], bounded["messages"][1]["content"])
                self.assertNotIn(image, str(bounded))
                self.assertLess(len(bounded["messages"][1]["content"]), 2600)
                self.assertEqual(self.session.messages[-1]["content"], current["content"])
                self.assertEqual(self.session.messages[-1]["alter_task_state"]["first_session_request"], goal["text"])
                self.assertEqual(self.session.reads, {})

    def test_engine_reported_input_is_separate_and_missing_usage_stays_unknown(self):
        agent = self.agent
        self.session.messages = [user("Hi.")]
        self.session.mrid = "fixture"
        entry = self.session.add(kind="assistant")
        for reported in (3210, None):
            chunk = {"choices": [{"delta": {"content": "Done."}}]}
            if reported is not None:
                chunk["usage"] = {"prompt_tokens": reported}
            stream = io.BytesIO(b"data: " + json.dumps(chunk).encode() + b"\n")
            with patch.object(agent.urllib.request, "urlopen", return_value=stream), patch.object(agent.usage, "event") as event:
                prepared = agent.prepare_code_request(self.session, "model", None, False)
                agent.stream(self.session, "model", entry, prepared=prepared)
            self.assertFalse(self.session.context_budget["window_reported"])
            self.assertEqual(self.session.context_budget["engine_input"], reported)
            self.assertEqual(event.call_args.kwargs["engine_input"], reported)
            self.assertEqual(event.call_args.kwargs["estimated_input"], prepared[1]["input"])

    def test_sampled_memory_metrics_are_a_separate_peak(self):
        usage = self.agent.usage
        with patch.dict(usage.active, {"test": {}}, clear=True):
            usage.record_memory("test", {"ram_used": 500, "gpu_mem_used": 100})
            usage.record_memory("test", {"ram_used": 400, "gpu_mem_used": 200})
            memory = usage.active["test"]["memory"]
            self.assertEqual(memory, {"peak_ram_bytes": 500, "ram_samples": 2, "peak_vram_bytes": 200, "vram_samples": 2})
        row = usage.timeline({"begin": {"rid": "test", "t": 1, "stable_prefix": True},
                              "end": {"secs": 7, "engine_scope": "shared", **memory}, "events": [
                                  {"e": "context", "estimated_input": 4000, "engine_input": 3900, "t": 2},
                                  {"e": "context", "estimated_input": 3000, "engine_input": None, "t": 3}]})
        self.assertEqual(row["code"]["context"]["peak_estimated_input"], 4000)
        self.assertIsNone(row["code"]["context"]["engine_input"])
        self.assertEqual(row["code"]["memory"], memory)
        self.assertEqual(row["model"]["engine_scope"], "shared")


def compare():
    with tempfile.TemporaryDirectory() as folder:
        archive = subprocess.check_output(["git", "archive", "--format=zip", BASELINE, "shell-tool", "alter_paths.py"], cwd=ROOT)
        with zipfile.ZipFile(io.BytesIO(archive)) as source:
            source.extractall(folder)
        def run(root):
            data = subprocess.check_output([sys.executable, "-I", "-B", str(Path(__file__).resolve()), "--sample", str(root)])
            return json.loads(data)

        baseline, candidate = run(folder), run(ROOT)
    checks = {"counts_system_and_tool_definitions": all(c["system"] > 0 and c["tools"] > 0 for c in candidate.values()),
              "includes_more_than_history_meter": all(candidate[k]["input"] > old["history_meter"] for k, old in baseline.items()),
              "charges_attachments_and_long_history": candidate["attachments"]["images"] > 0 and candidate["long"]["input"] > candidate["short"]["input"],
              "sets_reply_headroom_for_32k": candidate["short"]["reply_reserve"] == 8192,
              "baseline_reply_cap_would_exceed_window_with_long_prompt": candidate["long"]["input"] + baseline["long"]["reply_cap"] > 32768,
              "candidate_preserves_reply_headroom_in_long_prompt": not candidate["long"]["over_limit"],
              "candidate_flags_full_request_before_dispatch": candidate["over_limit"]["over_limit"]}
    print(json.dumps({"baseline_commit": BASELINE, "window": 32768, "baseline": baseline, "candidate": candidate,
                      "checks": checks}, indent=2))
    return not all(checks.values())


if __name__ == "__main__":
    if sys.argv[1:] == ["--compare"]:
        raise SystemExit(compare())
    if len(sys.argv) == 3 and sys.argv[1] == "--sample":
        print(json.dumps(sample(Path(sys.argv[2]))))
    else:
        unittest.main()
