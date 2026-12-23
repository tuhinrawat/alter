"""Launch the PolyStrata configs prepared by its Windows installer."""
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import subprocess
import time
from uuid import uuid4

import switcher_core as C

PORT = 8081
URL = f"http://127.0.0.1:{PORT}"
_install = C.AP.CFG.get("polystrata_dir")
INSTALL_DIR = Path(os.path.expandvars(_install)) if _install else Path(C.AP.ROOT).parent / "PolyStrata"
TERMINAL = INSTALL_DIR / "terminal"
PYTHON = TERMINAL / ".venv" / "Scripts" / "python.exe"
SERVER = TERMINAL / "serve" / "server.py"
PROCESS_FILE = C.HERE / "polystrata-process.json"
READY_FILE = C.HERE / "polystrata-ready.json"
LOG_FILE = C.HERE / "polystrata.log"


def read_object(path):
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def installed_models():
    """Use the model and context in each installed run config, including its chosen cache and drafter."""
    if not PYTHON.is_file() or not SERVER.is_file():
        return []
    models = []
    for path in sorted(TERMINAL.glob("strata-*.json")):
        cfg = read_object(path)
        args, exe, name = cfg.get("args"), cfg.get("exe"), cfg.get("model_name")
        if not isinstance(args, list) or not isinstance(exe, str) or not isinstance(name, str) or not name:
            continue
        cwd = cfg.get("cwd")
        if cwd and not isinstance(cwd, str):
            continue
        folder = Path(cwd) if cwd else TERMINAL
        if not (folder / exe).is_file():
            continue
        try:
            length = int(args[args.index("--max-context") + 1])
            source = args[args.index("--model") + 1] if "--model" in args else None
            if length <= 0 or (source and not (folder / source).is_file()):
                continue
        except (ValueError, TypeError, IndexError):
            continue
        context = f"{length // 1024}k" if length % 1024 == 0 else str(length)
        label = cfg.get("display_name") or name
        models.append({"id": path.stem, "label": str(label), "note": "Installed preset",
                       "model": name, "context": length, "contexts": [context]})
    return models


def creation_time(pid):
    """Check the Windows process identity before acting on a PID recorded by an earlier Switcher."""
    if os.name != "nt":
        return None
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel.GetProcessTimes.argtypes = (wintypes.HANDLE, *((ctypes.POINTER(wintypes.FILETIME),) * 4))
    kernel.GetProcessTimes.restype = wintypes.BOOL
    handle = kernel.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return None
    started, exited, system, user = (wintypes.FILETIME() for _ in range(4))
    try:
        if (kernel.GetProcessTimes(handle, *(ctypes.byref(t) for t in (started, exited, system, user)))
                and not (exited.dwHighDateTime or exited.dwLowDateTime)):
            return (started.dwHighDateTime << 32) | started.dwLowDateTime
    finally:
        kernel.CloseHandle(handle)
    return None


def owned_process():
    record = read_object(PROCESS_FILE)
    pid, started = record.get("pid"), record.get("created")
    if isinstance(pid, int) and pid > 0 and isinstance(started, int) and creation_time(pid) == started:
        return record
    return None


def engine_log(record):
    cfg = read_object(TERMINAL / f'{record["model"]}.json')
    name = cfg.get("log")
    return str(Path(cfg.get("cwd") or TERMINAL) / name) if isinstance(name, str) and name else ""


def health():
    data = C.fetch_json("/health", 0.6, base=URL)
    return data if isinstance(data, dict) and data.get("status") == "ok" else {}


def available(say):
    if C.port_in_use(PORT) and not owned_process():
        say(f"Port {PORT} is in use outside Switcher. Close that server before starting PolyStrata here.")
        return False
    return True


def stop(say):
    record = owned_process()
    if not record:
        PROCESS_FILE.unlink(missing_ok=True)
        READY_FILE.unlink(missing_ok=True)
        return True
    say(f"Stopping PolyStrata (process {record['pid']})")
    result = subprocess.run(["taskkill.exe", "/PID", str(record["pid"]), "/T", "/F"],
                            stdin=subprocess.DEVNULL, capture_output=True, timeout=20,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    until = time.monotonic() + 30
    while owned_process() or C.port_in_use(PORT):
        if time.monotonic() >= until:
            say(f"PolyStrata is still running or port {PORT} is busy (taskkill exit {result.returncode}).")
            return False
        time.sleep(0.25)
    PROCESS_FILE.unlink(missing_ok=True)
    READY_FILE.unlink(missing_ok=True)
    return True


def start(model, say, configure=None):
    config = TERMINAL / f'{model["id"]}.json'
    # Recheck the installed model and port after waiting for Strata to shut down.
    if model not in installed_models() or not available(say):
        say("The PolyStrata preset changed or is unavailable. Refresh Switcher and try again.")
        return False
    if configure is not None:
        configure(config)
    # Windows venv Python can start a child that publishes a different PID.
    # Only this launch knows its ready-file path. Keep tracking the launcher for shutdown.
    ready_path = READY_FILE.with_name(f"{READY_FILE.stem}-{uuid4().hex}{READY_FILE.suffix}")
    say(f'Starting {model["label"]} from {config.name}')
    cmd = [str(PYTHON), str(SERVER), "--engine", "strata", "--config", str(config),
           "--host", "127.0.0.1", "--port", str(PORT), "--ready-file", str(ready_path)]
    with LOG_FILE.open("w", encoding="utf-8") as log:
        proc = subprocess.Popen(cmd, cwd=TERMINAL, stdin=subprocess.DEVNULL, stdout=log,
                                stderr=subprocess.STDOUT, env=dict(os.environ, PYTHONUTF8="1", PYTHONUNBUFFERED="1"),
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    success = False
    try:
        started = creation_time(proc.pid)
        if started is None:
            say("Could not verify the new PolyStrata process.")
            return False
        pending = PROCESS_FILE.with_suffix(".tmp")
        pending.write_text(json.dumps({"pid": proc.pid, "created": started, "model": model["id"]}), encoding="utf-8")
        pending.replace(PROCESS_FILE)
        deadline = time.monotonic() + 900
        while proc.poll() is None and time.monotonic() < deadline:
            ready = read_object(ready_path)
            if (ready.get("api_url") == URL
                    and ready.get("model_id") == model["model"] and ready.get("model_state") == "ready"):
                h = health()
                if h.get("loaded") is True and h.get("model") == model["model"]:
                    if proc.poll() is not None:
                        break
                    if h.get("max_context") != model["context"]:
                        say(f'PolyStrata reported {h.get("max_context")} tokens, expected {model["context"]}.')
                        return False
                    say(f"PolyStrata is ready at {URL}/v1")
                    success = True
                    return True
            time.sleep(1)
        say(f"PolyStrata exited with code {proc.returncode}." if proc.returncode is not None
            else "PolyStrata did not become ready within 15 minutes.")
        with LOG_FILE.open("rb") as log:
            log.seek(-min(LOG_FILE.stat().st_size, 8192), os.SEEK_END)
            for line in log.read().decode("utf-8", errors="replace").splitlines()[-12:]:
                say(line)
        return False
    finally:
        ready_path.unlink(missing_ok=True)
        # Keep a successfully started server. On failure, use the owned process tree when available.
        if not success:
            if owned_process():
                stop(say)
            else:
                if proc.poll() is None:
                    proc.terminate()
                if read_object(PROCESS_FILE).get("pid") == proc.pid:
                    PROCESS_FILE.unlink(missing_ok=True)
