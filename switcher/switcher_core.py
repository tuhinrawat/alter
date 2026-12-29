"""Strata switcher, core: which models exist, how each is started and stopped, and the job that does it.

Two kinds of model:
  launch - started with Strata's own `strata launch` (the official engine); Strata tracks the server.
  serve  - started with `strata serve --profile CONFIG` (the self-built engine); this switcher tracks the server's
           process (serve.json) and stops it itself.
"""
import ctypes
import json
import os
import re
import socket
import subprocess
import threading
import time
import urllib.request
from pathlib import Path

STRATA_URL = "http://127.0.0.1:8080"
import os as _os, sys as _sys  # noqa: E401
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))
import alter_paths as AP  # noqa: E402  where Alter and Strata live (alter.json)
DATA_ROOT = Path(AP.STRATA_DATA)                       # Strata's data folder (terminal\current\bin\strata.cmd)
MODEL_ROOTS = [Path(p) for p in AP.MODEL_ROOTS]        # each is a `strata launch --data-dir`
STRATA_CMD = DATA_ROOT / "terminal" / "current" / "bin" / "strata.cmd"
HERE = Path(__file__).resolve().parent
LOG_FILE = HERE / "last-switch.log"
LAST_FILE = HERE / "last.json"          # what the switcher started last
SERVE_FILE = HERE / "serve.json"        # the process of a "serve" model this switcher started
SERVE_LOG = HERE / "serve.log"
CONTEXTS = ["32k", "64k", "128k", "256k"]
# Qwen4-35B-A3B is built for 1M tokens (Qwen3.8 models stop at 256K). Past 256K the conversation memory uses q4_0,
# half of int8's size: about 2.7 GB at 512K and 5.4 GB at 1M for Qwen4's 10 attention layers.
LONG_CONTEXTS = {"512k": 524288, "1m": 1048576}
QWEN4_CONTEXTS = CONTEXTS + list(LONG_CONTEXTS)
NEMOCHONK_MODEL_ID = "nemochonk-iq2-xxs"
NEMOCHONK_FILE = "NemoChonk-Nano-95B-A7B-Preview-GSQ-RCO-IQ2_XXS.gguf"
LAUNCH_CONFIG = re.compile(r"[A-Za-z0-9_-]+\.json")


def context_args(ctx):
    """The `strata launch` arguments for a context choice: long ones pass the token count and the smaller KV format."""
    if ctx in LONG_CONTEXTS:
        return ["--context", str(LONG_CONTEXTS[ctx]), "--kv", "q4_0"]
    return ["--context", ctx]

# folder name -> (family, model, label, note); a "serve" entry also names its run config and its contexts
KNOWN = {
    "Q2_0": ("qwen", "Q2_0", "Qwen3.8-Flash-Next Q2_0", "General use, fastest"),
    "IQ2_XS": ("qwen", "IQ2_XS", "Qwen3.8-Flash-Next IQ2_XS", "General use, a bit better quality"),
    "IQ3_XXS": ("qwen", "IQ3_XXS", "Qwen3.8-Flash-Next IQ3_XXS", "General use, great quality, slower"),
    "IQ3_S": ("qwen", "IQ3_S", "Qwen3.8-Flash-Next IQ3_S", "Best quality, slowest"),
    "coder-IQ1_M": ("coder", "IQ1_M", "Qwen3.8-Flash-Next Coder IQ1_M", "Coding: best local pick, fast"),
}
SERVE_MODELS = {} if not (HERE / "q4-selfbuilt.json").exists() else {     # optional: a self-built engine run config, kept locally
    "unsloth-UD-Q4_K_XL": dict(family="unsloth", model="UD-Q4_K_XL", label="Qwen3.8-Flash-Next Q4 (UD-Q4_K_XL)",
                               note="Higher precision; 40 GiB in RAM, the rest from T:. Self-built engine, about 20 tok/s",
                               config=HERE / "q4-selfbuilt.json", contexts=["32k"]),
}

# folder -> (family, file pattern, [(build, note)]): Strata's own .strata builds kept together in one folder
MULTI_BUILD = {
    "qwen4-35b-a3b": ("qwen4-35b-a3b", "Qwen4-35B-A3B-{build}.strata", [
        ("Compact", "Newest model; made for a 12 GB card: fastest, least RAM"),
        ("Balanced", "Newest model; more precision, more of it in RAM"),
        ("Ultra", "Newest model; most precision, most of it in RAM, slowest here"),
    ]),
}

# folder -> a community build in Strata's own format, started from its file (`strata launch --model-path`). It lies in the official folder,
# because Strata looks beside it for the word table, drafter and picture files the two share.
CUSTOM_BUILDS = {
    "qwen4-35b-a3b": dict(id="qwen4-35b-a3b-uncensored", family="qwen4-35b-a3b", model="balanced",
                                     file="Qwen4-35B-A3B-Balanced-v3-abliterated.strata", label="Qwen4-35B-A3B Uncensored",
                                     note="Balanced with far fewer refusals (SC117); check important answers", contexts=QWEN4_CONTEXTS),
}

state = {"busy": False, "action": None, "target": None, "started": None, "finished": None, "ok": None, "log": []}
lock = threading.Lock()


# ---------------------------------------------------------------------------------------------- models

def installed_models():
    """Models whose files are all downloaded (every .gguf has its .done marker), in both model folders."""
    out = []
    for root in MODEL_ROOTS:
        mdir = root / "models"
        if not mdir.is_dir():
            continue
        for d in sorted(mdir.iterdir()):
            if d.is_dir() and d.name in MULTI_BUILD:
                # one folder, several builds (Qwen4-35B-A3B: Compact, Balanced, Ultra .strata files beside a shared PLE)
                fam, pattern, builds = MULTI_BUILD[d.name]
                for build, note in builds:
                    f = d / pattern.format(build=build)
                    if f.exists() and Path(str(f) + ".done").exists():
                        out.append({"id": f"{d.name}-{build.lower()}", "kind": "launch", "family": fam, "model": build.lower(),
                                    "label": f"Qwen4-35B-A3B {build}", "note": note, "data_dir": str(root), "contexts": QWEN4_CONTEXTS})
                c = CUSTOM_BUILDS.get(d.name)
                if c and (d / c["file"]).is_file() and (d / (c["file"] + ".done")).exists():
                    out.append({**{k: c[k] for k in ("id", "family", "model", "label", "note", "contexts")},
                                "kind": "launch", "path": str(d / c["file"]), "data_dir": str(root)})
                continue
            if d.is_dir() and d.name == "nemochonk":
                f = d / NEMOCHONK_FILE
                if f.is_file() and f.with_name(f.name + ".done").is_file() and not any(
                    model["id"] == NEMOCHONK_MODEL_ID for model in out
                ):
                    out.append({"id": NEMOCHONK_MODEL_ID, "kind": "launch", "family": "nemochonk",
                                "model": "GSQ-RCO-IQ2_XXS", "label": "NemoChonk Nano 95B IQ2_XXS",
                                "note": "ISTA-DASLab GGUF", "data_dir": str(root), "contexts": CONTEXTS})
                continue
            ggufs = list(d.glob("*.gguf")) if d.is_dir() else []
            if not ggufs or not all(Path(str(g) + ".done").exists() for g in ggufs):
                continue
            if d.name in SERVE_MODELS:
                s = SERVE_MODELS[d.name]
                if not s["config"].exists():
                    continue
                exe = json.loads(s["config"].read_text()).get("exe", "")
                if not Path(exe).exists():
                    continue
                out.append({"id": d.name, "kind": "serve", "family": s["family"], "model": s["model"], "label": s["label"],
                            "note": s["note"], "data_dir": str(root), "contexts": s["contexts"]})
                continue
            if d.name in KNOWN:
                fam, model, label, note = KNOWN[d.name]
            elif d.name.startswith("coder-"):
                fam, model, label, note = "coder", d.name[6:], f"Coder {d.name[6:]}", ""
            elif d.name.startswith("unsloth-"):
                fam, model, label, note = "unsloth", d.name[8:], f"Qwen3.8-Flash-Next (Unsloth) {d.name[8:]}", ""
            else:
                fam, model, label, note = "qwen", d.name, f"Qwen3.8-Flash-Next {d.name}", ""
            out.append({"id": d.name, "kind": "launch", "family": fam, "model": model, "label": label, "note": note,
                        "data_dir": str(root), "contexts": CONTEXTS})
    return out


def preset_name(model_id, ctx):
    return "sw-" + re.sub(r"[^a-z0-9]+", "-", model_id.lower()).strip("-") + "-" + ctx


def saved_preset(name):
    path = Path(os.environ.get("APPDATA", "")) / "Strata" / "launch-presets" / f"{name}.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def last():
    try:
        d = json.loads(LAST_FILE.read_text(encoding="utf-8"))
        if d.get("kind") == "serve" and d.get("model") in SERVE_MODELS:
            return d
        if re.fullmatch(r"[a-z0-9-]+", d.get("preset") or ""):
            return {**d, "kind": "launch"}
    except Exception:  # noqa: BLE001
        pass
    return {"kind": "launch", "preset": "default"}


# ---------------------------------------------------------------------------------------------- processes

def fetch_json(path, timeout=2.0, *, base=STRATA_URL):
    try:
        with urllib.request.urlopen(base + path, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception:  # noqa: BLE001
        return None


def active_launch_log():
    """Resolve the standard engine log from the serving Strata config, never the last Switcher job."""
    config = fetch_json("/config", timeout=0.8)
    name = config.get("file") if isinstance(config, dict) else None
    if not isinstance(name, str) or not LAUNCH_CONFIG.fullmatch(name):
        return ""
    try:
        folder = (Path(AP.STRATA_HOME) / "launch").resolve()
        path = (folder / (name[:-5] + ".engine.log")).resolve()
        return str(path) if path.parent == folder and path.is_file() else ""
    except (OSError, RuntimeError):
        return ""


def pid_alive(pid):
    h = ctypes.windll.kernel32.OpenProcess(0x1000, False, int(pid))   # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return False
    code = ctypes.c_ulong()
    ok = ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code))
    ctypes.windll.kernel32.CloseHandle(h)
    return bool(ok) and code.value == 259                              # STILL_ACTIVE


def serve_pid():
    try:
        pid = int(json.loads(SERVE_FILE.read_text())["pid"])
        return pid if pid_alive(pid) else None
    except Exception:  # noqa: BLE001
        return None


def port_in_use(port):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.3):
            return True
    except OSError:
        return False


def wait_port_free(say, seconds=60):
    deadline = time.monotonic() + seconds
    while port_in_use(8080):
        if time.monotonic() >= deadline:
            say("Port 8080 is still listening. Close the Strata server before switching.")
            return False
        time.sleep(1)
    return True


def stop_serve(say):
    pid = serve_pid()
    if pid is None:
        SERVE_FILE.unlink(missing_ok=True)
        return True
    say(f"stopping the self-built server (process {pid})")
    subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
    SERVE_FILE.unlink(missing_ok=True)
    return wait_port_free(say)


def start_serve(model_id, say):
    cfg = SERVE_MODELS[model_id]["config"]
    say(f"starting the self-built engine with {cfg.name}")
    log = open(SERVE_LOG, "w", encoding="utf-8", errors="replace")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    p = subprocess.Popen(["cmd", "/c", str(STRATA_CMD), "serve", "--profile", str(cfg), "--port", "8080"],
                         stdout=log, stderr=subprocess.STDOUT, cwd=str(DATA_ROOT), creationflags=flags,
                         env=dict(os.environ, STRATA_DATA_DIR=str(DATA_ROOT), PYTHONUTF8="1"))
    SERVE_FILE.write_text(json.dumps({"pid": p.pid, "model": model_id}))
    t0, seen = time.time(), 0
    while time.time() - t0 < 900:
        try:
            lines = SERVE_LOG.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            lines = []
        for ln in lines[seen:]:
            if ln.strip():
                say(ln.strip())
        seen = len(lines)
        h = fetch_json("/health", 2.0)
        if h and h.get("loaded"):
            say("The model is loaded and answering. Ready: http://127.0.0.1:8080")
            return True
        if p.poll() is not None:
            say(f"the server stopped while starting (exit code {p.returncode})")
            SERVE_FILE.unlink(missing_ok=True)
            return False
        time.sleep(2)
    say("the server did not become ready in 15 minutes")
    return False


def run_strata(args, say):
    env = dict(os.environ, STRATA_DATA_DIR=str(DATA_ROOT), PYTHONUTF8="1")
    try:
        p = subprocess.Popen(["cmd", "/c", str(STRATA_CMD), *args], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             env=env, cwd=str(DATA_ROOT), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        buf = b""
        while True:
            chunk = p.stdout.read1(4096)
            if not chunk:
                break
            buf += chunk
            parts = re.split(rb"[\r\n]+", buf)
            buf = parts.pop()
            for raw in parts:
                if raw.strip():
                    say(raw.decode("utf-8", "replace").strip())
        if buf.strip():
            say(buf.decode("utf-8", "replace").strip())
        return p.wait() == 0
    except Exception as e:  # noqa: BLE001
        say(f"Could not run strata: {e}")
        return False


def stop_launch(say):
    """Stop a model `strata launch` started (the last preset this switcher used, then any other)."""
    lp = last()
    if lp["kind"] == "launch":
        run_strata(["launch", "--stop", "--preset", lp["preset"]], say)
    if fetch_json("/health", 1.0) is not None and serve_pid() is None:
        run_strata(["launch", "--stop"], say)
    return True


# ---------------------------------------------------------------------------------------------- jobs

def run_job(action, target, steps, on_ok=None):
    lines = []

    def say(msg):
        lines.append(msg)
        with lock:
            state["log"] = lines[-200:]

    with lock:
        state.update(busy=True, action=action, target=target, started=time.time(), finished=None, ok=None, log=[])
    ok = True
    for step in steps:
        try:
            ok = bool(step(say))
        except Exception as e:  # noqa: BLE001
            say(f"error: {e}")
            ok = False
        if not ok:
            break
    try:
        if ok and on_ok:
            on_ok()
        LOG_FILE.write_text("\n".join(lines), encoding="utf-8")
    except OSError as e:
        say(f"Could not save Switcher state: {e}")
        ok = False
    finally:
        with lock:
            state.update(busy=False, finished=time.time(), ok=ok, log=lines[-200:])
