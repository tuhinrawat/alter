"""P02 request-shape A/B, compatibility, and timing fixtures without a model."""

import io
import json
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "shell-tool"))
frontier = types.ModuleType("frontier")
frontier.DIR = str(ROOT)     # no frontier providers or Windows credentials in these fixtures
with patch.dict(sys.modules, {"frontier": frontier}):
    import agent
metrics = agent.usage


def tool_exchange(session):
    session.messages.extend([
        {"role": "assistant", "content": "", "tool_calls": [{"id": "call_1", "type": "function",
         "function": {"name": "edit_file", "arguments": "{}"}}]},
        {"role": "tool", "tool_call_id": "call_1", "content": "Edited app.py (+1 -1)."},
    ])


def prefix_case(root, enabled):
    session = agent.Session(root, "prefix-fixture")
    session.messages.append({"role": "user", "content": "Fix the total and test it."})
    with patch.dict(os.environ, {"ALTER_TOOL_OBSERVATIONS": "on"}), patch.object(agent, "lessons_prompt", return_value=""), \
            patch.object(agent.T, "git_info", side_effect=[{"branch": "main", "changed": 0}, {"branch": "main", "changed": 1}]):
        first = agent.code_messages(session, enabled)
        tool_exchange(session)
        second = agent.code_messages(session, enabled)
    return first, second, session


class Prefix(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        self.session = agent.Session(self.root, "prefix-fixture")

    def test_routine_edit_preserves_previous_messages_with_p02_only(self):
        before, after, _ = prefix_case(self.root, False)
        self.assertIn("0 changed file(s)", before[0]["content"])
        self.assertIn("1 changed file(s)", after[0]["content"])
        self.assertNotEqual(before[0], after[0])

        before, after, session = prefix_case(self.root, True)
        self.assertEqual(before, after[:len(before)])
        self.assertIn("0 changed file(s)", before[-1]["content"])
        self.assertIn("1 changed file(s)", after[-1]["content"])
        self.assertEqual(after[-1]["tool_call_id"], "call_1")
        self.assertEqual(session.messages[-1]["content"], "Edited app.py (+1 -1).")
        self.assertTrue(all("alter_project_state" not in m for m in after))

    def test_branch_scope_permissions_and_instructions_are_refreshable(self):
        self.session.messages.append({"role": "user", "content": "Read app.py."})
        instructions = Path(self.root) / "AGENTS.md"
        instructions.write_text("Use the unit tests.", encoding="utf-8")
        with patch.object(agent, "lessons_prompt", return_value=""), patch.object(agent.T, "git_info") as git:
            git.return_value = {"branch": "main", "changed": 0}
            first = agent.code_messages(self.session, True)
            tool_exchange(self.session)
            git.return_value = {"branch": "feature", "changed": 0}
            branched = agent.code_messages(self.session, True)
            self.assertIn("Git: branch feature", branched[-1]["content"])
            self.assertEqual(first, branched[:len(first)])
            instructions.write_text("Use the integration tests.", encoding="utf-8")
            self.session.mode = "plan"
            plan = agent.code_messages(self.session, True)
            self.assertIn("PLAN MODE", plan[0]["content"])
            self.assertIn("Use the integration tests.", plan[0]["content"])
            names = {t["function"]["name"] for t in agent.tools_for(self.session)}
            self.assertNotIn("run_command", names)
            self.assertNotIn("edit_file", names)
            _, ok = agent.do_tool(self.session, "run_command", {"command": "Write-Output blocked"}, "denied")
            self.assertFalse(ok)
            self.session.mode = "accept"
            accept = agent.code_messages(self.session, True)
            self.assertIn("commands still need approval", accept[0]["content"])

    def test_multimodal_state_survives_save_format_and_can_be_turned_off(self):
        picture = {"type": "image_url", "image_url": {"url": "data:image/png;base64,fixture"}}
        raw = [{"type": "text", "text": "Look at this."}, picture]
        self.session.messages = [{"role": "user", "content": raw}]
        with patch.object(agent, "lessons_prompt", return_value=""), patch.object(agent.T, "git_info", return_value=None):
            first = agent.code_messages(self.session, True)
            self.assertEqual(first[1]["content"][:2], raw)
            self.assertIn("Alter project state", first[1]["content"][2]["text"])
            self.session.messages = json.loads(json.dumps(self.session.messages))
            self.assertEqual(first, agent.code_messages(self.session, True))
            off = agent.code_messages(self.session, False)
            self.assertEqual(off[1], {"role": "user", "content": raw})
            self.assertIn("Not a git repository.", off[0]["content"])

    def test_state_change_at_same_boundary_uses_current_state_without_rewriting_event(self):
        self.session.messages.append({"role": "user", "content": "Check git."})
        with patch.object(agent, "lessons_prompt", return_value=""), patch.object(agent.T, "git_info", side_effect=[
                {"branch": "main", "changed": 0}, {"branch": "feature", "changed": 2}]):
            agent.code_messages(self.session, True)
            result = agent.code_messages(self.session, True)
        self.assertIn("branch feature, 2 changed file(s)", result[0]["content"])
        self.assertEqual(result[1]["content"], "Check git.")
        self.assertIn("branch main, 0 changed file(s)", self.session.messages[0]["alter_project_state"])

    def test_wait_stops_at_first_meaningful_delta_and_ignores_role_header(self):
        self.session.mrid = "test"
        self.session.messages = [{"role": "user", "content": "check"}]
        entry = self.session.add(kind="assistant")
        clock = [5]

        class TimedResponse(io.BytesIO):
            def __iter__(self):
                for at, line in zip((6, 8.25, 9), self.getvalue().splitlines(keepends=True)):
                    clock[0] = at
                    yield line

        response = TimedResponse(b'data: {"choices":[{"delta":{"role":"assistant"}}]}\n'
                                 b'data: {"choices":[{"delta":{"reasoning_content":"Checking"}}]}\n'
                                 b'data: {"choices":[{"delta":{"content":"Done"}}]}\n')
        with patch.object(agent, "lessons_prompt", return_value=""), patch.object(agent.T, "git_info", return_value=None), \
                patch.object(agent.urllib.request, "urlopen", return_value=response), \
                patch.object(agent.time, "perf_counter", side_effect=lambda: clock[0]), patch.object(metrics, "event") as event:
            message, calls, _ = agent.stream(self.session, "test-model", entry, stable_prefix=True, after_tools=5)
        self.assertEqual(message, "Done")
        self.assertEqual(calls, [])
        waits = [item for item in event.call_args_list if item.args[1] == "step_wait"]
        self.assertEqual(len(waits), 1)
        self.assertEqual(waits[0].args, ("test", "step_wait", "next_model"))
        self.assertEqual(waits[0].kwargs, {"secs": 3.25})

    def test_analytics_keeps_variants_and_calculates_waits_for_both(self):
        for enabled in (False, True):
            request = {"begin": {"rid": "test", "t": 1, "via": "code", "stable_prefix": enabled,
                                 "bounded_observations": True},
                       "end": {"secs": 21, "tests_passed": True}, "events": [
                           {"e": "card", "secs": 4, "t": 2},
                           *({"e": "step_wait", "secs": n, "t": n + 2} for n in range(1, 11)),
                       ]}
            code = metrics.timeline(request)["code"]
            self.assertEqual(code, {"stable_prefix": enabled, "bounded_observations": True, "active_s": 17,
                                    "tests_passed": True, "step_wait": {"count": 10, "median_s": 5.5, "p90_s": 9}})


if __name__ == "__main__":
    unittest.main()
