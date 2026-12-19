"""run_ab.py - does the frontier model make local Qwen better, and what does it cost?

For every task in tasks\\ and every condition, Strata's Code mode agent (the same code the chat uses) works on a fresh copy of
the task, in Accept-edits mode. The only command that may run is the task's test command (on the project's always-allow
list); any other command is declined automatically after 2 seconds - nothing else is ever approved. Afterwards the hidden
tests (which the agent never saw) are run, and pass rate, time, steps and frontier cost are recorded.

Conditions:  local  = frontier model off
             checks = Light level: final check when worth it + help when stuck
             plan   = checks + "Plan first" (frontier plan and acceptance tests) on every task
The frontier level is set inside this process only; projects-data\\frontier\\settings.json is not changed.
Frontier calls are real and are billed (they show in the Frontier panel's call list, tagged with this folder).

    python -I run_ab.py [conditions, default local,checks] [task names...]
"""
import json
import os
import re
import shutil
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
import alter_paths as AP  # noqa: E402
sys.path.insert(0, AP.HOST)
sys.path.insert(1, os.path.join(AP.HOST, "pylib"))
sys.stdout.reconfigure(encoding="utf-8")
import terminal_host as H      # noqa: E402
import agent as A              # noqa: E402
import frontier as F           # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
SET = os.environ.get("FE_SET", "")              # "hard" -> tasks-hard, results-hard.jsonl, report-hard.md
SUF = f"-{SET}" if SET else ""
TASKS = os.path.join(HERE, "tasks" + SUF)
WORK = os.path.join(HERE, "work" + SUF)
RESULTS = os.path.join(HERE, f"results{SUF}.jsonl")
TEST_CMD = "python -m unittest -v"


def hidden_score(work):
    p = subprocess.run([sys.executable, "-m", "unittest", "hidden_test", "-v"], cwd=work, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=180)
    out = p.stdout + p.stderr
    ran = int((re.search(r"Ran (\d+) test", out) or [0, 0])[1])
    bad = sum(int(x) for x in re.findall(r"(?:failures|errors)=(\d+)", out))
    tests = re.findall(r"^(test_\w+) \(.*?\) \.\.\. (ok|FAIL|ERROR)", out, re.M)
    return {"ran": ran, "passed": ran - bad if ran else 0, "all_pass": ran > 0 and bad == 0 and p.returncode == 0, "tests": tests,
            "tail": out[-1500:]}


def wipe(path):
    """Delete a folder even when git made files read-only."""
    import stat
    def unlock(func, p, exc):
        os.chmod(p, stat.S_IWRITE)
        func(p)
    if os.path.exists(path):
        shutil.rmtree(path, onexc=unlock)


def run_one(task, cond):
    src = os.path.join(TASKS, task)
    work = os.path.join(WORK, cond, task)
    wipe(work)
    shutil.copytree(src, work, ignore=shutil.ignore_patterns("hidden_test.py", "prompt.txt", "__pycache__"))
    subprocess.run(["git", "init", "-q"], cwd=work)
    subprocess.run(["git", "add", "-A"], cwd=work)
    subprocess.run(["git", "-c", "user.name=eval", "-c", "user.email=eval@localhost", "commit", "-qm", "start"], cwd=work)
    prompt = open(os.path.join(src, "prompt.txt"), encoding="utf-8").read().strip()
    prompt += f"\n\nRun the tests with exactly this command: {TEST_CMD}\nAdd your own tests for the cases described."
    with open(A.allow_file(work), "w", encoding="utf-8") as f:     # the only command that may run
        json.dump([TEST_CMD], f)
    F.save_project(A.pdir(work), allowed=(cond != "local"))
    real = F.settings
    level = "off" if cond == "local" else "light"
    F.settings = lambda: {**real(), "level": level}
    s = A.Session(work)
    s.mode = "accept"
    s.plan_next = cond == "plan"
    A.sessions[s.id] = s
    s.running = True
    t0 = time.time()
    try:
        A.run(s, prompt)
    finally:
        F.settings = real
        t = A.terminals.pop(work, None) or A.terminals.pop(os.path.realpath(work), None)
        if t:
            H.kill_tree(t.p.pid)
    secs = time.time() - t0
    shutil.copy2(os.path.join(src, "hidden_test.py"), os.path.join(work, "hidden_test.py"))   # only now, after the agent is done
    score = hidden_score(work)
    calls = [c for c in F.ledger(t0 - 5) if c.get("session") == s.id]
    fes = [e for e in s.entries if e.get("kind") == "frontier"]
    rec = {"time": time.time(), "task": task, "cond": cond, "session": s.id, "secs": round(secs, 1),
           "steps": sum(1 for e in s.entries if e.get("kind") == "tool"),
           "hidden_ran": score["ran"], "hidden_passed": score["passed"], "all_pass": score["all_pass"],
           "frontier_calls": len(calls), "frontier_cost": round(sum(c.get("cost", 0) for c in calls), 5),
           "checks": [{"purpose": e.get("purpose"), "status": e.get("status"), "rounds": len(e.get("rounds") or []),
                       "issues": [i.get("problem", "")[:120] for r in (e.get("rounds") or []) for i in r.get("issues", []) if i.get("severity") != "style"]}
                      for e in fes],
           "declined_commands": sum(1 for e in s.entries if e.get("kind") == "tool" and e.get("name") == "run_command"
                                    and "Nobody approved" in str(e.get("result", ""))),
           "hidden_failures": [t for t, r in score["tests"] if r != "ok"]}
    with open(RESULTS, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec) + "\n")
    print(f"{cond:7} {task:10} hidden {score['passed']}/{score['ran']}  {'PASS' if score['all_pass'] else 'fail'}  "
          f"{secs:5.0f}s  {rec['steps']:2} steps  frontier {len(calls)} call(s) ${rec['frontier_cost']:.4f}", flush=True)
    return rec


def report():
    rows = [json.loads(l) for l in open(RESULTS, encoding="utf-8")]
    latest = {}
    for r in rows:
        latest[(r["cond"], r["task"])] = r
    conds = sorted({c for c, _ in latest}, key=lambda c: ["local", "checks", "plan"].index(c) if c in ("local", "checks", "plan") else 9)
    tasks = sorted({t for _, t in latest})
    lines = [f"# Frontier A/B evaluation{(' (' + SET + ' set)') if SET else ''}", "", f"Generated {time.strftime('%Y-%m-%d %H:%M')}. {len(tasks)} tasks; hidden tests the agent never saw.", "",
             "| Condition | Tasks fully solved | Hidden tests passed | Avg time | Avg steps | Frontier cost | Cost per solved task |",
             "|---|---|---|---|---|---|---|"]
    for c in conds:
        rs = [latest[(c, t)] for t in tasks if (c, t) in latest]
        solved = sum(r["all_pass"] for r in rs)
        hp, hr = sum(r["hidden_passed"] for r in rs), sum(r["hidden_ran"] for r in rs)
        cost = sum(r["frontier_cost"] for r in rs)
        lines.append(f"| {c} | {solved}/{len(rs)} | {hp}/{hr} | {sum(r['secs'] for r in rs) / max(1, len(rs)):.0f} s | "
                     f"{sum(r['steps'] for r in rs) / max(1, len(rs)):.1f} | ${cost:.3f} | {'$%.3f' % (cost / solved) if solved else '-'} |")
    lines += ["", "## Per task", "", "| Task | " + " | ".join(conds) + " |", "|---|" + "---|" * len(conds)]
    for t in tasks:
        cells = []
        for c in conds:
            r = latest.get((c, t))
            cells.append("-" if not r else f"{r['hidden_passed']}/{r['hidden_ran']}{' ✓' if r['all_pass'] else ''}"
                         f"{' · $%.3f' % r['frontier_cost'] if r['frontier_cost'] else ''}")
        lines.append(f"| {t} | " + " | ".join(cells) + " |")
    lines += ["", "## What the frontier checks found", ""]
    for (c, t), r in sorted(latest.items()):
        for ch in r.get("checks", []):
            if ch["issues"]:
                lines.append(f"- **{t}** ({c}, {ch['purpose']}, {ch['status']}): " + "; ".join(ch["issues"][:4]))
    open(os.path.join(HERE, f"report{SUF}.md"), "w", encoding="utf-8").write("\n".join(lines) + "\n")
    print("\n".join(lines))


def main():
    conds = (sys.argv[1] if len(sys.argv) > 1 else "local,checks").split(",")
    tasks = sys.argv[2:] or sorted(d for d in os.listdir(TASKS) if os.path.isdir(os.path.join(TASKS, d)))
    H.APPROVAL_TIMEOUT_S = 2                         # any command except the test command is declined, never approved
    H.session = H.Session()
    A.init(H)
    F.init(lambda m: None)
    for task in tasks:
        for c in conds:
            try:
                run_one(task, c)
            except Exception as e:      # noqa: BLE001
                print(f"{c:7} {task:10} ERROR {e!r}", flush=True)
    report()


if __name__ == "__main__":
    main()
