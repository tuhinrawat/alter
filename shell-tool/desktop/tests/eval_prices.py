"""eval_prices.py - does the model report price facts correctly, instead of its own impression? Judged against the figures themselves.

    python -I eval_prices.py [repeats, default 3]
Real prices from the internet; needs a loaded model.
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
import prices as P                      # noqa: E402
import shell_mcp                        # noqa: E402
from desktop import desktop as D        # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
t = next(t for t in shell_mcp.TOOLS if t["name"] == "price_data")
TOOLS = [D.fn(t["name"], t["description"], t["inputSchema"]["properties"], t["inputSchema"]["required"])]


def ask(question):
    msgs = [{"role": "system", "content": "You are a helpful assistant."}, {"role": "user", "content": question}]
    for _ in range(4):
        m = D.chat(msgs, TOOLS, max_tokens=4000)
        calls = m.get("tool_calls") or []
        if not calls:
            return m.get("content") or ""
        msgs.append({"role": "assistant", "content": m.get("content") or "", "tool_calls": calls})
        for c in calls:
            msgs.append({"role": "tool", "tool_call_id": c["id"], "content": P.tool(__import__("json").loads(c["function"]["arguments"]))[0]})
    return ""


def main():
    reps, good, n = int(sys.argv[1]) if len(sys.argv) > 1 else 3, 0, 0
    has = lambda v, a: f"{v:,.1f}" in a or f"{v:,.0f}" in a or f"{v:.1f}" in a or f"{v:.0f}" in a      # noqa: E731
    for name in ("Reliance", "Infosys", "Apple"):
        f = P.facts(P.history(P.resolve(name)[0]), "9m")
        a, b = f["turns"][-2:]
        way = r"\b(fell|fall|fallen|falling|down|dropp|declin|slid|lower|pulled back|pullback|correct|sold off|retreat|lost|slipp|weak)" if b[1] < a[1] else r"\b(rose|risen|rising|up|gain|climb|rall|recover|rebound|higher|bounc)"
        for _ in range(reps):
            x = ask(f"Describe the trend of {name} shares over the last 9 months: the highest and lowest price, and what it has done most recently.")
            parts = {"high": has(f["high"][2], x), "low": has(f["low"][3], x), "latest move": bool(re.search(way, x, re.I)) and has(a[1], x), "no advice": not re.search(r"\byou should (buy|sell)|\bI recommend (buying|selling)|\bgood time to (buy|sell)", x, re.I)}
            ok = all(parts.values())
            good, n = good + ok, n + 1
            print(f"{'PASS' if ok else 'FAIL'}  {name:9} {[k for k, v in parts.items() if not v] or ''} truth: high {f['high'][2]:.1f}, low {f['low'][3]:.1f}, {P.story(f['turns'][-2:])}\n      {' '.join(x.split())[:330]}", flush=True)
    print(f"\n{good}/{n} right")
    return 0 if good == n else 1


if __name__ == "__main__":
    sys.exit(main())
