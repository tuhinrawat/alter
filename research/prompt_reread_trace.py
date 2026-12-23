"""Attribute prompt processing to individual calls in an isolated Code benchmark."""

from contextlib import contextmanager
import json
import math
import time
from unittest.mock import patch


# Use the same large, low-reuse threshold as Alter's Analytics.
LARGE_PROMPT = 8000
MIN_REUSE_PERCENT = 30
PROMPT_FIELDS = ("model", "tools", "tool_choice", "reasoning_effort")
ROLES = {"system", "developer", "user", "assistant", "tool"}


class MeasuredReply:
    """Pass the real response through while timing decoded output and counting tokens."""

    def __init__(self, response, row, started, after_tools):
        self.response = response
        self.row = row
        self.started = started
        self.after_tools = after_tools
        self.ended = False

    def __enter__(self):
        self.response.__enter__()
        return self

    def __exit__(self, *args):
        try:
            return self.response.__exit__(*args)
        finally:
            self.end()

    def close(self):
        try:
            self.response.close()
        finally:
            self.end()

    def end(self):
        if not self.ended:
            self.row["wall_ms"] = round((time.perf_counter() - self.started) * 1000, 2)
            self.ended = True

    def __iter__(self):
        for line in self.response:
            if line.startswith(b"data:"):
                payload = line[5:].strip()
                if payload == b"[DONE]":
                    self.row["completed"] = True
                else:
                    self.observe(payload, streaming=True)
            yield line
        self.end()

    def read(self, *args):
        data = self.response.read(*args)
        self.observe(data, streaming=False)
        return data

    def observe(self, data, *, streaming):
        try:
            message = json.loads(data)
        except (ValueError, UnicodeError):
            return
        if not isinstance(message, dict):
            return
        if message.get("error"):
            self.row["api_error"] = True
        usage = message.get("usage")
        tokens = usage.get("prompt_tokens") if isinstance(usage, dict) else None
        if type(tokens) is int and tokens > 0:
            self.row["api_prompt_tokens"] = tokens
        choices = message.get("choices")
        if not choices or not isinstance(choices[0], dict):
            return
        choice = choices[0]
        if not streaming or choice.get("finish_reason"):
            self.row["completed"] = True
        delta = choice.get("delta")
        if not streaming or not isinstance(delta, dict):
            return
        output = next((name for name in ("content", "reasoning_content", "reasoning", "tool_calls") if delta.get(name)), None)
        if output and self.row["first_output_ms"] is None:
            now = time.perf_counter()
            self.row["first_output_ms"] = round((now - self.started) * 1000, 2)
            self.row["tool_wait_ms"] = (round((now - self.after_tools) * 1000, 2)
                                        if self.after_tools is not None else None)


class PromptTrace:
    """Keep only call types, structural changes and timings in the report."""

    def __init__(self):
        self.calls = []
        self.previous = {}
        self.kind = "other"
        self.after_tools = None
        self.session = None

    @contextmanager
    def observe_agent(self, agent):
        def scoped(function, kind):
            def run(*args, **kwargs):
                previous = self.kind, self.after_tools, self.session
                self.kind, self.after_tools = kind, kwargs.get("after_tools")
                self.session = args[0].id if kind == "code" else None
                try:
                    return function(*args, **kwargs)
                finally:
                    self.kind, self.after_tools, self.session = previous
            return run

        with patch.object(agent, "stream", scoped(agent.stream, "code")), \
                patch.object(agent, "compact", scoped(agent.compact, "compaction")), \
                patch.object(agent, "against_request", scoped(agent.against_request, "verification")), \
                patch.object(agent, "maybe_critic", scoped(agent.maybe_critic, "critic")):
            yield

    def request(self, opener, request, args, kwargs, stage):
        data = json.loads(request.data)
        messages = data.get("messages", [])
        previous = self.previous.get(self.session)
        row = {"call": len(self.calls) + 1, "stage": stage, "kind": self.kind,
               "session": ("side" if stage == "switch-away" else "primary") if self.kind == "code" else None,
               "previous_call_kind": self.calls[-1]["kind"] if self.calls else None,
               "previous_code_call": previous[0] if previous else None,
               "message_count": len(messages), "common_messages": None, "first_changed_role": None,
               "prompt_change": None, "changed_fields": [], "api_prompt_tokens": None,
               "first_output_ms": None, "tool_wait_ms": None, "wall_ms": None, "completed": False, "api_error": False}
        if self.kind == "code":
            row.update(self.history_change(previous[1] if previous else None, data))
            row["preceding_tools"] = self.preceding_tools(messages)
            self.previous[self.session] = row["call"], data
        self.calls.append(row)
        started = time.perf_counter()
        try:
            response = opener(request, *args, **kwargs)
        except OSError:
            row["wall_ms"] = round((time.perf_counter() - started) * 1000, 2)
            raise
        return MeasuredReply(response, row, started, self.after_tools)

    @staticmethod
    def preceding_tools(messages):
        result_ids = set()
        for message in reversed(messages):
            if message.get("role") == "tool":
                result_ids.add(message.get("tool_call_id"))
                continue
            if message.get("role") != "assistant" or not result_ids:
                break
            names = [call["function"]["name"] for call in message.get("tool_calls", [])
                     if call.get("id") in result_ids]
            return [name for name in names if name.isidentifier() and len(name) <= 64]
        return []

    @staticmethod
    def history_change(previous, current):
        if previous is None:
            return {"prompt_change": "first_code_call"}
        before, after = previous.get("messages", []), current.get("messages", [])
        common = 0
        for old, new in zip(before, after):
            if old != new:
                break
            common += 1
        fields = [field for field in PROMPT_FIELDS if previous.get(field) != current.get(field)]
        if common < len(before):
            role = (after[common] if common < len(after) else before[common]).get("role")
            relation = "history_changed"
        else:
            role = None
            relation = "appended" if len(after) > common else "unchanged"
        return {"prompt_change": relation, "common_messages": common,
                "first_changed_role": role if role in ROLES else None, "changed_fields": fields}

    def report(self, status, samples):
        if status == "matched":
            if not samples or len(samples) != len(self.calls):
                status = "call_count_mismatch"
            elif any(not row["completed"] or row["api_error"] for row in self.calls):
                status = "incomplete_response"
            elif any(row["api_prompt_tokens"] is not None and row["api_prompt_tokens"] != sample[0]
                     for row, sample in zip(self.calls, samples)):
                status = "api_prompt_count_mismatch"
            elif any(total != reused + fresh for total, reused, fresh, *_ in samples):
                status = "invalid_prompt_totals"
        calls = []
        for index, row in enumerate(self.calls):
            if status != "matched":
                calls.append(row.copy())
                continue
            total, reused, fresh, read_ms, generated, write_ms = samples[index]
            prior_call = row["previous_code_call"]
            low_reuse = total > LARGE_PROMPT and reused * 100 < total * MIN_REUSE_PERCENT
            append_low_reuse = bool(low_reuse and prior_call and samples[prior_call - 1][0] > LARGE_PROMPT
                                    and row["prompt_change"] in ("appended", "unchanged") and not row["changed_fields"])
            calls.append({**row, "prompt_tokens": total, "fresh_tokens": fresh, "reused_tokens": reused,
                          "prefill_ms": read_ms, "generated_tokens": generated, "decode_ms": write_ms,
                          "large_low_reuse": low_reuse, "append_low_reuse": append_low_reuse})
        waits = sorted(row["tool_wait_ms"] for row in calls if row["tool_wait_ms"] is not None)
        return {"engine_log_status": status, "api_prompt_counts": sum(row["api_prompt_tokens"] is not None for row in calls),
                "large_low_reuse_calls": sum(row["large_low_reuse"] for row in calls) if status == "matched" else None,
                "append_low_reuse_calls": sum(row["append_low_reuse"] for row in calls) if status == "matched" else None,
                "tool_wait_p90_ms": waits[math.ceil(len(waits) * .9) - 1] if waits else None,
                "tool_wait_samples": len(waits), "calls": calls}


def show(trace):
    print(f"Per-call prompt trace: {trace['engine_log_status']}.")
    rows = trace["calls"]
    print("| Call | Stage | Activity | Prompt change | Reused | Fresh | Reading ms | First output ms | After tool ms |")
    print("| ---: | --- | --- | --- | ---: | ---: | ---: | ---: | ---: |")
    for row in rows:
        change = row["prompt_change"] or "—"
        if row["first_changed_role"]:
            change += f" ({row['first_changed_role']})"
        if row["changed_fields"]:
            change += ", " + ", ".join(row["changed_fields"])
        if row.get("append_low_reuse"):
            change += " (low reuse)"
        values = [row.get(field) for field in ("reused_tokens", "fresh_tokens", "prefill_ms", "first_output_ms", "tool_wait_ms")]
        timings = " | ".join(f"{value:,}" if value is not None else "—" for value in values)
        activity = row["kind"]
        if row.get("preceding_tools"):
            activity += " after " + ", ".join(row["preceding_tools"])
        print(f"| {row['call']} | {row['stage']} | {activity} | {change} | {timings} |")
    if trace["engine_log_status"] == "matched":
        print(f"Large prompts with low reuse: {trace['large_low_reuse_calls']}; "
              f"unchanged or appended Code histories with low reuse: {trace['append_low_reuse_calls']}.")
    p90 = trace["tool_wait_p90_ms"]
    if p90 is not None:
        print(f"p90 after tools: {p90:,.2f} ms ({trace['tool_wait_samples']} samples).")
