"""integrations.py - the Integrations panel's backend: connectors (MCP servers) and skills, served by terminal_host.py.

State: <Alter>\\integrations\\installed.json  {"items": [...], "skills": [...]}   - never a secret
Secrets: Windows Credential Manager, "Strata/integration/<id>/<KEY>"                  - the page can only see set / last 4
Strata's run configs get one entry per enabled connector (written by Turbo, see config_entries) that starts it through
mcp_launch.py, plus the skills server. Strata reads its tools when a model loads, so changes take effect on a reload.
"""
import model_backend
import base64
import io
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
import frontier_keys as K   # noqa: E402
import market as M          # noqa: E402

import os as _os, sys as _sys  # noqa: E401
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))
import alter_paths as AP  # noqa: E402  where Alter and Strata live (alter.json)
ROOT = AP.INTEGRATIONS
CATALOG = os.path.join(ROOT, "catalog.json")
INSTALLED = os.path.join(ROOT, "installed.json")
SKILLS = os.path.join(ROOT, "skills")
PY = AP.PYTHON
LAUNCH = os.path.join(HERE, "mcp_launch.py")
SKILLS_MCP = os.path.join(HERE, "skills_mcp.py")
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,30}$")
BUILTIN = {"exa", "shell", "skills"}
lock = threading.Lock()


def catalog():
    try:
        return json.load(open(CATALOG, encoding="utf-8"))["items"]
    except (OSError, ValueError, KeyError):
        return []


def state():
    try:
        d = json.load(open(INSTALLED, encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d.setdefault("items", [])
    d.setdefault("skills", [])
    return d


def save(d):
    os.makedirs(ROOT, exist_ok=True)
    tmp = INSTALLED + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=1)
    os.replace(tmp, INSTALLED)


def target(iid, key):
    return f"Strata/integration/{iid}/{key}"


def secret_status(it):
    out = {}
    for s in it.get("secrets") or []:
        v = K.get_cred(target(it["id"], s["key"]))
        out[s["key"]] = {"set": bool(v), "last4": v[-4:] if v and len(v) > 8 else ""}
    return out


def ready(it):
    st = secret_status(it)
    return all(st[s["key"]]["set"] or s.get("optional") for s in it.get("secrets") or [])


# ------------------------------------------------------------------ what Strata's configs should contain
def config_entries():
    """{server name: config} for every enabled, ready connector, plus the skills server. Used by Turbo."""
    out = {"skills": {"command": PY, "args": ["-I", SKILLS_MCP]}}
    for it in state()["items"]:
        if not it.get("enabled", True) or not ready(it):
            continue
        out[it["id"]] = {"command": PY, "args": ["-I", LAUNCH, it["id"]]}      # also without a key: the launcher holds the lock (outbound.py)
    return out


def ours(name, cfg):
    """Config entries this panel manages (so Turbo may remove them when they are switched off or removed)."""
    if name == "skills":
        return True
    args = (cfg or {}).get("args") or []
    return any(str(a).endswith("mcp_launch.py") for a in args) or name in {i["id"] for i in state()["items"]} \
        or name in set(state().get("ever", []))


# ------------------------------------------------------------------ test: start it and list its tools
def _rpc_client(cmd, timeout):
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    replies, err = {}, []
    def reader():
        for raw in p.stdout:
            try:
                m = json.loads(raw)
            except ValueError:
                continue
            if isinstance(m, dict) and m.get("id") is not None:
                replies[m["id"]] = m
    def errs():
        for raw in p.stderr:
            err.append(raw.decode("utf-8", "replace").rstrip())
            del err[:-30]
    threading.Thread(target=reader, daemon=True).start()
    threading.Thread(target=errs, daemon=True).start()
    def ask(mid, method, params, wait):
        p.stdin.write((json.dumps({"jsonrpc": "2.0", "id": mid, "method": method, "params": params}) + "\n").encode())
        p.stdin.flush()
        end = time.time() + wait
        while time.time() < end:
            if mid in replies:
                return replies[mid]
            if p.poll() is not None:
                time.sleep(0.3)
                if mid in replies:
                    return replies[mid]
                raise RuntimeError("it stopped: " + (" | ".join(err[-4:]) or f"exit code {p.returncode}"))
            time.sleep(0.1)
        raise RuntimeError("no answer in time" + (": " + " | ".join(err[-3:]) if err else ""))
    try:
        init = ask(1, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                     "clientInfo": {"name": "strata-panel", "version": "1"}}, timeout)
        if "error" in init:
            raise RuntimeError(init["error"].get("message", "initialize failed"))
        p.stdin.write((json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n").encode())
        p.stdin.flush()
        tl = ask(2, "tools/list", {}, 60)
        if "error" in tl:
            raise RuntimeError(tl["error"].get("message", "tools/list failed"))
        info = (init.get("result") or {}).get("serverInfo") or {}
        return {"ok": True, "server": info, "tools": [{"name": t.get("name"), "description": (t.get("description") or "")[:200]}
                                                     for t in (tl.get("result") or {}).get("tools", [])]}
    finally:
        try:
            p.kill()
        except OSError:
            pass


def test(iid):
    it = next((i for i in state()["items"] if i["id"] == iid), None)
    if not it:
        return {"ok": False, "error": "not installed"}
    if not ready(it):
        return {"ok": False, "error": "add the required key first"}
    t0 = time.time()
    try:
        r = _rpc_client([PY, "-I", LAUNCH, iid], 240 if it["kind"] == "npx" else 45)
    except Exception as e:      # noqa: BLE001
        r = {"ok": False, "error": str(e)[:500]}
    r["secs"] = round(time.time() - t0, 1)
    with lock:
        d = state()
        for i in d["items"]:
            if i["id"] == iid:
                i["last_test"] = {"time": time.time(), "ok": r["ok"], "tools": len(r.get("tools") or []),
                                  "error": r.get("error")}
        save(d)
    return r


# ------------------------------------------------------------------ connectors: add, keys, switch, remove
def add(body):
    """Add a catalog connector ({"id": ...}) or your own ({"custom": {...}}), with its settings and keys."""
    cat = {c["id"]: c for c in catalog()}
    if body.get("custom"):
        c = body["custom"]
        name = (c.get("name") or "").strip()[:40]
        iid = re.sub(r"[^a-z0-9-]+", "-", name.lower()).strip("-")[:30]
        if not name or not ID_RE.match(iid or "") or iid in BUILTIN:
            return 400, {"error": "give it a short name (letters and numbers)"}
        if c.get("kind") == "url":
            url = (c.get("url") or "").strip()
            if not re.match(r"^https://[^\s]+$|^http://(127\.0\.0\.1|localhost)(:\d+)?/[^\s]*$", url):
                return 400, {"error": "the address must start with https:// (or be a local http://127.0.0.1 address)"}
            it = {"id": iid, "name": name, "kind": "url", "url": url, "custom": True}
        elif c.get("kind") == "command":
            cmd = (c.get("command") or "").strip()
            args = c.get("args") or []
            if isinstance(args, str):
                args = [a for a in re.findall(r'"[^"]*"|\S+', args)]
                args = [a.strip('"') for a in args]
            if not cmd:
                return 400, {"error": "give the command that starts the server"}
            it = {"id": iid, "name": name, "kind": "npx", "package": args[1] if cmd in ("npx", "npx.cmd") and len(args) > 1
                  and args[0] == "-y" else None, "custom": True}
            if cmd in ("npx", "npx.cmd") and args[:1] == ["-y"] and len(args) > 1:
                it.update(package=args[1], args=args[2:])
            else:
                it = {"id": iid, "name": name, "kind": "command", "command": cmd, "args": args, "custom": True}
        else:
            return 400, {"error": "kind must be url or command"}
        it["secrets"] = []
        for s in c.get("secrets") or []:
            key = re.sub(r"[^A-Z0-9_]", "_", (s.get("key") or "").upper())[:40]
            if not key:
                continue
            sec = {"key": key, "label": s.get("label") or key, **({"optional": True} if s.get("optional") else {})}
            if it["kind"] == "url":
                sec.update(header=s.get("header") or "Authorization", prefix=s.get("prefix", "Bearer "))
            else:
                sec["env"] = key
            it["secrets"].append(sec)
        it.update(category="Your own", icon="🔌", about=c.get("about") or "Added by you.",
                  access=["Whatever this server's tools can do"], sends="Whatever Qwen sends to its tools")
    else:
        base = cat.get(body.get("id"))
        if not base:
            return 404, {"error": "unknown integration"}
        it = json.loads(json.dumps(base))
        if it["kind"] == "npx" and not (shutil.which("npx.cmd") or shutil.which("npx")):
            return 400, {"error": "this one needs Node.js, which is not installed"}
    vals = {}
    for f in it.get("fields") or []:
        v = (body.get("values") or {}).get(f["key"])
        if f.get("type") == "lines":
            v = [x.strip() for x in str(v or "").splitlines() if x.strip()]
            if f["key"] == "folders":
                bad = [x for x in v if not os.path.isdir(x)]
                if bad:
                    return 400, {"error": "these folders do not exist: " + ", ".join(bad)}
                if not v:
                    return 400, {"error": "list at least one folder"}
        vals[f["key"]] = v
    if vals:
        it["values"] = vals
    it["enabled"] = True
    it["added"] = time.time()
    for s in it.get("secrets") or []:
        v = ((body.get("secrets") or {}).get(s["key"]) or "").strip()
        if v:
            K.set_cred(target(it["id"], s["key"]), v, f"Strata integration {it['name']}")
    with lock:
        d = state()
        d["items"] = [i for i in d["items"] if i["id"] != it["id"]] + [it]
        d["ever"] = sorted(set(d.get("ever", [])) | {it["id"]})
        save(d)
    return 200, {"ok": True, "item": view(it)}


def view(it):
    v = {k: it.get(k) for k in ("id", "name", "kind", "category", "icon", "about", "access", "sends", "tip", "url", "package",
                                "command", "args", "enabled", "custom", "last_test", "values", "fields")}
    v["secrets"] = [{**{k: s.get(k) for k in ("key", "label", "optional", "help")}, **secret_status(it).get(s["key"], {})}
                    for s in it.get("secrets") or []]
    v["ready"] = ready(it)
    return v


def set_secret(body):
    d = state()
    it = next((i for i in d["items"] if i["id"] == body.get("id")), None)
    s = next((s for s in (it or {}).get("secrets") or [] if s["key"] == body.get("key")), None)
    if not s:
        return 404, {"error": "unknown key"}
    v = (body.get("value") or "").strip()
    if v:
        K.set_cred(target(it["id"], s["key"]), v, f"Strata integration {it['name']}")
    else:
        K.delete_cred(target(it["id"], s["key"]))
    return 200, {"ok": True, "item": view(it)}


def toggle(body):
    with lock:
        d = state()
        for i in d["items"]:
            if i["id"] == body.get("id"):
                i["enabled"] = bool(body.get("enabled"))
                save(d)
                return 200, {"ok": True, "item": view(i)}
    return 404, {"error": "not installed"}


def remove(body):
    with lock:
        d = state()
        it = next((i for i in d["items"] if i["id"] == body.get("id")), None)
        if not it:
            return 404, {"error": "not installed"}
        for s in it.get("secrets") or []:
            K.delete_cred(target(it["id"], s["key"]))
        d["items"] = [i for i in d["items"] if i["id"] != it["id"]]
        save(d)
    return 200, {"ok": True}


# ------------------------------------------------------------------ skills
MAX_ZIP = 25 << 20
MAX_SKILL_FILES = 300
SCRIPT_EXT = (".py", ".ps1", ".bat", ".cmd", ".sh", ".js", ".mjs", ".ts", ".exe", ".dll", ".vbs")


def _meta(text):
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n", text, re.S)
    out = {}
    for line in (m.group(1).splitlines() if m else []):
        k, _, v = line.partition(":")
        if k.strip() and v.strip():
            out[k.strip().lower()] = v.strip().strip("'\"")
    return out


def skills():
    st = {s["name"]: s for s in state()["skills"]}
    out = []
    if os.path.isdir(SKILLS):
        for name in sorted(os.listdir(SKILLS)):
            p = os.path.join(SKILLS, name, "SKILL.md")
            if not os.path.isfile(p):
                continue
            meta = _meta(open(p, encoding="utf-8", errors="replace").read(4000))
            files = [os.path.join(d, f) for d, _, fs in os.walk(os.path.join(SKILLS, name)) for f in fs]
            out.append({"name": name, "title": meta.get("name", name), "description": meta.get("description", ""),
                        "enabled": st.get(name, {}).get("enabled", True), "source": st.get(name, {}).get("source", ""),
                        "files": len(files), "scripts": sum(f.lower().endswith(SCRIPT_EXT) for f in files)})
    return out


def _safe_name(n):
    n = re.sub(r"[^a-z0-9-]+", "-", (n or "").lower()).strip("-")[:40]
    return n if n and ID_RE.match(n[:31]) else None


def _install_tree(files, source):
    """files: {relative path: bytes} of ONE skill (SKILL.md at the root). Returns the installed skill's name."""
    if "SKILL.md" not in files:
        raise ValueError("no SKILL.md at the top of the skill")
    meta = _meta(files["SKILL.md"].decode("utf-8", "replace"))
    name = _safe_name(meta.get("name") or source.rstrip("/").split("/")[-1])
    if not name:
        raise ValueError("the skill needs a name (front matter 'name:')")
    if len(files) > MAX_SKILL_FILES:
        raise ValueError(f"too many files ({len(files)})")
    dest = os.path.join(SKILLS, name)
    tmp = dest + ".installing"
    shutil.rmtree(tmp, ignore_errors=True)
    for rel, data in files.items():
        rel = rel.replace("\\", "/")
        if rel.startswith("/") or ".." in rel.split("/") or ":" in rel:
            continue
        p = os.path.join(tmp, *rel.split("/"))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(data)
    if os.path.isdir(dest):
        shutil.rmtree(dest)
    os.replace(tmp, dest)
    with lock:
        d = state()
        d["skills"] = [s for s in d["skills"] if s["name"] != name] + [{"name": name, "enabled": True, "source": source,
                                                                         "added": time.time()}]
        save(d)
    return name


def _skills_in_zip(blob, sub=""):
    z = zipfile.ZipFile(io.BytesIO(blob))
    names = [n for n in z.namelist() if not n.endswith("/")]
    root = os.path.commonprefix([n.split("/")[0] + "/" for n in names]) if names and all("/" in n for n in names) else ""
    sub = (root + sub.strip("/") + "/") if sub else root
    roots = sorted({n[:-len("SKILL.md")] for n in names if n.startswith(sub) and n.endswith("/SKILL.md") or n == sub + "SKILL.md"})
    roots = [r for r in roots if not any(r != o and r.startswith(o) for o in roots)]       # outermost skills only
    out = []
    for r in roots[:50]:
        files = {n[len(r):]: z.read(n) for n in names if n.startswith(r) and z.getinfo(n).file_size < (5 << 20)}
        out.append(files)
    return out


def install_skill(body):
    try:
        if body.get("text"):
            text = body["text"]
            if not text.lstrip().startswith("---"):
                nm = _safe_name(body.get("name"))
                if not nm:
                    return 400, {"error": "give the skill a name"}
                text = f"---\nname: {nm}\ndescription: {body.get('description') or nm}\n---\n\n" + text
            return 200, {"ok": True, "installed": [_install_tree({"SKILL.md": text.encode()}, "typed in")]}
        if body.get("zip_b64"):
            blob = base64.b64decode(body["zip_b64"])
            if len(blob) > MAX_ZIP:
                return 400, {"error": "the zip is larger than 25 MB"}
            trees, src = _skills_in_zip(blob), body.get("filename") or "uploaded zip"
        elif body.get("url"):
            url = body["url"].strip()
            m = re.match(r"^https://github\.com/([\w.-]+)/([\w.-]+?)(?:\.git)?(?:/(?:tree|blob)/([^/]+)(?:/(.*))?)?/?$", url)
            if not m:
                return 400, {"error": "paste a GitHub link like https://github.com/owner/repo or .../tree/main/skills/name"}
            owner, repo, ref, sub = m.groups()
            sub = (sub or "").removesuffix("SKILL.md").strip("/")
            zurl = f"https://codeload.github.com/{owner}/{repo}/zip/{'refs/heads/' + ref if ref else 'HEAD'}"
            req = urllib.request.Request(zurl, headers={"User-Agent": "strata-integrations"})
            with urllib.request.urlopen(req, timeout=60) as r:
                blob = r.read(MAX_ZIP + 1)
            if len(blob) > MAX_ZIP:
                return 400, {"error": "that repository is larger than 25 MB; link to the skill's own folder instead"}
            trees, src = _skills_in_zip(blob, sub), url
        else:
            return 400, {"error": "nothing to install"}
        if not trees:
            return 400, {"error": "no SKILL.md found there"}
        names = [_install_tree(t, src) for t in trees]
        return 200, {"ok": True, "installed": names}
    except (ValueError, zipfile.BadZipFile) as e:
        return 400, {"error": str(e)}
    except OSError as e:
        return 502, {"error": f"could not download it: {e}"}


def market_skill(body):
    """Installs one skill found in the catalog, from its GitHub repository."""
    source, skill = str(body.get("source") or ""), str(body.get("skill") or "")
    try:
        return 200, {"ok": True, "installed": [_install_tree(M.skill_files(source, skill), f"https://github.com/{source} ({skill})")]}
    except (M.MarketError, ValueError, zipfile.BadZipFile, OSError) as e:
        return 400, {"error": str(e)}


def skill_toggle(body):
    with lock:
        d = state()
        names = {s["name"] for s in d["skills"]}
        if body.get("name") not in names and not os.path.isdir(os.path.join(SKILLS, body.get("name") or "-")):
            return 404, {"error": "no such skill"}
        d["skills"] = [s for s in d["skills"] if s["name"] != body["name"]] + \
            [{**next((s for s in d["skills"] if s["name"] == body["name"]), {"name": body["name"]}), "enabled": bool(body.get("enabled"))}]
        save(d)
    return 200, {"ok": True}


def skill_remove(body):
    n = body.get("name") or ""
    p = os.path.realpath(os.path.join(SKILLS, n))
    if not n or os.path.dirname(p) != os.path.realpath(SKILLS) or not os.path.isdir(p):
        return 404, {"error": "no such skill"}
    shutil.rmtree(p)
    with lock:
        d = state()
        d["skills"] = [s for s in d["skills"] if s["name"] != n]
        save(d)
    return 200, {"ok": True}


def skill_text(name):
    p = os.path.realpath(os.path.join(SKILLS, name or "-", "SKILL.md"))
    if not p.startswith(os.path.realpath(SKILLS) + os.sep) or not os.path.isfile(p):
        return 404, {"error": "no such skill"}
    return 200, {"name": name, "text": open(p, encoding="utf-8", errors="replace").read(60000)}


# ------------------------------------------------------------------ live state and reload
def live():
    try:
        with urllib.request.urlopen(model_backend.active().base + "/mcp", timeout=5) as r:
            d = json.loads(r.read())
        return {s.get("name"): {"status": s.get("status"), "error": s.get("error"),
                                "tools": len(s["tools"]) if isinstance(s.get("tools"), list) else s.get("tools")}
                for s in d.get("servers", [])}
    except Exception:      # noqa: BLE001
        return None


def _switcher(method, path, body=None):
    req = urllib.request.Request(AP.SWITCHER_URL + path, method=method,
                                 data=json.dumps(body or {}).encode() if method == "POST" else None,
                                 headers={"Content-Type": "application/json", "X-Strata-Switcher": "1"})
    with urllib.request.urlopen(req, timeout=180) as r:
        return json.loads(r.read())


def reload_model(force=False):
    """Write the configs now (Turbo), then reload the selected engine so it picks up the tools."""
    st = _switcher("GET", "/api/status")
    srv, pre = st.get("server") or {}, st.get("preset") or {}
    if not srv.get("up"):
        _switcher("POST", "/api/turbo")
        return 200, {"ok": True, "message": "Saved. The integrations load with the next model."}
    if srv.get("state") == "generating" and not force:
        return 409, {"error": "Qwen is busy answering. Try again when it finishes, or reload anyway.", "busy": True}
    if (st.get("job") or {}).get("busy"):
        return 409, {"error": "Wait until Switcher finishes loading the model.", "busy": True}
    if srv.get("engine") == "polystrata":
        model = srv.get("model_id")
        choices = (st.get("polystrata") or {}).get("models", [])
        current = next((m for m in choices if m["id"] == model and m["context"] == srv.get("context")), None)
        if current is None:
            return 409, {"error": "Load this PolyStrata model through Switcher before reloading its tools."}
        _switcher("POST", "/api/switch", {"engine": "polystrata", "model": model, "context": current["contexts"][0]})
        return 200, {"ok": True, "message": f"Reloading {current['label']} with its current tools."}
    low = lambda v: str(v or "").lower()      # noqa: E731
    m = next((m for m in st.get("models", []) if m.get("id") == srv.get("model")), None) \
        or next((m for m in st.get("models", []) if low(m.get("family")) == low(pre.get("family"))
                 and low(m.get("model")) == low(pre.get("model"))), None)
    if not m:
        return 500, {"error": "could not tell which model is loaded"}
    n = int(srv.get("context") or pre.get("context") or 0)
    label = (f"{n // 1048576}m" if n >= 1048576 and n % 1048576 == 0 else f"{n // 1024}k")
    if label not in (m.get("contexts") or []):
        return 500, {"error": f"the loaded context ({label}) is not one the switcher offers for this model"}
    _switcher("POST", "/api/turbo")
    threading.Thread(target=_restart, daemon=True).start()       # Strata skips a switch to the same choices: stop, then start
    return 200, {"ok": True, "message": f"Reloading {m.get('label', m['id'])} at {label}; the tools are ready in about a minute."}


def _restart():
    def wait(cond, secs):
        end = time.time() + secs
        while time.time() < end:
            try:
                if cond(_switcher("GET", "/api/status")):
                    return True
            except Exception:      # noqa: BLE001
                pass
            time.sleep(2)
        return False
    try:
        _switcher("POST", "/api/stop")
        wait(lambda st: not (st.get("job") or {}).get("busy") and not (st.get("server") or {}).get("up"), 120)
        _switcher("POST", "/api/start")
    except Exception as e:      # noqa: BLE001
        print(f"[integrations] reload failed: {e!r}", file=sys.stderr)


def overview():
    lv = live()
    want = config_entries()
    items = []
    for it in state()["items"]:
        v = view(it)
        v["live"] = (lv or {}).get(it["id"])
        v["needs_reload"] = lv is not None and ((it["id"] in want) != (it["id"] in lv))
        items.append(v)
    sk = skills()
    skills_live = (lv or {}).get("skills")
    return {"catalog": catalog(), "items": items, "skills": sk, "skills_live": skills_live,
            "needs_reload": lv is not None and (any(i["needs_reload"] for i in items) or (("skills" in want) != ("skills" in lv))),
            "strata_up": lv is not None, "node": bool(shutil.which("npx.cmd") or shutil.which("npx")),
            "builtin": {k: (lv or {}).get(k) for k in ("exa", "shell")}}


def handle(method, path, q, body):
    p = path[len("/integrations"):]
    if method == "GET":
        if p == "/overview":
            return 200, overview()
        if p == "/skill":
            return skill_text(q("name"))
        if p == "/search":
            return 200, M.search(q("q"))
        if p == "/picks":
            return 200, {"picks": M.picks()}
        if p == "/look":
            try:
                return 200, M.look(q("source"), q("skill"))
            except (M.MarketError, zipfile.BadZipFile) as e:
                return 400, {"error": str(e)}
        return 404, {"error": "not found"}
    routes = {"/add": add, "/secret": set_secret, "/toggle": toggle, "/remove": remove, "/skill/install": install_skill, "/market/skill": market_skill,
              "/skill/toggle": skill_toggle, "/skill/remove": skill_remove}
    if p in routes:
        return routes[p](body)
    if p == "/test":
        r = test(body.get("id"))
        return 200, r
    if p == "/reload":
        return reload_model(bool(body.get("force")))
    return 404, {"error": "not found"}
