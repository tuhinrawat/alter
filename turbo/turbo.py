"""turbo.py - keeps Strata "Turbo": our local additions on top of stock Strata, put back automatically.

`strata update` installs a fresh copy of Strata's page and can rewrite the model configs. ensure() checks and repairs, in
place and idempotently:
  1. the page add-ons (<Alter>\\ui-patch) in every installed Strata Control version, and that they are the current files;
  2. every model config (install\\ and launch\\): the web search (Exa) and terminal (shell) tools, the connectors and
     skills from the Integrations panel, the tool time limit, and
     the 2 GB GPU memory reserve;
  3. the persistent terminal and Code mode agent (<Alter>\\shell-tool\\terminal_host.py) is running.
The model switcher calls it every minute (quietly) and on the page's Turbo button. Nothing here restarts the model: a
config repair takes effect at the next model load, and the report says so.
"""
import hashlib
import json
import os
import subprocess
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
import os as _os, sys as _sys  # noqa: E401
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))
import alter_paths as AP  # noqa: E402  where Alter and Strata live (alter.json)
UI = AP.UI
SHELL = AP.HOST
STRATA = AP.STRATA_HOME
LOG = os.path.join(HERE, "turbo.log")
VRAM_RESERVE_MIB = "2048"
# the engine keeps 4 conversations in RAM; the short side requests of one computer task push a long chat out, which is then read again from the
# start (up to 84 s). The RAM they may take, and what stays free, is bounded by the engine's own options.
KEEP_CHATS = {"--vram-reserve-mib": VRAM_RESERVE_MIB, "--conversation-cache-slots": "16", "--conversation-cache-min-tokens": "1500"}
# web search goes through mcp_launch.py, which asks outbound.py before anything is sent
MCP = {"exa": {"command": AP.PYTHON, "args": ["-I", os.path.join(AP.HOST, "mcp_launch.py"), "--url", "exa", "https://mcp.exa.ai/mcp"]},
       "shell": {"command": AP.PYTHON, "args": ["-I", os.path.join(AP.HOST, "shell_mcp.py")]}}
MCP_TIMEOUT = 660
MCP_ROUNDS = 60             # how often one chat answer may use tools (Strata's own default is 8): a long job needs many

sys.path.insert(0, UI)
import apply_ui_patch as P      # noqa: E402  (the same file list and page tags the manual script uses)


def log(line):
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + line + "\n")
    except OSError:
        pass


def _sha(path):
    try:
        with open(path, "rb") as f:
            return hashlib.sha1(f.read()).hexdigest()
    except OSError:
        return None


def check_ui(metadata):
    """[(control version, problem)] for page add-ons that are missing or out of date."""
    out = []
    for web in P.web_dirs():
        ver = web.parent.parent.name
        try:
            html = (web / "index.html").read_text(encoding="utf-8")
        except OSError as e:
            out.append((ver, f"cannot read the page: {e}"))
            continue
        try:
            mon = (web / "monitor.html").read_text(encoding="utf-8")
        except OSError:
            mon = ""
        if P.JS_TAG not in html or P.CSS_TAG not in html or (P.EARLY_ANCHOR in html and P.EARLY_TAG not in html) or \
                (getattr(P, "MONITOR_ANCHOR", None) and P.MONITOR_ANCHOR in mon and P.MONITOR_TAG not in mon):
            out.append((ver, "add-ons not loaded by the page"))
            continue
        try:
            stamp = (web / P.BUILD_FILE).read_text(encoding="utf-8")
        except OSError:
            stamp = ""
        if stamp != P.build_script(metadata):
            out.append((ver, "page build information is missing or older"))
            continue
        for f in P.FILES + getattr(P, "FONTS", ()):
            name = os.path.basename(f)
            target = P.dest(web, f) if hasattr(P, "dest") else web / name
            if _sha(os.path.join(UI, f)) != _sha(str(target)):
                out.append((ver, f"{name} is missing or older"))
                break
    return out


def wanted_mcp():
    """(servers every config should have, a test for entries the Integrations panel manages)."""
    want = dict(MCP)
    ours = lambda name, cfg: False      # noqa: E731
    try:
        if SHELL not in sys.path:
            sys.path.insert(1, SHELL)
        import integrations as I
        want.update(I.config_entries())
        ours = I.ours
    except Exception as e:      # noqa: BLE001 - a broken panel must never cost the base tools
        log(f"integrations skipped: {e!r}")
    return want, ours


def configs():
    import glob
    files = glob.glob(os.path.join(STRATA, "install", "strata-*.json")) + glob.glob(os.path.join(STRATA, "launch", "*.json"))
    return [p for p in sorted(files) if not p.endswith((".choices.json", ".shared-settings.json", ".tune.json"))]


def config_problems(d):
    probs = []
    servers = d.get("mcp_servers") or {}
    wanted, ours = wanted_mcp()
    for name, want in wanted.items():
        if servers.get(name) != want:
            probs.append(f"{name} tool")
    for name, cfg in servers.items():
        if name not in wanted and ours(name, cfg):
            probs.append(f"{name} tool (switched off)")
    if (d.get("mcp") or {}).get("timeout_s") != MCP_TIMEOUT or (d.get("mcp") or {}).get("max_rounds") != MCP_ROUNDS:
        probs.append("tool time limit")
    ua = d.get("user_args") or []
    for flag, value in KEEP_CHATS.items():
        if flag not in ua or ua[ua.index(flag) + 1:ua.index(flag) + 2] != [value]:
            probs.append("GPU memory reserve" if flag == "--vram-reserve-mib" else "memory for conversations")
    return probs


def configure_mcp(d):
    """Attach the same Alter tools without changing an engine's model settings."""
    wanted, ours = wanted_mcp()
    servers = d.setdefault("mcp_servers", {})
    for name in [n for n, c in servers.items() if n not in wanted and ours(n, c)]:
        del servers[name]
    servers.update(wanted)
    d.setdefault("mcp", {}).update(timeout_s=MCP_TIMEOUT, max_rounds=MCP_ROUNDS)
    return d


def fix_config(path, d):
    configure_mcp(d)
    ua = list(d.get("user_args") or [])
    for flag in KEEP_CHATS:
        while flag in ua:
            i = ua.index(flag)
            del ua[i:i + 2]
    d["user_args"] = ua + [x for kv in KEEP_CHATS.items() for x in kv]
    tmp = path + ".turbo-tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(json.dumps(d, indent=1) + "\n")
    os.replace(tmp, path)


STOCK_CSP = 'PAGE_CSP = "frame-src \'none\'"'
# M7 Preview: the page may frame LOCAL addresses only (your running app), never a website. Strata's own sandboxed previews
# (srcdoc) are not affected.
TURBO_CSP = 'PAGE_CSP = "frame-src http://localhost:* http://127.0.0.1:*"'
OLDER_TURBO_CSP = ['PAGE_CSP = "frame-src http://localhost:* http://127.0.0.1:* http://[::1]:*"']   # browsers reject [::1] here


def ensure_csp():
    """[(version, changed?)] after making every Strata Control's page header allow local preview frames."""
    out = []
    for web in P.web_dirs():
        f = web.parent / "server_parts" / "engines.py"
        try:
            src = f.read_text(encoding="utf-8")
        except OSError:
            continue
        for o in OLDER_TURBO_CSP:
            if o in src:
                src = src.replace(o, STOCK_CSP, 1)
        if TURBO_CSP in src:
            out.append((web.parent.parent.name, False))
        elif STOCK_CSP in src:
            if not (f.parent / "engines.py.pre-turbo").exists():
                (f.parent / "engines.py.pre-turbo").write_text(src, encoding="utf-8")
            f.write_text(src.replace(STOCK_CSP, TURBO_CSP, 1), encoding="utf-8")
            out.append((web.parent.parent.name, True))
    return out


def host_ok():
    try:
        with urllib.request.urlopen("http://127.0.0.1:8092/health", timeout=3) as r:
            return json.loads(r.read()).get("ok") is True
    except Exception:      # noqa: BLE001
        return False


def running_config():
    """The config file the running Strata server was started with (to say whether a reload is needed)."""
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command",
                              "(Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | Where-Object { $_.CommandLine -match 'serve.server' }).CommandLine"],
                             capture_output=True, text=True, timeout=20, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        i = out.find("--config ")
        return out[i + 9:].split(" --")[0].strip() if i >= 0 else None
    except Exception:      # noqa: BLE001
        return None


def ensure(start_host=None, quiet=False):
    """Repair the Alter installation and report its problems and expected build identifiers."""
    fixed, problems = [], []
    # 1. page add-ons
    metadata = None
    try:
        metadata = P.build_metadata()
        bad = check_ui(metadata)
        if bad:
            for web in P.web_dirs():
                P.apply(web, metadata)
            fixed.append("page add-ons re-applied to Strata " + ", ".join(sorted({v for v, _ in bad})))
            problems.extend(f"page {v}: {why}" for v, why in check_ui(metadata))
    except Exception as e:      # noqa: BLE001
        problems.append(f"could not check or re-apply the page add-ons: {e}")
    # 2. model configs
    touched = []
    for p in configs():
        try:
            d = json.loads(open(p, encoding="utf-8-sig").read())
        except (OSError, ValueError):
            continue
        if not isinstance(d, dict) or "args" not in d:
            continue
        probs = config_problems(d)
        if probs:
            try:
                fix_config(p, d)
                touched.append(p)
                fixed.append(f"{os.path.basename(p)}: {', '.join(probs)}")
            except OSError as e:
                problems.append(f"{os.path.basename(p)}: {e}")
    needs_reload = False
    if touched:
        rc = running_config()
        needs_reload = bool(rc and any(os.path.normcase(rc) == os.path.normcase(t) for t in touched))
    # 3. the page header that lets the Preview panel show your local app
    try:
        changed = [v for v, c in ensure_csp() if c]
        if changed:
            fixed.append("local preview allowed in Strata " + ", ".join(changed) + " (takes effect at the next model load)")
            needs_reload = True
    except OSError as e:
        problems.append(f"could not allow the local preview: {e}")
    # 4. the terminal / Code mode agent
    if not host_ok():
        if start_host:
            try:
                start_host()
                fixed.append("terminal and Code mode agent started")
            except Exception as e:      # noqa: BLE001
                problems.append(f"could not start the terminal: {e}")
        if not host_ok():
            problems.append("the terminal and Code mode agent are not running")
    # 5. Alter Remote: while it is on, its gateway must run (Tailscale publishes it; see <Alter>\\remote)
    if os.path.exists(os.path.join(AP.REMOTE, "enabled")):
        try:
            if SHELL not in sys.path:
                sys.path.insert(1, SHELL)
            import remote as R
            if not R.gateway_up():
                if R.start_gateway():
                    fixed.append("Alter Remote gateway started")
                else:
                    problems.append("the Alter Remote gateway does not start (remote\\gateway.log)")
        except Exception as e:      # noqa: BLE001
            problems.append(f"Alter Remote check failed: {e}")
    rep = {"ok": not problems, "fixed": fixed, "problems": problems, "needs_reload": needs_reload,
           "versions": [w.parent.parent.name for w in P.web_dirs()], "deployment": metadata, "time": time.time()}
    if fixed or problems or not quiet:
        log(json.dumps({k: rep[k] for k in ("ok", "fixed", "problems", "needs_reload")}))
    return rep


if __name__ == "__main__":
    print(json.dumps(ensure(), indent=1))
