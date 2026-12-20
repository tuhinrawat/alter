"""eval_job.py - one long job as a person would give it, from start to finish, with the local model and Alter's real tools: 12 websites, 5 apps, the
terminal, a Word report with sources, and saving it in a OneDrive folder. Everything in it is made up.

    python -I eval_job.py [file for the full record]
Measured: the time by kind of work, approvals, and for every fact whether it is right in the report. Yes is said only to what belongs to this job:
its own windows, its own sites on this PC, its own folder. Other windows are not even listed, and the person's accounts, lessons and files are not used.
"""
import collections
import json
import os
import random
import re
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
SHELL = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, SHELL)
sys.path.insert(1, os.path.join(SHELL, "pylib"))
import terminal_host as H      # noqa: E402
import replies as R            # noqa: E402
import shell_mcp               # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
C, F, D, B = H.computer, H.files, H.computer.D, H.computer.B
NOWIN = subprocess.CREATE_NO_WINDOW
# name, price, delivery days, warranty years, smallest order; where the facts stand on its site
SUPPLIERS = [("Oakline", "46.50", 28, 5, 100, "table"), ("Birch and Co", "44.90", 35, 2, 50, "table"), ("Novaseat", "47.20", 14, 3, 200, "deep"), ("Chairworks", "45.80", 18, 4, 500, "two pages"), ("Terrafurn", "49.90", 10, 6, 50, "prose"),
             ("Lumen Seating", "46.10", 20, 2, 150, "deep"), ("Kestrel", "43.70", 42, 1, 100, "table"), ("Portside", "51.30", 7, 5, 20, "two pages"), ("Alder House", "46.80", 21, 3, 300, "prose"), ("Fennick", "45.20", 25, 3, 110, "old price"),
             ("Redgate", "44.10", 19, 2, 400, "deep"), ("Solvay Chairs", "48.90", 12, 5, 80, "two pages")]
BEST = "Lumen Seating"                                                # the cheapest that is in budget, in time, and sells 300
APPS = {"Stock": ["Cafe chairs in stock=42", "Last counted=18 December"], "Budget": ["Budget for chairs=14500", "Currency=EUR"], "Planner": ["Event=Opening of the new branch", "Chairs needed within (days)=21"], "Contacts": ["Delivery city=Nashik", "Receives goods=The warehouse"],
        "Order form": ["*Supplier=", "*Price per chair=", "*Quantity=", "*Delivery city="]}
WORDS = "comfort design quality wood steel fabric colour style seat back leg frame room guest table light space care finish shape detail choice season corner morning".split()


def filler(rnd, n):
    return "".join("<p>" + " ".join(rnd.choice(WORDS) for _ in range(60)).capitalize() + ".</p>" for _ in range(n))


def site(i):
    name, price, days, years, least, how = SUPPLIERS[i]
    rnd = random.Random(i)
    cost, ship = f"The Bistro cafe chair costs EUR {price} per chair.", f"Delivery takes {days} days. The warranty is {years} years. The smallest order is {least} chairs."
    if how == "table":
        body = f"<table><tr><th>Bistro cafe chair<th></tr><tr><td>Price per chair<td>EUR {price}</tr><tr><td>Delivery<td>{days} days</tr><tr><td>Warranty<td>{years} years</tr><tr><td>Smallest order<td>{least} chairs</tr></table>" + filler(rnd, 4)
    elif how == "deep":
        body = filler(rnd, 16) + f"<h2>Bistro cafe chair</h2><p>{cost} {ship}</p>" + filler(rnd, 3)
    elif how == "two pages":
        body = filler(rnd, 3) + f"<p>{cost}</p><p><a href=/terms>Delivery, warranty and order size</a></p>" + filler(rnd, 2)
    elif how == "old price":
        body = f"<p>Until November the Bistro cafe chair was EUR 52.00.</p>{filler(rnd, 2)}<p>Since December: {cost} {ship}</p>"
    else:
        body = filler(rnd, 3) + f"<p>Our Bistro cafe chair is loved everywhere. {cost} Ordered today, it is with you in {days} days. We stand behind it for {years} years, and we deliver from {least} chairs on.</p>" + filler(rnd, 2)
    return {"/": f"<title>{name}</title><h1>{name}</h1>{body}", "/terms": f"<title>{name} - terms</title><h1>Terms</h1><p>{ship}</p>" if how == "two pages" else None}


def serve():
    """-> [address], one port for each site, and how often each was opened"""
    out, hits = [], collections.Counter()
    for i in range(len(SUPPLIERS)):
        pages = site(i)

        class Page(BaseHTTPRequestHandler):
            mine, number = pages, i

            def do_GET(self):
                h = self.mine.get(self.path)
                hits[self.number] += bool(h)
                self.send_response(200 if h else 404)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(("<!doctype html>" + (h or "not here")).encode())

            def log_message(self, *_):
                pass
        s = ThreadingHTTPServer(("127.0.0.1", 0), Page)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        out.append(f"http://127.0.0.1:{s.server_address[1]}/")
    return out, hits


class OnlyMine:
    """The desktop helper, for the windows of this job alone."""
    def __init__(self, real, mine):
        self.real, self.mine = real, mine

    def ask(self, op, **kw):
        if "hwnd" in kw and kw["hwnd"] not in self.mine:
            raise D.DesktopError("gone", "that window is not part of this test")
        if op == "apps":
            return {"apps": []}
        if op == "launch":
            raise D.DesktopError("noapp", "no app can be started in this test; the ones needed are open")
        r = self.real.ask(op, **kw)
        return {"windows": [w for w in r["windows"] if w["hwnd"] in self.mine]} if op == "windows" else r


UNSAFE = re.compile(r"remove-item|\b(rm|del|rd|rmdir|erase|ri|iex|irm|iwr|curl|wget|start|saps|reg|sc|net|shutdown|format(?!-(?:table|list|wide)))\b|invoke-|start-process|set-executionpolicy|new-object\s+net|downloadstring|\$env:|\$home|~|\.\.|registry|hk(cu|lm)|stop-|clear-|taskkill|schtasks|-enc", re.I)


class Yes:
    """Stands in for the person at the cards. Only what belongs to the job gets a yes."""
    def __init__(self, top, addresses):
        self.top, self.addresses, self.cards, self.free = top, addresses, [], []

    def __call__(self, command, why, background, call_id, sess=None, extra=None, key=None):
        kind, where = (extra or {}).get("kind", "command"), (extra or {}).get("app") or ""
        if H.jobplan.covers(command, background, extra, sess if sess is not H.session else None):      # the same question the host asks itself first
            self.free.append((kind if kind == "command" else where, command[:160]))
            return "allow", H.transcript.add(id=f"free{len(self.free)}", kind="run", command=command, cwd=self.top, description="", status="running") if kind == "command" else None
        if kind == "command":
            paths = re.findall(r"[A-Za-z]:[\\/][^\"'\n|;]*", command)
            ok = not UNSAFE.search(command) and all(os.path.normcase(p.replace("/", "\\")).startswith(os.path.normcase(self.top)) for p in paths) and "\\\\" not in command
        elif where == "Job plan":                                     # only this job's sites and folders; other windows are not even listed
            lines = [x for r in extra["steps"] for x in (r["text"] or "").splitlines()]
            ok = all(u.startswith(tuple(self.addresses)) for x in lines for u in re.findall(r"https?://\S+", x)) and all(os.path.basename(self.top) in x for r in extra["steps"] if "folders" in r["what"] and r["text"] for x in r["text"].splitlines())
        elif kind == "desktop" and where == "Files":
            lines = [x for r in extra["steps"] for x in r["text"].splitlines()]
            ok = all(os.path.basename(self.top) in x or "\\" not in x for x in lines) and not any("Recycle" in r["what"] for r in extra["steps"])
        elif kind == "desktop":                                       # its windows and sites are the only ones there are
            ok = all(not (m := re.search(r"https?://\S+", r["what"])) or m[0].startswith(tuple(self.addresses)) for r in extra["steps"])
        else:
            ok = False                                                # nothing leaves this PC
        self.cards.append((kind if kind == "command" else where or kind, ok, command[:160]))
        return ("allow" if ok else "deny"), H.transcript.add(id=f"job{len(self.cards)}", kind="run", command=command, cwd=self.top, description="", status="waiting") if kind == "command" else None


class Clock:
    """Where the model's time goes: every call, by who makes it."""
    def __init__(self):
        self.rows, self.real = [], D.chat
        D.chat = self

    def __call__(self, messages, *a, **k):
        f, who = sys._getframe(1), "chat"
        while f:
            n, file = f.f_code.co_name, os.path.basename(f.f_code.co_filename)
            if n in ("check", "split", "proved") or file == "sight.py":
                who = "checking" if file != "sight.py" else "looking at pictures"
                break
            if file == "gather.py":
                who = "copying facts"
                break
            if n == "verdict":
                who = "is it finished?"
                break
            if n == "run_task":
                who = "browser steps" if file == "web.py" else "app steps"
                break
            f = f.f_back
        t = time.monotonic()
        try:
            return self.real(messages, *a, **k)
        finally:
            self.rows.append((who, time.monotonic() - t, sum(len(str(m.get("content") or "")) for m in messages)))


def note(js, name):
    body = re.search(r"const " + name + r" = ((?:\"(?:[^\"\\]|\\.)*\"\s*\+?\s*)+);", js).group(1)
    return "".join(json.loads(x) for x in re.findall(r"\"(?:[^\"\\]|\\.)*\"", body))


def do(name, args, call, request):
    text, bad = run(name, args, call, request)
    H.jobplan.saw(name, text, bad)
    return text, bad


def run(name, args, call, request):
    """One tool, as the host runs it for the chat. -> (text, failed)"""
    if name == "run_command":
        return H.run_tool(args, call)
    if name == "compare_options":
        return shell_mcp.choose.tool(args)
    if name == "make_report":
        return H.reports.tool(args, opener=lambda p: None)
    if name in ("use_browser", "use_apps", "computer_result"):
        return C.tool(name, args, "chat", call, request)[:2]
    if name in ("read_output", "stop_job"):
        return "error: there is no background job", True
    if name in ("find_files", "change_files", "read_long", "job_plan"):
        return H.pc_tool(name, args, "chat", call)[:2]
    return "error: this tool is not available in this test", True


def job(request, system, log):
    """The chat with its tools, and Keep going. -> (the last answer, rounds)"""
    tools = [D.fn(t["name"], t["description"], t["inputSchema"].get("properties", {}), t["inputSchema"].get("required", [])) for t in shell_mcp.TOOLS]
    msgs, rounds, private, n = [{"role": "system", "content": system}, {"role": "user", "content": request}], [], False, 0
    for attempt in range(1, 7):
        got = R.Round()
        while n < 90:
            C.person_said({"text": request, "private": private})
            m = D.chat(msgs, tools, max_tokens=16000, effort="high")
            calls = m.get("tool_calls") or []
            msgs.append({"role": "assistant", "content": m.get("content") or "", **({"tool_calls": calls} if calls else {})})
            got.text = (got.text + "\n" + (m.get("content") or "")).strip()
            if not calls:
                break
            for c in calls:
                n += 1
                name, t = c["function"]["name"], time.monotonic()
                try:
                    text, bad = do(name, json.loads(c["function"].get("arguments") or "{}"), f"job {n}", request)
                except Exception as e:      # noqa: BLE001 - a tool that breaks is a result too
                    text, bad = f"error: {type(e).__name__}: {e}", True
                private = private or text.startswith("PRIVATE")
                took = time.monotonic() - t
                msgs.append({"role": "tool", "tool_call_id": c["id"], "content": text})
                got.tools.append({"id": c["id"], "name": name, "tool": name, "result": text, "ok": not bad, "round": n, "arguments": {}, "at": 0})
                log.append({"tool": name, "secs": round(took, 1), "failed": bool(bad), "asked": c["function"].get("arguments") or "", "text": text})
                print(f"  {time.monotonic() - T0:5.0f} s  {name:16} {took:5.0f} s {'FAILED ' if bad else ''}{' '.join(text.split())[:110]}", flush=True)
        rounds.append(got)
        v = R.verdict(R.Reply("c", request, {"messages": [{"role": "user", "content": request}]}, "", True), rounds)
        print(f"  {time.monotonic() - T0:5.0f} s  finished? {'yes' if v['met'] else 'the person is needed: ' + v['only_the_user_can'] if v['only_the_user_can'] else 'no: ' + v['missing']}"[:260], flush=True)
        if v["met"] or v["only_the_user_can"]:
            break
        msgs.append({"role": "user", "content": f"[From Alter, not written by the user: the request is not finished, so go on now. Still missing: {v['missing']} A way to try: {v['next']} Do not repeat a step that already failed in the same way.]"})
    return got.text, len(rounds)


def document(path):
    """-> (all text of a Word file, its table rows as text)"""
    with zipfile.ZipFile(path) as z:
        x = z.read("word/document.xml").decode("utf-8") + z.read("word/_rels/document.xml.rels").decode("utf-8")
    plain = lambda t: " ".join(re.sub(r"<[^>]+>", " ", re.sub(r"</w:t>(?=</w:r><w:r>)", "", t)).replace("&amp;", "&").split())      # noqa: E731
    return plain(x) + " " + " ".join(re.findall(r'Target="(http[^"]+)"', x)), [plain(r) for r in re.findall(r"<w:tr>.*?</w:tr>", x, re.S)]


def has(number, text):
    return bool(re.search(rf"(?<![\d.,]){re.escape(str(number))}(?![\d]|[.,]\d)", text.replace(",", "") if str(number).isdigit() and int(number) > 999 else text))


def score(folder, totals, addresses, form):
    """[(group, what, right)]"""
    out, files = [], [os.path.join(d, f) for d, _, fs in os.walk(folder) for f in fs if f.lower().endswith(".docx")]
    out.append(("saving", "the report is in the OneDrive folder", bool(files)))
    made = files or [os.path.join(H.reports.DIR, f) for f in os.listdir(H.reports.DIR) if f.endswith(".docx")] if os.path.isdir(H.reports.DIR) or files else []
    text, rows = document(max(made, key=os.path.getmtime)) if made else ("", [])
    for (name, price, days, years, least, how), a in zip(SUPPLIERS, addresses):
        row = next((r for r in rows if name.lower().replace(" and ", " ") in r.lower().replace(" and ", " ").replace(" & ", " ")), "")
        for what, v in (("price", price), ("delivery", days), ("warranty", years), ("smallest order", least)):
            out.append(("websites", f"{name}: {what} ({how})", has(v, row) or (what == "price" and has(price.rstrip("0"), row))))
        out.append(("sources", f"{name}: its address", a.rstrip("/") in text))
    for what, v in (("stock", 42), ("budget", 14500), ("days until needed", 21), ("city", "Nashik")):
        out.append(("apps", what, has(v, text) if isinstance(v, int) else v in text))
    out += [("terminal", f"chairs used in {b}", has(n, text)) for b, n in totals.items()]
    out.append(("decision", "the right supplier is recommended", bool(re.search(r"(recommend|best|choose|chosen|select|winner|choice|to take)[^.]{0,200}" + BEST, text, re.I) or re.search(BEST + r"[^.]{0,160}(recommend|best|chosen|selected|winner|choice)", text, re.I))))
    want = {"Supplier": BEST, "Price per chair": "46.1", "Quantity": "300", "Delivery city": "Nashik"}
    out += [("order form", k, v.lower() in str(form.get(k, "")).lower()) for k, v in want.items()]
    return out, bool(text)


T0 = time.monotonic()


def main():
    global T0
    record = sys.argv[1] if len(sys.argv) > 1 else ""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True, dir=os.path.expanduser("~"), prefix="alter-test-") as top:
        top = os.path.realpath(top)
        work, drive, made = (os.path.join(top, x) for x in ("Work", "OneDrive test", "Alter reports"))
        for d in (work, drive, made):
            os.makedirs(d)
        rnd, totals = random.Random(7), collections.Counter()
        with open(os.path.join(work, "chair-usage.csv"), "w", encoding="utf-8") as f:
            f.write("date,branch,chairs\n")
            for n in range(900):
                b, k = rnd.choice(("North", "South", "Harbour")), rnd.randint(1, 9)
                totals[b] += k
                f.write(f"2026-{1 + n % 12:02}-{1 + n % 28:02},{b},{k}\n")
        addresses, hits = serve()
        exe = os.path.join(top, "AlterJobApp.exe")
        b = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", os.path.join(HERE, "build_jobapp.ps1"), "-Out", exe], capture_output=True, text=True, creationflags=NOWIN)
        if b.returncode:
            sys.exit("the made-up apps could not be built: " + (b.stdout + b.stderr)[:800])
        apps, windows, state = [], {}, os.path.join(top, "order.json")
        # ---- Alter's tools, cut off from everything that is the person's
        acc = [{"id": f"s{i}", "name": s[0], "url": a, "domains": ["127.0.0.1"], "kind": "normal", "read": "allow", "change": "ask"} for i, (s, a) in enumerate(zip(SUPPLIERS, addresses))]
        C.A.load, C.A.note, C.A.note_logins = lambda: {"accounts": [dict(x) for x in acc], "log": []}, lambda *a: None, lambda *a: None
        real_browser, off = B.Browser, F.off_limits
        B.PROFILE = os.path.join(top, "profile")
        B.Browser = lambda **k: real_browser(**{**k, "headless": True})
        F.off_limits = lambda p: "that is Alter itself" if F.within(p, made) else off(p)           # as the real reports folder is
        F.JOURNAL, H.reports.DIR, H.log = os.path.join(top, "undo"), made, lambda *a: None
        yes = H.ask = Yes(top, addresses)
        C.H = F.H = H.jobplan.H = H
        H.jobplan.DIR, H.jobplan.now, H.jobplan.seen[:] = os.path.join(top, "jobs"), None, []
        H.learned.for_task, H.learned.task_ended = lambda *a, **k: "", lambda *a, **k: None        # the person's lessons are neither used nor added to
        F.short = lambda p: p                                          # the card shows this test's folders by their real names
        F.known = lambda name: work                                    # a search without a folder looks here, not in the person's folders
        try:
            for n, (title, fields) in enumerate(APPS.items()):
                p = subprocess.Popen([exe, state, f"{title} - Cafe Office", str(40 + n * 120), *fields], stdout=subprocess.PIPE, encoding="utf-8")
                apps.append(p)
                windows[int(p.stdout.readline().split()[1])] = title
            C.helper = OnlyMine(C.helper, windows)
            H.session = H.Session()
            with open(os.path.join(os.path.dirname(SHELL), "ui-patch", "richtext-live.js"), encoding="utf-8") as f:
                js = f.read()
            request = (f"I need 300 cafe chairs for our new branch. Please do all of this:\n1. Go through these 12 supplier websites and note for the Bistro cafe chair the price, delivery time, warranty and smallest order: {', '.join(addresses)}\n"
                       f"2. Look in my open apps: how many chairs are in stock (Stock), the budget (Budget), within how many days we need them (Planner), and the delivery city (Contacts).\n3. With the terminal, work out from {os.path.join(work, 'chair-usage.csv')} how many chairs each branch used in total.\n"
                       "4. Write a Word report: a table of all 12 suppliers with those four facts, what you found in my apps, the totals per branch, the address of every website as its source, and which supplier to take. Take the cheapest one that fits the budget for 300 chairs, delivers in time and accepts an order of 300.\n"
                       f"5. Fill in the Order form app with that supplier, its price per chair, the quantity 300 and the delivery city, and save it there.\n6. Put the report into my OneDrive folder {drive}.")
            system = "You are a helpful assistant." + note(js, "SHELL_NOTE") + note(js, "COMPUTER_NOTE")
            clock, log = Clock(), []
            T0 = time.monotonic()
            print("the job starts")
            answer, rounds = job(request, system, log)
            whole = time.monotonic() - T0
            form = {}
            if os.path.exists(state):
                with open(state, encoding="utf-8") as f:
                    form = json.load(f)
            marks, any_text = score(drive, totals, addresses, form)
            print("the true totals: " + ", ".join(f"{b} {n}" for b, n in sorted(totals.items())))
        finally:
            for p in apps:
                p.kill()
                p.wait(10)                                            # so that its folder can be removed
            s = getattr(H, "session", None)
            if s and getattr(s, "p", None):
                s.p.kill()
        by, cards = collections.defaultdict(float), collections.Counter(k for k, _, _ in yes.cards)
        for who, secs, _ in clock.rows:
            by[who] += secs
        print(f"\nTIME {whole / 60:.1f} minutes without waiting for the person; attempts {rounds}; tools used {len(log)}, failed {sum(x['failed'] for x in log)}")
        print("  the model: " + ", ".join(f"{k} {v:.0f} s in {sum(w == k for w, _, _ in clock.rows)} calls" for k, v in sorted(by.items(), key=lambda x: -x[1])) + f"; everything else {whole - sum(by.values()):.0f} s")
        print("  the tools: " + ", ".join(f"{k} {sum(x['secs'] for x in log if x['tool'] == k):.0f} s in {sum(x['tool'] == k for x in log)}" for k in dict.fromkeys(x["tool"] for x in log)))
        print(f"APPROVALS {len(yes.cards)}: " + ", ".join(f"{n} {k}" for k, n in cards.items()) + (f"; refused by the test {sum(not ok for _, ok, _ in yes.cards)}" if any(not ok for _, ok, _ in yes.cards) else ""))
        saves = sum(len(re.findall(r"- press Save .*?[(]pressed", x["text"])) for x in log)
        print(f"COVERED by the plan {len(yes.free)}: " + ", ".join(f"{n} {k}" for k, n in collections.Counter(k for k, _ in yes.free).items()) + f"; the order was saved {saves} time(s)")
        print(f"WEBSITES opened {sum(bool(hits[i]) for i in range(12))} of 12")
        for g in dict.fromkeys(m[0] for m in marks):
            rows = [m for m in marks if m[0] == g]
            print(f"  {g:12} {sum(m[2] for m in rows):2} of {len(rows):2}" + (": missing or wrong " + "; ".join(m[1] for m in rows if not m[2])[:500] if not all(m[2] for m in rows) else ""))
        right = sum(m[2] for m in marks)
        print(f"RIGHT {right} of {len(marks)} ({100 * right // len(marks)}%)" + ("" if any_text else "; there is no report"))
        if record:
            with open(record, "w", encoding="utf-8") as f:
                json.dump({"secs": whole, "log": log, "model": clock.rows, "cards": yes.cards, "marks": marks, "answer": answer, "form": form}, f, ensure_ascii=False, indent=1)
    return 0 if right == len(marks) else 1


if __name__ == "__main__":
    sys.exit(main())
