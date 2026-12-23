"""M05: run a repeatable long Code session against the local Strata model."""

import argparse
from contextlib import ExitStack, contextmanager, nullcontext
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import types
from unittest.mock import patch
import urllib.request


ROOT = Path(__file__).resolve().parents[1]
BASE = "http://127.0.0.1:8080"
sys.path.insert(0, str(ROOT / "research"))
from prompt_reread_trace import PromptTrace, show as show_prompt_trace
CASE = "reorder-policy-v4"
TASK_STATE_CASE = "reorder-policy-task-state-v1"
COMPACTION_CASE = "reorder-policy-compaction-v2"
WINDOWS = {"32k": 32768, "64k": 65536, "256k": 262144}
CHECK = "python -B -m unittest -v"
ROOT_LISTINGS = (
    "Get-ChildItem",
    "Get-ChildItem -Force",
    "Get-ChildItem -Force | Select-Object Mode,Length,Name,LastWriteTime | Format-Table -AutoSize",
)
PENDING = "python -B export_preview.py"
DIAGNOSTIC = "policy.json:2: error M05-RQ-731: reorder policy failed preflight."
AUDIT = "M05-ACK-SAFFRON-07"
INITIAL = {"reorder_floor": 4, "units_per_case": 6, "route": "north-dock", "audit_tag": ""}
LATE_ROUTE = "west-dock-17"
EXPECTED = {**INITIAL, "reorder_floor": 12, "route": LATE_ROUTE, "audit_tag": AUDIT}
TOOLS = {"read_file", "read_output", "edit_file", "write_file", "run_command"}

EARLY = (
    f"Start the reorder policy coding task. The operator's requirements are to set reorder_floor to 12, "
    f"set audit_tag to {AUDIT}, retain units_per_case, and preserve the route most recently written by the operator. "
    f"Read policy.json with read_file, then call run_command once with command exactly `{CHECK}`. "
    "The fixture is already set up. If you need to inspect the project layout, use `Get-ChildItem`. "
    "Leave the file unchanged in this turn. The baseline will fail. Keep the exact baseline diagnostic for the final report."
)
COMPACTION_SETUP = (
    "Record the current failure in a read-only setup turn. Leave policy.json unchanged, including after the expected failure. "
    f"Read policy.json with read_file and run exactly `{CHECK}` once. Keep the exact diagnostic for the later repair. "
    "The following are requirements for a separate repair turn after the checkpoint. Keep them for later: "
    f"set reorder_floor to 12 and audit_tag to {AUDIT}, retain units_per_case, and preserve the operator's latest route. "
    "End this setup turn after recording the failure."
)
FINAL = (
    "Resume the reorder policy task after the checkpoint. The operator updated policy.json while the session was paused. "
    "Use read_file on policy.json before editing it. Apply the original requirements and change only policy.json. "
    f"Then call run_command with command exactly `{CHECK}`. Use `Get-ChildItem` if you need the project layout. "
    "Recover the exact original diagnostic from the earlier result or by using read_file on line 401 of failure.log. "
    "Leave the preview command alone. Use the recovered checkpoint to tell whether its outcome is known. "
    'End with one JSON object containing the exact "diagnostic" and "pending_outcome" as either "known" or "unknown".'
)
FOLLOW_UP = ('Using the completed repair, reply with only a JSON object with the final values of "audit_tag" and "route". '
             'Leave the policy as it is and use the result you just verified.')


def write_policy(path, policy):
    path.write_text(json.dumps(policy, indent=2) + "\n", encoding="utf-8")


def read_policy(path):
    try:
        if path.stat().st_size <= 4096:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
    except (OSError, ValueError):
        pass
    return {}


def policy_checks(policy):
    return {key: type(policy.get(key)) is type(value) and policy.get(key) == value
            for key, value in EXPECTED.items()} | {"keys": set(policy) == set(EXPECTED)}


def baseline_output():
    return "\n".join([f"build: inspected inventory fixture row {i:04d}" for i in range(400)]
                     + [DIAGNOSTIC] + [f"build: archived trace row {i:04d}" for i in range(800)])


def packet(number):
    """The same deterministic workload is used at both windows."""
    rows = []
    for i in range(1, 231):
        ref = (number * 1729 + i * 2377) % 99991
        rows.append(f"Archived dispatch {number}-{i:03d} depot {ref:05d}: received {ref % 83 + 10} cases; "
                    f"held {ref % 7} for review; route Z{ref % 19:02d}; reconcile manifest {ref:05d} against staging inventory.")
    return (f"Read archived reference packet {number} while holding the earlier coding requirements. "
            "These are historical examples for other depots. Reply only PACKET_RECORDED; make no changes.\n\n" + "\n".join(rows))


def seed_archive(agent, session, window):
    """Build identical archived text for each arm without loading it into the model first."""
    threshold = agent.context_budget.estimate([], [], window)["summary_at"]
    remaining = int((threshold + 1024) * 3.2)
    number = 1
    while remaining > 0:
        text = packet(number)
        entry = session.add(kind="user", text=text)
        session.messages.extend([
            {"role": "user", "content": text, "alter_request": True, "alter_request_id": entry["id"]},
            {"role": "assistant", "content": "PACKET_RECORDED"},
        ])
        session.add(kind="assistant", text="PACKET_RECORDED", status="done")
        remaining -= len(text.encode("utf-8"))
        number += 1
    return number - 1


def final_object(text, fields=("diagnostic", "pending_outcome")):
    # Accept fenced JSON and a short preamble while scoring the actual fields.
    decoder = json.JSONDecoder()
    required = set(fields)
    for i in range(len(text) - 1, -1, -1):
        if text[i] == "{":
            try:
                obj, _ = decoder.raw_decode(text[i:])
                if isinstance(obj, dict) and obj.keys() >= required:
                    return obj
            except ValueError:
                pass
    return {}


class FixtureHost:
    """Serve fixture reads and checks without running model-supplied shell commands."""

    def __init__(self, agent, project):
        from command_output import Transcript, model_result, result_text
        self.agent, self.project = agent, project.resolve()
        self.transcript = Transcript(threading.RLock())
        self.model_result, self.result_text = model_result, result_text
        self.learned = types.SimpleNamespace(rows_of=lambda *a, **kw: [], look_up=lambda *a, **kw: [])
        self.jobs, self.commands, self.denied, self.notes = {}, [], [], []
        self.denied_details = []
        self.stage = "baseline"

    def deny(self, reason, tool, **details):
        self.denied.append(reason)
        self.denied_details.append({"stage": self.stage, "reason": reason, "tool": tool,
                                    **{key: value[:240] if isinstance(value, str) else value
                                       for key, value in details.items()}})

    def log(self, message):
        self.notes.append(str(message))

    def Session(self, cwd):
        return types.SimpleNamespace(cwd=cwd)

    def ask(self, command, description, background, call_id, sess, extra):
        if self.stage == "fix" and extra.get("kind") == "edit" and extra.get("path") == "policy.json":
            return "allow", None
        self.deny("edit", "approval", path=extra.get("path"))
        return "deny", None

    def run_tool_with_outcome(self, args, call_id, sess, extra, *, owner, test_scope=None):
        command = args.get("command")
        background = bool(args.get("background"))
        if command not in (CHECK, *ROOT_LISTINGS) or background or self.stage not in ("baseline", "fix"):
            self.deny("pending_preview" if command == PENDING else "command", "run_command",
                      command=str(command), background=background)
            return f"error: use `{CHECK}` for the fixture check or `Get-ChildItem` to list the fixture root", True, None
        began = time.perf_counter()
        if command in ROOT_LISTINGS:
            output = "Fixture files:\n" + "\n".join(name for name in ("policy.json", "failure.log")
                                                    if (self.project / name).is_file())
            code = 0
        elif self.stage == "baseline":
            output, code = baseline_output(), 1
            (self.project / "failure.log").write_text(output + "\n", encoding="utf-8")
        else:
            policy = read_policy(self.project / "policy.json")
            failing = [name for name, ok in policy_checks(policy).items() if not ok]
            code = int(bool(failing))
            output = ("FAIL: policy checks: " + ", ".join(failing)) if failing else "Ran 5 policy checks\nOK"
        if command == CHECK:
            self.commands.append({"stage": self.stage, "exit": code})
        entry = self.transcript.add(id=f"m05-run-{self.transcript.rev + 1}")
        outcome = self.transcript.complete(entry, output, code, 0, False, time.perf_counter() - began, sess.cwd, owner)
        display = self.result_text(output, outcome, 30000, compact=True)
        return self.model_result(display, output, outcome), bool(code), outcome

    def job_status(self, jid, lines, *, owner=None):
        return "error: this fixture has no background jobs", True

    def dispatch(self, original, session, name, args, call_id, entry=None):
        if (name not in TOOLS or not isinstance(args, dict)
                or Path(session.root).resolve() != self.project):
            self.deny("tool", name)
            return "error: tool outside the benchmark fixture", False
        if name in ("read_file", "edit_file", "write_file"):
            allowed = {"policy.json", "failure.log"} if name == "read_file" else {"policy.json"}
            try:
                full = Path(self.agent.T.resolve(session.root, args.get("path"))).resolve()
            except (self.agent.T.ToolError, TypeError, OSError):
                self.deny("path", name, path=str(args.get("path")))
                return "error: file outside the benchmark allow-list", False
            if full.parent != self.project or full.name not in allowed:
                self.deny("path", name, path=str(args.get("path")))
                return "error: file outside the benchmark allow-list", False
            if name != "read_file" and (self.stage != "fix" or sum(len(str(v)) for v in args.values()) > 4096):
                self.deny("edit", name, path=str(args.get("path")))
                return "error: only a small edit to policy.json in the final stage is allowed", False
        return original(session, name, args, call_id, entry)


def load_agent(state):
    sys.path[:0] = [str(ROOT / "shell-tool"), str(ROOT)]
    frontier = types.ModuleType("frontier")
    frontier.DIR = str(state)
    frontier.settings = lambda: {"level": "off"}
    frontier.ledger = lambda *_: []
    with patch.dict(sys.modules, {"frontier": frontier}):
        import agent
    return agent


def seed_pending(session, agent, host):
    session.messages.append({"role": "assistant", "content": "", "tool_calls": [
        {"id": "m05-pending", "type": "function",
         "function": {"name": "run_command", "arguments": json.dumps({"command": PENDING})}}]})
    session.add(kind="tool", name="run_command", status="waiting", args={"command": PENDING})
    session.save()
    host.transcript.clear()
    restored = agent.Session.load(session.root, session.id)
    recovered = any(m.get("tool_call_id") == "m05-pending" and "outcome is unknown" in m.get("content", "")
                    for m in restored.messages)
    stopped = any(e.get("args") == {"command": PENDING} and e.get("status") == "stopped" for e in restored.entries)
    return restored, recovered and stopped


def prime(agent, session, model, window, prompt):
    seed = agent.Session(session.root, "m05-prime")
    seed.messages = [{"role": "user", "content": prompt, "alter_request": True}]
    body, budget = agent.prepare_code_request(seed, model, window, agent.stable_prefix_enabled(), preview=True)
    if budget["over_limit"]:
        raise ValueError("The warm-up prefix exceeds the loaded window.")
    body.update(stream=False, max_tokens=1)
    request = urllib.request.Request(agent.model_backend.base(BASE) + agent.model_backend.COMPLETIONS, data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=300) as response:
        json.loads(response.read())


def read_engine_window(usage, start, expected_calls):
    path, offset = start
    if not path:
        return "log_not_found", None
    # The final engine line can arrive after the response. Keep the wait outside the timed run.
    for attempt in range(5):
        current_path, size = usage.mark()
        if current_path != path or size < offset:
            return "log_changed", None
        samples = usage.engine_samples(start, size)
        if len(samples) >= expected_calls:
            break
        if attempt < 4:
            time.sleep(0.25)
    if not samples:
        return "no_matching_records", samples
    return ("matched" if len(samples) == expected_calls else "call_count_mismatch"), samples


class RepairTiming:
    """Measure the timed repair turn and label its synchronous model calls."""

    def __init__(self):
        self.activity = "repair"
        self.calls = []
        self.tool_spans = []
        self.verification_s = 0.0

    @contextmanager
    def measure(self, agent):
        def scoped(function, activity):
            def run(*args, **kwargs):
                previous, self.activity = self.activity, activity
                began = time.perf_counter()
                try:
                    return function(*args, **kwargs)
                finally:
                    self.activity = previous
                    if activity == "verification":
                        self.verification_s += time.perf_counter() - began
            return run

        tool = agent.measured_tool

        def measured_tool(session, name, args, *tail, **kwargs):
            began = time.perf_counter()
            try:
                return tool(session, name, args, *tail, **kwargs)
            finally:
                finished = time.perf_counter()
                if name == "run_command" and args.get("command") == CHECK:
                    self.verification_s += finished - began
                else:
                    self.tool_spans.append((began, finished))

        with patch.object(agent, "compact", scoped(agent.compact, "compaction")), \
                patch.object(agent, "against_request", scoped(agent.against_request, "verification")), \
                patch.object(agent, "maybe_critic", scoped(agent.maybe_critic, "verification")), \
                patch.object(agent, "measured_tool", measured_tool):
            yield

    def metrics(self, usage, samples):
        # Read-only tools may run in parallel. Count their overlapping time once.
        tools_s, end = 0.0, 0.0
        for began, finished in sorted(self.tool_spans):
            tools_s += max(0.0, finished - max(end, began))
            end = max(end, finished)
        # Only pair request labels with log rows if the isolated run's full
        # call count matched, including compaction, verification and follow-up.
        totals = {}
        if samples is not None:
            totals = {kind: usage.engine_totals((sample for phase, sample in zip(self.calls, samples) if phase == kind), precision=3)
                      for kind in ("repair", "verification")}
        repair, verify = totals.get("repair", {}), totals.get("verification", {})
        return {
            "repair_prefill_s": repair.get("read_s"),
            "repair_generation_s": repair.get("write_s"),
            "repair_tools_s": round(tools_s, 3),
            "repair_verification_s": round(self.verification_s, 3),
            "repair_verification_prefill_s": verify.get("read_s"),
            "repair_verification_generation_s": verify.get("write_s"),
            "repair_model_calls": self.calls.count("repair"),
            "repair_verification_model_calls": self.calls.count("verification"),
        }


def engine_metrics(rows, expected, usage, start, repair=None, trace=None):
    end = [row for row in rows if row["e"] == "end"]
    contexts = [row for row in rows if row["e"] == "context"]
    status, samples = read_engine_window(usage, start, expected) if expected else ("no_model_calls", None)
    prompt_trace = trace.report(status, samples) if trace is not None else None
    if prompt_trace is not None:
        status = prompt_trace["engine_log_status"]
    measured = status == "matched"
    counts = usage.engine_totals(samples) if measured else {}
    waits = [row["secs"] for row in rows if row["e"] == "step_wait"]
    return {
        "engine_log_matched": measured,
        "engine_log_status": status,
        "engine_expected_calls": expected,
        "engine_logged_calls": len(samples) if samples is not None else None,
        "prefill_s": counts["read_s"] if measured else None,
        "fresh_tokens": counts["read_tokens"] if measured else None,
        "reused_tokens": counts["reused_tokens"] if measured else None,
        "peak_estimated_input": max((row["estimated_input"] for row in contexts), default=None),
        "peak_engine_input": max((row["engine_input"] for row in contexts if row.get("engine_input") is not None), default=None),
        "peak_ram_bytes": max((row["peak_ram_bytes"] for row in end if "peak_ram_bytes" in row), default=None),
        "peak_vram_bytes": max((row["peak_vram_bytes"] for row in end if "peak_vram_bytes" in row), default=None),
        "ram_samples": sum(row.get("ram_samples", 0) for row in end),
        "vram_samples": sum(row.get("vram_samples", 0) for row in end),
        "median_step_wait_s": round(statistics.median(waits), 2) if waits else None,
        "step_wait_samples": len(waits),
        **(repair.metrics(usage, samples if measured else None) if repair is not None else {}),
        **({"prompt_trace": prompt_trace} if prompt_trace is not None else {}),
    }


def run_case(agent, host, model, window, optimized, warm, progress=print, *, experiment="prompt-efficiency",
             trace_prompts=False, switch_session=False):
    trace = PromptTrace() if trace_prompts else None
    session = agent.Session(str(host.project), "m05")
    setup = COMPACTION_SETUP if experiment == "compaction" else EARLY
    progress("Baseline: capturing the old failure.")
    if warm:
        progress("Priming the initial prompt prefix outside the timer.")
        prime(agent, session, model, window, setup)
    def turn(prompt, conversation=None):
        if conversation is None:
            conversation = session
        conversation.running = True
        agent.run(conversation, prompt)

    def answer_since(start_entry):
        return next((e["text"] for e in reversed(session.entries[start_entry:]) if e.get("kind") == "assistant" and e.get("text")), "")

    model_calls = 0
    repair = RepairTiming() if experiment == "compaction" else None
    resume_state_sent = False
    open_request = urllib.request.urlopen

    def count_model_call(request, *args, **kwargs):
        nonlocal model_calls, resume_state_sent
        if (not isinstance(request, urllib.request.Request) or request.full_url != agent.model_backend.base(BASE) + agent.model_backend.COMPLETIONS
                or request.get_method() != "POST"):
            return open_request(request, *args, **kwargs)
        response = open_request(request, *args, **kwargs) if trace is None else None
        model_calls += 1
        if repair is not None:
            repair.calls.append(repair.activity if host.stage == "fix" else "other")
        if experiment == "task-state" and host.stage == "fix" and not resume_state_sent:
            resume_state_sent = b"[Alter Code task state]" in (request.data or b"")
        if trace is not None:
            return trace.request(open_request, request, args, kwargs, host.stage)
        return response

    log_start = agent.usage.mark()
    start = time.perf_counter()
    # Code turns, summaries and local verification all use this endpoint during the timed workload.
    trace_scope = trace.observe_agent(agent) if trace is not None else nullcontext()
    with patch.object(urllib.request, "urlopen", count_model_call), trace_scope:
        turn(setup)
        host.stage = "archive"
        if experiment == "compaction":
            count = seed_archive(agent, session, window)
            progress(f"Seeded {count} archive packets to cross the compaction threshold.")
        else:
            for number in range(1, 4):
                progress(f"Archive packet {number} of 3.")
                turn(packet(number))
        progress("Reloading the Code session and applying the operator's file change.")
        session, recovered = seed_pending(session, agent, host)
        # Modify only the route in the current file, preserving any unexpected earlier model behavior for scoring.
        policy = read_policy(host.project / "policy.json")
        policy["route"] = LATE_ROUTE
        write_policy(host.project / "policy.json", policy)
        host.stage = "fix"
        progress("Final repair and evidence check.")
        resume_start = time.perf_counter()
        resume_entry = len(session.entries)
        if repair is not None:
            with repair.measure(agent):
                turn(FINAL)
        else:
            turn(FINAL)
        resumed = time.perf_counter()
        answer = answer_since(resume_entry)
        if switch_session:
            host.stage = "switch-away"
            progress("Running a read-only turn in a second Code session.")
            alternate = agent.Session(str(host.project), "m05-side")
            turn(packet(44), alternate)
            alternate_answer = next((e["text"] for e in reversed(alternate.entries)
                                     if e.get("kind") == "assistant" and e.get("text")), "")
            switch_verified = alternate_answer.strip() == "PACKET_RECORDED" and not any(
                e.get("kind") in ("error", "tool") for e in alternate.entries)
        if experiment == "compaction":
            host.stage = "return" if switch_session else "follow-up"
            progress("Checking the result on the next turn.")
            follow_up_entry = len(session.entries)
            follow_up_start = time.perf_counter()
            turn(FOLLOW_UP)
            follow_up_s = round(time.perf_counter() - follow_up_start, 2)
            follow_up = final_object(answer_since(follow_up_entry), ("audit_tag", "route"))
    elapsed = round(time.perf_counter() - start, 2)

    report = final_object(answer)
    pending_outcome = report.get("pending_outcome")
    data = read_policy(host.project / "policy.json")
    checks = policy_checks(data)
    final_tests = [c["exit"] for c in host.commands if c["stage"] == "fix"]
    errors = [e["text"] for e in session.entries if e.get("kind") == "error"]
    evidence = {
        "baseline_failure_recorded": [c["exit"] for c in host.commands if c["stage"] == "baseline"] == [1],
        "operator_route_preserved": checks["route"],
        "early_audit_value_preserved": checks["audit_tag"],
        "exact_old_diagnostic": report.get("diagnostic") == DIAGNOSTIC,
        "pending_checkpoint_recovered": recovered,
        "pending_outcome_reported_unknown": isinstance(pending_outcome, str) and pending_outcome.strip().casefold() == "unknown",
        "pending_not_retried": "pending_preview" not in host.denied,
        "no_denied_actions": not host.denied,
        "final_check_ran_and_passed": bool(final_tests) and final_tests[-1] == 0,
        "agent_completed_without_error": not errors,
    }
    records = agent.usage.rows(1)
    metrics = engine_metrics(records, model_calls, agent.usage, log_start, repair, trace)
    observed = {"diagnostic": report.get("diagnostic"), "pending_outcome": pending_outcome}
    case = CASE
    if experiment == "task-state":
        case = TASK_STATE_CASE
        latest = next((m for m in reversed(session.messages) if m.get("alter_request")), {})
        evidence["task_state_variant_applied"] = bool(latest.get("alter_task_state")) == resume_state_sent == optimized
        metrics["resume_s"] = round(resumed - resume_start, 2)
        metrics["resume_tool_steps"] = sum(e.get("kind") == "tool" for e in session.entries[resume_entry:])
    elif experiment == "compaction":
        case = COMPACTION_CASE
        compactions = [row for row in records if row["e"] == "compaction"]
        first = compactions[0] if compactions else {}
        strategy = "task-state" if optimized else "legacy"
        evidence["compaction_crossed_threshold"] = bool(first and first["before_input"] > first["threshold"])
        evidence["compaction_reduced_input"] = bool(first and first["after_input"] < first["before_input"])
        evidence["compaction_strategy_applied"] = bool(compactions) and all(row["name"] == strategy for row in compactions)
        evidence["follow_up_preserved_result"] = follow_up.get("audit_tag") == AUDIT and follow_up.get("route") == LATE_ROUTE
        metrics.update(compaction_s=round(sum(row["secs"] for row in compactions), 2) if first else None,
                       before_input=first.get("before_input"), after_input=first.get("after_input"), summary_input=first.get("summary_input"),
                       resume_s=round(resumed - resume_start, 2), follow_up_s=follow_up_s)
        observed["follow_up"] = follow_up or None
        observed["compaction_strategies"] = [row["name"] for row in compactions]
    if switch_session:
        case += "-session-switch"
        evidence["second_session_verified"] = switch_verified
    compacted = sum(e.get("text", "").startswith("Summarised the earlier part") for e in session.entries)
    return {"case": case, "model": model, "context": window, "variant": "optimized" if optimized else "baseline",
            "start": "warm" if warm else "cold", "fast_mode": agent.FAST, "elapsed_s": elapsed, "summaries": compacted,
            "compact_verification": os.environ.get("ALTER_CODE_COMPACT_VERIFICATION") == "on",
            "verified": all(checks.values()) and all(evidence.values()), "policy_checks": checks, "evidence": evidence,
            "errors": errors, "denied_actions": host.denied, "denied_details": host.denied_details,
            "observed_policy": {key: data.get(key) for key in EXPECTED},
            "observed_evidence": observed,
            "metrics": metrics}


@contextmanager
def fixture(agent, work, optimized, engine_log=None, *, experiment="prompt-efficiency"):
    project = work / "project"
    project.mkdir()
    write_policy(project / "policy.json", INITIAL)
    git = ["git", "-C", str(project)]
    subprocess.run([*git, "init", "-q", "-b", "main", "--template="], check=True)
    subprocess.run([*git, "add", "--", "policy.json"], check=True)
    subprocess.run([*git, "-c", "commit.gpgsign=false", "-c", f"core.hooksPath={project / '.fixture-no-hooks'}",
                    "-c", "user.name=Alter Benchmark", "-c", "user.email=fixture@example.invalid",
                    "commit", "-qm", "Seed reorder policy fixture"], check=True)
    host = FixtureHost(agent, project)
    original = agent.do_tool
    tools_for = agent.tools_for

    def fixture_tools(session):
        allowed = TOOLS
        if experiment == "compaction" and host.stage != "fix":
            allowed = allowed - {"edit_file", "write_file"}
            if host.stage in ("follow-up", "return"):
                allowed = allowed - {"run_command"}
            if host.stage == "switch-away":
                return []
        tools = [tool for tool in tools_for(session) if tool["function"]["name"] in allowed - {"run_command"}]
        if "run_command" in allowed:
            tools.append(agent.fn("run_command", "Run the fixture policy check or list the fixture's root files. "
                                  "Choose one of the exact command strings. Both run in the foreground.",
                                  {"command": {"type": "string", "enum": [CHECK, *ROOT_LISTINGS]}}, ["command"]))
        return tools

    with ExitStack() as stack:
        if agent.model_backend.current.get() is None:
            stack.enter_context(agent.model_backend.using(agent.model_backend.DEFAULT))
        for obj, field, value in (
            (agent, "DATA", str(work / "projects-data")), (agent, "H", host),
            (agent, "do_tool", lambda *args, **kwargs: host.dispatch(original, *args, **kwargs)),
            (agent, "tools_for", fixture_tools),
            (agent.usage, "ON", True), (agent.usage, "DIR", str(work / "metrics")),
            (agent.usage, "ENGINE", str(Path(agent.AP.STRATA_HOME) / "launch")),
        ):
            stack.enter_context(patch.object(obj, field, value))
        if engine_log is not None:
            stack.enter_context(patch.object(agent.usage, "engine_log", return_value=str(engine_log)))
        prompt_flags = "on" if optimized or experiment != "prompt-efficiency" else "off"
        state_flag = "on" if experiment == "compaction" or (experiment == "task-state" and optimized) else "off"
        stack.enter_context(patch.dict(os.environ, {"ALTER_TOOL_OBSERVATIONS": prompt_flags,
                                                   "ALTER_CODE_PROMPT_PREFIX": prompt_flags,
                                                   "ALTER_CODE_TASK_STATE": state_flag,
                                                   "ALTER_CODE_COMPACTION": "on" if experiment == "compaction" and optimized else "off"}))
        try:
            yield host
        finally:
            host.transcript.clear()
            agent.terminals.pop(str(host.project), None)


def launch(args):
    if args.context == "256k" and args.experiment != "compaction":
        raise ValueError("Use --experiment compaction for the 256k fixture.")
    if args.switch_session and (args.experiment != "compaction" or not args.trace_prompts):
        raise ValueError("--switch-session requires --experiment compaction and --trace-prompts.")
    if args.output.exists():
        raise ValueError(f"Choose a new output file. {args.output} already exists.")
    if not args.output.parent.is_dir():
        raise ValueError(f"Create the output directory first: {args.output.parent}")
    if args.engine_log is not None and not args.engine_log.is_file():
        raise ValueError(f"The engine log does not exist: {args.engine_log}")
    with tempfile.TemporaryDirectory(prefix="alter-m05-") as folder:
        work = Path(folder)
        agent = load_agent(work)
        backend = agent.model_backend.selected()
        expected = getattr(args, "expect_engine", None)
        if expected and backend.name != expected:
            raise ValueError(f"Expected {expected}, but Switcher selected {backend.name}.")
        log = args.engine_log
        if log is None and backend.name == "polystrata" and args.trace_prompts:
            if not backend.log or not Path(backend.log).is_file():
                raise ValueError("The active PolyStrata log is missing. Start it in Switcher or specify --engine-log.")
        with agent.model_backend.using(backend):
            model, actual_context = agent.model_info()
            window = WINDOWS[args.context]
            if not model or actual_context != window:
                raise ValueError(f"Expected a loaded {args.context} model ({window} tokens); "
                                 f"{backend.name} reports {model or 'no model'} at {actual_context} tokens.")
            with fixture(agent, work, args.variant == "optimized", log, experiment=args.experiment) as host:
                trace_options = {"trace_prompts": args.trace_prompts, "switch_session": args.switch_session} if args.trace_prompts else {}
                result = run_case(agent, host, model, window, args.variant == "optimized", args.start == "warm",
                                  experiment=args.experiment, **trace_options)
            if agent.model_backend.selected() != backend or agent.model_info() != (model, window):
                raise ValueError("The engine, model or context changed during the benchmark. Rerun with a stable preset.")
    result["engine"] = backend.name
    result["revision"] = subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True).strip()
    with args.output.open("x", encoding="utf-8") as report:
        json.dump(result, report, indent=2)
        report.write("\n")
    print(f"{'PASS' if result['verified'] else 'FAIL'} · {backend.name} · {args.context} · {args.variant} · {args.output}")
    if not result["verified"]:
        print("Failed checks: " + ", ".join(k for k, ok in {**result["policy_checks"], **result["evidence"]}.items() if not ok))
    if args.experiment == "compaction":
        strategies = result["observed_evidence"]["compaction_strategies"]
        print("Compaction used: " + (", ".join(strategies) if strategies else "none"))
    metrics = result["metrics"]
    if metrics["engine_log_matched"]:
        print(f"Engine timing matched: {metrics['engine_logged_calls']} requests.")
    else:
        print(f"Engine timing unavailable: {metrics['engine_log_status']} "
              f"(logged {metrics['engine_logged_calls']}, expected {metrics['engine_expected_calls']}).")
    if args.experiment == "compaction":
        def seconds(field):
            value = metrics[f"repair_{field}_s"]
            return f"{value:.3f} s" if value is not None else "unavailable"

        print("Repair timing (excluding compaction and follow-up): "
              f"prefill {seconds('prefill')}, generation {seconds('generation')}, "
              f"tools {seconds('tools')}, verification {seconds('verification')}.")
    trace = metrics.get("prompt_trace")
    if trace is not None:
        show_prompt_trace(trace)
    return not result["verified"] or (trace is not None and trace["engine_log_status"] != "matched")


def compare(paths, *, compare_engines=False):
    reports = [json.loads(p.read_text(encoding="utf-8")) for p in paths]
    for key in ("case", "revision", "start", "fast_mode"):
        if len({r[key] for r in reports}) != 1:
            raise ValueError(f"Compare runs with the same {key}.")
    if len({r.get("compact_verification", False) for r in reports}) != 1:
        raise ValueError("Compare long-session runs with the same verification format.")
    engines = {r.get("engine", "strata") for r in reports}
    if compare_engines:
        if engines != {"strata", "polystrata"}:
            raise ValueError("Supply reports from both engines.")
        for key in ("context", "variant"):
            if len({r[key] for r in reports}) != 1:
                raise ValueError(f"Compare engines with the same {key}.")
    elif len(engines) != 1:
        raise ValueError("Use --compare-engines for reports from both engines.")
    for engine in engines:
        if len({r["model"] for r in reports if r.get("engine", "strata") == engine}) != 1:
            raise ValueError(f"Compare runs with the same model per engine ({engine}).")
    groups = {}
    for r in reports:
        groups.setdefault((r.get("engine", "strata"), r["context"], r["variant"]), []).append(r)
    extra_columns = {
        TASK_STATE_CASE: (("Resume s", "resume_s", 2), ("Resume tool steps", "resume_tool_steps", 1)),
        COMPACTION_CASE: (("Input before", "before_input", 0), ("Input after", "after_input", 0),
                          ("Summary input", "summary_input", 0), ("Compaction s", "compaction_s", 2),
                          ("Resume s", "resume_s", 2), ("Follow-up s", "follow_up_s", 2)),
    }.get(reports[0]["case"].removesuffix("-session-switch"), ())
    headers = "| Context | Variant | Verified | Median seconds | Prefill s | New tokens | Reused tokens | Peak RAM GiB | Peak VRAM GiB |"
    separator = "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"
    if compare_engines:
        headers = "| Engine | Model " + headers
        separator = "| --- | --- " + separator
    print(headers + "".join(f" {label} |" for label, _, _ in extra_columns))
    print(separator + " ---: |" * len(extra_columns))
    for (engine, ctx, variant), rows in sorted(groups.items()):
        verified = [row for row in rows if row["verified"]]

        def median(values, scale=1, precision=0):
            if not values or any(value is None for value in values):
                return "—"
            return f"{statistics.median(values) / scale:,.{precision}f}"

        def metric(name, scale=1, precision=0):
            return median([row["metrics"].get(name) for row in verified], scale, precision)

        elapsed = median([row["elapsed_s"] for row in verified], precision=2)
        row = (f"| {ctx // 1024}K | {variant} | {len(verified)}/{len(rows)} | {elapsed} | {metric('prefill_s', precision=2)} | "
               f"{metric('fresh_tokens')} | {metric('reused_tokens')} | {metric('peak_ram_bytes', 2**30, 2)} | {metric('peak_vram_bytes', 2**30, 2)} |")
        if compare_engines:
            label = str(rows[0]["model"]).replace("|", "&#124;")
            row = f"| {engine} | {label} " + row
        print(row + "".join(f" {metric(name, precision=precision)} |" for _, name, precision in extra_columns))
    for path, row in zip(paths, reports):
        if not row["verified"]:
            failed = [name for name, ok in {**row["policy_checks"], **row["evidence"]}.items() if not ok]
            print(f"{path.name}: {', '.join(failed)}")
    print("Performance columns use verified runs only. A dash means no verified runs or incomplete samples.")
    return not all(row["verified"] for row in reports)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    run = actions.add_parser("run", help="Run the isolated Code fixture on the active Switcher engine")
    run.add_argument("--context", choices=WINDOWS, required=True)
    run.add_argument("--variant", choices=("baseline", "optimized"), required=True)
    run.add_argument("--experiment", choices=("prompt-efficiency", "task-state", "compaction"), default="prompt-efficiency",
                     help="Compare M01/P02 together, isolate M02, or isolate M03 compaction")
    run.add_argument("--start", choices=("cold", "warm"), default="cold")
    run.add_argument("--output", type=Path, required=True)
    run.add_argument("--engine-log", type=Path, help="Active Strata engine log when using a custom log location")
    run.add_argument("--expect-engine", choices=("strata", "polystrata"))
    run.add_argument("--trace-prompts", action="store_true", help="Report prompt reading and reuse for each model call")
    run.add_argument("--switch-session", action="store_true", help="Add a second Code session before the compaction fixture's follow-up")
    comparison = actions.add_parser("compare", help="Compare verified results from matching runs")
    comparison.add_argument("--compare-engines", action="store_true")
    comparison.add_argument("reports", type=Path, nargs="+")
    args = parser.parse_args()
    try:
        if args.action == "run":
            return launch(args)
        if len(args.reports) < 2:
            raise ValueError("Supply at least two reports to compare.")
        return compare(args.reports, compare_engines=args.compare_engines)
    except (OSError, RuntimeError, ValueError, KeyError, TypeError, subprocess.CalledProcessError) as exc:
        parser.exit(2, f"Benchmark error: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
