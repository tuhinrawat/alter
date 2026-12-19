"""chats.py - Strata's saved chats kept on this PC, so every device (desktop, phone, laptop) sees the same chats.

Stock Strata keeps chats only in each browser (IndexedDB). The page add-on richtext-sync.js mirrors them here:
<Alter>\\chats\\<id>.json, one file per chat, plus index.json (id, title, time, size, deleted) for quick listing.
Last writer wins by the chat's `time`; a deleted chat leaves a small tombstone so other devices delete it too.
Served by terminal_host.py under /chats/ (page origin only; over Alter Remote, only your Tailscale login).
"""
import json
import os
import re
import threading
import time

import os as _os, sys as _sys  # noqa: E401
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))
import alter_paths as AP  # noqa: E402  where Alter and Strata live (alter.json)
ROOT = AP.CHATS
INDEX = os.path.join(ROOT, "index.json")
ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
lock = threading.Lock()


def _load_index():
    try:
        return json.load(open(INDEX, encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_index(ix):
    os.makedirs(ROOT, exist_ok=True)
    tmp = INDEX + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(ix, f)
    os.replace(tmp, INDEX)


def _title(chat):
    t = (chat.get("title") or "").strip()
    if t:
        return t[:120]
    for m in chat.get("messages") or []:
        if m.get("role") == "user":
            c = m.get("text") or m.get("content")
            if isinstance(c, list):
                c = " ".join(x.get("text", "") for x in c if isinstance(x, dict))
            return str(c or "").strip().replace("\n", " ")[:120]
    return ""


def put(chat):
    cid = str(chat.get("id") or "")
    if not ID_RE.match(cid):
        return 400, {"error": "bad chat id"}
    t = float(chat.get("time") or 0)
    with lock:
        ix = _load_index()
        have = ix.get(cid)
        if have and have.get("time", 0) > t:
            return 200, {"ok": False, "stale": True, "time": have["time"]}     # a newer copy is already here
        data = json.dumps(chat, ensure_ascii=False)
        os.makedirs(ROOT, exist_ok=True)
        tmp = os.path.join(ROOT, cid + ".json.tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(data)
        os.replace(tmp, os.path.join(ROOT, cid + ".json"))
        ix[cid] = {"time": t, "title": _title(chat), "size": len(data), "n": len(chat.get("messages") or [])}
        _save_index(ix)
    return 200, {"ok": True, "time": t}


def delete(cid, t):
    if not ID_RE.match(cid or ""):
        return 400, {"error": "bad chat id"}
    with lock:
        ix = _load_index()
        if ix.get(cid, {}).get("time", 0) > t:
            return 200, {"ok": False, "stale": True}
        try:
            os.remove(os.path.join(ROOT, cid + ".json"))
        except OSError:
            pass
        ix[cid] = {"time": t, "deleted": True}
        _save_index(ix)
    return 200, {"ok": True}


def get(cid):
    if not ID_RE.match(cid or ""):
        return 400, {"error": "bad chat id"}
    try:
        return 200, json.load(open(os.path.join(ROOT, cid + ".json"), encoding="utf-8"))
    except (OSError, ValueError):
        return 404, {"error": "no such chat"}


def handle(method, path, q, body):
    p = path[len("/chats"):]
    if method == "GET" and p == "/list":
        since = float(q("since") or 0)
        ix = _load_index()
        return 200, {"now": time.time(), "chats": {k: v for k, v in ix.items() if v.get("time", 0) > since}}
    if method == "GET" and p == "/get":
        return get(q("id"))
    if method == "POST" and p == "/put":
        return put(body.get("chat") or {})
    if method == "POST" and p == "/delete":
        return delete(body.get("id"), float(body.get("time") or time.time() * 1000))
    return 404, {"error": "not found"}
