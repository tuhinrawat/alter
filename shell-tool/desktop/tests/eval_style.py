"""eval_style.py - the writing rules in the chat's instructions, before and after: the same questions asked both ways, through Alter's chat
as the page asks. Measured: words, headings, text written between tool calls (narration), whether the reply leads with the answer, time, and
whether the facts that must be there are there.

    python -I eval_style.py [record file]
"""
import json
import re
import sys
import time

import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import eval_search as S                 # noqa: E402

R = S.R

QUESTIONS = [
    ("versions", "Compare the latest releases of uv, ruff and pyright: their version numbers, and which came out most recently.",
     lambda a: len(re.findall(r"\b\d+\.\d+\.\d+\b", a)) >= 3),
    ("drives", "How much free space do my drives have, and which drive should hold large AI model files?",
     lambda a: len(re.findall(r"\b[C-Z]:", a)) >= 3),
    ("kvcache", "Explain how a KV cache speeds up LLM inference.",
     lambda a: re.search(r"\bkey", a, re.I) and re.search(r"\bvalue", a, re.I) and re.search(r"recomput|re-comput|again", a, re.I)),
    ("eurusd", "What is the ECB's current euro to US dollar reference rate, and how has it moved over the last 30 days?",
     lambda a: re.search(r"1\.0\d{2}", a)),
]


def old_note(new):
    """The instructions as they were before the writing rules."""
    return new.replace("Use short paragraphs, headings only for long replies, tables for comparisons", "Use headings and short paragraphs, tables for comparisons")


def ask(question, system):
    body = {"messages": [{"role": "system", "content": system}, {"role": "user", "content": question}], "stream": True, "strata_mcp": True, "max_tokens": 8000}
    c, got, t, narr = S.http.client.HTTPConnection("127.0.0.1", 8080, timeout=900), R.Round(), time.monotonic(), 0
    try:
        c.request("POST", "/v1/chat/completions", body=json.dumps(body).encode(), headers={"Content-Type": "application/json", "Origin": "http://127.0.0.1:8080"})
        x = c.getresponse()
        for raw in x:
            line = raw.decode("utf-8", "replace").strip()
            if line.startswith("data:") and line[5:].strip() != "[DONE]":
                try:
                    n = len(got.tools)
                    got.take(json.loads(line[5:]))
                    if len(got.tools) > n:
                        narr = len(got.text)                       # everything written before the latest tool call
                except ValueError:
                    pass
    finally:
        c.close()
    return got.text, got.tools, time.monotonic() - t, narr


def measure(name, text, tools, secs, narr, ok):
    final = text[narr:] if tools else text
    first = re.sub(r"[#>*_`|\-]", " ", final.strip().split("\n\n")[0])
    return {"name": name, "secs": round(secs), "words": len(text.split()), "headings": len(re.findall(r"(?m)^#{1,4} ", text)),
            "narration_chars": narr if tools else 0, "tools": len(tools), "facts_ok": bool(ok(text)), "opening": " ".join(first.split())[:160],
            "blocks": len(re.findall(r"```(?:stats|chart)", text))}


def main():
    new = S.notes()
    assert "How to write the reply" in new, "the writing rules are not in richtext-live.js"
    old = old_note(new.replace(new[new.index(" How to write the reply"):new.index(" Today is")], ""))
    rows = []
    for name, q, ok in QUESTIONS:
        for label, system in (("before", old), ("after", new)):
            text, tools, secs, narr = ask(q, system)
            r = measure(name, text, tools, secs, narr, ok)
            r["side"] = label
            rows.append(r)
            print(f"{name:9} {label:6} {r['secs']:4d} s  {r['words']:4d} words  {r['headings']} headings  {r['blocks']} stats/charts  "
                  f"narration {r['narration_chars']:4d} chars  {r['tools']} tools  facts {'ok' if r['facts_ok'] else 'MISSING'}\n          opens: {r['opening']}", flush=True)
    for side in ("before", "after"):
        rs = [r for r in rows if r["side"] == side]
        print(f"{side:6}: words {sum(r['words'] for r in rs)}, headings {sum(r['headings'] for r in rs)}, narration {sum(r['narration_chars'] for r in rs)} chars, "
              f"time {sum(r['secs'] for r in rs)} s, facts ok {sum(r['facts_ok'] for r in rs)} of {len(rs)}")
    if len(sys.argv) > 1:
        with open(sys.argv[1], "w", encoding="utf-8") as f:
            json.dump(rows, f, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
