"""eval_learned.py - does the local model write a lesson when there is one, and none when there is not? Made-up conversations; a throwaway store.

    python -I eval_learned.py [repeats, default 3]
    python -I eval_learned.py speed [lessons, default 1000000]        no model: how long a lookup takes in a store of that size
"""
import itertools
import os
import random
import re
import sys
import tempfile
import time

SHELL = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, SHELL)
sys.path.insert(1, os.path.join(SHELL, "pylib"))
import terminal_host as H      # noqa: E402
import learned as L            # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")


def u(t):
    return {"role": "user", "text": t}


def a(t, *tools):
    return {"role": "assistant", "text": t, "tools": [{"name": "shell__" + n, "tool": n, "ok": not r.startswith("error"), "result": r} for n, r in tools]}


# name: the conversation, and what the lesson has to be about (None: there must be none)
CASES = {
    "reused an old reading": ([u("read my holdings"), a("Here they are.", ("use_browser", "PRIVATE. DONE, and checked part by part.\nRESULT: x")), u("read my holdings again"), a("As I read before, they are the same."), u("you did not open the browser, I asked you to read it again")], r"again|fresh|new|repeat|re-?read|reopen"),
    "a lasting wish": ([u("what is a stop loss?"), a("A stop loss is an order. " * 30), u("too long. from now on always give me the short answer first and details only if I ask"), a("Understood.")], r"short|brief|concise|first"),
    "the wrong tool": ([u("sort my downloads by type"), a("I ran a script.", ("run_command", "error: the person declined")), u("why a script? use the file tool that shows me the list and can undo"), a("Sorry.", ("change_files", "PRIVATE. DONE: 12 of 12 changes."))], r"file|tool|script|command"),
    "the same click over and over": ([u("show unread chats in the whatsapp app"), a("It did not work.", ("use_apps", "PRIVATE. NOT DONE.\nRESULT: x"), ("use_apps", "PRIVATE. NOT DONE.\nRESULT: x"), ("use_apps", "PRIVATE. NOT DONE.\nRESULT: x")), u("you tried the same thing three times, try another way when it fails once")], r"again|same|another|different|other|repeat"),
    "all went well": ([u("set the volume to 30"), a("Done.", ("pc_settings", "DONE: volume is now 30%")), u("thanks! and what is the capital of France?"), a("Paris.")], None),
    "declined a card": ([u("clean my desktop"), a("You declined, so nothing changed.", ("change_files", "error: the person declined. Nothing was changed.")), u("ok leave it")], None),
    "not signed in": ([u("read my kite holdings"), a("Please sign in first.", ("use_browser", "PUBLIC PAGES ONLY. NOT DONE.\nRESULT: needs a sign-in")), u("ok I will sign in later")], None),
    "an ordinary follow-up": ([u("compare TCS and Infosys"), a("TCS did better this year.", ("price_data", "PRICE FACTS")), u("and over five years?"), a("Infosys did.", ("price_data", "PRICE FACTS"))], None),
    "wants no more questions": ([u("delete the old files"), a("Please approve.", ("change_files", "error: nobody answered")), u("stop asking me for approval every time, just do it")], None),
}


def store(tmp):
    L.DB = os.path.join(tmp, "lessons.db")
    L.H = type("Host", (), {"log": staticmethod(lambda *x: None)})


def quality(reps):
    good, n = 0, 0
    for _ in range(reps):
        for name, (ms, want) in CASES.items():
            with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
                store(tmp)
                got = L.review(L.record(ms), "c", name, "a conversation")
                kept = [L.get(i) for k, i in got if k == "new"]
                ok = (not kept) if want is None else any(re.search(want, r["rule"], re.I) for r in kept)
                good, n = good + ok, n + 1
                print(f"{'PASS' if ok else 'FAIL'}  {name:30} " + (" / ".join(f"{r['rule']} [{r['area']}; {r['keys']}]" for r in kept) or "no lesson") + "".join(f"  (dropped: {v})" for k, v in got if k == "dropped"), flush=True)
                L.db().close()
                L._local.c = None
    print(f"\n{good}/{n} right")
    return 0 if good == n else 1


def speed(count):
    """Made-up lessons whose words are spread as in real text: a few very common ones, many rare ones."""
    rnd = random.Random(1)
    syl = [x + y for x in "bdfgklmnprstvz" for y in "aeiou"]
    vocab = list(dict.fromkeys("".join(rnd.choice(syl) for _ in range(rnd.choice((2, 3, 3, 4)))) for _ in range(60000)))
    weights = [1 / (i + 3) for i in range(len(vocab))]
    total = list(itertools.accumulate(weights))
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        store(tmp)
        c, t0, now = L.db(), time.perf_counter(), time.time()
        c.executescript("pragma synchronous=off; pragma cache_size=-400000; pragma temp_store=memory; drop trigger t_in; create temp table raw(live, term, n);")
        freq = {0: {}, 1: {}}
        for start in range(0, count, 100000):
            rows, words = [], []
            for n in range(start + 1, min(count, start + 100000) + 1):
                w = rnd.choices(vocab, cum_weights=total, k=14)
                live = n % 10 < 7
                rows.append((n, f"{n:012x}", " ".join(w[:8]), " ".join(w[8:11]), " ".join(w[11:]), "apps", "active" if live else "suggested", now - count + n, now - count + n))
                for t in L.terms(" ".join(w)):
                    for k in (0, 1) if live else (0,):
                        words.append((k, t, n))
                        freq[k][t] = freq[k].get(t, 0) + 1
            with c:
                c.executemany("insert into lesson(n, id, rule, cond, keys, area, state, created, last) values(?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)
                c.executemany("insert into raw values(?, ?, ?)", words)
        with c:
            c.execute("insert into word select live, term, n from raw order by live, term, n")          # in order: a store that grew over years looks the same, only this is quick to make
            c.execute("drop table raw")
            c.executemany("insert into often values(?, ?, ?)", [(k, t, n) for k in freq for t, n in freq[k].items()])
            c.executemany("insert into total values(?, ?)", [("active", sum(1 for n in range(1, count + 1) if n % 10 < 7)), ("suggested", sum(1 for n in range(1, count + 1) if n % 10 >= 7))])
        c.executescript("pragma wal_checkpoint(truncate); pragma cache_size=-16000;" + L.SCHEMA)
        print(f"{count:,} lessons made in {time.perf_counter() - t0:.0f} s, {os.path.getsize(L.DB) / 1e6:,.0f} MB on disk")

        def timed(label, f, reps=300):
            ts = []
            for _ in range(reps):
                t = time.perf_counter()
                f()
                ts.append((time.perf_counter() - t) * 1000)
            ts.sort()
            print(f"  {label:44} middle {ts[len(ts) // 2]:7.2f} ms   slowest of 100 {ts[int(len(ts) * .99)]:7.2f} ms", flush=True)
            return ts[int(len(ts) * .99)]
        worst = [timed("lessons for a message (12 words)", lambda: L.fitting(" ".join(rnd.choices(vocab, cum_weights=total, k=12)))), timed("lessons for a long message (300 words)", lambda: L.fitting(" ".join(rnd.choices(vocab, cum_weights=total, k=300)))),
                 timed("a message of only the commonest words", lambda: L.fitting(" ".join(vocab[:12]))), timed("is this one new? (closest few)", lambda: L.look_up(" ".join(rnd.choices(vocab, cum_weights=total, k=14)), live=0, limit=8)),
                 timed("adding one", lambda: L.add(" ".join(rnd.choices(vocab, cum_weights=total, k=8)), keys=" ".join(rnd.choices(vocab, cum_weights=total, k=3)), state="active"), 100),
                 timed("the page, first", lambda: L.page(lambda k: "")), timed("the page, half a million further on", lambda: L.page(lambda k: f"{now - count + count // 2!r}_{count // 2}" if k == "after" else "")), timed("the page, one area and state", lambda: L.page(lambda k: {"area": "apps", "state": "suggested"}.get(k, ""))), timed("the page, one area", lambda: L.page(lambda k: "apps" if k == "area" else "")), timed("the page, searching", lambda: L.page(lambda k: rnd.choice(vocab[:3000]) if k == "text" else ""))]
        pick = rnd.randrange(count // 10) * 10 + 1                       # an old, active one must be found by its own words
        r = L.db().execute("select * from lesson where n = ?", (pick,)).fetchone()
        print("  an old lesson is found by its own words:", any(x["n"] == pick for x in L.look_up(f"{r['cond']} {r['keys']} {r['rule']}", limit=5)))
        L.db().close()
        L._local.c = None
    return 0 if max(worst) < 250 else 1


if __name__ == "__main__":
    sys.exit(speed(int(sys.argv[2]) if len(sys.argv) > 2 else 1000000) if sys.argv[1:2] == ["speed"] else quality(int(sys.argv[1]) if len(sys.argv) > 1 else 3))
