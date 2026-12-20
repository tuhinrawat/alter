"""eval_job_claude.py - the job of eval_job.py with a Claude model in place of the local one: same tools, same made-up data, same scoring.

    python -I eval_job_claude.py --dry                          the translation and the limits, without sending anything
    python -I eval_job_claude.py <record file> <most USD>       BILLED: only with the person's yes
Before every request the most it can cost is set aside; when that would go over the limit, nothing more is sent. Only what belongs to the job
is sent: the person's lessons are switched off, and a text with a key or with a path outside the test folder stops the run.
"""
import json
import os
import re
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import eval_job as J                # noqa: E402
import frontier as FR               # noqa: E402

MODEL = "claude-opus-5-5"
IN, OUT, WRITE, READ = 4.0, 20.0, 5.0, 0.20                           # USD for a million tokens
EFFORT = {"none": "low", "low": "low", "medium": "medium", "high": "high"}
OUTSIDE = re.compile(r"[A-Za-z]:[\\/]+Users[\\/]+[^\\/\s\"'\]]+[\\/]+(?!alter-test-)[^\s\"'\\/\]]+", re.I)


class Stop(OSError):
    """No further request may be sent."""


def blocks(content):
    """A message text or list of the local format -> content blocks."""
    if isinstance(content, str):
        return [{"type": "text", "text": content}] if content.strip() else []
    out = []
    for p in content or []:
        if p.get("type") == "text":
            out.append({"type": "text", "text": p["text"]})
        elif p.get("type") == "image_url":
            kind, data = re.match(r"data:(image/\w+);base64,(.+)", p["image_url"]["url"], re.S).groups()
            out.append({"type": "image", "source": {"type": "base64", "media_type": kind, "data": data}})
    return out


class Claude:
    """Stands in for desktop.chat: takes and gives messages in the local format."""
    def __init__(self, client, limit):
        self.client, self.limit, self.lock = client, limit, threading.Lock()
        self.spent, self.held, self.rows, self.said, self.why = 0.0, 0.0, [], {}, ""

    def key(self, m):
        return (m.get("content") or "", tuple(c["id"] for c in m.get("tool_calls") or []))

    def translate(self, messages):
        system, out = "", []
        for m in messages:
            if m["role"] == "system":
                system += m["content"]
                continue
            if m["role"] == "assistant":                              # as it was said, with its thinking, so that the conversation stays the same
                role, new = "assistant", self.said.get(self.key(m)) or blocks(m.get("content")) + [
                    {"type": "tool_use", "id": c["id"], "name": c["function"]["name"], "input": json.loads(c["function"]["arguments"] or "{}")} for c in m.get("tool_calls") or []]
            elif m["role"] == "tool":
                role, new = "user", [{"type": "tool_result", "tool_use_id": m["tool_call_id"], "content": str(m["content"]) or "(empty)"}]
            else:
                role, new = "user", blocks(m["content"])
            if out and out[-1]["role"] == role:
                out[-1]["content"] = [*out[-1]["content"], *new]
            elif new:
                out.append({"role": role, "content": new})
        return system, out

    def guard(self, system, messages, tools):
        text = json.dumps([system, [[b for b in m["content"] if not (isinstance(b, dict) and b.get("type") == "image")] for m in messages], tools], ensure_ascii=False, default=lambda o: o.model_dump() if hasattr(o, "model_dump") else str(o)).replace("\\\\", "\\")
        found = [kind for kind, rx in FR.SECRET_PATTERNS if rx.search(text)]
        if found or OUTSIDE.search(text):
            self.why = "something that does not belong to the test was about to be sent: " + (", ".join(found) or "a path outside the test folder")
            raise Stop(self.why)
        return len(text) + 14000 * sum(isinstance(b, dict) and b.get("type") == "image" for m in messages for b in m["content"])

    def __call__(self, messages, tools=None, max_tokens=2000, effort="low"):
        if self.why:
            raise Stop(self.why)
        system, msgs = self.translate(messages)
        defs = [{"name": t["function"]["name"], "description": t["function"]["description"], "input_schema": t["function"]["parameters"]} for t in tools or []]
        size = self.guard(system, msgs, defs)
        with self.lock:
            entry = size / 2.5 * WRITE / 1e6 + 0.003                  # more than it can be: 2.5 characters a token, all of it new
            room = int((self.limit - self.spent - self.held - entry) / OUT * 1e6)
            most = min(max(max_tokens, 8000), room)                   # its thinking counts as output, so short limits get some air
            if most < 2000:
                self.why = f"the limit of ${self.limit:.2f} is reached (${self.spent:.3f} used)"
                raise Stop(self.why)
            hold = entry + most * OUT / 1e6
            self.held += hold
        t, cost = time.monotonic(), hold                              # a request that breaks off counts as fully used
        try:
            kw = {"model": MODEL, "max_tokens": most, "messages": msgs, "output_config": {"effort": EFFORT[effort]}, "thinking": {"type": "adaptive"}, "cache_control": {"type": "ephemeral"}}
            if system:
                kw["system"] = system
            if defs:
                kw["tools"] = defs
            with self.client.messages.stream(**kw) as s:
                r = s.get_final_message()
            u = r.usage
            new, kept, read = u.input_tokens or 0, getattr(u, "cache_creation_input_tokens", 0) or 0, getattr(u, "cache_read_input_tokens", 0) or 0
            cost = (new * IN + kept * WRITE + read * READ + u.output_tokens * OUT) / 1e6
        finally:
            with self.lock:
                self.held -= hold
                self.spent += cost
                row = {"in": new + kept + read, "reused": read, "out": u.output_tokens, "secs": time.monotonic() - t, "cost": cost, "stop": r.stop_reason} if cost != hold else {"in": 0, "reused": 0, "out": 0, "secs": time.monotonic() - t, "cost": cost, "stop": "broke off"}
                self.rows.append(row)
                self.book(row)
        if r.stop_reason == "refusal":
            raise Stop("Claude declined this request")
        text = "".join(b.text for b in r.content if b.type == "text")
        calls = [{"id": b.id, "type": "function", "function": {"name": b.name, "arguments": json.dumps(b.input, ensure_ascii=False)}} for b in r.content if b.type == "tool_use"]
        out = {"role": "assistant", "content": text, **({"tool_calls": calls} if calls else {})}
        self.said[self.key(out)] = list(r.content)
        return out

    def book(self, row):
        FR._write_ledger({"id": "job" + os.urandom(4).hex(), "time": time.time(), "purpose": "comparison run", "provider": "anthropic", "model": MODEL, "project": None, "session": "job-comparison",
                          "cost": round(row["cost"], 6), "in": row["in"], "out": row["out"], "ok": row["stop"] != "broke off", "secs": round(row["secs"], 1)})


def dry():
    """A stand-in for the service."""
    class B:
        def __init__(self, **k):
            self.__dict__.update(k)
    sent, answers = [], []

    class S:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get_final_message(self):
            r = answers.pop(0)
            if r.usage.output_tokens == "all":                        # as long as this very request allows
                r.usage.output_tokens = sent[-1]["max_tokens"]
            return r

    class Service:
        class messages:
            @staticmethod
            def stream(**kw):
                sent.append(kw)
                if not answers:
                    raise RuntimeError("down")
                return S()
    use = lambda n: B(input_tokens=1000, output_tokens=n, cache_creation_input_tokens=0, cache_read_input_tokens=0)      # noqa: E731
    think = B(type="thinking", thinking="", signature="s")
    c = Claude(Service, 2.0)
    c.book = lambda row: None
    answers += [B(content=[think, B(type="text", text="Looking."), B(type="tool_use", id="a", name="look", input={"x": 1}), B(type="tool_use", id="b", name="look", input={})], usage=use(1000), stop_reason="tool_use"),
                B(content=[B(type="text", text="Done.")], usage=use(10), stop_reason="end_turn")]
    tool = J.D.fn("look", "d", {"x": J.D.S}, [])
    msgs = [{"role": "system", "content": "rules"}, {"role": "user", "content": "go"}]
    m = c(msgs, [tool], effort="none")
    msgs += [{"role": "assistant", "content": m["content"], "tool_calls": m["tool_calls"]}, {"role": "tool", "tool_call_id": "a", "content": "1"}, {"role": "tool", "tool_call_id": "b", "content": "2"}, {"role": "user", "content": "and?"}]
    c(msgs, [tool], max_tokens=16000, effort="high")
    s = sent[1]
    checks = {"the order of roles": [x["role"] for x in s["messages"]] == ["user", "assistant", "user"], "its thinking goes back unchanged": s["messages"][1]["content"][0] is think,
              "both results in one message": [b["type"] for b in s["messages"][2]["content"]] == ["tool_result", "tool_result", "text"], "system apart": s["system"] == "rules", "effort": (sent[0]["output_config"], s["output_config"]) == ({"effort": "low"}, {"effort": "high"}),
              "cost": abs(c.spent - (2000 * IN + 1010 * OUT) / 1e6) < 1e-9 and abs(c.held) < 1e-9, "picture": blocks([{"type": "image_url", "image_url": {"url": "data:image/png;base64,QUJD"}}])[0]["source"]["data"] == "QUJD"}
    for name, text in (("a key", "sk-" + "ant-" + "a" * 30), ("another folder", r"C:\Users\Someone\Documents\x.txt"), ("the same in JSON", json.dumps(r"C:\Users\Someone\Documents\x.txt"))):
        g = Claude(Service, 2.0)
        n = len(sent)
        try:
            g([{"role": "user", "content": text}])
            checks[f"{name} is not sent"] = False
        except Stop:
            checks[f"{name} is not sent"] = len(sent) == n
    ok = Claude(Service, 2.0)
    ok.guard("", [{"content": blocks(r"C:\Users\Someone\alter-test-ab1\Work\x.csv [folder: C:\Users\Someone]")}], [])      # what belongs to the test may go
    low = Claude(Service, 0.30)
    low.book = lambda row: None
    n = len(sent)
    for _ in range(60):
        answers.append(B(content=[B(type="text", text="x")], usage=B(input_tokens=300, output_tokens="all", cache_creation_input_tokens=0, cache_read_input_tokens=0), stop_reason="end_turn"))
        try:
            low([{"role": "user", "content": "go"}])
        except Stop:
            break
    checks[f"never over the limit (${low.spent:.4f} of $0.30 after {len(sent) - n} full answers)"] = low.spent <= 0.30 and bool(low.why) and len(sent) - n >= 2
    answers.clear()
    br = Claude(Service, 2.0)
    br.book = lambda row: None
    try:
        br([{"role": "user", "content": "go"}])
    except RuntimeError:
        pass
    checks["a broken request counts in full"] = br.spent > 0.15 and abs(br.held) < 1e-9
    print("\n".join(f"{'ok   ' if v else 'WRONG'} {k}" for k, v in checks.items()))
    return 0 if all(checks.values()) else 1


def main():
    if sys.argv[1:] == ["--dry"]:
        return dry()
    record, limit = sys.argv[1], float(sys.argv[2])
    left = FR.budget_left()
    if min(left["day"], left["month"]) < limit:
        print(f"not started: the budgets have ${left['day']:.2f} left today and ${left['month']:.2f} this month")
        return 2
    c = Claude(FR.anthropic_client().with_options(max_retries=0), limit)
    J.D.chat = c
    J.H.learned.for_task, J.H.learned.task_ended = lambda *a, **k: "", lambda *a, **k: None        # the person's own lessons stay here
    real = J.job

    def job(*a):
        try:
            return real(*a)
        except Stop as e:
            print(f"  STOPPED: {e}", flush=True)
            return "", 0
    J.job = job
    sys.argv = [sys.argv[0], record]
    code = None
    try:
        code = J.main()
    finally:
        r = c.rows
        print(f"\nCLAUDE {MODEL}: {len(r)} requests, read {sum(x['in'] for x in r):,} tokens ({sum(x['reused'] for x in r):,} of them reused), wrote {sum(x['out'] for x in r):,} with its thinking, {sum(x['secs'] for x in r):.0f} s of answering"
              f"\nCOST ${c.spent:.3f} of at most ${limit:.2f}" + (f"; {c.why}" if c.why else "") + f"; longest answers {sorted((x['out'] for x in r), reverse=True)[:8]}; cut off {sum(x['stop'] == 'max_tokens' for x in r)}, broke off {sum(x['stop'] == 'broke off' for x in r)}")
    return code


if __name__ == "__main__":
    sys.exit(main())
