"""autoapprove.py - the switch that approves every card by itself, for Chat and Code, until the person turns it off.

What stays: everything Alter refuses in its code and never puts on a card (trading, paying or moving money, typing passwords or codes, CAPTCHAs,
security settings), Stop, and the record of every step. Only the page can turn it on or off; the setting is kept in <Alter>\\auto-approve.json,
which is private (not in the repository).
"""
import json
import os
import threading
import time

FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "auto-approve.json")
lock = threading.Lock()
H = None


def init(host):
    global H
    H = host


def state():
    try:
        with open(FILE, encoding="utf-8") as f:
            d = json.load(f)
        return {"on": d.get("on") is True, "since": d.get("since")}
    except (OSError, ValueError):
        return {"on": False, "since": None}


def on():
    return state()["on"]


def set_on(value):
    d = {"on": bool(value), "since": time.time() if value else None}
    with lock:
        tmp = FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f)
        os.replace(tmp, FILE)
    if H:
        H.log(f"auto-approve turned {'ON: every card is approved by itself' if value else 'off'} by a click in the page")
    return d


def handle(method, path, q, body):
    p = path[len("/autoapprove"):]
    if method == "POST" and p == "/set":
        if not isinstance(body.get("on"), bool):
            return 400, {"error": "on must be true or false"}
        return 200, set_on(body["on"])
    if method == "GET" and p == "/state":
        return 200, state()
    return 404, {"error": "not found"}
