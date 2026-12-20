"""computer.py - the Computer panel's backend (/computer/*, served by terminal_host.py): one desktop task at a time.

The person writes a goal and picks an open window, or lets the model choose; the local model works the controls of the windows it
may use (desktop\\desktop.py). Opening an app, the first use of another window and every
change goes through the same approval card as a terminal command (terminal_host.ask), one card for changes that belong
together, and Stop ends the task at once, also while a card is waiting or between two steps. The running task lives in memory, so this module is never hot-reloaded.
"""
import json
import threading
import time
import urllib.error
import uuid

from desktop import desktop as D

H = None                                   # terminal_host, set by init()
helper = D.Helper()
lock = threading.Lock()
task, history = None, []                   # the running or last task; earlier ones, newest first (this run of the host)


def init(host):
    global H
    H = host


def wording(x):
    """One line of the approval card: exactly what will happen, to which control. The text itself is shown separately."""
    c, one = x["control"], lambda t: " ".join(str(t).split())                    # app text must not look like another line
    name, now = f'"{one(c["name"])}"' if c["name"] else "(unnamed)", one(c["value"] or "")
    if x["action"] == "open_app":
        return f"Open the app {name}"
    if x["action"] == "use":
        return f"Read and use the open window {name} ({x['text']})"
    if x["action"] == "set_text":
        return f"Type into {name}" + (f", replacing the {c.get('length') or len(now)} characters in it" if now else "")
    if x["action"] == "set_number":
        return f"Set {name} to {x['text']} (now {now})"
    if x["action"] == "choose":
        return f'Choose "{one(x["text"])}" in {name}' + (f" (now {now})" if now else "")
    return f"{x['action'].capitalize()} {name} ({c['role']}{', now ' + now if now else ''})"


def card(steps):
    """-> (the card as structured steps, the same as plain text)"""
    rows = [{"what": wording(x), "text": x["text"] if x["action"] == "set_text" else None, "warn": x["warn"]} for x in steps]
    flat = []
    for n, r in enumerate(rows, 1):
        flat.append((f"{n}. " if len(rows) > 1 else "") + r["what"] + (f" - {r['warn']}" if r["warn"] else ""))
        if r["text"] is not None:
            flat += ["   | " + t for t in (r["text"].splitlines() or ["(empty)"])]
    return rows, "\n".join(flat)


def start(body):
    global task
    goal = str(body.get("goal") or "").strip()[:2000]
    if not goal:
        return 400, {"error": "say what should be done"}
    win = {"hwnd": None, "app": "", "title": ""}                 # no window picked: the model asks for the ones it needs
    if body.get("hwnd"):
        win = next((w for w in helper.ask("windows", timeout=60)["windows"] if w["hwnd"] == body["hwnd"]), None)
        if not win or win["blocked"]:
            return 400, {"error": "that window is closed, or Alter may not use it"}
    with lock:
        if task and task["running"]:
            return 409, {"error": "a task is already running; stop it first"}
        if task:
            history.insert(0, {k: task[k] for k in ("goal", "app", "done", "verified", "summary", "why", "parts", "secs", "steps")})
            del history[20:]
        task = {"id": uuid.uuid4().hex[:8], "goal": goal, "app": win["app"], "title": win["title"], "running": True, "steps": [],
                "done": None, "verified": None, "summary": "", "why": "", "parts": [], "secs": 0, "call": None, "started": time.time(),
                "stop": threading.Event()}
        threading.Thread(target=_run, args=(task, win["hwnd"]), daemon=True).start()
    return 200, status()


def _run(t, hwnd):
    def confirm(app, steps, why):
        t["call"] = uuid.uuid4().hex
        rows, flat = card(steps)
        # the key is new every time, so a step declined in an earlier task is asked again instead of being declined from memory
        decision, _ = H.ask(flat, why, False, t["call"],
                            extra={"kind": "desktop", "cwd": f"{app} - task {t['id']}", "goal": t["goal"], "steps": rows, "app": app}, key=f"{t['id']} {uuid.uuid4().hex}")
        t["call"] = None
        return decision == "allow"
    try:
        r = D.run_task(helper, hwnd, t["goal"], confirm, t["stop"], t["steps"].append)
    except D.DesktopError as e:
        r = {"done": False, "verified": False, "summary": str(e), "why": ""}
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        r = {"done": False, "verified": False, "summary": f"the local model did not answer ({e}); is one loaded?", "why": ""}
    except Exception as e:      # noqa: BLE001 - the panel must never be left on "running"
        H.log(f"computer task {t['id']}: {e!r}")
        r = {"done": False, "verified": False, "summary": f"the task failed: {e}", "why": ""}
    t.update(done=r["done"], verified=r["verified"], summary=r["summary"], why=r["why"], parts=r.get("parts", []), secs=round(time.time() - t["started"], 1), running=False)
    H.log(f"computer task {t['id']} in {t['app'] or 'apps of its choice'}: done={t['done']} verified={t['verified']} steps={len(t['steps'])}")


def stop():
    t = task
    if t and t["running"]:
        t["stop"].set()
        with H.lock:                                          # a card that is waiting goes away: the step does not happen
            item = H.pending.get(H.by_call.get(t["call"]))
            if item and item["decision"] is None:
                item["decision"] = "cancel"
                item["event"].set()
    return 200, status()


def status():
    t = task
    return {"task": None if not t else {k: v for k, v in t.items() if k not in ("stop", "call")}, "history": history}


def handle(method, path, q, body):
    p = path[len("/computer"):]
    try:
        if method == "GET" and p == "/windows":
            wins = helper.ask("windows", timeout=60)["windows"]
            return 200, {"windows": [w for w in wins if not w["blocked"]], "blocked": sorted({w["app"] for w in wins if w["blocked"]})}
        if method == "GET" and p == "/status":
            return 200, status()
        if method == "POST" and p == "/start":
            return start(body)
        if method == "POST" and p == "/stop":
            return stop()
    except D.DesktopError as e:
        return 502, {"error": str(e)}
    return 404, {"error": "not found"}
