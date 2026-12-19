"""remote.py - Alter Remote on/off and status for the Devices panel (served by terminal_host.py under /remote/).

On: the gateway (<Alter>\\remote\\gateway.py, 127.0.0.1:8095) runs, and Tailscale publishes it inside the owner's
tailnet with `tailscale serve` (HTTPS, a real certificate, never Funnel / the public internet). Only the Tailscale
logins in <Alter>\\remote\\allowed.json get in; setup writes the owner's login there.
Off: `tailscale serve` is reset and the gateway stops. Turbo keeps the gateway running while Remote is on.
"""
import json
import os
import re
import shutil
import socket
import subprocess
import threading
import time

import os as _os, sys as _sys  # noqa: E401
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))
import alter_paths as AP  # noqa: E402  where Alter and Strata live (alter.json)
ROOT = AP.REMOTE
ALLOWED = os.path.join(ROOT, "allowed.json")
ENABLED = os.path.join(ROOT, "enabled")
GATEWAY = os.path.join(ROOT, "gateway.py")
PORT = 8095
TS = shutil.which("tailscale") or r"C:\Program Files\Tailscale\tailscale.exe"
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def ts(*args, timeout=20):
    p = subprocess.run([TS, *args], capture_output=True, text=True, timeout=timeout, creationflags=NOWIN,
                       encoding="utf-8", errors="replace")
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def ts_status():
    if not os.path.exists(TS):
        return {"installed": False}
    try:
        code, out = ts("status", "--json")
        d = json.loads(out[out.index("{"):]) if "{" in out else {}
    except Exception as e:      # noqa: BLE001
        return {"installed": True, "state": "error", "error": str(e)}
    me = d.get("Self") or {}
    users = d.get("User") or {}
    owner = users.get(str(me.get("UserID"))) or {}
    peers = [{"name": (p.get("HostName") or ""), "os": p.get("OS"), "online": p.get("Online")}
             for p in (d.get("Peer") or {}).values()]
    return {"installed": True, "state": d.get("BackendState"), "dns": (me.get("DNSName") or "").rstrip("."),
            "login": owner.get("LoginName"), "devices": peers, "auth_url": d.get("AuthURL") or None}


def gateway_up():
    try:
        with socket.create_connection(("127.0.0.1", PORT), timeout=1):
            return True
    except OSError:
        return False


def start_gateway():
    if gateway_up():
        return True
    exe = AP.PYTHONW
    subprocess.Popen([exe, "-I", GATEWAY], cwd=ROOT, creationflags=0x00000008 | 0x00000200 | NOWIN,   # detached, own group
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
    for _ in range(20):
        time.sleep(0.25)
        if gateway_up():
            return True
    return False


def serve_status():
    try:
        code, out = ts("serve", "status", "--json")
        d = json.loads(out[out.index("{"):]) if "{" in out else {}
    except Exception:      # noqa: BLE001
        return {"on": False}
    text = json.dumps(d)
    return {"on": f"127.0.0.1:{PORT}" in text, "funnel": bool(d.get("AllowFunnel"))}


def allowed():
    try:
        return json.load(open(ALLOWED, encoding="utf-8")).get("logins", [])
    except (OSError, ValueError):
        return []


_serve_lock = threading.Lock()


def serve_on(wait=25):
    """Run `tailscale serve --bg`; it exits when done, but when Serve or HTTPS is not yet allowed for the tailnet it prints
    an approval link and waits forever. Return {"ok": True} or {"approve_url": ...} within `wait` seconds, never hang."""
    if not _serve_lock.acquire(blocking=False):
        return {"out": "already trying; wait a moment"}
    try:
        p = subprocess.Popen([TS, "serve", "--bg", "--yes", "--https=443", f"http://127.0.0.1:{PORT}"],
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=NOWIN, text=True,
                             encoding="utf-8", errors="replace")
        lines = []
        t = threading.Thread(target=lambda: [lines.append(x) for x in p.stdout], daemon=True)
        t.start()
        end = time.time() + wait
        while time.time() < end:
            text = "".join(lines)
            m = re.search(r"https://login\.tailscale\.com/\S+", text)
            if m:
                p.kill()
                return {"approve_url": m.group(0), "out": text}
            if p.poll() is not None:
                t.join(2)
                return {"ok": p.returncode == 0, "out": "".join(lines)}
            time.sleep(0.25)
        p.kill()
        return {"out": "".join(lines) or "no answer from Tailscale in time"}
    finally:
        _serve_lock.release()


def status():
    t = ts_status()
    s = serve_status() if t.get("state") == "Running" else {"on": False}
    on = os.path.exists(ENABLED)
    return {"enabled": on, "tailscale": t, "serve": s, "gateway": gateway_up(), "allowed": allowed(),
            "url": f"https://{t['dns']}" if t.get("dns") else None,
            "ready": on and s.get("on") and gateway_up() and t.get("state") == "Running"}


def enable():
    t = ts_status()
    for _ in range(4):                    # Tailscale can report no login for a moment while it reconnects
        if t.get("state") == "Running" and t.get("login"):
            break
        time.sleep(1.5)
        t = ts_status()
    if not t.get("installed"):
        return 400, {"error": "Tailscale is not installed on this PC."}
    if t.get("state") != "Running" or not t.get("login"):
        return 400, {"error": "Sign in to Tailscale on this PC first (the Tailscale icon in the taskbar → Log in).",
                     "needs_login": True}
    os.makedirs(ROOT, exist_ok=True)
    logins = sorted(set(allowed()) - {"selftest@example.invalid"} | {t["login"]})
    with open(ALLOWED, "w", encoding="utf-8") as f:
        json.dump({"logins": logins, "note": "Tailscale logins allowed to use Alter Remote."}, f, indent=1)
    if not start_gateway():
        return 500, {"error": "the gateway did not start (see remote\\gateway.log in the Alter folder)"}
    r = serve_on()
    if r.get("approve_url"):
        return 409, {"error": "Tailscale needs a one-time OK to publish Strata inside your tailnet (Serve and HTTPS).",
                     "approve_url": r["approve_url"]}
    if not r.get("ok"):
        return 500, {"error": "tailscale serve did not finish: " + (r.get("out") or "").strip()[-400:]}
    open(ENABLED, "w").write(time.strftime("%Y-%m-%d %H:%M:%S"))
    return 200, {"ok": True, **status()}


def disable():
    if os.path.exists(TS):
        ts("serve", "--https=443", "off", timeout=30)
    try:
        os.remove(ENABLED)
    except OSError:
        pass
    return 200, {"ok": True, **status()}


def handle(method, path, q, body):
    p = path[len("/remote"):]
    if method == "GET" and p == "/status":
        return 200, status()
    if method == "POST" and p == "/enable":
        return enable()
    if method == "POST" and p == "/disable":
        return disable()
    return 404, {"error": "not found"}
