"""workfolder.py - the folder Chat works in, as Claude Code has its project folder.

Picked by the person next to the message box (only the page can set it). Then: the terminal moves there before its next command, find_files
looks there when no folder is named, a relative path in change_files or show_page means a path inside it, the folder's notes file
(STRATA.md, ALTER.md, CLAUDE.md or AGENTS.md) goes into the chat's instructions, and a file change outside it says so on its card.
One folder for all chats and devices, kept in <Alter>\\work-folder.json, which is private (not in the repository).
"""
import json
import os
import string
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILE = os.path.join(ROOT, "work-folder.json")
NOTES = ("STRATA.md", "ALTER.md", "CLAUDE.md", "AGENTS.md", ".github/copilot-instructions.md")
NOTES_MAX, RECENT, LIST_MAX = 8000, 8, 400
lock = threading.Lock()
H = None


def init(host):
    global H
    H = host


def _load():
    try:
        with open(FILE, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(d):
    with lock:
        tmp = FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)
        os.replace(tmp, FILE)


def get():
    """The working folder, or None (none chosen, or it is gone)."""
    p = _load().get("path")
    return p if isinstance(p, str) and os.path.isdir(p) else None


def inside(p, top=None):
    top = top or get()
    if not top or not p:
        return False
    p, top = os.path.normcase(os.path.realpath(p)), os.path.normcase(os.path.realpath(top)).rstrip("\\")
    return p == top or p.startswith(top + "\\")


def resolve(path):
    """A path the model gave: a relative one is inside the working folder."""
    t = os.path.expandvars(str(path or "").strip().strip('"'))
    top = get()
    if t and top and not os.path.isabs(t) and not t.startswith(("~", "\\")):
        return os.path.realpath(os.path.join(top, t))
    return t


def refuse(p):
    """Why this cannot be the working folder, or None."""
    if not os.path.isabs(p) or not os.path.isdir(p):
        return "that folder does not exist on this PC"
    if os.path.dirname(p.rstrip("\\")) == p.rstrip("\\") or len(p.rstrip("\\")) <= 2:
        return "a whole drive is too wide; pick a folder on it"
    for k in ("SystemRoot", "ProgramFiles", "ProgramFiles(x86)", "ProgramW6432", "ProgramData"):
        e = os.environ.get(k)
        if e and inside(p, e):
            return "that folder belongs to Windows or to programs"
    if inside(p, os.path.join(os.path.expanduser("~"), "AppData")):
        return "that folder belongs to programs (AppData)"
    return None


def notes(top=None):
    """(file name, text) of the folder's notes for the assistant, or (None, "")."""
    top = top or get()
    if not top:
        return None, ""
    for n in NOTES:
        f = os.path.join(top, n)
        if os.path.isfile(f):
            try:
                with open(f, encoding="utf-8", errors="replace") as fh:
                    t = fh.read(NOTES_MAX + 1)
            except OSError:
                continue
            return n, t[:NOTES_MAX] + ("\n[... the rest of the file was left out]" if len(t) > NOTES_MAX else "")
    return None, ""


def state():
    d, top = _load(), get()
    name, text = notes(top)
    return {"path": top, "name": os.path.basename(top.rstrip("\\")) if top else None, "notes_file": name, "notes": text,
            "recent": [r for r in d.get("recent", []) if isinstance(r, str) and os.path.isdir(r) and r != top][:RECENT]}


def set_path(p):
    """-> (state, error)"""
    d = _load()
    if p:
        p = os.path.realpath(os.path.expandvars(str(p).strip().strip('"')))
        if why := refuse(p):
            return None, why
    old = d.get("path")
    recent = [r for r in [old] + d.get("recent", []) if isinstance(r, str) and r and r != p]
    d.update(path=p or None, since=time.time() if p else None, recent=list(dict.fromkeys(recent))[:RECENT])
    _save(d)
    if H:
        if getattr(H, "session", None):
            H.session.go_to = p or os.path.expanduser("~")            # the terminal moves there (or home) before its next command
        H.log(f"working folder {'set by a click in the page' if p else 'cleared by a click in the page'}")
    return state(), None


def listing(p):
    """The subfolders of p (or the drives and your own folder), for the picker on the page; names only."""
    if not p:
        drives = [f"{c}:\\" for c in string.ascii_uppercase if os.path.isdir(f"{c}:\\")]
        return {"path": None, "parent": None, "folders": [{"name": "Your folder", "path": os.path.expanduser("~")}] + [{"name": d, "path": d} for d in drives]}
    p = os.path.realpath(p)
    if not os.path.isdir(p):
        return {"error": "that folder does not exist"}
    out = []
    try:
        with os.scandir(p) as it:
            for e in it:
                try:
                    if e.is_dir() and not e.name.startswith((".", "$")) and e.name.lower() not in ("node_modules", "system volume information", "__pycache__"):
                        out.append({"name": e.name, "path": e.path})
                except OSError:
                    pass
    except OSError as ex:
        return {"error": f"cannot open that folder: {ex.strerror or ex}"}
    out.sort(key=lambda x: x["name"].casefold())
    parent = os.path.dirname(p.rstrip("\\"))
    return {"path": p, "parent": parent if parent and parent != p.rstrip("\\") else "", "folders": out[:LIST_MAX], "more": max(0, len(out) - LIST_MAX), "can_use": refuse(p) is None}


def handle(method, path, q, body):
    p = path[len("/workfolder"):]
    if method == "GET" and p == "/state":
        return 200, state()
    if method == "GET" and p == "/list":
        d = listing(q("path"))
        return (400 if "error" in d else 200), d
    if method == "POST" and p == "/set":
        v = body.get("path")
        if v is not None and not isinstance(v, str):
            return 400, {"error": "path must be a folder or null"}
        s, err = set_path(v)
        return (400, {"error": err}) if err else (200, s)
    return 404, {"error": "not found"}
