"""compare_runs.py - the hard eval before and after a change: per condition, solved tasks, hidden tests, time, frontier
calls and cost, and the judge's average tokens per call (from the ledger, by session).

    python -I tools/compare_runs.py results-hard-v1.jsonl results-hard.jsonl
"""
import json
import os
import sys
from collections import defaultdict

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
import alter_paths as AP  # noqa: E402

LEDGER = os.path.join(AP.PROJECTS_DATA, "frontier", "ledger.jsonl")


def latest(path):
    out = {}
    for line in open(os.path.join(HERE, path), encoding="utf-8"):
        r = json.loads(line)
        out[(r["cond"], r["task"])] = r
    return out


def calls_by_session():
    by = defaultdict(list)
    for line in open(LEDGER, encoding="utf-8"):
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if r.get("session") and r.get("ok"):
            by[r["session"]].append(r)
    return by


def summary(runs, calls):
    rows = {}
    for (cond, task), r in runs.items():
        a = rows.setdefault(cond, {"tasks": 0, "solved": 0, "hp": 0, "hr": 0, "secs": 0, "cost": 0.0, "calls": 0,
                                   "in": 0, "out": 0, "by_purpose": defaultdict(lambda: [0, 0, 0, 0.0])})
        a["tasks"] += 1
        a["solved"] += r["all_pass"]
        a["hp"] += r["hidden_passed"]
        a["hr"] += r["hidden_ran"]
        a["secs"] += r["secs"]
        a["cost"] += r["frontier_cost"]
        for c in calls.get(r["session"], []):
            a["calls"] += 1
            a["in"] += c.get("in", 0)
            a["out"] += c.get("out", 0)
            p = "re-check" if str(c.get("purpose", "")).startswith("re-check") else c.get("purpose")
            b = a["by_purpose"][p]
            b[0] += 1
            b[1] += c.get("in", 0)
            b[2] += c.get("out", 0)
            b[3] += c.get("cost", 0)
    return rows


def main():
    old, new = latest(sys.argv[1]), latest(sys.argv[2])
    calls = calls_by_session()
    so, sn = summary(old, calls), summary(new, calls)
    out = ["# Hard eval: before and after the challenging judge, compact messages and learning loop", "",
           "| Condition | Solved (before → after) | Hidden tests | Avg time | Frontier calls | Frontier cost | Avg tokens per call (in / out) |",
           "|---|---|---|---|---|---|---|"]
    for cond in ("local", "checks", "plan"):
        a, b = so.get(cond), sn.get(cond)
        if not a or not b:
            continue
        tok = lambda x: f"{x['in'] // max(1, x['calls'])} / {x['out'] // max(1, x['calls'])}" if x["calls"] else "-"  # noqa: E731
        out.append(f"| {cond} | {a['solved']}/{a['tasks']} → **{b['solved']}/{b['tasks']}** | {a['hp']}/{a['hr']} → {b['hp']}/{b['hr']} | "
                   f"{a['secs'] / a['tasks']:.0f} s → {b['secs'] / b['tasks']:.0f} s | {a['calls']} → {b['calls']} | "
                   f"${a['cost']:.3f} → **${b['cost']:.3f}** | {tok(a)} → {tok(b)} |")
    out += ["", "## Per call type (after)", "", "| Condition | Call | Calls | Avg in | Avg out | Avg cost |", "|---|---|---|---|---|---|"]
    for cond in ("checks", "plan"):
        for p, (n, i, o, c) in sorted(sn.get(cond, {}).get("by_purpose", {}).items()):
            out.append(f"| {cond} | {p} | {n} | {i // n} | {o // n} | ${c / n:.4f} |")
    out += ["", "## Per task", "", "| Task | " + " | ".join(f"{c} before | {c} after" for c in ("local", "checks", "plan")) + " |",
            "|---|" + "---|" * 6]
    for task in sorted({t for _, t in new}):
        cells = []
        for c in ("local", "checks", "plan"):
            for runs in (old, new):
                r = runs.get((c, task))
                cells.append("-" if not r else f"{r['hidden_passed']}/{r['hidden_ran']}{' ✓' if r['all_pass'] else ''}"
                             f"{' · $%.3f' % r['frontier_cost'] if r['frontier_cost'] else ''}")
        out.append(f"| {task} | " + " | ".join(cells) + " |")
    text = "\n".join(out) + "\n"
    open(os.path.join(HERE, "compare-hard.md"), "w", encoding="utf-8").write(text)
    sys.stdout.reconfigure(encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
