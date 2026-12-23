"""notify.py - Alter Remote R4: tell your phone (or any open Strata page) when something needs you or is done.

Events, made by a watcher thread in terminal_host.py:
  approval  - Qwen is waiting for your Run / Deny (a command, a file change)
  task      - a Code mode task finished, stopped, or failed (runs over 20 s)
  answer    - a long chat answer (over 45 s) is ready
Delivery: every open Strata page polls /notify/events and shows a system notification while it is in the background;
phones that subscribed also get real Web Push (works with the app closed), when the `cryptography` package is installed.
Push messages are end-to-end encrypted to the phone (RFC 8291); Apple / Google / Mozilla / Microsoft only relay them.
A notification never approves anything: tapping it opens Strata, where you decide.
"""
import model_backend
import base64
import json
import os
import struct
import threading
import time
import urllib.parse
import urllib.request

import os as _os, sys as _sys  # noqa: E401
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))
import alter_paths as AP  # noqa: E402  where Alter and Strata live (alter.json)
ROOT = AP.REMOTE
SUBS = os.path.join(ROOT, "push-subs.json")
KEYS = os.path.join(ROOT, "vapid.json")          # the PC's push signing key (private; never leaves this PC)
PREFS = os.path.join(ROOT, "notify.json")
PUSH_HOSTS = ("fcm.googleapis.com", "updates.push.services.mozilla.com", "web.push.apple.com", ".notify.windows.com",
              "push.services.mozilla.com")
DEFAULT_PREFS = {"approval": True, "task": True, "answer": True}
events, ev_lock = [], threading.Lock()
_next = [1]


def prefs():
    try:
        return {**DEFAULT_PREFS, **json.load(open(PREFS, encoding="utf-8"))}
    except (OSError, ValueError):
        return dict(DEFAULT_PREFS)


def emit(kind, title, body, tag, url="/", sticky=False):
    if not prefs().get(kind, True):
        return
    with ev_lock:
        ev = {"id": _next[0], "time": time.time(), "kind": kind, "title": title, "body": body[:180], "tag": tag, "url": url,
              "sticky": sticky}
        _next[0] += 1
        events.append(ev)
        del events[:-200]
    threading.Thread(target=push_all, args=(ev,), daemon=True).start()


# ------------------------------------------------------------------ the watcher
def watch(get_pending, agent_mod, log=print):
    seen_appr, seen_runs, seen_req = set(), {}, set()
    first = True
    while True:
        try:
            for pid, v in list(get_pending().items()):
                if v.get("decision") is None and pid not in seen_appr:
                    seen_appr.add(pid)
                    if not first:
                        what = {"edit": "change a file", "write": "change a file", "desktop": "use an app", "outbound": "send something to the internet"}.get(v.get("kind"), "run a command")
                        detail = v.get("path") or v.get("command") or v.get("description") or ""
                        emit("approval", f"Qwen wants to {what}", str(detail).strip().replace("\n", " "), "approval-" + pid, sticky=True)
            for s in list(getattr(agent_mod, "sessions", {}).values()):
                if s.kind:
                    continue
                fin = getattr(s, "finished", 0) or 0
                if fin and seen_runs.get(s.id) != fin:
                    started = next((e.get("time") for e in reversed(s.entries) if e.get("kind") == "user"), fin)
                    if not first and fin - (started or fin) > 20 and not s.running:
                        errs = any(e.get("kind") == "error" for e in s.entries[-30:])
                        state = "stopped" if s.stop else ("finished with errors" if errs else "is done")
                        emit("task", f"Code task {state}", s.title or "", "task-" + s.id)
                    seen_runs[s.id] = fin
            try:
                with urllib.request.urlopen(model_backend.active().base + "/metrics", timeout=5) as r:
                    reqs = json.loads(r.read()).get("requests") or []
            except Exception:      # noqa: BLE001
                reqs = []
            busy_agent = any(s.running for s in getattr(agent_mod, "sessions", {}).values())
            for q in reqs:
                if q["id"] in seen_req:
                    continue
                seen_req.add(q["id"])
                if not first and (q.get("duration_s") or 0) > 45 and q.get("finish") in ("stop", "length") and not busy_agent:
                    emit("answer", "Your answer is ready", f"{int(q['duration_s'])} s, {q.get('output_tokens', 0)} tokens", "answer")
            first = False
        except Exception as e:      # noqa: BLE001 - the watcher must keep going
            log(f"notify watcher: {e!r}")
        time.sleep(3)


# ------------------------------------------------------------------ Web Push (RFC 8291 + VAPID RFC 8292)
def crypto():
    try:
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.kdf.hkdf import HKDF
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
        return ec, hashes, serialization, HKDF, AESGCM, decode_dss_signature
    except ImportError:
        return None


b64u = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=").decode()                       # noqa: E731
unb64u = lambda s: base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))                    # noqa: E731


def vapid():
    c = crypto()
    if not c:
        return None
    ec, hashes, serialization = c[0], c[1], c[2]
    try:
        d = json.load(open(KEYS, encoding="utf-8"))
        priv = serialization.load_pem_private_key(d["pem"].encode(), password=None)
    except (OSError, ValueError, KeyError):
        priv = ec.generate_private_key(ec.SECP256R1())
        pem = priv.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
        os.makedirs(ROOT, exist_ok=True)
        with open(KEYS, "w", encoding="utf-8") as f:
            json.dump({"pem": pem, "created": time.time()}, f)
    pub = priv.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    return priv, b64u(pub)


def _jwt(priv, aud):
    c = crypto()
    hashes, decode = c[1], c[5]
    from cryptography.hazmat.primitives.asymmetric import ec
    head = b64u(json.dumps({"typ": "JWT", "alg": "ES256"}).encode())
    body = b64u(json.dumps({"aud": aud, "exp": int(time.time()) + 12 * 3600, "sub": "mailto:strata@localhost"}).encode())
    r, s = decode(priv.sign(f"{head}.{body}".encode(), ec.ECDSA(hashes.SHA256())))
    return f"{head}.{body}.{b64u(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}"


def encrypt(sub, payload: bytes):
    ec, hashes, serialization, HKDF, AESGCM, _ = crypto()
    ua_pub = unb64u(sub["keys"]["p256dh"])
    auth = unb64u(sub["keys"]["auth"])
    eph = ec.generate_private_key(ec.SECP256R1())
    eph_pub = eph.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    shared = eph.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_pub))
    ikm = HKDF(hashes.SHA256(), 32, auth, b"WebPush: info\x00" + ua_pub + eph_pub).derive(shared)
    salt = os.urandom(16)
    cek = HKDF(hashes.SHA256(), 16, salt, b"Content-Encoding: aes128gcm\x00").derive(ikm)
    nonce = HKDF(hashes.SHA256(), 12, salt, b"Content-Encoding: nonce\x00").derive(ikm)
    ct = AESGCM(cek).encrypt(nonce, payload + b"\x02", None)
    return salt + struct.pack(">IB", 4096, len(eph_pub)) + eph_pub + ct


def subs():
    try:
        return json.load(open(SUBS, encoding="utf-8"))
    except (OSError, ValueError):
        return []


def save_subs(items):
    os.makedirs(ROOT, exist_ok=True)
    with open(SUBS, "w", encoding="utf-8") as f:
        json.dump(items, f, indent=1)


def push_ok_host(endpoint):
    try:
        u = urllib.parse.urlsplit(endpoint)
    except ValueError:
        return False
    h = (u.hostname or "").lower()
    return u.scheme == "https" and any(h == x or (x.startswith(".") and h.endswith(x)) for x in PUSH_HOSTS)


def push_one(sub, ev):
    v = vapid()
    if not v or not push_ok_host(sub.get("endpoint", "")):
        return "skipped"
    priv, pub = v
    u = urllib.parse.urlsplit(sub["endpoint"])
    body = encrypt(sub, json.dumps({k: ev[k] for k in ("title", "body", "tag", "url", "sticky")}).encode())
    req = urllib.request.Request(sub["endpoint"], data=body, method="POST", headers={
        "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream", "TTL": "3600",
        "Urgency": "high" if ev["kind"] == "approval" else "normal",
        "Authorization": f"vapid t={_jwt(priv, f'{u.scheme}://{u.netloc}')}, k={pub}"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except OSError as e:
        return str(e)


def push_all(ev):
    if not crypto():
        return
    keep, changed = [], False
    for s in subs():
        code = push_one(s, ev)
        if code in (404, 410):            # the phone unsubscribed or the app was removed
            changed = True
            continue
        keep.append(s)
    if changed:
        save_subs(keep)


# ------------------------------------------------------------------ endpoints (/notify/...)
def handle(method, path, q, body):
    p = path[len("/notify"):]
    if method == "GET" and p == "/events":
        since = int(q("since") or 0)
        with ev_lock:
            out = [e for e in events if e["id"] > since]
            last = _next[0] - 1
        return 200, {"events": out, "last": last}
    if method == "GET" and p == "/status":
        v = vapid()
        return 200, {"push_ready": bool(v), "vapid": v[1] if v else None, "devices": len(subs()), "prefs": prefs(),
                     "needs": None if v else "the `cryptography` package (for real push to a closed app)"}
    if method == "POST" and p == "/subscribe":
        sub = body.get("subscription") or {}
        if not push_ok_host(sub.get("endpoint", "")) or not (sub.get("keys") or {}).get("p256dh"):
            return 400, {"error": "not a push subscription from a known push service"}
        items = [s for s in subs() if s.get("endpoint") != sub["endpoint"]]
        items.append({"endpoint": sub["endpoint"], "keys": {"p256dh": sub["keys"]["p256dh"], "auth": sub["keys"]["auth"]},
                      "device": (body.get("device") or "")[:80], "added": time.time()})
        save_subs(items)
        return 200, {"ok": True, "devices": len(items)}
    if method == "POST" and p == "/unsubscribe":
        items = [s for s in subs() if s.get("endpoint") != body.get("endpoint")]
        save_subs(items)
        return 200, {"ok": True, "devices": len(items)}
    if method == "POST" and p == "/prefs":
        cur = prefs()
        cur.update({k: bool(v) for k, v in (body or {}).items() if k in DEFAULT_PREFS})
        os.makedirs(ROOT, exist_ok=True)
        json.dump(cur, open(PREFS, "w", encoding="utf-8"))
        return 200, {"ok": True, "prefs": cur}
    if method == "POST" and p == "/test":
        emit("approval", "Alter test notification", "If you see this, notifications work.", "test")
        return 200, {"ok": True}
    return 404, {"error": "not found"}
