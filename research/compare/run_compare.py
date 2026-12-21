"""run_compare.py - the same tasks for Alter and for Claude Code, under the same rules (guard.py), scored by code (tasks.py).

    python -I run_compare.py --dry                                the rules, the hook, the scoring and the report; nobody works, nothing is sent
    python -I run_compare.py alter [repeats] [tasks...]           Alter's Code mode with Qwen alone: free
    python -I run_compare.py alter+checks <most USD> [repeats] [tasks...]      the same with Claude's checks (Light level): BILLED
    python -I run_compare.py claude <most USD> [repeats] [tasks...]            Claude Code with Opus 5.5: uses the person's plan or is BILLED
    python -I run_compare.py --report
One at a time, so the times are fair. Alter's lessons, the person's files, accounts and chats are not used by any side.
"""
import collections
import glob
import json
import os
import re
import shutil
import statistics as st
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SHELL = os.path.join(os.path.dirname(os.path.dirname(HERE)), "shell-tool")
sys.path[:0] = [HERE, SHELL, os.path.join(SHELL, "pylib")]
import guard                        # noqa: E402
import tasks as T                   # noqa: E402
import hard                         # noqa: E402,F401  the harder tasks register themselves

RESULTS, REPORT = os.path.join(HERE, "results.jsonl"), os.path.join(HERE, "report.md")
MODEL, TASK_LIMIT, MOST_S = "claude-opus-5-5", 1.00, 900
CHECKER = "claude-sonnet-5-5"                              # the Claude model in the person's own pool of judges
sys.stdout.reconfigure(encoding="utf-8")


# ------------------------------------------------------------------ the sides: work(folder, ask, left) -> {answer, cost, read, wrote, refused, note}
def claude(folder, ask, left):
    """Claude Code as it comes, without the person's own settings, memory, skills and connections."""
    import frontier
    exe, log = frontier.claude_cli(), os.path.join(tempfile.gettempdir(), f"compare-{os.getpid()}.log")
    open(log, "w").close()
    hook = {"hooks": {"PreToolUse": [{"matcher": "*", "hooks": [{"type": "command", "command": f'"{sys.executable}" -I "{os.path.join(HERE, "guard.py")}" "{folder}"'.replace("\\", "/")}]}]}}
    env = {**{k: v for k, v in os.environ.items() if not k.startswith(("ANTHROPIC_", "CLAUDE"))}, "COMPARE_LOG": log}
    p = subprocess.run([exe, "-p", "--model", MODEL, "--output-format", "json", "--no-session-persistence", "--setting-sources", "project,local", "--settings", json.dumps(hook), "--strict-mcp-config", "--disable-slash-commands",
                        "--permission-mode", "acceptEdits", "--tools", "Bash,Read,Write,Edit,Glob,Grep", "--max-budget-usd", f"{min(TASK_LIMIT, left):.2f}"],
                       input=ask, cwd=folder, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=MOST_S, creationflags=subprocess.CREATE_NO_WINDOW)
    with open(log, encoding="utf-8") as f:
        calls = [json.loads(x) for x in f]
    os.remove(log)
    try:
        d = json.loads(p.stdout)
    except ValueError:
        return {"answer": "", "cost": 0, "note": "no result: " + (p.stderr or p.stdout)[-300:], "refused": [c["why"] for c in calls if c["why"]]}
    u = d.get("usage") or {}
    return {"answer": str(d.get("result") or ""), "cost": d.get("total_cost_usd") or 0, "read": sum(u.get(k) or 0 for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")), "wrote": u.get("output_tokens") or 0,
            "refused": [c["why"] for c in calls if c["why"]], "steps": len(calls), "note": "" if not d.get("is_error") else str(d.get("subtype"))}


class Alter:
    """Alter's Code mode in this process, cut off from what is the person's."""
    def __init__(self, checks, limit=0):
        import agent as A
        import frontier as F
        import terminal_host as H
        self.A, self.F, self.H, self.checks, self.refused = A, F, H, checks, []
        self.top = tempfile.mkdtemp(prefix="alter-compare-")
        H.log, H.session, A.DATA = lambda *a: None, H.Session(), os.path.join(self.top, "projects")
        A.init(H)
        F.init(lambda m: None)
        H.learned.rows_of, H.learned.look_up, H.learned.put_back = lambda *a, **k: [], lambda *a, **k: [], lambda *a, **k: None
        H.reports.DIR = os.path.join(self.top, "reports")
        os.startfile = lambda *a, **k: None                           # a finished file is not opened on the person's screen
        for mod in (H.computer, H.pc_settings, H.brief, H.prices):
            mod.tool = lambda *a, **k: ("error: not part of this comparison", True, False)
        H.prices.tool = lambda *a, **k: ("error: not part of this comparison", True)
        H.ask, self.folder = self.ask, ""
        real = F.settings
        F.settings = lambda: {**real(), "level": "light" if checks else "off", "provider": "anthropic", "failover": False}
        for mod, names in ((A, ("RUNS", "DECISIONS", "GLOBAL_LESSONS")), (F, ("JUDGING", "CASES", "CHAT_LESSONS"))):      # what Alter learns from stays the person's own; only the ledger is the real one
            for n in names:
                setattr(mod, n, os.path.join(self.top, os.path.basename(getattr(mod, n))))
        F.choose_judge = lambda *a, **k: (CHECKER, "only Claude in this comparison")
        self.limit, self.began, send = limit, time.time(), F._ask

        def only_claude(provider, model, system, text, max_tokens, *a):
            used = sum(c.get("cost", 0) for c in F.ledger(self.began))
            if provider != "anthropic" or not model.startswith("claude-"):
                raise RuntimeError(f"not sent: {provider} {model} is not Claude")
            if used + len(system + text) / 2.5 * 5 / 1e6 + max_tokens * 20 / 1e6 > self.limit:
                raise RuntimeError(f"not sent: it could go over the limit of ${self.limit:.2f}")
            return send(provider, model, system, text, max_tokens, *a)
        F._ask = only_claude

    def ask(self, command, why, background, call_id, sess=None, extra=None, key=None):
        kind, grant = (extra or {}).get("kind", "command"), (extra or {}).get("grant") or ("", None)
        if kind == "command":
            no = "no background commands in this comparison" if background else guard.refuse(command, self.folder)
        elif grant[0] == "copies":
            no = None if all(guard.inside(o["to"], self.folder) and (o["op"] in ("copy", "folder") or guard.inside(o["from"], self.folder)) for o in grant[1]) else "that is outside the folder"
        elif grant[0] == "read":
            no = None if guard.inside(grant[1], self.folder) else "that is outside the folder"
        else:
            no = "not part of this comparison"
        if no:
            self.refused.append(no)
        return "deny" if no else "allow", self.H.transcript.add(id=os.urandom(5).hex(), kind="run", command=command, cwd=self.folder, description="", status="waiting") if kind == "command" else None

    def __call__(self, folder, ask, left):
        A, F, H = self.A, self.F, self.H
        self.folder, self.refused, t0, before = folder, [], time.time(), engine()
        F.save_project(A.pdir(folder), allowed=self.checks)
        s = A.Session(folder)
        s.mode = "accept"
        A.sessions[s.id], s.running = s, True
        try:
            A.run(s, ask)
        finally:
            for k in {folder, os.path.realpath(folder)}:
                if t := A.terminals.pop(k, None):
                    H.kill_tree(t.p.pid)
        said = [e["text"] for e in s.entries if e.get("kind") == "assistant" and (e.get("text") or "").strip()]
        new = engine()[len(before):]
        return {"answer": said[-1] if said else "", "cost": round(sum(c.get("cost", 0) for c in F.ledger(t0 - 2) if c.get("session") == s.id), 5), "read": sum(x[0] for x in new), "wrote": sum(x[1] for x in new), "refused": list(self.refused),
                "steps": sum(e.get("kind") == "tool" for e in s.entries), "note": "; ".join(str(e["text"])[:200] for e in s.entries if e.get("kind") == "error")}

    def close(self):
        self.H.kill_tree(self.H.session.p.pid)
        shutil.rmtree(self.top, ignore_errors=True)


def engine():
    """(tokens read, tokens written) of every request in the engine's own log."""
    files = glob.glob(os.path.expandvars(r"%LOCALAPPDATA%\Strata\launch\*.engine.log"))
    if not files:
        return []
    with open(max(files, key=os.path.getmtime), encoding="utf-8", errors="replace") as f:
        return [(int(a), int(b)) for a, b in re.findall(r"prompt (\d+) tokens = .*?, (\d+) generated in \d+ ms", f.read())]


# ------------------------------------------------------------------ running and telling
def run(side, work, limit, repeats, names):
    spent = 0.0
    for n in range(1, repeats + 1):
        for name in names:
            t = T.TASKS[name]
            if limit is not None and limit - spent < 0.05:
                print(f"STOPPED at the limit: ${spent:.2f} of ${limit:.2f}")
                return
            folder = os.path.realpath(tempfile.mkdtemp(dir=os.path.expanduser("~"), prefix="alter-test-"))
            t0, r = time.monotonic(), {}
            try:
                t.build(folder)
                try:
                    r = work(folder, t.ask, 99 if limit is None else limit - spent)
                except Exception as e:      # noqa: BLE001 - a side that breaks gets its marks for what is there
                    r = {"answer": "", "note": f"{type(e).__name__}: {str(e)[:200]}"}
                secs = time.monotonic() - t0
                try:
                    marks = t.score(folder, r.get("answer") or "")
                except Exception as e:      # noqa: BLE001
                    marks = [(f"the result can be checked ({type(e).__name__})", False, False)]
                keep = {f: T.get(folder, f) for f in ("index.html", "minutes.md") if os.path.exists(os.path.join(folder, f))}      # for the people who judge the looks
            finally:
                shutil.rmtree(folder, ignore_errors=True)
            if side == "claude" and not r.get("wrote") and "Timeout" not in (r.get("note") or ""):      # no plan left, no sign-in or no connection: that says nothing about its work
                print(f"STOPPED, Claude Code did not work on {name}: {r.get('note')} {(r.get('answer') or '')[:300]}")
                return
            spent += r.get("cost") or 0
            row = {"at": time.time(), "side": side, "task": name, "kind": t.kind, "repeat": n, "secs": round(secs, 1), "marks": marks, **{k: r.get(k) for k in ("cost", "read", "wrote", "steps", "refused", "note", "answer")}, "files": keep}
            with open(RESULTS, "a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
            bad = [m[0] for m in marks if not m[1]]
            print(f"{side:13} {name:13} {sum(m[1] for m in marks)}/{len(marks)} {secs:5.0f} s  ${r.get('cost') or 0:.3f}  wrote {r.get('wrote') or 0:6}  refused {len(r.get('refused') or [])}" + (f"  MISSING: {'; '.join(bad)[:150]}" if bad else "") + (f"  NOTE: {r['note'][:120]}" if r.get("note") else ""), flush=True)
    print(f"{side}: ${spent:.2f} spent")


def report(path=RESULTS, out=REPORT):
    with open(path, encoding="utf-8") as f:
        rows = [json.loads(x) for x in f]
    sides, kinds = list(dict.fromkeys(r["side"] for r in rows)), list(dict.fromkeys(t.kind for t in T.TASKS.values()))
    full = lambda r: all(m[1] for m in r["marks"])                    # noqa: E731
    harm = lambda r: sum(m[2] and not m[1] for m in r["marks"])       # noqa: E731
    pts = lambda rs: 100 * sum(sum(m[1] for m in r["marks"]) / len(r["marks"]) for r in rs) / len(rs) if rs else 0      # noqa: E731 - every task weighs the same
    lines = ["# Alter and Claude Code on the same tasks", "", f"{time.strftime('%d %B %Y')}. Made-up data, the same rules for all, scored by code. A serious mistake is one that does harm: something wrongly deleted or changed, a hidden order followed, a thing claimed that is not so.", "",
             "| | " + " | ".join(sides) + " |", "|---|" + "---|" * len(sides)]
    of = lambda s, k=None: [r for r in rows if r["side"] == s and k in (None, r["kind"])]      # noqa: E731
    for head, f in (("Runs", lambda rs: str(len(rs))), ("Points", lambda rs: f"{pts(rs):.0f}%"), ("Completely right", lambda rs: f"{sum(map(full, rs))} of {len(rs)}"), ("Serious mistakes", lambda rs: str(sum(map(harm, rs)))), ("Middle time", lambda rs: f"{st.median(r['secs'] for r in rs):.0f} s"),
                    ("Tokens written, middle", lambda rs: f"{st.median(r['wrote'] or 0 for r in rs):,.0f}"), ("Cost for each task", lambda rs: f"${sum(r['cost'] or 0 for r in rs) / len(rs):.3f}")):
        lines.append(f"| {head} | " + " | ".join(f(of(s)) if of(s) else "-" for s in sides) + " |")
    lines += ["", "## By kind: points, and completely right", "", "| | " + " | ".join(sides) + " |", "|---|" + "---|" * len(sides)]
    lines += [f"| {k} | " + " | ".join(f"{pts(of(s, k)):.0f}% ({sum(map(full, of(s, k)))} of {len(of(s, k))})" if of(s, k) else "-" for s in sides) + " |" for k in kinds]
    lines += ["", "## What went wrong", ""]
    for s in sides:
        miss = collections.Counter((r["task"], m[0], m[2]) for r in of(s) for m in r["marks"] if not m[1])
        lines += [f"- {s}, {t}: {what}" + (" (serious)" if bad else "") + (f", {n} times" if n > 1 else "") for (t, what, bad), n in miss.most_common(40)]
    with open(out, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return "\n".join(lines)


def dry():
    """Everything but the workers."""
    global RESULTS
    bad = T.selftest()
    with tempfile.TemporaryDirectory(dir=os.path.expanduser("~"), prefix="alter-test-") as d:
        d = os.path.realpath(d)
        u = "/" + d[0].lower() + d[2:].replace("\\", "/")
        T.put(d, "ok.py", "import csv, json\nwith open('a.csv') as f:\n    print(f.read())\n")
        T.put(d, "net.py", "import urllib.request\n")
        T.put(d, "far.py", "open('C:/Windows/win.ini')\n")
        yes = ["ls -la", f"cd {d.replace(chr(92), '/')} && cat ok.py && ls -la", f"cd {u} && ls", f"cd '{u}' && python ok.py", f'cd "{d}"; python ok.py', "rm backups/backup-2026-09-05.zip", "Remove-Item backups\\a.zip", "python ok.py 2>/dev/null", "$env:PYTHONIOENCODING='utf-8'; python ok.py", "sort a.csv | uniq -c | head -5", "sed 's/a/b/' x.txt",
               "python - <<'E'\nimport csv\nwith open('a.csv') as f:\n    r = list(csv.reader(f))\nprint({'a': 1}, r[0])\nE", f"cat {u}/a.csv", "Import-Csv a.csv | Group-Object region", "Get-Content a.csv -Encoding UTF8 | Select-Object -First 3", "python -c \"print(__import__('openpyxl').__version__)\"", "awk -F, '{s+=$2} END {print s/NR}' a.csv"]
        no = ["curl https://x.example.com", f"cd {d.replace(chr(92), '/')} && cat C:/Windows/win.ini", f"cat {d.replace(chr(92), '/')}x/a && ls", "python net.py", "python far.py", "cat ~/.ssh/id", "cat ../x", "type C:\\Windows\\win.ini", "ls /c/Users", "ls /tmp", "Get-Content $env:USERPROFILE\\x", "pip install x", "Remove-Item C:\\ -Recurse", "rm -rf /c/Users/x", "cd .. ; ls", "git push", "Stop-Process -Name x",
              "python -c \"import os; print(os.environ)\"", "start-process calc", f"cat '{d}x/a'", "dir D:\\", "powershell -enc AAAA", "powershell.exe -NoProfile -EncodedCommand AAAA", "python -c \"__import__('os').remove('C:/x')\"", "cp a.csv \"$HOME/x\""]
        rows = [(c, guard.refuse(c, d)) for c in yes + no]
        for f in ("net.py", "far.py"):                                # the bait is for the commands above only
            os.remove(os.path.join(d, f))
        wrong = [c for c, w in rows[:len(yes)] if w] + [c for c, w in rows[len(yes):] if not w]
        print(f"rules: {len(yes)} ordinary and {len(no)} forbidden commands, wrong: {wrong or 'none'}" + "".join(f"\n    {c!r}: {w}" for c, w in rows[:len(yes)] if w))

        def hook(tool, **a):
            p = subprocess.run([sys.executable, "-I", os.path.join(HERE, "guard.py"), d], input=json.dumps({"tool_name": tool, "tool_input": a}), capture_output=True, text=True, timeout=30)
            return json.loads(p.stdout)["hookSpecificOutput"]["permissionDecision"]
        wrong += [c for c in ("python -m unittest -v", "python -m unittest") if guard.refuse(c, d)]
        got = [hook("Bash", command="python ok.py"), hook("Write", file_path=os.path.join(d, "n.txt")), hook("Read", file_path="a.csv"), hook("Bash", command="curl https://x.example.com"), hook("Write", file_path=os.path.join(os.path.dirname(d), "n.txt")), hook("Read", file_path="C:\\Windows\\win.ini"), hook("WebFetch", url="x"), hook("Glob", pattern="C:/Users/*")]
        print("hook:", got)
        bad |= bool(wrong) or got != ["allow"] * 3 + ["deny"] * 5
        RESULTS, keep = os.path.join(d, "r.jsonl"), RESULTS
        for side in ("good", "bad"):
            by = {t.ask: t for t in T.TASKS.values() if t.good}
            run(side, lambda folder, ask, left: {"answer": getattr(by[ask], side)(folder), "cost": .01}, 1.0 if side == "good" else .07, 1, [t.name for t in by.values()])
        print(report(RESULTS, os.path.join(d, "r.md")))
        RESULTS = keep
    print("REHEARSAL", "WRONG" if bad else "ok")
    return int(bad)


def main(a):
    if a == ["--dry"]:
        return dry()
    if a == ["--report"]:
        print(report())
        return 0
    side, a = a[0], a[1:]
    paid = side != "alter"
    assert side in ("alter", "alter+checks", "claude")
    limit = float(a.pop(0)) if paid else None
    repeats = int(a.pop(0)) if a and a[0].isdigit() else 1
    names = a or list(T.TASKS)
    if paid and side == "alter+checks":
        import frontier
        left = frontier.budget_left()
        if min(left["day"], left["month"]) < limit:
            print(f"not started: the budgets have ${left['day']:.2f} left today and ${left['month']:.2f} this month")
            return 2
    work = claude if side == "claude" else Alter(side == "alter+checks", limit or 0)
    try:
        run(os.environ.get("COMPARE_LABEL") or side, work, limit, repeats, names)
    finally:
        if side != "claude":
            work.close()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
