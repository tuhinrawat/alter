"""jobplan.py - the plan of a longer job: its steps, what one yes covers, and the facts its final steps rest on (tool job_plan, Chat only).

One yes    covers only what stands on the card: reading the exact addresses, the exact open windows and the files of the folders named there, and
           saving new copies in those folders. Filling in, sending, buying, deleting and everything else asks as before. It ends with the
           request it was given for, when the person takes it back or stops the reply, after two hours, and when the host restarts.
Final      a step that orders, fills in, sends or publishes names the facts it uses. Until each of them is recorded, it is not even asked about.
Facts      count only when they stand in what a tool really returned, or in the person's own words; the model's word is not enough.
Kept in    <Alter>\\jobs (private, not in the repository), so that an interrupted job can go on. A final step that was under way then is
           never simply repeated.
"""
import base64
import json
import os
import re
import subprocess
import time
import uuid
from urllib.parse import urlsplit

import files
import metrics
import outbound

HERE = os.path.dirname(os.path.abspath(__file__))
DIR = os.path.join(os.path.dirname(HERE), "jobs")                    # not in the repository (allow-list)
LASTS, KEEP, MOST_SEEN = 2 * 3600, 40, 60
H, now, seen = None, None, []                                        # the host; the plan of the request at work; what tools returned, newest last
ECHO = {"job_plan", "compare_options"}                               # they repeat what the model gave them, so they prove nothing
S = {"type": "string"}
TOOL = {
    "name": "job_plan",
    "description": "The plan of a longer job. Call it first, with do: start, when a request needs several kinds of work (websites, apps, commands, files) or ends in an order, a form or a message. The person sees the plan on one card; their yes then covers reading the websites, windows and folders you name there and "
                   "saving new copies in those folders, so these do not ask again. Then do the steps with the usual tools. Before a final step record the facts it uses with do: facts; until then it is held back. do: resume takes up an interrupted job.",
    "inputSchema": {"type": "object", "properties": {
        "do": {**S, "enum": ["start", "facts", "show", "resume"]}, "goal": {**S, "description": "start: the job in one sentence"},
        "steps": {"type": "array", "maxItems": 20, "description": "start: the steps in order, short", "items": {"type": "object", "properties": {
            "what": S,
            "final": {"type": "boolean", "description": "true only for a step that orders, fills in and saves a form, sends, books or publishes; not for writing a report or copying a file"}, "app": {**S, "description": "final: the app or website it happens in"},
            "uses": {"type": "array", "items": S, "description": "final: names of the facts it needs, such as supplier, price, city"}}, "required": ["what"]}},
        "websites": {"type": "array", "items": S, "description": "start: full addresses that will be read"}, "windows": {"type": "array", "items": S, "description": "start: open apps that will be read or used, by name"},
        "folders": {"type": "array", "items": S, "description": "start: full paths of folders whose files are read or where copies are saved"},
        "facts": {"type": "array", "description": "facts: only those named in uses", "items": {"type": "object", "properties": {"name": S, "value": {**S, "description": "only the value itself, such as a name or a number with its unit, copied exactly from a tool's result or the person's message"}, "unproven": {"type": "boolean", "description": "true if it stands in neither; the person is told"}}, "required": ["name", "value"]}},
        "done": {"type": "array", "items": {"type": "integer"}, "description": "facts: the steps that are done, by their number in the plan"}}, "required": ["do"]}}


class PlanError(Exception):
    pass


def init(host):
    global H
    H = host


def flat(t):
    return " ".join(str(t).split()).casefold()


def words(t):
    return set(re.findall(r"\w+", flat(t)))


def person():
    return H.computer.said["text"]


# ------------------------------------------------------------------ what tools returned
def saw(tool, text, failed=False):
    """Called by the host with the result of every tool of Alter's that the chat used."""
    if not failed and tool not in ECHO and text:
        seen.append({"tool": tool, "text": str(text)[:80000], "at": time.time()})
        del seen[:-MOST_SEEN]


def proof(value):
    """Where a value stands: the tool that returned it, or the person's own words. Else None"""
    from desktop.gather import stands
    if stands(value, person()):
        return "your message"
    for r in reversed(seen):
        if time.time() - r["at"] < LASTS and stands(value, r["text"]):
            return {"use_browser": "a website", "use_apps": "an app", "computer_result": "a website or app", "run_command": "a command's output", "read_long": "a file"}.get(r["tool"], r["tool"])
    return None


# ------------------------------------------------------------------ what the yes covers
def live():
    return bool(now and now["yes"] and time.time() < now["yes"]["until"] and person() == now["words"])


def covers(command, background=False, extra=None, sess=None):
    """Whether the person's yes to the plan already covers this card. `grant` in extra says in a structured way what the card is about; a text
    is never read for that."""
    extra = extra or {}
    if not live() or extra.get("session") or (extra.get("stopped") and extra["stopped"].is_set()):
        return False
    yes, (kind, what) = now["yes"], extra.get("grant") or ("", None)
    if "kind" not in extra:
        return sess is None and not background and reads_only(command, yes["folders"])
    if extra.get("by") != "chat":
        return False
    if kind == "windows":
        return bool(what) and all([t, a] in yes["windows"] for t, a in what)
    if kind == "read":
        return inside(what, yes["folders"])
    if kind == "copies":
        own = H.reports.DIR
        return bool(what) and all(o["op"] in ("copy", "folder") and inside(o["to"], yes["folders"]) and (o["op"] == "folder" or inside(o["from"], [*yes["folders"], own])) for o in what)
    return False


def inside(p, folders):
    p = os.path.realpath(p)
    return any(files.within(p, f) for f in folders)


def reads_only(command, folders):
    """Whether a PowerShell command does nothing but read files of these folders and work with what it read. It is taken apart by PowerShell's own
    parser and never run for this; whatever is not known to be harmless counts as no."""
    if not folders or len(command) > 6000:
        return False
    try:
        r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", os.path.join(HERE, "reads_only.ps1")],
                           input=base64.b64encode(command.encode("utf-16-le")).decode(), capture_output=True, text=True, timeout=20, creationflags=subprocess.CREATE_NO_WINDOW)
        d = json.loads(r.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return False
    paths = d.get("paths") or []
    return d.get("ok") is True and all(re.match(r"[A-Za-z]:[\\/]", p) and ":" not in p[2:] and inside(re.split(r"[*?\[]", p)[0], folders) for p in paths)


def addresses():
    """The addresses on the approved card, for the browser task: they are the person's as if typed."""
    return list(now["yes"]["websites"]) if live() else []


def take_back():
    if now and now["yes"]:
        now["yes"] = None
        save()


# ------------------------------------------------------------------ final steps
def final_for(text):
    """The open final step that happens in this app, window or website, or that this task speaks of."""
    if not now or person() != now["words"]:
        return None
    return next((s for s in now["steps"] if s["final"] and s["state"] != "done" and words(s["app"]) <= words(text)), None)


def names_final(text):
    """Whether a task speaks of the app of an open final step by its name."""
    s = final_for(text)
    return bool(s and flat(s["app"]) in flat(text))


def held(text):
    """Why a final step may not begin yet, or None."""
    s = final_for(text)
    if not s:
        return None
    facts = {flat(k) for k in now["facts"]}
    missing = [u for u in s["uses"] if flat(u) not in facts]
    if not missing:
        return None
    return (f"step {s['n']} of the plan ({s['what']}) is held back. Not recorded yet: {', '.join(missing)}. "
            + "Record them with job_plan, do: facts, as soon as they are known, then do this step.")


def about(text):
    """For the card of a final step. -> (the fact a typed text matches and where it comes from) or None"""
    number = re.compile(r"\d+(?:[.,]\d+)*")
    for k, f in (now or {}).get("facts", {}).items():
        a, b = flat(text), flat(f["value"])
        if a == b or (re.search(r"\d", a) and number.findall(a) == number.findall(b) and len(number.findall(a)) == 1 and (number.fullmatch(a) or number.fullmatch(b) or words(a) == words(b))):
            return k, f["from"]
    return None


def mark(text, state):
    """doing: the person has allowed it and it begins now. done: it was carried out and checked."""
    if s := final_for(text):
        s["state"] = state
        save()


# ------------------------------------------------------------------ keeping it
def save():
    os.makedirs(DIR, exist_ok=True)
    p = os.path.join(DIR, now["id"] + ".json")
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        json.dump({**now, "yes": None}, f, ensure_ascii=False)        # a yes is never kept
    os.replace(p + ".tmp", p)
    for old in sorted(x for x in os.listdir(DIR) if x.endswith(".json"))[:-KEEP]:
        os.remove(os.path.join(DIR, old))


def latest():
    try:
        name = max(x for x in os.listdir(DIR) if re.fullmatch(r"[0-9a-f-]+\.json", x))
        with open(os.path.join(DIR, name), encoding="utf-8") as f:
            d = json.load(f)
        return d if time.time() - d["at"] < 48 * 3600 and any(s["state"] != "done" for s in d["steps"]) else None
    except (OSError, ValueError, KeyError):
        return None


# ------------------------------------------------------------------ the tool
def steps_of(raw):
    out, wrong = [], []                                               # every problem at once, so that one correction is enough
    if not isinstance(raw, list) or not 2 <= len(raw) <= 20:
        raise PlanError("give 2 to 20 steps")
    for n, s in enumerate(raw, 1):
        if not isinstance(s, dict) or not str(s.get("what") or "").strip():
            wrong.append(f"step {n} needs what")
            continue
        uses = [" ".join(str(u).split())[:60] for u in s.get("uses") or []] if isinstance(s.get("uses"), list) else []
        if s.get("final") and (not words(s.get("app") or "") or not uses):
            wrong.append(f"step {n} is final, so it needs app, the app or website it happens in, and uses, the names of its facts, such as [\"supplier\", \"price\"]; if it only writes a report or copies a file, leave final out")
        out.append({"n": n, "what": " ".join(str(s["what"]).split())[:200], "final": bool(s.get("final")), "app": str(s.get("app") or "")[:80] if s.get("final") else "", "uses": uses if s.get("final") else [], "state": "open"})
    if wrong:
        raise PlanError("; ".join(wrong))
    return out


def scope(args):
    """What the yes is to cover, made exact. -> ({websites, windows, folders}, [what could not be taken in])"""
    sites, wins, tops, left = [], [], [], []
    for u in (args.get("websites") or [])[:40]:
        u = str(u).strip()
        try:
            p = urlsplit(u)
            ok = p.scheme in ("http", "https") and p.hostname and not p.username and not p.password and not re.search(r"\s", u)
        except ValueError:
            ok = False
        (sites if ok else left).append(u if ok else f"{u[:80]} (not a full address)")
    names = [str(x).strip() for x in (args.get("windows") or [])[:12] if words(x)]
    open_ = [w for w in H.computer.helper.ask("windows", timeout=60)["windows"] if not w["blocked"]] if names else []
    for name in names:
        hit = [w for w in open_ if words(name) <= words(f"{w['title']} {w['app']}")]
        if len(hit) == 1:
            wins.append([hit[0]["title"], hit[0]["app"]])
        else:
            left.append(f"{name} ({'not open' if not hit else 'more than one window fits'}, so it will ask)")
    for f in (args.get("folders") or [])[:8]:
        try:
            p = files.place(f, must=False)
            if os.path.isfile(p):
                p = os.path.dirname(p)
            if not os.path.isdir(p) or os.path.dirname(p) == p or files.within(files.HOME, p):
                raise files.FileError(f"{f}: not a folder, or far too large a part of the PC")
            tops.append(p)
        except files.FileError as e:
            left.append(f"{e} (so it will ask)")
    return {"websites": list(dict.fromkeys(sites)), "windows": [w for n, w in enumerate(wins) if w not in wins[:n]], "folders": list(dict.fromkeys(tops))}, left


def line(s):
    mark_ = {"done": "done", "doing": "begun, not known whether it was finished", "open": ""}[s["state"]]
    return f"{s['n']}. {s['what']}" + (" - asks you first" if s["final"] else "") + (f" [{mark_}]" if mark_ else "")


def shown():
    facts = "".join(f"\n- {k}: {f['value']} ({f['from']})" for k, f in now["facts"].items())
    return "PLAN: " + now["goal"] + "\n" + "\n".join(line(s) for s in now["steps"]) + (f"\nFACTS:{facts}" if facts else "")


def ask(plan, what, left, call_id, again=False):
    """The one card. -> the yes, or raises PlanError"""
    rows = [{"what": ("Go on with this plan" if again else "The plan") + f": {plan['goal']}", "text": "\n".join(line(s) for s in plan["steps"]), "warn": ""}]
    for head, items in ((f"Read these {len(what['websites'])} web addresses", what["websites"]), (f"Read and use these {len(what['windows'])} open windows; filling anything in still asks", [f"{t} ({a})" for t, a in what["windows"]]),
                        (f"Read the files in these {len(what['folders'])} folders and save new copies there; nothing is overwritten", [files.short(f) for f in what["folders"]])):
        if items:
            rows.append({"what": head, "text": "\n".join(items), "warn": ""})
    rows.append({"what": "Still asks you every time: filling in, ordering, sending, deleting, paying, and anything not listed here", "text": "\n".join(left) or None, "warn": ""})
    text = "\n".join(r["what"] + "\n" + "\n".join("   | " + t for t in (r["text"] or "").splitlines()) for r in rows)
    d, _ = H.ask(text, "one yes for the routine steps of this job; it ends with this request", False, call_id, extra={"kind": "desktop", "cwd": "Job plan", "goal": plan["goal"], "steps": rows, "app": "Job plan", "by": "chat"}, key=uuid.uuid4().hex)
    if d != "allow":
        raise PlanError("the person declined the plan. Nothing was started. Ask them what should be different" if d == "deny" else "nobody approved the plan in time, or the reply was stopped")
    return {**what, "until": time.time() + LASTS}


def tool(args, by="chat", call_id=None):
    """-> (text for the model, failed)"""
    global now
    try:
        do = args.get("do")
        if do == "start":
            steps, (what, left) = steps_of(args.get("steps")), scope(args)
            goal = " ".join(str(args.get("goal") or "").split())[:300]
            if not goal:
                raise PlanError("give the goal in one sentence")
            plan = {"id": time.strftime("%Y%m%d-%H%M%S-") + f"{time.time_ns() // 1000000 % 1000:03d}" + uuid.uuid4().hex[:4], "at": time.time(), "goal": goal, "words": person(), "steps": steps, "facts": {}, "scope": {k: args.get(k) or [] for k in ("websites", "windows", "folders")}}
            try:
                yes = ask(plan, what, left, call_id)
            finally:
                metrics.event(metrics.current("chat"), "plan", "start", ok="yes" in locals(), steps=len(steps), websites=len(what["websites"]), windows=len(what["windows"]), folders=len(what["folders"]))
            now = {**plan, "yes": yes}
        elif do == "resume":
            plan = latest()
            if not plan:
                raise PlanError("there is no unfinished job of the last two days")
            what, left = scope(plan["scope"])
            plan["words"] = person()
            yes = ask(plan, what, left, call_id, again=True)
            now = {**plan, "yes": yes}
            if plan["facts"]:
                outbound.remember("\n".join(str(f["value"]) for f in plan["facts"].values()))
        elif not now or person() != now["words"]:
            raise PlanError("there is no plan for this request; start one, or go on without")
        elif do == "facts":
            bad, extra, used = [], [], {flat(u) for s in now["steps"] for u in s["uses"]}
            for f in args.get("facts") or []:
                name, value = (" ".join(str((f if isinstance(f, dict) else {}).get(k) or "").split())[:200] for k in ("name", "value"))
                if not name or not value:
                    bad.append("a fact needs name and value")
                    continue
                if flat(name) not in used:                            # only what a final step rests on is kept, so nothing else has to be proven
                    extra.append(name)
                    continue
                at = proof(value)
                if at or f.get("unproven") is True:
                    now["facts"][name] = {"value": value, "from": at or "NOT PROVEN"}
                else:
                    bad.append(f"{name}: {value!r} does not stand like that in any result of your tools or in the person's message; copy it exactly, or set unproven: true, and the person is told")
            for n in args.get("done") or []:
                s = now["steps"][n - 1] if isinstance(n, int) and 0 < n <= len(now["steps"]) else None
                if s and not s["final"]:
                    s["state"] = "done"
                elif s and s["state"] != "done":
                    extra.append(f"step {n}, which counts as done by itself once it was carried out and checked")
            save()
            metrics.event(metrics.current("chat"), "plan", "facts", ok=not bad, refused=len(bad))
            if bad:
                return "error: " + "; ".join(bad) + "\n" + shown(), True
            return "Recorded." + (f" Not needed here: {', '.join(extra)}." if extra else "") + "\n" + shown(), False
        elif do != "show":
            raise PlanError("do is start, facts, show or resume")
        save()
        unsure = [s for s in now["steps"] if s["state"] == "doing"]
        return (("PLAN APPROVED. Reading what it names and saving copies there no longer asks.\n" if do in ("start", "resume") else "") + shown()
                + ("\nIt is not known whether step " + ", ".join(str(s["n"]) for s in unsure) + " was finished: look in the app before anything else, and never repeat it without asking the person." if unsure else "")), False
    except PlanError as e:
        return f"error: {e}.", True
    except files.FileError as e:
        return f"error: {e}.", True


# ------------------------------------------------------------------ the page
def handle(method, path, q, body):
    p = path[len("/plan"):]
    if method == "POST" and p == "/takeback":
        take_back()
    elif not (method == "GET" and p == "/status"):
        return 404, {"error": "not found"}
    if not now or person() != now["words"]:
        return 200, {"plan": None}
    return 200, {"plan": {"id": now["id"], "goal": now["goal"], "steps": [{**s, "held": bool(s["final"] and s["state"] == "open" and held(s["app"]))} for s in now["steps"]],
                          "facts": [{"name": k, **v} for k, v in now["facts"].items()], "covers": {k: len(now["yes"][k]) for k in ("websites", "windows", "folders")} if live() else None}}
