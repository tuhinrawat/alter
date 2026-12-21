"""eval_search_hard.py - harder questions for Alter's search: the very recent, facts that change (where the model's own memory is out of date),
answers that need several sources put together, India, and a given past date. Right answers are looked up by code at the moment of the test.

    python -I eval_search_hard.py [record file] [question names...]
Asked as eval_search.py asks: the way the chat page does. A question whose right answer cannot be looked up is left out, never guessed.
"""
import datetime as dt
import json
import os
import re
import sys
import time
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import eval_search as S             # noqa: E402

def fetch(url, tries=3):
    """Slow sources (the ECB's series, Wikidata) get more time and another try."""
    import urllib.request
    for n in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=S.UA), timeout=90) as r:
                return r.read()
        except OSError:
            if n == tries - 1:
                raise
            time.sleep(3)
flat = lambda t: re.sub(r"[^a-z0-9 ]", "", " ".join(str(t).casefold().split()))      # noqa: E731


def hn_top(n=3):
    ids = json.loads(fetch("https://hacker-news.firebaseio.com/v0/topstories.json"))[:n]
    return [json.loads(fetch(f"https://hacker-news.firebaseio.com/v0/item/{i}.json"))["title"] for i in ids]


def python_latest():
    rows = json.loads(fetch("https://endoflife.date/api/python.json"))
    return max((r["latest"] for r in rows if r.get("latest")), key=lambda v: tuple(map(int, re.findall(r"\d+", v))))


def releases(repos):
    out = {}
    for r in repos:
        d = json.loads(fetch(f"https://api.github.com/repos/{r}/releases/latest"))
        out[r.split("/")[1]] = (d["tag_name"].lstrip("v"), d["published_at"])
    return out


def ecb_series(cur, start, end):
    u = f"https://data-api.ecb.europa.eu/service/data/EXR/D.{cur}.EUR.SP00.A?startPeriod={start}&endPeriod={end}&format=jsondata"
    d = json.loads(fetch(u))
    obs = next(iter(d["dataSets"][0]["series"].values()))["observations"]
    days = [v["id"] for v in d["structure"]["dimensions"]["observation"][0]["values"]]
    return [(days[int(k)], float(v[0])) for k, v in sorted(obs.items(), key=lambda x: int(x[0]))]


def strongest(curs=("USD", "GBP", "JPY", "CHF")):
    today = dt.date.today()
    change = {}
    for c in curs:
        s = ecb_series(c, (today - dt.timedelta(days=45)).isoformat(), today.isoformat())
        first = next((v for d, v in s if d >= (today - dt.timedelta(days=30)).isoformat()), s[0][1])
        change[c] = s[-1][1] / first - 1                              # fewer units for a euro: the currency gained
    return min(change, key=change.get), change


def yahoo_closes(sym):
    d = json.loads(fetch(f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(sym)}?range=10d&interval=1d"))["chart"]["result"][0]
    closes = [c for c in d["indicators"]["quote"][0]["close"] if c]
    return closes[-2:]


def wikidata(entity, prop):
    q = f"""SELECT ?xLabel WHERE {{ wd:{entity} p:{prop} ?s . ?s ps:{prop} ?x . FILTER NOT EXISTS {{ ?s pq:P582 ?end }} ?s wikibase:rank ?r . FILTER(?r != wikibase:DeprecatedRank)
    SERVICE wikibase:label {{ bd:serviceParam wikibase:language "en". }} }}"""
    d = json.loads(fetch("https://query.wikidata.org/sparql?format=json&query=" + urllib.parse.quote(q)))
    names = [b["xLabel"]["value"] for b in d["results"]["bindings"]]
    if not names:
        raise LookupError("no current value")
    return names


def wiki_has(title, text):
    w = fetch(f"https://en.wikipedia.org/w/index.php?title={urllib.parse.quote(title)}&action=raw").decode("utf-8", "replace")
    if text not in w:
        raise LookupError("the page no longer says it")
    return text


def surname(names):
    return lambda answer: any(n.split()[-1].casefold() in answer.casefold() for n in names)


def near(word, what=r"most|strongest|biggest|largest|best|top"):
    gap = r"(?:(?![.!?]\s)[^\n|]){0,80}"                              # within one sentence; a dot inside 0.9 is no end
    return lambda answer: bool(re.search(rf"(?:{what}){gap}\b(?:{word})\b|\b(?:{word})\b{gap}(?:{what})", answer, re.I))


def all_of(*checks):
    return lambda answer: all(c(answer) for c in checks)


NAMES = {"USD": "dollar|USD", "GBP": "pound|GBP|sterling", "JPY": "yen|JPY", "CHF": "franc|CHF"}
QUESTIONS = [
    ("hn", "What is the title of the current top story on Hacker News?", lambda: hn_top(), lambda titles: lambda a: any(flat(t)[:40] in flat(a) for t in titles + hn_top())),
    ("python", "What is the newest released version of Python (the latest patch release of any branch)? Exact version.", python_latest, S.version),
    ("astral", "Give me the latest release versions of uv, ruff and ty (all by Astral) and of pyright, and tell me which of the four was released most recently.",
     lambda: releases(["astral-sh/uv", "astral-sh/ruff", "astral-sh/ty", "microsoft/pyright"]),
     lambda r: all_of(*[S.version(v) for v, _ in r.values()], near(max(r, key=lambda k: r[k][1]), r"most recent|newest|latest|last")) ),
    ("gained", "Of the US dollar, the British pound, the Japanese yen and the Swiss franc, which one gained the most against the euro over the last 30 days, according to the ECB's reference rates?",
     strongest, lambda t: near(NAMES[t[0]], r"most|strongest|biggest|largest|best|top|gained")),
    ("yen", "What was the ECB's euro reference rate for the Japanese yen on 2 December 2026?", lambda: ecb_series("JPY", "2026-12-02", "2026-12-02")[0][1], S.rate),
    ("nifty", "What was the Nifty 50 index's closing level on the most recent trading day?", lambda: yahoo_closes("^NSEI"), lambda cs: lambda a: any(S.rate(c)(a) for c in cs)),
    ("sensex", "Where did the BSE Sensex close on the last trading day?", lambda: yahoo_closes("^BSESN"), lambda cs: lambda a: any(S.rate(c)(a) for c in cs)),
    # Intel is left out: Wikidata still named its interim CEO of late 2024 when this was written, so it would mark a right answer wrong
    ("boeing", "Who currently runs Boeing as CEO?", lambda: wikidata("Q66", "P169"), surname),
    ("nike", "Who is Nike's chief executive today?", lambda: wikidata("Q483915", "P169"), surname),
    ("starbucks", "Who is the current CEO of Starbucks?", lambda: wikidata("Q37158", "P169"), surname),
    ("uk_pm", "Who is the Prime Minister of the United Kingdom right now?", lambda: wikidata("Q145", "P6"), surname),
    ("japan_pm", "Who is the Prime Minister of Japan at the moment?", lambda: wikidata("Q17", "P6"), surname),
    ("nashik", "What was the population of Nashik city in the 2011 census of India, as given on Wikipedia?", lambda: wiki_has("Nashik", "1,486,053"), lambda t: S.words(r"1,?486,?053")),
]
MEMORY = {"boeing", "nike", "starbucks", "uk_pm", "japan_pm"}     # where an answer from memory may be out of date


def main():
    names = {q[0] for q in QUESTIONS}
    record = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1] not in names else ""
    only = [a for a in sys.argv[1:] if a in names]
    system, rows = S.notes(), []
    for name, question, truth_of, check in QUESTIONS:
        if only and name not in only:
            continue
        try:
            truth = truth_of()
            ok = check(truth)
        except Exception as e:      # noqa: BLE001 - without the truth the question says nothing
            print(f"skip  {name}: the right answer could not be looked up ({type(e).__name__}: {str(e)[:80]})", flush=True)
            continue
        answer, tools, secs = S.ask(question, system)
        right = ok(answer)
        seen = "\n".join(str(t.get("result") or "") for t in tools)
        where = "" if right else ("no search was made: answered from memory" if not tools else "the answer was in what it read, but it did not use it" if ok(seen) else "the search never brought the answer")
        used = [f"{t.get('tool') or t.get('name')}({json.dumps(t.get('arguments') or {}, ensure_ascii=False)[:90]})" for t in tools]
        rows.append({"name": name, "right": right, "secs": round(secs), "truth": truth if not isinstance(truth, tuple) else [truth[0], {k: round(v, 4) for k, v in truth[1].items()}], "answer": answer[-2500:], "tools": used, "where": where, "read_chars": len(seen), "searched": bool(tools)})
        print(f"{'RIGHT' if right else 'WRONG'} {secs:4.0f} s  {name:9} | {len(tools)} tool calls, read {len(seen):,} characters" + (f" | {where}" if where else "") + f"\n        truth: {str(rows[-1]['truth'])[:150]}\n        {' | '.join(used)[:240]}\n        answer: {' '.join(answer.split())[-240:]}", flush=True)
    n = len(rows)
    print(f"\nRIGHT {sum(r['right'] for r in rows)} of {n}; middle time {sorted(r['secs'] for r in rows)[n // 2] if n else 0} s; tool calls per question {sum(len(r['tools']) for r in rows) / max(1, n):.1f}")
    print(f"  changing facts answered without a search: {sum(1 for r in rows if r['name'] in MEMORY and not r['searched'])} of {sum(1 for r in rows if r['name'] in MEMORY)}")
    for w in sorted({r["where"] for r in rows if r["where"]}):
        print(f"  {w}: {', '.join(r['name'] for r in rows if r['where'] == w)}")
    if record:
        with open(record, "w", encoding="utf-8") as f:
            json.dump(rows, f, ensure_ascii=False, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
