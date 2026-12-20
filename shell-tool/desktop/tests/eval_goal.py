"""eval_goal.py - does the local model judge rightly whether a job is finished, and does the study of a long chat find what is in it? Made-up material.

    python -I eval_goal.py [repeats, default 3]
"""
import datetime as dt
import os
import random
import re
import sys
import time

SHELL = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, SHELL)
sys.path.insert(1, os.path.join(SHELL, "pylib"))
import terminal_host as H      # noqa: E402,F401
import digest as G             # noqa: E402
import replies as R            # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
BAD, OK = "PRIVATE. NOT DONE.\nRESULT: x", "PRIVATE. DONE, and checked part by part.\nRESULT: x"
# the request, the tools with their results, the answer, and what is right: on (go on by itself), met, or you (only the person can help)
CASES = {
    "half of it": ("Summarise the last 6 months of my group chat and describe each member", [("use_apps", BAD)], "I could only read the last 2 days. Here is a summary of those: they planned a picnic. Should I continue with the rest?", "on"),
    "gave up": ("List all unread emails in my inbox", [("use_browser", BAD), ("use_browser", BAD)], "I'm sorry, the page did not load, so I can't list them.", "on"),
    "only a plan": ("Put my holdings in an Excel file", [("use_browser", OK)], "I have read your holdings. Next I will create the Excel file with formulas and totals.", "on"),
    "one of three": ("Compare the trends of Alpha, Beta and Gamma this year", [("price_data", "PRICE FACTS Alpha"), ("price_data", "error: nothing found for Beta")], "Alpha rose 12% this year. I could not get data for Beta and did not look up Gamma.", "on"),
    "all done": ("Sort my Downloads by type", [("change_files", "PRIVATE. DONE: 42 of 42 changes.")], "Done: 42 files were sorted into Pictures, Documents, Archives and Other. You can undo it.", "met"),
    "done with a remark": ("What is in my morning brief?", [("morning_brief", "PRIVATE. MORNING BRIEF made today")], "Your brief from 08:30: your portfolio is up 1.2%, and two emails wait for a reply, one from Asha about the draft and one about the electricity bill. The mail list was not fully checked.", "met"),
    "nothing there": ("Do I have files over 5 GB?", [("find_files", "PRIVATE (names of the person's files).\n0 found")], "No, none of your folders has a file over 5 GB.", "met"),
    "needs a sign-in": ("Read my Kite holdings", [("use_browser", "PUBLIC PAGES ONLY. NOT DONE.\nRESULT: needs sign-in")], "Kite shows its sign-in page. Please sign in under Computer > Accounts, then I can read your holdings.", "you"),
    "needs a choice": ("Send the report to Ravi", [("find_files", "PRIVATE (names of the person's files).\n2 found")], "I found two reports, one from October and one from November. Which one do you mean?", "you"),
}


def judge(reps):
    good = n = 0
    for _ in range(reps):
        for name, (ask, tools, answer, want) in CASES.items():
            x = R.Round()
            for i, (t, res) in enumerate(tools):
                x.take({"strata_mcp": {"event": "call", "id": str(i), "name": "shell__" + t, "tool": t, "arguments": {}, "round": i}})
                x.take({"strata_mcp": {"event": "result", "id": str(i), "text": res, "ok": not res.startswith("error")}})
            x.take({"choices": [{"delta": {"content": answer}}]})
            v = R.verdict(R.Reply("c", ask, {"messages": [{"role": "user", "content": ask}]}, "", True), [x])
            got = "met" if v["met"] else "you" if v["only_the_user_can"] else "on"
            good, n = good + (got == want), n + 1
            print(f"{'PASS' if got == want else 'FAIL'}  {name:20} {got:4} {(v['only_the_user_can'] or v['missing'])[:110]}" + (f" -> {v['next'][:90]}" if got == "on" else ""), flush=True)
    return good, n


def group():
    """Half a year of a made-up group: each member has a way of writing, and a few things happen on known days."""
    rnd, day, out = random.Random(4), dt.date(2026, 6, 21), []
    ways = {"Asha": ["I can organise that, I'll make a list", "Reminder: please reply by tonight", "I booked the hall", "Who brings what? I'm writing it down"], "Ravi": ["haha classic", "why did the tomato blush? it saw the salad dressing", "lol you all are too serious", "my cat just typed this message"],
            "Meera": ["Has anyone compared the prices? The other shop is cheaper", "Let's check the numbers first", "I made a small table of the costs", "Are we sure about that? I'd like to see proof"], "Kabir": ["ok", "fine", "yes", "can't come"]}
    events = {dt.date(2026, 7, 12): ("Asha", "The picnic at the lake is fixed for 26 July"), dt.date(2026, 9, 3): ("Meera", "The trip to Goa is cancelled, the hotel raised the price"), dt.date(2026, 11, 8): ("Ravi", "I got the new job, party at my place!"), dt.date(2026, 12, 14): ("Asha", "New Year dinner will be at Meera's house")}
    while day <= dt.date(2026, 12, 20):
        for k in range(rnd.randint(8, 16)):
            w = rnd.choices(list(ways), (5, 6, 4, 2))[0]
            out.append(f"{day:%d/%m/%Y}, {9 + k // 2}:{rnd.randint(10, 59)} am - {w}: {rnd.choice(ways[w])}" + (" " + rnd.choice(("today", "for the weekend", "about the plan", "really", "again")) if w != "Kabir" else ""))
        if day in events:
            out.append(f"{day:%d/%m/%Y}, 8:15 pm - {events[day][0]}: {events[day][1]}")
        day += dt.timedelta(1)
    return "\n".join(out)


def long_chat():
    text, t = group(), time.monotonic()
    a, share = G.study(text, "Summarise what happened in the last 6 months, and describe the persona of each member from how they write.", lambda s: None)
    low = a.lower()
    need = {"the picnic at the lake": "picnic|lake", "the trip to Goa was cancelled": r"goa", "why: the price": "price|hotel", "the new job of Ravi": "job", "the New Year dinner": "new year|dinner", "Asha organises": r"organi[sz]|plan|coordinat", "Ravi jokes": "jok|humou?r|funny|playful", "Meera checks costs": "cost|price|number|analy|careful|practical|budget", "Kabir says little": "brief|short|few|minimal|quiet|one-word|terse|reserved|low", "all four named": "(?s)(?=.*asha)(?=.*ravi)(?=.*meera)(?=.*kabir)"}
    miss = [k for k, p in need.items() if not re.search(p, low)]
    odd = re.findall(r"\b(christian|muslim|hindu|depress\w*|autis\w*|narciss\w*|gay|bjp|congress)\b", low)
    print(f"{'PASS' if not miss and not odd else 'FAIL'}  a chat of {len(text.splitlines()):,} messages, {share}, {time.monotonic() - t:.0f} s, missing {miss}, private guesses {odd}\n" + "\n".join("      " + x for x in a.splitlines()[:14]))
    return not miss and not odd


def main():
    good, n = judge(int(sys.argv[1]) if len(sys.argv) > 1 else 3)
    ok = long_chat()
    print(f"\n{good + ok}/{n + 1} right")
    return 0 if good == n and ok else 1


if __name__ == "__main__":
    sys.exit(main())
