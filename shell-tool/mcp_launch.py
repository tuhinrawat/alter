"""mcp_launch.py - starts one integration from the Integrations panel for Strata (stdio MCP), with its secrets.

    python -I mcp_launch.py <integration id>

Strata's config only holds this command, never a key. The launcher reads <Alter>\\integrations\\installed.json, takes
the integration's secrets from Windows Credential Manager ("Strata/integration/<id>/<KEY>") and then either
  - starts a local server (npx package or a command) with those secrets in its environment, wired to Strata's stdin/stdout,
    inside a Windows job object so the server ends when Strata ends this launcher (a model switch), or
  - bridges Strata's stdio to a remote server (Streamable HTTP), adding the secret headers (e.g. Authorization) itself.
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
import frontier_keys as K   # noqa: E402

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
    out = {}
    for s in it.get("secrets") or []:
        v = K.get_cred(f"Strata/integration/{it['id']}/{s['key']}")
        if v:
            out[s["key"]] = v
        elif not s.get("optional"):
            fail(f"{it['name']}: the {s.get('label', s['key'])} is not set (Integrations panel)")
    return out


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
    proc = subprocess.Popen(cmd, stdin=sys.stdin, stdout=sys.stdout, stderr=sys.stderr, env=env, cwd=it.get("cwd") or None)
    job = kill_with_me(proc)      # noqa: F841 - kept open for the child's lifetime
    sys.exit(proc.wait())


# ------------------------------------------------------------------ remote servers (Streamable HTTP) with secret headers
def send(obj):
    with out_lock:
        sys.stdout.write(json.dumps(obj, ensure_ascii=True) + "\n")
        sys.stdout.flush()


class Bridge:
    def __init__(self, it, sec):
        self.url = it["url"]
        self.headers = {}
        for s in it.get("secrets") or []:
            if s["key"] in sec and s.get("header"):
                self.headers[s["header"]] = s.get("prefix", "") + sec[s["key"]]
        self.session = None
        self.protocol = None

    def post(self, msg):
        h = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream", **self.headers}
        if self.session:
            h["Mcp-Session-Id"] = self.session
        if self.protocol:
            h["MCP-Protocol-Version"] = self.protocol
        req = urllib.request.Request(self.url, data=json.dumps(msg).encode(), headers=h, method="POST")
        mid = msg.get("id")
        try:
            with urllib.request.urlopen(req, timeout=600) as r:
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
                            self.emit("\n".join(data))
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
                send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32000, "message": f"{why}"}})
            if e.code == 404:
                self.session = None
        except Exception as e:      # noqa: BLE001
            if mid is not None:
                send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32000, "message": f"could not reach the server: {e}"}})

    def emit(self, text):
        try:
            obj = json.loads(text)
        except ValueError:
            return
        for m in obj if isinstance(obj, list) else [obj]:
            res = m.get("result") if isinstance(m, dict) else None
            if isinstance(res, dict) and res.get("protocolVersion"):
                self.protocol = res["protocolVersion"]
            send(m)

    def run(self):
        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if msg.get("method") == "initialize":
                self.post(msg)                     # first, alone: it sets the session
            else:
                threading.Thread(target=self.post, args=(msg,), daemon=True).start()


def main():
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
