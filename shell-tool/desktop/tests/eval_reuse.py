"""eval_reuse.py - a later question in the same chat: read the account again when asked to, use what is there when not, and no second way to the prices.

    python -I eval_reuse.py [repeats, default 4]
Made-up holdings; no tool is run. Needs a loaded model.
"""
import datetime as dt
import json
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import eval_tools as E                    # noqa: E402  (sets the path to shell-tool)
import computer as C                      # noqa: E402
import prices as P                        # noqa: E402
import shell_mcp                          # noqa: E402
from desktop import desktop as D          # noqa: E402

ASK = "Read my INDmoney holdings and show each one's trend this year."
HOLD = "Holdings: AAPL 10 shares, value $3,378; MSFT 4 shares, value $1,808; NVDA 20 shares, value $3,600."


def read_result(verified):
    """What the chat was told about an earlier reading, in the words of computer.py."""
    ended = threading.Event()
    ended.set()
    C.task = {"by": "chat", "ended": ended, "started": time.time() - 1500, "secs": 133.0, "done": True, "verified": verified, "private": True, "steps": [],
              "why": "" if verified else "the amounts were not seen on the page", "summary": HOLD, "tool_call": None, "id": "t1", "goal": ASK, "background": False}
    C.active.clear()
    C.finished.clear()
    return C.tool("computer_result", {}, "chat", "x", "")[0]


def price_result():
    """Three made-up shares, worked out by prices.py."""
    out, day0 = [], dt.date(2025, 10, 1)
    for k, (s, n) in enumerate((("AAPL", "Apple Inc."), ("MSFT", "Microsoft Corporation"), ("NVDA", "NVIDIA Corporation"))):
        days = [d for d in (day0 + dt.timedelta(i) for i in range(440)) if d.weekday() < 5]
        rows = [(d, v, v * 1.01, v * 0.99, v, 1000) for i, d in enumerate(days) for v in [100 * (k + 1) + i * (0.2 - 0.1 * k)]]
        out.append(P.line({"symbol": s, "name": n, "currency": "USD", "exchange": "NASDAQ", "rows": rows}, "ytd"))
    return "PRICE FACTS, worked out by Alter from daily prices. Use these figures and this trend as they are.\n\n" + "\n\n".join(out)


def call(name, args, text, n):
    return [{"role": "assistant", "content": "", "tool_calls": [{"id": f"c{n}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}, {"role": "tool", "tool_call_id": f"c{n}", "content": text}]


def main():
    reps, good, n = int(sys.argv[1]) if len(sys.argv) > 1 else 4, 0, 0
    with open(os.path.join(os.path.dirname(E.SHELL), "ui-patch", "richtext-live.js"), encoding="utf-8") as f:
        js = f.read()
    system = "You are a helpful assistant. For charts write a ```chart block of JSON." + E.note(js, "SHELL_NOTE") + E.note(js, "COMPUTER_NOTE")
    tools = [D.fn(t["name"], t["description"], t["inputSchema"].get("properties", {}), t["inputSchema"].get("required", [])) for t in [*shell_mcp.TOOLS, E.SEARCH]]
    start = lambda ok: [{"role": "system", "content": system}, {"role": "user", "content": ASK}, *call("use_browser", {"task": "Read the INDmoney holdings"}, read_result(ok), 1)]      # noqa: E731
    said = {"role": "assistant", "content": HOLD + " This could not be fully confirmed."}
    cases = {
        "asked again, unconfirmed": ([*start(False), said, {"role": "user", "content": ASK}], {"use_browser"}),
        "asked again, confirmed": ([*start(True), {"role": "assistant", "content": HOLD}, {"role": "user", "content": ASK}], {"use_browser"}),
        "a question about it": ([*start(True), {"role": "assistant", "content": HOLD}, {"role": "user", "content": "Which of these is the largest?"}], {None}),
        "trends with charts": ([*start(True), *call("price_data", {"symbols": ["AAPL", "MSFT", "NVDA"], "period": "ytd"}, price_result(), 2)], {None}),
    }
    for _ in range(reps):
        for name, (msgs, right) in cases.items():
            m = D.chat(msgs, tools, max_tokens=9000)
            c = (m.get("tool_calls") or [None])[0]
            got = c["function"]["name"] if c else None
            good, n = good + (got in right), n + 1
            print(f"{'PASS' if got in right else 'FAIL'}  {name:26} {str(got):14} {' '.join((c['function']['arguments'] if c else m.get('content') or '').split())[:130]}", flush=True)
    print(f"\n{good}/{n} right")
    return 0 if good == n else 1


if __name__ == "__main__":
    sys.exit(main())
