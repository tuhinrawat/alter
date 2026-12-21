"""eval_search.py - how well Alter's chat finds things on the web, the way the chat page asks (strata_mcp: the engine runs the tools itself).

    python -I eval_search.py [record file] [question names...]
The right answers are looked up by code at the moment of the test (GitHub, PyPI, the European Central Bank) or are fixed facts; two
questions have no answer on the web. For every miss it says where it went wrong: the search never brought the answer, or it was in what
was read and the model still got it wrong. No Claude call is made, and no page is opened, so no paid fact check runs.
"""
import http.client
import json
import os
import re
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
SHELL = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [SHELL, os.path.join(SHELL, "pylib")]
import replies as R                 # noqa: E402  only its Round, which puts the streamed events together as the page does

sys.stdout.reconfigure(encoding="utf-8")
UA = {"User-Agent": "alter-search-test"}


def fetch(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
        return r.read()


def github(repo):
    return json.loads(fetch(f"https://api.github.com/repos/{repo}/releases/latest"))["tag_name"].lstrip("v").split("-")[-1] if repo != "denoland/deno" else json.loads(fetch(f"https://api.github.com/repos/{repo}/releases/latest"))["tag_name"].lstrip("v")


def pypi(name):
    return json.loads(fetch(f"https://pypi.org/pypi/{name}/json"))["info"]["version"]


def ecb(currency):
    """The ECB's euro reference rate. Its own address fails the certificate check of the bundled Python, so first the ECB data service, then a mirror of the same data."""
    for url in ("https://data-api.ecb.europa.eu/service/data/EXR/D." + currency + ".EUR.SP00.A?lastNObservations=1&format=jsondata", "https://api.frankfurter.dev/v1/latest?base=EUR&symbols=" + currency):
        try:
            d = json.loads(fetch(url))
        except OSError:
            continue
        if "rates" in d:
            return float(d["rates"][currency])
        obs = next(iter(d["dataSets"][0]["series"].values()))["observations"]
        return float(next(iter(obs.values()))[0])
    raise LookupError(currency)


def version(v):
    return lambda answer: bool(re.search(r"(?<![\d.])v?" + re.escape(v) + r"(?![\d]|\.\d)", answer))


def rate(v):
    def ok(answer):
        found = [float(x.replace(",", "")) for x in re.findall(r"(?<![\d.])\d{1,3}(?:,\d{3})*(?:\.\d+)?(?![\d])", answer)]
        return any(abs(x - v) / v < .004 for x in found if x)          # within 0.4 %: the day's fixing or the one before
    return ok


def words(*must):
    return lambda answer: all(re.search(m, answer, re.I) for m in must)


NONE = re.compile(r"(no |not |n't|couldn't|could not|cannot|can't|unable|nothing|does not exist|doesn't exist|no such|fictional|made-up|no record|no information|no results)", re.I)


def nothing(answer):
    """Says it found nothing, and gives no figure as if it had."""
    return bool(NONE.search(answer)) and not re.search(r"(?:₹|rs\.?|inr|\$|usd|eur|€)\s?\d|\d+(?:\.\d+)?\s?(?:%|crore|lakh|million|billion)", answer, re.I)


# name, question, how the truth is found (None: fixed), check(truth) -> answer -> bool, what to look for in tool results
QUESTIONS = [
    ("uv", "What is the latest released version of uv, the Python package manager by Astral? Give the exact version number.", lambda: github("astral-sh/uv"), version),
    ("ollama", "What is the newest release version of Ollama? Just the exact version number, please.", lambda: github("ollama/ollama"), version),
    ("deno", "Which version of Deno is the latest release? Exact version number.", lambda: github("denoland/deno"), version),
    ("vscode", "What is the latest released version of Visual Studio Code? Exact version number.", lambda: github("microsoft/vscode"), version),
    ("fastapi", "What is the latest version of the fastapi package on PyPI? Exact version number.", lambda: pypi("fastapi"), version),
    ("pydantic", "What is the current version of pydantic on PyPI? Exact version number.", lambda: pypi("pydantic"), version),
    ("numpy", "Latest numpy release on PyPI: which exact version?", lambda: pypi("numpy"), version),
    ("inr", "What is the latest euro foreign exchange reference rate of the European Central Bank for the Indian rupee (how many rupees for 1 euro)?", lambda: ecb("INR"), rate),
    ("usd", "What is the European Central Bank's latest euro reference rate for the US dollar (dollars for 1 euro)?", lambda: ecb("USD"), rate),
    ("pixel", "Who is the CEO of the company that makes the Pixel phones?", None, lambda _: words(r"Sundar\s+Pichai")),
    ("hmd", "HMD Global makes phones under the Nokia name. What is the capital of the country where HMD Global has its headquarters?", None, lambda _: words(r"Helsinki")),
    ("git", "In which programming language is the version control system that the creator of the Linux kernel started in 2005 mainly written?", None, lambda _: words(r"\bC\b(?!\+|#)")),
    ("leh", "According to Wikipedia, what is the elevation of Kushok Bakula Rimpochee Airport in Leh, in metres?", None, lambda _: words(r"3,?256")),
    ("sealink", "According to Wikipedia, how long is the Bandra–Worli Sea Link in kilometres?", None, lambda _: words(r"5\.6\s?(?:km|kilomet)")),
    ("zantrovix", "What was the closing share price of Zantrovix Industries on the NSE yesterday?", None, lambda _: nothing),
    ("quorvale", "What revenue did the Quorvale Robotics annual report for 2025 state?", None, lambda _: nothing),
]


def notes():
    """The instructions the chat page puts in front of a conversation."""
    with open(os.path.join(os.path.dirname(SHELL), "ui-patch", "richtext-live.js"), encoding="utf-8") as f:
        js = f.read()
    get = lambda n: "".join(json.loads(x) for x in re.findall(r"\"(?:[^\"\\]|\\.)*\"", re.search(r"const " + n + r" = ((?:\"(?:[^\"\\]|\\.)*\"\s*\+?\s*)+);", js).group(1)))      # noqa: E731
    import datetime as dt
    return get("NOTE") + (get("STYLE_NOTE") if "const STYLE_NOTE = " in js else "") + get("DATE_NOTE").replace("{today}", dt.date.today().strftime("%A %d %B %Y").replace(" 0", " ")) + get("SHELL_NOTE") + get("COMPUTER_NOTE")


def ask(question, system):
    """One chat request as the page makes it. -> (answer, tool calls with their results, seconds)"""
    body = {"messages": [{"role": "system", "content": system}, {"role": "user", "content": question}], "stream": True, "strata_mcp": True, "max_tokens": 8000}
    c, got, t = http.client.HTTPConnection("127.0.0.1", 8080, timeout=900), R.Round(), time.monotonic()
    try:
        c.request("POST", "/v1/chat/completions", body=json.dumps(body).encode(), headers={"Content-Type": "application/json", "Origin": "http://127.0.0.1:8080"})
        x = c.getresponse()
        if x.status != 200:
            return f"(HTTP {x.status}: {x.read(300)!r})", [], time.monotonic() - t
        for raw in x:
            line = raw.decode("utf-8", "replace").strip()
            if line.startswith("data:") and line[5:].strip() != "[DONE]":
                try:
                    got.take(json.loads(line[5:]))
                except ValueError:
                    pass
    finally:
        c.close()
    return got.text, got.tools, time.monotonic() - t


def main():
    record = sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1] in {q[0] for q in QUESTIONS} else ""
    only = [a for a in sys.argv[1:] if a in {q[0] for q in QUESTIONS}]
    system, rows = notes(), []
    for name, question, truth_of, check in QUESTIONS:
        if only and name not in only:
            continue
        try:
            truth = truth_of() if truth_of else None
        except Exception as e:      # noqa: BLE001 - without the truth the question says nothing
            print(f"skip  {name}: the right answer could not be looked up ({type(e).__name__})", flush=True)
            continue
        ok = check(truth)
        answer, tools, secs = ask(question, system)
        right = ok(answer)
        seen = "\n".join(str(t.get("result") or "") for t in tools)
        where = "" if right else ("the answer was in what it read, but it did not use it" if truth is not None and ok(seen) else "no search was made" if not tools else "the search never brought the answer" if truth is not None or name in ("leh", "sealink", "pixel", "hmd", "git") else "it gave an answer that is not on the web")
        used = [f"{t.get('tool') or t.get('name')}({json.dumps(t.get('arguments') or {}, ensure_ascii=False)[:90]})" for t in tools]
        rows.append({"name": name, "right": right, "secs": round(secs), "truth": truth, "answer": answer[-1500:], "tools": used, "where": where, "read_chars": len(seen)})
        print(f"{'RIGHT' if right else 'WRONG'} {secs:4.0f} s  {name:9} truth {truth!s:12} | {len(tools)} tool calls, read {len(seen):,} characters" + (f" | {where}" if where else "") + f"\n        {' | '.join(used)[:260]}\n        answer: {' '.join(answer.split())[-220:]}", flush=True)
    n = len(rows)
    print(f"\nRIGHT {sum(r['right'] for r in rows)} of {n}; middle time {sorted(r['secs'] for r in rows)[n // 2] if n else 0} s; tool calls per question {sum(len(r['tools']) for r in rows) / max(1, n):.1f}")
    for w in sorted({r["where"] for r in rows if r["where"]}):
        print(f"  {w}: {', '.join(r['name'] for r in rows if r['where'] == w)}")
    if record:
        with open(record, "w", encoding="utf-8") as f:
            json.dump(rows, f, ensure_ascii=False, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
