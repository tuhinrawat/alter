"""Alter model Switcher at 127.0.0.1:8091 (switcher_port in alter.json).

Strata serves Alter and its model API on 8080. The optional PolyStrata install
uses 8081 and keeps its own run configs. Switcher loads one engine at a time.
"""
import ctypes
import json
import os
import re
import secrets
import socket
import subprocess
import sys
import time
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

import switcher_core as C
import switcher_polystrata as P

_generation = secrets.token_hex(12)

HOST = "127.0.0.1"   # PORT: alter_paths.SWITCHER_PORT (8091), set below once alter_paths is imported


def commit_charge():
    """Windows' committed memory and its limit (RAM + page files), in bytes, as Task Manager's "Committed" shows."""
    class MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
    try:
        m = MEMORYSTATUSEX()
        m.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
            return None, None, None, None
        return (m.ullTotalPageFile - m.ullAvailPageFile, m.ullTotalPageFile, m.ullTotalPhys - m.ullAvailPhys, m.ullTotalPhys)
    except Exception:  # noqa: BLE001
        return None, None, None, None


def stop_strata_for_poly(say):
    if C.serve_pid():
        if not C.stop_serve(say):
            return False
    elif C.fetch_json("/health", 1.0):
        C.stop_launch(say)
    return C.wait_port_free(say)


def release_poly_for_strata(say):
    if P.owned_process():
        return P.stop(say)
    # A server launched outside Switcher belongs to the person who started it.
    if P.installed_models() and P.health().get("loaded"):
        say("Close the separately started PolyStrata server before loading Strata.")
        return False
    return True


def prepare_poly_tools(config):
    if TURBO is None:
        raise RuntimeError("Alter could not load its tool configuration.")
    data = P.read_object(config)
    if not data:
        raise ValueError("Could not read the PolyStrata preset.")
    updated = TURBO.configure_mcp(data)
    pending = config.with_suffix(".alter-tmp")
    pending.write_text(json.dumps(updated, indent=2), encoding="utf-8")
    pending.replace(config)


def start_action(action, body):
    global _generation
    if not isinstance(body, dict):
        return 400, {"error": "expected an object"}
    on_ok = None
    if action == "switch":
        engine, model, ctx = body.get("engine", "strata"), body.get("model"), body.get("context")
        if engine not in ("strata", "polystrata") or not isinstance(model, str) or not isinstance(ctx, str):
            return 400, {"error": "unknown engine, model, or context"}
        if engine == "polystrata":
            models = P.installed_models()
            m = next((m for m in models if m["id"] == model and ctx in m["contexts"]), None)
            if not m:
                return 400, {"error": "PolyStrata model or context not installed. Run PolyStrata setup first."}
            target = f'PolyStrata · {m["label"]} at {ctx}'
            steps = [P.available, stop_strata_for_poly, P.stop, lambda say: P.start(m, say, configure=prepare_poly_tools)]
        else:
            m = next((m for m in C.installed_models() if m["id"] == model and ctx in m["contexts"]), None)
            if not m:
                return 400, {"error": "unknown Strata model or context"}
            target = f'Strata · {m["label"]} at {ctx}'
            if m["kind"] == "serve":
                steps = [release_poly_for_strata, C.stop_launch, C.stop_serve, lambda say: C.start_serve(m["id"], say)]
                rec = {"kind": "serve", "model": m["id"], "context": ctx}
            else:
                preset = C.preset_name(m["id"], ctx)
                saved = C.saved_preset(preset)
                if C.last().get("preset") == preset or (
                    saved.get("family") == m["family"] and str(saved.get("model", "")).lower() == m["model"].lower()
                ):
                    # Reopen the saved preset so its drafting and other launch choices survive a switch.
                    args = ["launch", "--preset", preset, "--restart", "--yes", "--no-tui"]
                else:
                    which = (["--model-path", m["path"], "--custom-label", m["label"]] if m.get("path")
                             else ["--family", m["family"], "--model", m["model"]])
                    args = ["launch", *which, *C.context_args(ctx),
                            "--data-dir", m["data_dir"], "--save-preset", preset, "--restart", "--yes", "--no-tui"]
                steps = [release_poly_for_strata, C.stop_serve, lambda say: C.run_strata(args, say)]
                rec = {"kind": "launch", "preset": preset, "model": m["id"], "context": ctx}

            def save_strata_preset():
                C.LAST_FILE.write_text(json.dumps(rec), encoding="utf-8")

            on_ok = save_strata_preset
    elif action == "stop":
        if P.owned_process():
            target = "Stop PolyStrata"
            steps = [P.stop]
        else:
            target = "Stop Strata"
            steps = [C.stop_serve] if C.serve_pid() else [C.stop_launch]
    elif action == "start":
        lp = C.last()
        if lp["kind"] == "serve":
            target = f'Strata · {C.SERVE_MODELS[lp["model"]]["label"]}'
            steps = [release_poly_for_strata, lambda say: C.start_serve(lp["model"], say)]
        else:
            target = f'Strata · {lp["preset"]}'
            steps = [release_poly_for_strata,
                     lambda say: C.run_strata(["launch", "--preset", lp["preset"], "--yes", "--no-tui"], say)]
    else:
        return 404, {"error": "unknown action"}
    with C.lock:
        if C.state["busy"]:
            return 409, {"error": "another change is still running"}
        _generation = secrets.token_hex(12)
        C.state.update(busy=True, action=action, target=target)
    try:
        threading.Thread(target=C.run_job, args=(action, target, steps, on_ok), daemon=True).start()
    except RuntimeError:
        with C.lock:
            C.state["busy"] = False
        return 503, {"error": "Could not start the switch job."}
    return 202, {"started": action, "target": target}


def hardware(hw):
    out = {k: hw.get(k) for k in ("gpu_util", "gpu_mem_used", "gpu_mem_total", "gpu_temp", "cpu")}
    committed, limit, ram_used, ram_total = commit_charge()
    # RAM and commit come from Windows itself, so they show even while the model server is stopped
    out.update(ram_used=ram_used if ram_used is not None else hw.get("ram_used"),
               ram_total=ram_total if ram_total is not None else hw.get("ram_total"),
               commit_used=committed, commit_limit=limit)
    return out


def code_engine():
    with C.lock:
        owner = P.owned_process()
        return {"engine": "polystrata" if owner else "strata", "generation": _generation,
                "busy": C.state["busy"], "log": P.engine_log(owner) if owner else ""}


def status():
    strata_health = C.fetch_json("/health") or {}
    poly_models = P.installed_models()
    owner = P.owned_process()
    poly_health = P.health() if poly_models or owner else {}
    is_poly = bool(owner or (poly_health.get("loaded") and not strata_health.get("loaded")))
    engine = "polystrata" if is_poly else "strata"
    base = P.URL if is_poly else C.STRATA_URL
    health = poly_health if is_poly else strata_health
    metrics = C.fetch_json("/metrics", base=base) if health else None
    log = C.active_launch_log() if not is_poly and health.get("loaded") else ""
    hw = (metrics or {}).get("hardware") or {}
    live = (metrics or {}).get("live") or {}
    lp = C.last()
    preset = None
    if lp["kind"] == "serve":
        s = C.SERVE_MODELS[lp["model"]]
        preset = {"family": s["family"], "model": s["model"], "context": 32768}
    else:
        saved = C.saved_preset(lp["preset"])
        if saved:
            preset = {key: saved.get(key) for key in ("family", "model", "context")}
    with C.lock:
        job = dict(C.state, log=list(C.state["log"][-40:]))
    return {
        "server": {"up": bool(health.get("loaded")), "engine": engine, "url": base,
                   "model": health.get("model"), "context": health.get("max_context"),
                   "state": live.get("state"), "tok_s": live.get("tok_s"), "launch_log": log,
                   "self_built": C.serve_pid() is not None,
                   "managed": not is_poly or owner is not None, "model_id": owner["model"] if owner else None},
        "hardware": hardware(hw), "preset": preset, "models": C.installed_models(),
        "contexts": C.CONTEXTS, "job": job,
        "polystrata": {"models": poly_models, "directory": str(P.INSTALL_DIR),
                      "external": bool(poly_health.get("loaded") and not owner)},
    }


# The chat's persistent terminal (<Alter>\shell-tool\terminal_host.py) is started from here, not by Strata: Strata keeps its
# tool servers in a job object that ends everything they start at a model switch, and the terminal should outlive that.
import os as _os, sys as _sys  # noqa: E401
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))
import alter_paths as AP  # noqa: E402  where Alter and Strata live (alter.json)
sys.path.insert(0, AP.HOST)
import workspace  # noqa: E402
TERMINAL_HOST = Path(AP.HOST) / "terminal_host.py"
PORT = AP.SWITCHER_PORT


def terminal_up():
    import urllib.request
    try:
        with urllib.request.urlopen("http://127.0.0.1:8092/health", timeout=2) as r:
            return json.loads(r.read()).get("ok") is True
    except Exception:  # noqa: BLE001
        return False


_term_lock = threading.Lock()


def start_terminal():
    with _term_lock:
        if terminal_up():
            return {"ok": True, "started": False}
        exe = Path(sys.executable)
        w = exe.with_name("pythonw.exe")
        # The host reads its switches from the environment once, at start (tool_observations.enabled() and the rest),
        # so pass this shell's on: a variable set in the registry after the switcher began would never reach it.
        env = dict(os.environ)
        env.setdefault("ALTER_TOOL_OBSERVATIONS", "on")
        subprocess.Popen([str(w if w.exists() else exe), "-I", str(TERMINAL_HOST)], cwd=str(TERMINAL_HOST.parent),
                         env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         creationflags=0x00000200 | 0x08000000)   # CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW
        for _ in range(60):
            time.sleep(0.25)
            if terminal_up():
                return {"ok": True, "started": True}
        return {"ok": False, "error": "the terminal did not start; see shell-tool\\shell-tool.log in the Alter folder"}


# Turbo (<Alter>\turbo\turbo.py): our additions on top of stock Strata, checked every minute and repaired when a Strata
# update (or anything else) removed them. The page's Turbo button asks for a check now through the terminal host.
sys.path.insert(0, AP.TURBO)
try:
    import turbo as TURBO
except Exception:  # noqa: BLE001
    TURBO = None
_turbo_state = {"report": None}


_turbo_mtimes = {}


def _fresh_turbo():
    """Load turbo.py (and the Integrations panel module it uses) again when either file changed on disk."""
    global TURBO
    import importlib
    files = {"turbo": _os.path.join(AP.TURBO, "turbo.py"), "integrations": _os.path.join(AP.HOST, "integrations.py"),
             "apply_ui_patch": _os.path.join(AP.UI, "apply_ui_patch.py")}
    changed = False
    for name, path in files.items():
        try:
            m = os.path.getmtime(path)
        except OSError:
            continue
        if _turbo_mtimes.get(name) not in (None, m):
            changed = True
        _turbo_mtimes[name] = m
    if changed or TURBO is None:
        try:
            for dep in ("integrations", "apply_ui_patch"):
                if dep in sys.modules:
                    importlib.reload(sys.modules[dep])
            TURBO = importlib.reload(TURBO) if TURBO is not None else importlib.import_module("turbo")
        except Exception:  # noqa: BLE001 - keep the last good copy
            pass


def turbo_now(quiet=False):
    _fresh_turbo()
    if TURBO is None:
        return {"ok": False, "problems": ["turbo.py could not be loaded"], "fixed": []}
    rep = TURBO.ensure(start_host=start_terminal, quiet=quiet)
    _turbo_state["report"] = rep
    return rep


def turbo_loop():
    time.sleep(20)                                   # let the model and the terminal start first
    while True:
        try:
            turbo_now(quiet=True)
        except Exception as e:  # noqa: BLE001
            _turbo_state["report"] = {"ok": False, "problems": [f"check failed: {e}"], "fixed": []}
        time.sleep(60)


class Handler(BaseHTTPRequestHandler):
    server_version = "StrataSwitcher/2"

    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json", *, extra=None):
        data = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(data)

    def _local_host(self):
        return self.headers.get("Host", "") in (f"127.0.0.1:{PORT}", f"localhost:{PORT}")

    def do_GET(self):
        if not self._local_host():
            return self._send(403, {"error": "forbidden"})
        if self.path in ("/", "/index.html"):
            return self._send(200, (C.HERE / "index.html").read_bytes(), "text/html; charset=utf-8")
        path = urlsplit(self.path).path
        if path in ("/alter", "/code", "/code/"):
            return self._send(303, b"", extra={"Location": workspace.PREFIX})
        if path == "/api/code-engine":
            return self._send(200, code_engine())
        if workspace.handles(path):
            return workspace.serve(self, code_engine)
        if self.path.startswith("/fonts/"):                      # Alter's fonts (the same files Strata serves)
            name = self.path[len("/fonts/"):]
            f = Path(AP.UI) / "fonts" / name
            if "/" in name or "\\" in name or not name.endswith(".woff2") or not f.is_file():
                return self._send(404, {"error": "not found"})
            return self._send(200, f.read_bytes(), "font/woff2")
        if self.path == "/api/status":
            return self._send(200, status())
        if self.path == "/api/turbo":
            return self._send(200, _turbo_state["report"] or {"ok": None, "fixed": [], "problems": [], "pending": True})
        self._send(404, {"error": "not found"})

    def do_POST(self):
        if self._local_host() and self.path.startswith(workspace.PREFIX):
            return workspace.serve(self, code_engine)
        # Only this page may change the server: a local Host, a same-origin Origin, and a custom header that a
        # cross-site form cannot send without a CORS preflight (which this server never answers).
        origin = self.headers.get("Origin")
        if not self._local_host() or self.headers.get("X-Strata-Switcher") != "1" or \
                (origin and origin not in (f"http://127.0.0.1:{PORT}", f"http://localhost:{PORT}")):
            return self._send(403, {"error": "forbidden"})
        if self.path == "/api/terminal":
            return self._send(200, start_terminal())
        if self.path == "/api/turbo":
            return self._send(200, turbo_now())
        m = re.fullmatch(r"/api/(switch|stop|start)", self.path)
        if not m:
            return self._send(404, {"error": "not found"})
        try:
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n) or b"{}") if n <= 4096 else {}
        except Exception:  # noqa: BLE001
            return self._send(400, {"error": "bad request"})
        code, out = start_action(m.group(1), body)
        self._send(code, out)


class SwitcherServer(ThreadingHTTPServer):
    allow_reuse_address = False

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


if __name__ == "__main__":
    threading.Thread(target=turbo_loop, daemon=True).start()
    SwitcherServer((HOST, PORT), Handler).serve_forever()
