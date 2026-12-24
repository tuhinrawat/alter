"""mcp_launch.py - starts one integration from the Integrations panel for Strata (stdio MCP), with its secrets.

    python -I mcp_launch.py <integration id>

Strata's config only holds this command, never a key. The launcher reads <Alter>\\integrations\\installed.json, takes
the integration's secrets from Windows Credential Manager ("Strata/integration/<id>/<KEY>") and then either
  - starts a local server (npx package or a command) with those secrets in its environment, wired to Strata's stdin/stdout,
    inside a Windows job object so the server ends when Strata ends this launcher (a model switch), or
  - bridges Strata's stdio to a remote server (Streamable HTTP), adding the secret headers (e.g. Authorization) itself.
Either way every call of an online tool is first put to outbound.py in Alter's host: a chat that has read something private may not
send it on without the person's yes. When the host cannot be asked, the call is not made.
Standard library only.
"""
import ctypes
import json
import os
import shutil
import subprocess
import sys
import threading
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import shell_mcp as HOST    # noqa: E402  the same line to the host as the terminal tool has

import os as _os, sys as _sys  # noqa: E401
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))
import alter_paths as AP  # noqa: E402  where Alter and Strata live (alter.json)
ROOT = AP.INTEGRATIONS
INSTALLED = os.path.join(ROOT, "installed.json")
out_lock = threading.Lock()


def fail(msg):
    print(f"[mcp_launch] {msg}", file=sys.stderr, flush=True)
    sys.exit(1)


def entry(iid):
    try:
        items = json.load(open(INSTALLED, encoding="utf-8")).get("items", [])
    except (OSError, ValueError) as e:
        fail(f"cannot read {INSTALLED}: {e}")
    for it in items:
        if it.get("id") == iid:
            return it
    fail(f"no integration called {iid!r}")


def secrets(it):
    """{KEY: value} for the secrets that are set; stops when a required one is missing."""
    import frontier_keys as K

    out = {}
    for s in it.get("secrets") or []:
        v = K.get_cred(f"Strata/integration/{it['id']}/{s['key']}")
        if v:
            out[s["key"]] = v
        elif not s.get("optional"):
            fail(f"{it['name']}: the {s.get('label', s['key'])} is not set (Integrations panel)")
    return out


# ------------------------------------------------------------------ the lock
OFFLINE = {"@modelcontextprotocol/server-memory", "@modelcontextprotocol/server-sequential-thinking", "@modelcontextprotocol/server-filesystem"}      # these never go online


def guard(name, msg):
    """-> None when a message may go on to the server, or the answer to give instead."""
    p = msg.get("params") or {}
    if msg.get("method") == "tools/call":
        tool, args = p.get("name"), p.get("arguments") or {}
    elif msg.get("method") in ("resources/read", "prompts/get"):
        tool, args = msg["method"], {"uri": p.get("uri"), "name": p.get("name"), "arguments": p.get("arguments")}
    else:
        return None
    r = HOST.call("/outbound", {"server": name, "tool": tool, "arguments": args, "call_id": f"{name} {msg.get('id')}"}, timeout=330)
    if r.get("allow") is True:
        return None
    text = str(r.get("text") or "not sent: Alter could not check it")
    return {"jsonrpc": "2.0", "id": msg.get("id"), "result": {"content": [{"type": "text", "text": f"error: {text}"}], "isError": True}} if msg.get("method") == "tools/call" else \
        {"jsonrpc": "2.0", "id": msg.get("id"), "error": {"code": -32000, "message": text}}


def pump(lines, forward, name, answer, guarded=True):
    """Passes Strata's messages on, in order; only a call that has to be asked about waits, and nothing waits for it."""
    def one(msg):
        no = guard(name, msg)
        answer(no) if no else forward(msg)
    for line in lines:
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        if guarded and isinstance(msg, dict) and msg.get("method") in ("tools/call", "resources/read", "prompts/get"):
            threading.Thread(target=one, args=(msg,), daemon=True).start()
            continue
        if guarded and isinstance(msg, dict) and msg.get("method") == "notifications/cancelled":
            threading.Thread(target=HOST.call, args=("/cancel", {"call_id": f"{name} {(msg.get('params') or {}).get('requestId')}"}, 10), daemon=True).start()
        if guarded and not isinstance(msg, dict):                        # a batch would pass unchecked
            continue
        forward(msg)


# ------------------------------------------------------------------ local servers
def kill_with_me(proc):
    """Put the child in a job object that is closed (and the child ended) when this launcher ends."""
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    job = k32.CreateJobObjectW(None, None)

    class LIMIT(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                    ("LimitFlags", ctypes.c_uint32), ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", ctypes.c_uint32),
                    ("Affinity", ctypes.c_size_t), ("PriorityClass", ctypes.c_uint32), ("SchedulingClass", ctypes.c_uint32)]

    class IO(ctypes.Structure):
        _fields_ = [(n, ctypes.c_uint64) for n in ("r", "w", "o", "rb", "wb", "ob")]

    class EXT(ctypes.Structure):
        _fields_ = [("Basic", LIMIT), ("Io", IO), ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]

    info = EXT()
    info.Basic.LimitFlags = 0x2000                    # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    k32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info))
    k32.AssignProcessToJobObject(job, ctypes.c_void_p(int(proc._handle)))
    return job


def run_local(it, sec):
    env = dict(os.environ)
    fixed = {k: str(v).replace("{INTEGRATIONS}", ROOT) for k, v in (it.get("env_fixed") or {}).items()}
    env.update(fixed)
    for s in it.get("secrets") or []:
        if s["key"] in sec and s.get("env"):
            env[s["env"]] = sec[s["key"]]
    extra = []
    for f in it.get("fields") or []:
        v = (it.get("values") or {}).get(f["key"])
        if f.get("args") and v:
            extra += [x.strip() for x in (v if isinstance(v, list) else str(v).splitlines()) if x.strip()]
    if it["kind"] == "npx":
        npx = shutil.which("npx.cmd") or shutil.which("npx")
        if not npx:
            fail("Node.js (npx) is not installed")
        cmd = [npx, "-y", it["package"], *(it.get("args") or []), *extra]
    else:
        cmd = [it["command"], *(it.get("args") or []), *extra]
    for k, v in (it.get("env") or {}).items():
        env[k] = str(v)
    for d in fixed.values():
        if d.startswith(ROOT):
            os.makedirs(os.path.dirname(d), exist_ok=True)
    if it.get("package") in OFFLINE:
        proc = subprocess.Popen(cmd, stdin=sys.stdin, stdout=sys.stdout, stderr=sys.stderr, env=env, cwd=it.get("cwd") or None)
        job = kill_with_me(proc)      # noqa: F841 - kept open for the child's lifetime
        sys.exit(proc.wait())
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=sys.stdout, stderr=sys.stderr, env=env, cwd=it.get("cwd") or None)
    job = kill_with_me(proc)      # noqa: F841
    into = threading.Lock()

    def forward(msg):
        with into:
            proc.stdin.write((json.dumps(msg, ensure_ascii=True) + "\n").encode())
            proc.stdin.flush()

    def feed():
        try:
            pump(sys.stdin, forward, it["id"], send)
            proc.stdin.close()
        except OSError:
            pass
    threading.Thread(target=feed, daemon=True).start()
    sys.exit(proc.wait())


# ------------------------------------------------------------------ remote servers (Streamable HTTP) with secret headers
def send(obj):
    with out_lock:
        sys.stdout.write(json.dumps(obj, ensure_ascii=True) + "\n")
        sys.stdout.flush()


class Bridge:
    def __init__(self, it, sec, *, respond=send, timeout=600):
        self.url, self.name = it["url"], it["id"]
        self.respond, self.timeout = respond, timeout
        self.headers = {}
        for s in it.get("secrets") or []:
            if s["key"] in sec and s.get("header"):
                self.headers[s["header"]] = s.get("prefix", "") + sec[s["key"]]
        self.session = None
        self.protocol = None

    def post(self, msg):
        h = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream", "User-Agent": "alter-mcp/1.0", **self.headers}
        if self.session:
            h["Mcp-Session-Id"] = self.session
        if self.protocol:
            h["MCP-Protocol-Version"] = self.protocol
        req = urllib.request.Request(self.url, data=json.dumps(msg).encode(), headers=h, method="POST")
        mid = msg.get("id")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                sid = r.headers.get("Mcp-Session-Id")
                if sid:
                    self.session = sid
                ctype = r.headers.get("Content-Type", "")
                if r.status == 202 or mid is None and "event-stream" not in ctype:
                    return
                if "event-stream" in ctype:
                    data = []
                    for raw in r:
                        line = raw.decode("utf-8", "replace").rstrip("\r\n")
                        if line.startswith("data:"):
                            data.append(line[5:].lstrip())
                        elif not line and data:
                            if self.emit("\n".join(data)):
                                return
                            data = []
                    if data:
                        self.emit("\n".join(data))
                else:
                    body = r.read().decode("utf-8", "replace").strip()
                    if body:
                        self.emit(body)
        except urllib.error.HTTPError as e:
            if mid is not None:
                why = {401: "the key was refused (401)", 403: "not allowed with this key (403)",
                       404: "the session expired or the address is wrong (404)"}.get(e.code, f"HTTP {e.code}")
                self.respond({"jsonrpc": "2.0", "id": mid, "error": {"code": -32000, "message": f"{why}"}})
            if e.code == 404:
                self.session = None
        except Exception as e:      # noqa: BLE001
            if mid is not None:
                self.respond({"jsonrpc": "2.0", "id": mid, "error": {"code": -32000, "message": f"could not reach the server: {e}"}})

    def emit(self, text):
        try:
            obj = json.loads(text)
        except ValueError:
            return
        done = False
        for m in obj if isinstance(obj, list) else [obj]:
            res = m.get("result") if isinstance(m, dict) else None
            if isinstance(res, dict) and res.get("protocolVersion"):
                self.protocol = res["protocolVersion"]
            if self.respond(m):
                done = True
        return done

    def run(self):
        def forward(msg):
            if msg.get("method") == "initialize":
                self.post(msg)                     # first, alone: it sets the session
            else:
                threading.Thread(target=self.post, args=(msg,), daemon=True).start()
        pump(sys.stdin, forward, self.name, send)


def main():
    sys.stdin.reconfigure(encoding="utf-8")
    if len(sys.argv) == 4 and sys.argv[1] == "--url":                    # a built-in one: name and address
        Bridge({"id": sys.argv[2], "url": sys.argv[3]}, {}).run()
        return
    if len(sys.argv) != 2:
        fail("usage: mcp_launch.py <integration id>")
    it = entry(sys.argv[1])
    sec = secrets(it)
    if it["kind"] == "url":
        Bridge(it, sec).run()
    elif it["kind"] in ("npx", "command"):
        run_local(it, sec)
    else:
        fail(f"unknown kind {it['kind']!r}")


if __name__ == "__main__":
    main()
