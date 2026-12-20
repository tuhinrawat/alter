"""frontier.py - Strata's link to frontier models: OpenRouter, the Claude API, or the Claude Code CLI (your Claude plan).

Local Qwen does the work; a frontier model is asked only at chosen points (M3 on: final check, rescue, plan). Every call
goes through call(), which:
  1. refuses unless the level allows it, the project is opted in, and the budgets (session / day / month) have room;
  2. removes secrets (API keys, tokens, private keys, passwords) and never sends excluded files;
  3. saves exactly what was sent (<Alter>\\projects-data\\frontier\\sent\\<id>.json) and the cost (ledger.jsonl);
  4. asks the provider (OpenRouter with no-data-collection routing; Claude through the official SDK) and returns the answer.
Keys live in Windows Credential Manager (frontier_keys.py).
"""
import fnmatch
import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request
import uuid

import frontier_keys as K
import providers as P

import os as _os, sys as _sys  # noqa: E401
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))
import alter_paths as AP  # noqa: E402  where Alter and Strata live (alter.json)
DIR = os.path.join(AP.PROJECTS_DATA, "frontier")
SENT = os.path.join(DIR, "sent")
SETTINGS_FILE = os.path.join(DIR, "settings.json")
LEDGER = os.path.join(DIR, "ledger.jsonl")
lock = threading.RLock()
log = print                                  # replaced by terminal_host's log in init()

DEFAULTS = {
    "level": "light",                        # off | on_demand | light | full
    "provider": "openrouter",                # openrouter | anthropic | claude_cli
    "budgets": {"session": 1.0, "day": 5.0, "month": 20.0},
    "models": {
        "openrouter": {"judge": "anthropic/claude-opus-5.5", "checker": "anthropic/claude-haiku-5.5"},
        "anthropic": {"judge": "claude-opus-5-5", "checker": "claude-haiku-5-5"},
        "claude_cli": {"judge": "opus", "checker": "haiku"},
        "openai": {"judge": "", "checker": ""},
        "gemini": {"judge": "", "checker": ""},
        "custom": {"judge": "", "checker": ""},
        "gemini_cli": {"judge": "auto", "checker": "auto"},
    },
    "failover": True,                        # when a provider fails (credit, key, limits, down), try the next one
    "chain": [],                             # your order of providers after the primary one (empty: the default order)
    "disabled": [],                          # providers set up but not to be used
    "custom": {"name": "", "base": "", "in": 0.0, "out": 0.0},   # an OpenAI-compatible API and its prices per million tokens
    "openrouter_no_data_collection": True,   # provider.data_collection = "deny"
    "openrouter_zdr": False,                 # provider.zdr = true (stricter, fewer providers)
    "chat_checks": True,                     # Chat-mode fact checks (M8): answers with checkable facts
    "falsify": True,                         # after a passing check, Qwen runs the judge's falsification tests (free, local)
    "effort": {},                            # per call kind, e.g. {"final check": "high"}; defaults in EFFORT
}
DEFAULT_EXCLUDES = [".env", ".env.*", "*.pem", "*.key", "*.pfx", "*.p12", "id_rsa*", "id_ed25519*", "*.kdbx",
                    "secrets/*", "**/secrets/*", "credentials*.json", "*.sqlite", "*.db"]

# Claude API prices per million tokens (input, output) - from the claude-api skill's table cached 2026-11-03; shown as
# estimates in the panel. Haiku 5.5 costs $0.50 / $2.50 above 100K prompt tokens.
ANTHROPIC_PRICES = {"claude-opus-5-5": (4.0, 20.0), "claude-sonnet-5-5": (2.0, 10.0), "claude-haiku-5-5": (0.10, 0.50),
                    "claude-fable-5-2": (8.0, 40.0), "claude-opus-5": (5.0, 25.0), "claude-sonnet-5": (2.0, 10.0)}
FALLBACK_OK = ("claude-opus-5-5", "claude-sonnet-5-5", "claude-fable-5-2", "claude-fable-5-1", "claude-opus-5")


def init(logger=None):
    global log
    if logger:
        log = logger
    os.makedirs(SENT, exist_ok=True)


# ---------------------------------------------------------------- settings
def settings():
    try:
        s = json.load(open(SETTINGS_FILE, encoding="utf-8"))
    except (OSError, ValueError):
        s = {}
    out = json.loads(json.dumps(DEFAULTS))
    for k, v in s.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            for k2, v2 in v.items():
                if isinstance(v2, dict) and isinstance(out[k].get(k2), dict):
                    out[k][k2].update(v2)
                else:
                    out[k][k2] = v2
        else:
            out[k] = v
    return out


def save_settings(new):
    cur = settings()
    if new.get("level") in ("off", "on_demand", "light", "full"):
        cur["level"] = new["level"]
    if new.get("provider") in P.REGISTRY:
        cur["provider"] = new["provider"]
    if isinstance(new.get("failover"), bool):
        cur["failover"] = new["failover"]
    if isinstance(new.get("chain"), list):
        cur["chain"] = [x for x in new["chain"] if x in P.REGISTRY][:10]
    if isinstance(new.get("disabled"), list):
        cur["disabled"] = [x for x in new["disabled"] if x in P.REGISTRY]
    c = new.get("custom")
    if isinstance(c, dict):
        cc = cur.setdefault("custom", {"name": "", "base": "", "in": 0.0, "out": 0.0})
        if isinstance(c.get("base"), str) and re.fullmatch(r"(https://[^\s]+|http://(127\.0\.0\.1|localhost)(:\d+)?(/[^\s]*)?)?", c["base"].strip()):
            cc["base"] = c["base"].strip()
        if isinstance(c.get("name"), str):
            cc["name"] = c["name"].strip()[:40]
        for k in ("in", "out"):
            if isinstance(c.get(k), (int, float)) and 0 <= c[k] <= 1000:
                cc[k] = float(c[k])
    for k in ("session", "day", "month"):
        v = (new.get("budgets") or {}).get(k)
        if isinstance(v, (int, float)) and 0 <= v <= 10000:
            cur["budgets"][k] = round(float(v), 2)
    for prov, tiers in (new.get("models") or {}).items():
        if prov in P.REGISTRY and isinstance(tiers, dict):
            cur["models"].setdefault(prov, {"judge": "", "checker": ""})
            for t in ("judge", "checker"):
                if isinstance(tiers.get(t), str) and re.fullmatch(r"[\w./:-]{1,120}", tiers[t]):
                    cur["models"][prov][t] = tiers[t]
    if new.get("routing") in ("learn", "fixed"):
        cur["routing"] = new["routing"]
    for k in ("openrouter_no_data_collection", "openrouter_zdr", "chat_checks", "falsify"):
        if isinstance(new.get(k), bool):
            cur[k] = new[k]
    for k, v in (new.get("effort") or {}).items():
        if k in EFFORT and v in ("low", "medium", "high", "xhigh", "max", ""):
            cur.setdefault("effort", {})[k] = v or None
    os.makedirs(DIR, exist_ok=True)
    with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
        json.dump(cur, f, indent=1)
    return cur


def project_file(pdir):
    return os.path.join(pdir, "frontier.json")


def project_settings(pdir):
    try:
        p = json.load(open(project_file(pdir), encoding="utf-8"))
    except (OSError, ValueError):
        p = {}
    return {"allowed": bool(p.get("allowed", False)), "exclude": p.get("exclude") or list(DEFAULT_EXCLUDES)}


def save_project(pdir, allowed=None, exclude=None):
    p = project_settings(pdir)
    if isinstance(allowed, bool):
        p["allowed"] = allowed
    if isinstance(exclude, list):
        p["exclude"] = [str(x).strip() for x in exclude if str(x).strip()][:100]
    with open(project_file(pdir), "w", encoding="utf-8") as f:
        json.dump(p, f, indent=1)
    return p


def excluded(path, patterns):
    p = path.replace("\\", "/")
    name = p.rsplit("/", 1)[-1]
    return any(fnmatch.fnmatch(p, g) or fnmatch.fnmatch(name, g) for g in patterns)


# ---------------------------------------------------------------- money
def ledger(since=0.0):
    out = []
    try:
        with open(LEDGER, encoding="utf-8") as f:
            for line in f:
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if e.get("time", 0) >= since:
                    out.append(e)
    except OSError:
        pass
    return out


def spend(session=None):
    now = time.localtime()
    day0 = time.mktime((now.tm_year, now.tm_mon, now.tm_mday, 0, 0, 0, 0, 0, -1))
    month0 = time.mktime((now.tm_year, now.tm_mon, 1, 0, 0, 0, 0, 0, -1))
    rows = ledger(month0)
    return {"month": round(sum(e.get("cost", 0) for e in rows), 4),
            "day": round(sum(e.get("cost", 0) for e in rows if e["time"] >= day0), 4),
            "session": round(sum(e.get("cost", 0) for e in rows if session and e.get("session") == session), 4),
            "calls_month": len(rows)}


def budget_left(session=None):
    b, s = settings()["budgets"], spend(session)
    return {k: round(b[k] - s[k], 4) for k in ("session", "day", "month")}


# ---------------------------------------------------------------- secrets out
SECRET_PATTERNS = [
    ("private key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]+?-----END [A-Z ]*PRIVATE KEY-----")),
    ("API key", re.compile(r"\b(?:sk|pk|rk)-(?:ant-|or-|proj-|live-|test-)?[A-Za-z0-9_\-]{20,}")),
    ("AWS key", re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b")),
    ("GitHub token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr|github_pat)_[A-Za-z0-9_]{20,}")),
    ("Slack token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}")),
    ("Google key", re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b")),
    ("JWT", re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}")),
    ("connection string", re.compile(r"\b[a-z][a-z0-9+.-]*://[^\s:/@]+:[^\s@]{3,}@[^\s]+", re.I)),
]
ASSIGN = re.compile(r"""(?im)^(\s*[\w.-]*(?:password|passwd|secret|api[_-]?key|token|private[_-]?key|access[_-]?key)[\w.-]*\s*[:=]\s*)(["']?)([^\s"'#]{6,})\2""")


def scrub(text):
    """(clean text, [kinds removed])"""
    removed = []
    for kind, rx in SECRET_PATTERNS:
        def sub(m, kind=kind):
            removed.append(kind)
            return f"[removed: {kind}]"
        text = rx.sub(sub, text)

    def asub(m):
        if m.group(3).startswith("[removed"):
            return m.group(0)
        removed.append("secret value")
        return f"{m.group(1)}{m.group(2)}[removed: secret value]{m.group(2)}"
    text = ASSIGN.sub(asub, text)
    return text, removed


# ---------------------------------------------------------------- providers
_or_models = {"time": 0, "data": []}


def openrouter_models():
    """[{id, name, in, out (USD per million tokens), context}] - the public list, cached for an hour."""
    if time.time() - _or_models["time"] < 3600 and _or_models["data"]:
        return _or_models["data"]
    with urllib.request.urlopen("https://openrouter.ai/api/v1/models", timeout=30) as r:
        data = json.loads(r.read())["data"]
    out = []
    for m in data:
        p = m.get("pricing") or {}
        try:
            pin, pout = float(p.get("prompt") or 0) * 1e6, float(p.get("completion") or 0) * 1e6
        except ValueError:
            continue
        if pin < 0 or pout < 0 or m["id"].endswith(":batch"):
            continue
        out.append({"id": m["id"], "name": m.get("name", m["id"]), "in": round(pin, 4), "out": round(pout, 4),
                    "context": m.get("context_length"),
                    "json": "structured_outputs" in (m.get("supported_parameters") or []) or "response_format" in (m.get("supported_parameters") or [])})
    out.sort(key=lambda x: x["id"])
    _or_models.update(time=time.time(), data=out)
    return out


def _catalog_price(or_id):
    try:
        for m in openrouter_models():
            if m["id"] == or_id:
                return m["in"], m["out"]
    except OSError:
        pass
    return None


def price(provider, model):
    """(USD in, USD out) per million tokens; None when unknown (the call is then refused, so the budget stays honest)."""
    if provider == "openrouter":
        return _catalog_price(model)
    if provider == "anthropic":
        return ANTHROPIC_PRICES.get(model)
    if provider == "openai":                                  # list prices, as OpenRouter publishes them for the same model
        return _catalog_price("openai/" + model)
    if provider == "gemini":
        return _catalog_price("google/" + re.sub(r"^models/", "", model))
    if provider == "custom":
        c = settings().get("custom") or {}
        return float(c.get("in") or 0), float(c.get("out") or 0)
    return (0.0, 0.0)                                         # the CLIs: they count against your plan, not dollars


# How hard the judge thinks, per kind of call. Hidden reasoning is billed as output (5x the input price), and on routine
# checks it was about half of every answer, so routine calls think less. Settings "effort" can override any of these.
EFFORT = {"final check": "medium", "re-check": "low", "fact check": "medium", "rescue": "high", "plan": "high",
          "risk check": "low", "connection test": "low"}


def effort_for(purpose, difficulty=None):
    base = purpose.split(" ")[0] if purpose.startswith("re-check") else purpose
    e = (settings().get("effort") or {}).get(base) or EFFORT.get(base, "medium")
    if difficulty == "hard" and base in ("final check", "fact check") and e in ("low", "medium"):
        e = "high"                                       # hard work gets a careful judge
    return e


def call_openrouter(model, system, user, max_tokens, json_mode, effort=None):
    key = K.get_key("openrouter")
    if not key:
        raise RuntimeError("no OpenRouter key saved; add it in the Frontier panel")
    s = settings()
    body = {"model": model, "max_tokens": max_tokens,
            "messages": ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": user}]}
    prov = {}
    if s["openrouter_no_data_collection"]:
        prov["data_collection"] = "deny"
    if s["openrouter_zdr"]:
        prov["zdr"] = True
    if prov:
        body["provider"] = prov
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    if effort:
        body["reasoning"] = {"effort": effort}            # OpenRouter's unified reasoning control
    req = urllib.request.Request("https://openrouter.ai/api/v1/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}",
                                          "X-Title": "Strata"})
    try:
        with urllib.request.urlopen(req, timeout=600) as r:
            d = json.loads(r.read())
    except urllib.error.HTTPError as e:
        msg = e.read()[:500].decode("utf-8", "replace")
        hint = {401: "the key was refused", 402: "your OpenRouter credit is used up", 429: "rate limited, try later",
                404: "no provider for this model matches your privacy settings (try turning off the stricter one)"}.get(e.code, "")
        raise RuntimeError(f"OpenRouter answered HTTP {e.code}{': ' + hint if hint else ''} - {msg}")
    if d.get("error"):
        raise RuntimeError(f"OpenRouter: {d['error'].get('message', d['error'])}")
    ch = (d.get("choices") or [{}])[0]
    u = d.get("usage") or {}
    return {"text": (ch.get("message") or {}).get("content") or "", "in": u.get("prompt_tokens", 0),
            "out": u.get("completion_tokens", 0), "cost": float(u.get("cost") or 0), "served_by": d.get("provider") or "",
            "finish": ch.get("finish_reason")}


_anthropic_client = {"key": None, "client": None}


def anthropic_client():
    key = K.get_key("anthropic")
    if not key:
        raise RuntimeError("no Claude API key saved; add it in the Frontier panel")
    if _anthropic_client["key"] != key:
        import anthropic                                      # the official SDK, installed in shell-tool\pylib
        _anthropic_client.update(key=key, client=anthropic.Anthropic(api_key=key, max_retries=2, timeout=600))
    return _anthropic_client["client"]


def call_anthropic(model, system, user, max_tokens, json_mode, tier, effort=None):
    import anthropic
    client = anthropic_client()
    kw = {"model": model, "max_tokens": max_tokens, "messages": [{"role": "user", "content": user}],
          "output_config": {"effort": effort or ("high" if tier == "judge" else "low")}}
    if system:
        kw["system"] = system
    if model in FALLBACK_OK:                                  # on a policy decline the API re-runs on a fallback model
        kw["betas"] = ["server-side-fallback-2026-07-01"]
        kw["fallbacks"] = "default"
    try:
        with client.beta.messages.stream(**kw) as stream:
            msg = stream.get_final_message()
    except anthropic.AuthenticationError:
        raise RuntimeError("the Claude API refused the key")
    except anthropic.PermissionDeniedError:
        raise RuntimeError("this Claude API key may not use that model")
    except anthropic.NotFoundError:
        raise RuntimeError(f"the Claude API does not know the model {model}")
    except anthropic.RateLimitError:
        raise RuntimeError("the Claude API is rate limiting this key; try again later")
    except anthropic.APIStatusError as e:
        raise RuntimeError(f"Claude API error {e.status_code}: {e.message}")
    except anthropic.APIConnectionError:
        raise RuntimeError("could not reach the Claude API (network)")
    if msg.stop_reason == "refusal":
        raise RuntimeError("Claude declined this request")
    text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
    u = msg.usage
    tin = (u.input_tokens or 0) + (getattr(u, "cache_read_input_tokens", 0) or 0) + (getattr(u, "cache_creation_input_tokens", 0) or 0)
    pin, pout = ANTHROPIC_PRICES.get(model, (0, 0))
    if model == "claude-haiku-5-5" and tin > 100_000:
        pin, pout = 0.50, 2.50
    return {"text": text, "in": tin, "out": u.output_tokens or 0, "cost": round(tin * pin / 1e6 + (u.output_tokens or 0) * pout / 1e6, 6),
            "served_by": "anthropic", "finish": msg.stop_reason}


def claude_cli():
    for c in (shutil.which("claude"), os.path.expanduser(r"~\.local\bin\claude.exe")):
        if c and os.path.isfile(c):
            return c
    return None


def call_claude_cli(model, system, user, max_tokens, json_mode):
    exe = claude_cli()
    if not exe:
        raise RuntimeError("the Claude Code CLI (claude) is not installed")
    env = {k: v for k, v in os.environ.items() if not k.startswith("ANTHROPIC_")}
    prompt = (system + "\n\n" if system else "") + user
    p = subprocess.run([exe, "-p", "--tools", "", "--no-session-persistence", "--output-format", "json", "--model", model,
                        "--setting-sources", "project,local"], input=prompt, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=900, env=env,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        d = json.loads(p.stdout)
    except ValueError:
        raise RuntimeError((p.stdout or p.stderr or "no answer").strip()[-400:])
    if d.get("is_error"):
        raise RuntimeError(str(d.get("result") or "the CLI reported an error")[:400])
    u = d.get("usage") or {}
    return {"text": d.get("result") or "", "in": u.get("input_tokens", 0), "out": u.get("output_tokens", 0),
            "cost": 0.0, "served_by": "claude plan", "finish": "end"}


# ---------------------------------------------------------------- the one way out
class Refused(Exception):
    """A call that the settings, the project or the budget do not allow (nothing was sent)."""


PROVIDER_STATE = os.path.join(DIR, "provider_state.json")     # providers resting after a failure, and why


def _ask(provider, model, sys_clean, clean, max_tokens, json_mode, tier, eff):
    if provider == "openrouter":
        return call_openrouter(model, sys_clean, clean, max_tokens, json_mode, eff)
    if provider == "anthropic":
        return call_anthropic(model, sys_clean, clean, max_tokens, json_mode, tier, eff)
    if provider == "claude_cli":
        return call_claude_cli(model, sys_clean, clean, max_tokens, json_mode)
    if provider == "gemini_cli":
        r = P.call_gemini_cli(model, sys_clean, clean)
        return {**r, "cost": 0.0, "served_by": "gemini plan"}
    base = (settings().get("custom") or {}).get("base") if provider == "custom" else P.REGISTRY[provider]["base"]
    r = P.call_compat(base, K.get_key(provider), model, sys_clean, clean, max_tokens, json_mode, eff,
                      newer_tokens=(provider == "openai"))
    pr = price(provider, model) or (0.0, 0.0)
    return {**r, "cost": r["in"] * pr[0] / 1e6 + r["out"] * pr[1] / 1e6, "served_by": provider}


def call(purpose, user, system="", tier="judge", project=None, pdir=None, session=None, max_tokens=2000,
         json_mode=False, on_demand=False, model=None, effort=None):
    """Ask the frontier model. Returns {id, text, cost, in, out, model, provider, removed, failover}. Raises Refused or
    RuntimeError. Tries your providers in order: one that is out of credit, refuses its key, is rate limited, hits its plan
    limit or is down rests for a while and the same request goes to the next (same model family when it has one)."""
    s = settings()
    level = s["level"]
    if level == "off":
        raise Refused("the frontier model is turned off (Frontier panel)")
    if level == "on_demand" and not on_demand:
        raise Refused("the frontier model only runs when you click (level: on demand)")
    if pdir is not None and not project_settings(pdir)["allowed"]:
        raise Refused("this project is not allowed to send code to a frontier model (Frontier panel)")
    providers = P.chain(s, K, PROVIDER_STATE)
    if not providers:
        raise Refused("no frontier provider is set up (Frontier panel: add a key or a subscription)")
    wanted = model or (s["models"].get(s["provider"]) or {}).get(tier) or P.DEFAULT_MODELS.get(s["provider"], {}).get(tier, "")
    clean, removed = scrub(user)
    sys_clean, removed2 = scrub(system or "")
    removed += removed2
    eff = effort or effort_for(purpose)
    notes, tried = [], []
    for prov in providers:
        rest = P.resting(PROVIDER_STATE, prov)
        if rest:
            notes.append(f"{P.REGISTRY[prov]['label']}: {rest['why']} (resting)")
            continue
        m = wanted if prov == s["provider"] else P.translate(wanted, prov, tier, s)
        if not m:
            continue
        pr = price(prov, m)
        if pr is None:
            notes.append(f"{P.REGISTRY[prov]['label']}: no price known for {m}")
            continue
        est = len(clean + sys_clean) / 3.5 * pr[0] / 1e6 + max_tokens * pr[1] / 1e6
        left = budget_left(session)
        for k in ("session", "day", "month"):
            if k == "session" and not session:
                continue
            if est > left[k]:
                raise Refused(f"this call (about ${est:.3f}) would go over the {k} budget (${left[k]:.2f} left)")
        cid = time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
        sent = {"id": cid, "time": time.time(), "purpose": purpose, "provider": prov, "model": m, "project": project,
                "session": session, "system": sys_clean, "user": clean, "removed": removed, "estimate": round(est, 5),
                "failover_from": tried[:]}
        with open(os.path.join(SENT, cid + ".json"), "w", encoding="utf-8") as f:
            json.dump(sent, f, indent=1)
        log(f"frontier {purpose} via {prov}/{m}: {len(clean)} chars, {len(removed)} secret(s) removed, est ${est:.4f}"
            + (f" (after {', '.join(tried)})" if tried else ""))
        t0 = time.time()
        try:
            r = _ask(prov, m, sys_clean, clean, max_tokens, json_mode, tier, eff)
        except Exception as e:      # noqa: BLE001
            err = str(e)
            _write_ledger({"id": cid, "time": time.time(), "purpose": purpose, "provider": prov, "model": m,
                           "project": project, "session": session, "cost": 0, "in": 0, "out": 0, "ok": False, "error": err[:300]})
            why = P.classify(err)
            if why is None:                          # the request itself is the problem: another provider would fail too
                raise RuntimeError(err)
            secs, reason = why
            if secs:
                P.rest(PROVIDER_STATE, prov, secs, reason)
            notes.append(f"{P.REGISTRY[prov]['label']}: {reason}")
            tried.append(prov)
            log(f"frontier {prov} failed ({reason}); trying the next provider")
            continue
        P.clear(PROVIDER_STATE, prov)
        row = {"id": cid, "time": time.time(), "purpose": purpose, "provider": prov, "model": m, "project": project,
               "session": session, "cost": round(r["cost"], 6), "in": r["in"], "out": r["out"], "ok": True,
               "secs": round(time.time() - t0, 1), "served_by": r.get("served_by", ""), "removed": len(removed),
               "effort": eff, "chars": len(clean) + len(sys_clean), "failover_from": tried}
        _write_ledger(row)
        sent["answer"] = r["text"][:50000]
        with open(os.path.join(SENT, cid + ".json"), "w", encoding="utf-8") as f:
            json.dump(sent, f, indent=1)
        return {**row, "text": r["text"], "removed_kinds": removed, "failover": tried}
    raise RuntimeError("no frontier provider could answer: " + "; ".join(notes))


def _write_ledger(row):
    with lock:
        with open(LEDGER, "a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")


# ---------------------------------------------------------------- the Frontier panel's API (page only; terminal_host checks the Origin)
def status(pdir=None):
    s = settings()
    cli = claude_cli()
    provs = []
    for pid in P.ORDER:
        info = P.REGISTRY[pid]
        ok, why = P.ready(pid, s, K)
        provs.append({"id": pid, "label": info["label"], "kind": info["kind"], "note": info["note"], "help": info.get("help"),
                      "install": info.get("install"), "ready": ok, "why": why, "resting": P.resting(PROVIDER_STATE, pid),
                      "key": K.describe(pid) if info["kind"] == "key" else None,
                      "installed": bool(P.cli_path("claude" if pid == "claude_cli" else "gemini")) if info["kind"] == "cli" else None,
                      "models": s["models"].get(pid) or P.DEFAULT_MODELS[pid], "disabled": pid in (s.get("disabled") or [])})
    month0 = time.mktime(time.localtime()[:2] + (1, 0, 0, 0, 0, 0, -1))
    split = {}
    for r in ledger(month0):                                 # where this month's money went (the budget counts all of it)
        proj = str(r.get("project") or "")
        k = "evaluations" if "frontier-eval" in proj else "fact checks" if r.get("purpose") == "fact check" else \
            "your Code mode work" if proj else "other"
        a = split.setdefault(k, {"calls": 0, "cost": 0.0})
        a["calls"] += 1
        a["cost"] = round(a["cost"] + (r.get("cost") or 0), 4)
    return {"settings": s, "providers": provs, "chain": P.chain(s, K, PROVIDER_STATE), "spend_split": split,
            "keys": {pid: K.describe(pid) for pid in P.REGISTRY if P.REGISTRY[pid]["kind"] == "key"},
            "claude_cli": {"installed": bool(cli)}, "spend": spend(), "left": budget_left(),
            "project": project_settings(pdir) if pdir else None, "prices": ANTHROPIC_PRICES}


def test_provider(prov):
    """A tiny call through one provider only (not the chain): does the key, model or subscription work?"""
    s = settings()
    ok, why = P.ready(prov, s, K)
    if not ok:
        return {"ok": False, "error": why}
    m = (s["models"].get(prov) or {}).get("checker") or (s["models"].get(prov) or {}).get("judge") or P.DEFAULT_MODELS[prov]["checker"]
    t0 = time.time()
    try:
        r = _ask(prov, m, "", "Reply with exactly: OK", 50, False, "checker", None)
    except Exception as e:      # noqa: BLE001
        why = P.classify(str(e))
        if why and why[0]:
            P.rest(PROVIDER_STATE, prov, why[0], why[1])      # a failed test counts: skip it until it can work again
        return {"ok": False, "error": str(e)[:300], "reason": why[1] if why else None}
    P.clear(PROVIDER_STATE, prov)
    _write_ledger({"id": "t" + uuid.uuid4().hex[:8], "time": time.time(), "purpose": "connection test", "provider": prov, "model": m,
                   "project": None, "session": None, "cost": round(r.get("cost", 0), 6), "in": r["in"], "out": r["out"], "ok": True})
    return {"ok": True, "model": m, "answer": r["text"][:60], "secs": round(time.time() - t0, 1), "cost": r.get("cost", 0)}


def learning():
    """The learning loop at a glance, for the Frontier panel."""
    cs = cases()
    by_kind, by_out = {}, {}
    for c in cs:
        by_kind[c["kind"]] = by_kind.get(c["kind"], 0) + 1
        by_out[c.get("outcome") or "open"] = by_out.get(c.get("outcome") or "open", 0) + 1
    weeks = {}
    try:
        with open(os.path.join(DIR, "runs.jsonl"), encoding="utf-8") as f:
            for line in f:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if "frontier-eval" in str(r.get("project", "")):
                    continue                                   # evaluation runs are not your work
                wk = time.strftime("%Y-W%W", time.localtime(r.get("time", 0)))
                w = weeks.setdefault(wk, {"week": wk, "tasks": 0, "calls": 0, "cost": 0.0})
                w["tasks"] += 1
                w["calls"] += r.get("frontier_calls", 0)
                w["cost"] += r.get("frontier_cost", 0)
    except OSError:
        pass
    trend = sorted(weeks.values(), key=lambda w: w["week"])[-8:]
    for w in trend:
        w["calls_per_task"] = round(w["calls"] / max(1, w["tasks"]), 2)
        w["cost"] = round(w["cost"], 3)
    reused = 0
    try:
        with open(os.path.join(DIR, "decisions.jsonl"), encoding="utf-8") as f:
            reused = sum(1 for line in f if "reused a past hint" in line)
    except OSError:
        pass
    per = {}
    for r in ledger(time.time() - 30 * 86400):
        k = str(r.get("purpose", "")).split(" ")[0] if str(r.get("purpose", "")).startswith("re-check") else r.get("purpose")
        a = per.setdefault(k, {"purpose": k, "calls": 0, "in": 0, "out": 0, "cost": 0.0})
        a["calls"] += 1
        a["in"] += r.get("in", 0)
        a["out"] += r.get("out", 0)
        a["cost"] += r.get("cost", 0)
    for a in per.values():
        n = max(1, a["calls"])
        a.update(avg_in=round(a["in"] / n), avg_out=round(a["out"] / n), avg_cost=round(a["cost"] / n, 4), effort=EFFORT.get(a["purpose"], ""))
    gl = []
    try:
        gl = json.load(open(os.path.join(DIR, "global_lessons.json"), encoding="utf-8"))
    except (OSError, ValueError):
        pass
    return {"cases": len(cs), "by_kind": by_kind, "by_outcome": by_out, "trend": trend, "reused_hints": reused,
            "calibration": [check_calibration(d) for d in ("easy", "medium", "hard")],
            "global_lessons": gl, "chat_lessons": chat_lessons(), "per_purpose": sorted(per.values(), key=lambda a: -a["calls"]),
            "falsify": settings().get("falsify", True)}


def handle(method, path, one, body, pdir_of):
    if path == "/frontier/provider-test" and method == "POST":
        return 200, test_provider(str(body.get("provider") or ""))
    if path == "/frontier/provider-rest" and method == "POST":           # "try it again now"
        P.clear(PROVIDER_STATE, str(body.get("provider") or ""))
        return 200, {"ok": True}
    if path == "/frontier/learning" and method == "GET":
        return 200, learning()
    if path == "/frontier/chat-lessons" and method == "GET":
        return 200, {"lessons": chat_lessons(active_only=True)}
    if path in ("/frontier/chat-lessons", "/frontier/global-lessons") and method == "POST":
        f = CHAT_LESSONS if path.endswith("chat-lessons") else os.path.join(DIR, "global_lessons.json")
        try:
            items = json.load(open(f, encoding="utf-8"))
        except (OSError, ValueError):
            items = []
        act, lid = body.get("action"), body.get("id")
        for l in items:
            if l["id"] == lid:
                if act == "activate":
                    l["active"], l["retired"] = True, None
                elif act == "deactivate":
                    l["active"] = False
        if act == "delete":
            items = [l for l in items if l["id"] != lid]
        with open(f, "w", encoding="utf-8") as fh:
            json.dump(items, fh, indent=1)
        return 200, {"ok": True}
    if path == "/frontier/export" and method == "GET":
        return 200, {"rows": export_cases()}
    if path == "/frontier/case-outcome" and method == "POST":
        if body.get("outcome") not in ("fixed", "helped", "not_helpful", "disputed"):
            return 400, {"error": "bad outcome"}
        case_outcome(str(body.get("case") or ""), body["outcome"], via="you")
        return 200, {"ok": True}
    if path == "/frontier/status" and method == "GET":
        root = one("project")
        return 200, status(pdir_of(root) if root and os.path.isdir(root) else None)
    if path == "/frontier/settings" and method == "POST":
        return 200, {"settings": save_settings(body)}
    if path == "/frontier/key" and method == "POST":
        prov = body.get("provider")
        if (P.REGISTRY.get(prov) or {}).get("kind") != "key":
            return 400, {"error": "unknown provider"}
        P.clear(PROVIDER_STATE, prov)                       # a new key: try it again right away
        if body.get("delete"):
            K.delete_key(prov)
            log(f"frontier key removed: {prov}")
            return 200, {"key": K.describe(prov)}
        key = str(body.get("key") or "").strip()
        if not re.fullmatch(r"[\x21-\x7e]{20,300}", key):
            return 400, {"error": "that does not look like an API key"}
        K.set_key(prov, key)
        log(f"frontier key saved: {prov} (ends {key[-4:]})")
        return 200, {"key": K.describe(prov)}
    if path == "/frontier/models" and method == "GET":
        prov = one("provider") or "openrouter"
        if prov == "openrouter":
            try:
                return 200, {"models": openrouter_models()}
            except OSError as e:
                return 502, {"error": f"could not load OpenRouter's model list: {e}"}
        if prov == "anthropic":
            return 200, {"models": [{"id": k, "name": k, "in": v[0], "out": v[1]} for k, v in ANTHROPIC_PRICES.items()],
                         "note": "Claude API prices as of 2026-11; check anthropic.com/pricing"}
        if prov == "claude_cli":
            return 200, {"models": [{"id": m, "name": m, "in": 0, "out": 0} for m in ("opus", "sonnet", "haiku")],
                         "note": "Uses your Claude plan through the Claude Code CLI; no per-token charge here"}
        if prov == "gemini_cli":
            try:
                ids = sorted({m["id"].split("/", 1)[1] for m in openrouter_models() if m["id"].startswith("google/gemini")}, reverse=True)
            except OSError:
                ids = []
            return 200, {"models": [{"id": "auto", "name": "auto", "in": 0, "out": 0}] + [{"id": m, "name": m, "in": 0, "out": 0} for m in ids],
                         "note": "Uses your Google plan through the Gemini CLI; no per-token charge here. auto lets the CLI pick."}
        if prov in ("openai", "gemini", "custom"):
            try:
                ids = P.list_models(prov, settings(), K)
            except Exception as e:      # noqa: BLE001
                return 502, {"error": f"could not list the models: {e}"}
            out = []
            for m in ids:
                pr = price(prov, m)
                out.append({"id": m, "name": m, "in": pr[0] if pr else None, "out": pr[1] if pr else None})
            return 200, {"models": out, "note": "Prices are list prices; models without a known price cannot be used (budgets)"
                         if prov != "custom" else "Prices: the ones you entered for this API"}
        return 400, {"error": "unknown provider"}
    if path == "/frontier/factcheck" and method == "POST":
        fid = str(body.get("id") or "")
        if not re.fullmatch(r"[\w-]{4,80}", fid):
            return 400, {"error": "bad id"}
        # The page says whether the chat has used the person's accounts or apps. Anything but a clear no, such as a page opened
        # before this rule existed, is not sent.
        if body.get("computer") is not False:
            return 200, {"status": "not_run", "reason": "this chat has used your accounts or apps (or the page is an old one: refresh it), so it stays on this PC"}
        st = settings()
        click = bool(body.get("on_demand"))
        if not click and (not st.get("chat_checks") or st["level"] not in ("light", "full")):
            return 200, {"status": "off"}
        if click and st["level"] == "off":
            return 200, {"status": "off", "reason": "the frontier model is turned off"}
        if (fact_get(fid) or {}).get("status") in ("checking", "done"):
            return 200, fact_get(fid)
        threading.Thread(target=factcheck, args=(fid, str(body.get("question") or ""), str(body.get("answer") or ""),
                                                 body.get("sources") or [], click), daemon=True).start()
        return 200, {"status": "checking"}
    if path == "/frontier/factcheck" and method == "GET":
        return 200, fact_get(one("id")) or {"status": "none"}
    if path == "/frontier/pool" and method == "GET":
        st = settings()
        stats = judge_stats()
        rows = [{"model": m, "difficulty": d, **v, "value": round(value(v), 3), "avg_cost": round(v["cost"] / v["checks"], 5) if v["checks"] else 0}
                for (m, d), v in sorted(stats.items())]
        return 200, {"pool": pool(st), "routing": st.get("routing", "learn"), "stats": rows,
                     "next": {d: choose_judge(d, explore=False)[0] for d in ("easy", "medium", "hard")}}
    if path == "/frontier/pool" and method == "POST":
        st = save_pool(settings()["provider"], body.get("pool") or [], body.get("routing"))
        return 200, {"pool": pool(st), "routing": st.get("routing", "learn")}
    if path == "/frontier/project" and method == "POST":
        root = str(body.get("project") or "")
        if not os.path.isdir(root):
            return 400, {"error": "no such project"}
        return 200, {"project": save_project(pdir_of(root), body.get("allowed"), body.get("exclude"))}
    if path == "/frontier/log" and method == "GET":
        rows = ledger(time.time() - 30 * 86400)[-200:][::-1]
        return 200, {"calls": rows}
    if path == "/frontier/sent" and method == "GET":
        cid = one("id")
        if not re.fullmatch(r"[\w-]{6,60}", cid or ""):
            return 400, {"error": "bad id"}
        try:
            return 200, json.load(open(os.path.join(SENT, cid + ".json"), encoding="utf-8"))
        except (OSError, ValueError):
            return 404, {"error": "not found"}
    if path == "/frontier/test" and method == "POST":
        try:
            r = call("connection test", "Reply with exactly: OK", tier="checker", max_tokens=16, on_demand=True)
            return 200, {"ok": True, "text": r["text"][:100], "cost": r["cost"], "model": r["model"], "provider": r["provider"],
                         "secs": r.get("secs")}
        except Refused as e:
            return 200, {"ok": False, "error": str(e)}
        except RuntimeError as e:
            return 200, {"ok": False, "error": str(e)}
    return 404, {"error": "not found"}


# ---------------------------------------------------------------- judge pool: several judges, chosen per task difficulty
JUDGING = os.path.join(DIR, "judging.jsonl")      # one line per check (model, difficulty, verdict, issues, cost) + outcome lines
DEFAULT_POOLS = {
    "openrouter": [{"model": "anthropic/claude-sonnet-5.5", "for": ["easy", "medium"]},
                   {"model": "anthropic/claude-opus-5.5", "for": ["medium", "hard"]},
                   {"model": "anthropic/claude-fable-5.2", "for": ["hard"]}],
    "anthropic": [{"model": "claude-sonnet-5-5", "for": ["easy", "medium"]},
                  {"model": "claude-opus-5-5", "for": ["medium", "hard"]},
                  {"model": "claude-fable-5-2", "for": ["hard"]}],
    "claude_cli": [{"model": "sonnet", "for": ["easy", "medium"]}, {"model": "opus", "for": ["medium", "hard"]}],
}
EXPLORE = 0.12                                    # how often to try a judge that has little data yet


def pool(s=None):
    s = s or settings()
    p = (s.get("judge_pools") or {}).get(s["provider"])
    if p:
        return p
    if s["provider"] in DEFAULT_POOLS:
        return DEFAULT_POOLS[s["provider"]]
    j = (s["models"].get(s["provider"]) or {}).get("judge")
    return [{"model": j, "for": ["easy", "medium", "hard"]}] if j else []


def save_pool(provider, items, routing=None):
    cur = settings()
    clean = []
    for it in items[:8]:
        m = str(it.get("model") or "")
        f = [x for x in (it.get("for") or []) if x in ("easy", "medium", "hard")]
        if re.fullmatch(r"[\w./:-]{1,120}", m) and f:
            clean.append({"model": m, "for": f})
    cur.setdefault("judge_pools", {})[provider] = clean
    if routing in ("learn", "fixed"):
        cur["routing"] = routing
    with open(SETTINGS_FILE, "w", encoding="utf-8") as fh:
        json.dump(cur, fh, indent=1)
    return cur


def judge_stats(days=90):
    """Per model and difficulty: checks, issues it found that were fixed or applied (good), issues disputed and kept (bad),
    passes, average cost - from judging.jsonl."""
    since = time.time() - days * 86400
    checks, outcomes = {}, []
    try:
        with open(JUDGING, encoding="utf-8") as fh:
            for line in fh:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if r.get("time", 0) < since:
                    continue
                if r.get("type") == "outcome":
                    outcomes.append(r)
                else:
                    checks[r["fe"] + ":" + str(r.get("round", 1))] = r
    except OSError:
        pass
    by_fe = {}
    for c in checks.values():
        by_fe.setdefault(c["fe"], []).append(c)
    stats = {}
    for c in checks.values():
        k = (c["model"], c.get("difficulty") or "medium")
        st = stats.setdefault(k, {"checks": 0, "good": 0, "bad": 0, "passes": 0, "cost": 0.0})
        st["checks"] += 1
        st["cost"] += c.get("cost", 0)
        st["passes"] += 1 if c.get("verdict") == "pass" else 0
    for o in outcomes:
        cs = sorted(by_fe.get(o["fe"], []), key=lambda c: c.get("round", 1))
        if not cs:
            continue
        c = next((x for x in cs if x.get("round", 1) == o.get("round", 1)), cs[0])
        st = stats.get((c["model"], c.get("difficulty") or "medium"))
        if st:
            st["good" if o.get("good") else "bad"] += 1
    return stats


def check_calibration(difficulty="medium", days=120):
    """How often a first-round check on this difficulty found something real (an issue Qwen then fixed): the check gate
    blends its own estimate with this, so Alter asks less where checks keep coming back clean."""
    since = time.time() - days * 86400
    first, good = {}, set()
    try:
        with open(JUDGING, encoding="utf-8") as fh:
            for line in fh:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if r.get("time", 0) < since:
                    continue
                if r.get("type") == "outcome" and r.get("good"):
                    good.add(r["fe"])
                elif r.get("type") == "check" and r.get("round", 1) == 1 and (r.get("difficulty") or "medium") == difficulty:
                    first[r["fe"]] = r
    except OSError:
        pass
    n = len(first)
    found = sum(1 for fe in first if fe in good)
    return {"difficulty": difficulty, "n": n, "found": found, "rate": (found + 1) / (n + 4)}


def value(st):
    """Value per call: issues that turned out real count 1, wrong ones -0.7, passes 0.25; minus cost (1 dollar = 3 points)."""
    n = st["checks"]
    v = (st["good"] - 0.7 * st["bad"] + 0.25 * st["passes"] + 0.5) / (n + 1)     # small prior: half a point
    return v - 3 * (st["cost"] / n if n else 0)


def choose_judge(difficulty="medium", purpose="final check", explore=True):
    """(model, why). Plans and hard tasks lean on the strongest allowed model; otherwise the best value so far."""
    s = settings()
    cands = [p["model"] for p in pool(s) if difficulty in p["for"]] or [p["model"] for p in pool(s)] or [s["models"][s["provider"]]["judge"]]
    if s.get("routing", "learn") == "fixed" or len(cands) == 1:
        return cands[0], "fixed choice" if len(cands) > 1 else "only judge for this difficulty"
    stats = judge_stats()
    rows = {m: stats.get((m, difficulty), {"checks": 0, "good": 0, "bad": 0, "passes": 0, "cost": 0.0}) for m in cands}
    import random
    thin = [m for m in cands if rows[m]["checks"] < 5]
    if thin and explore and random.random() < EXPLORE:
        m = random.choice(thin)
        return m, f"trying {m.split('/')[-1]} (only {rows[m]['checks']} {difficulty} check(s) so far)"
    if all(rows[m]["checks"] == 0 for m in cands):            # no data yet: cheapest for easy, strongest for hard
        ordered = sorted(cands, key=lambda m: sum(price(s["provider"], m) or (0, 0)))
        m = ordered[0] if difficulty == "easy" else ordered[-1] if difficulty == "hard" or purpose == "plan" else ordered[len(ordered) // 2]
        return m, f"no results yet; {'cheapest' if m == ordered[0] else 'strongest' if m == ordered[-1] else 'middle'} judge for {difficulty} tasks"
    best = max(cands, key=lambda m: value(rows[m]))
    r = rows[best]
    return best, f"best value for {difficulty} tasks so far ({r['checks']} checks: {r['good']} real issues, {r['bad']} wrong)"


def record_judging(**kw):
    with lock:
        with open(JUDGING, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"time": time.time(), **kw}) + "\n")


# ---------------------------------------------------------------- M8: fact-checking Chat mode answers
# ---------------------------------------------------------------- the learning loop: every intervention becomes a case
# cases.jsonl: one line per frontier intervention (a check's issues, a rescue hint, a plan, a fact check's corrections)
# and later "outcome" lines for it (fixed / tests passed / not helpful). Secrets are scrubbed before writing. The file is
# the memory Alter learns from: lessons, reuse of past fixes before paying again, the check gate's calibration, and a
# training-ready export (Frontier panel) for teaching a local model later.
CASES = os.path.join(DIR, "cases.jsonl")
METRIC_SAVED = []          # times a past case was reused instead of a paid call (this run of the host; the decisions log keeps them)
_case_lock = threading.Lock()


def loads_lenient(text):
    """JSON from a model answer; a reply cut off by the token limit keeps its complete parts (closes what is open)."""
    t = text.strip()
    m = re.search(r"\{[\s\S]*", t)
    t = m.group(0) if m else t
    try:
        return json.loads(t[:t.rfind("}") + 1] if t.rfind("}") > 0 else t)
    except ValueError:
        pass
    for cut in range(len(t), 0, -1):                 # back off to the last complete value, then close the brackets
        ch = t[cut - 1]
        if ch not in "]}\"0123456789elu":
            continue
        frag = t[:cut]
        stack, instr, esc = [], False, False
        for c in frag:
            if instr:
                esc = (c == "\\" and not esc)
                if c == '"' and not esc:
                    instr = False
                continue
            if c == '"':
                instr = True
            elif c in "[{":
                stack.append("]" if c == "[" else "}")
            elif c in "]}" and stack:
                stack.pop()
        if instr:
            continue
        try:
            return json.loads(frag + "".join(reversed(stack)))
        except ValueError:
            continue
    raise ValueError("no JSON in the answer")


def record_case(kind, **kw):
    cid = "c" + uuid.uuid4().hex[:10]
    row = {"id": cid, "time": time.time(), "kind": kind}
    for k, v in kw.items():
        row[k] = scrub(v)[0][:6000] if isinstance(v, str) else v
    with _case_lock:
        with open(CASES, "a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
    return cid


def case_outcome(cid, outcome, **kw):
    """outcome: "fixed" | "passed" | "helped" | "not_helpful" | "disputed" | "falsified" | "held"."""
    if not cid:
        return
    with _case_lock:
        with open(CASES, "a", encoding="utf-8") as f:
            f.write(json.dumps({"id": cid, "time": time.time(), "kind": "outcome", "outcome": outcome, **kw}) + "\n")


def cases(days=365, kind=None):
    """Cases with their latest outcome merged in, newest first."""
    since = time.time() - days * 86400
    out, order = {}, []
    try:
        with open(CASES, encoding="utf-8") as f:
            for line in f:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if r.get("time", 0) < since:
                    continue
                if r.get("kind") == "outcome":
                    if r["id"] in out:
                        out[r["id"]]["outcome"] = r.get("outcome")
                        out[r["id"]]["outcome_info"] = {k: v for k, v in r.items() if k not in ("id", "kind", "time", "outcome")}
                    continue
                out[r["id"]] = r
                order.append(r["id"])
    except OSError:
        pass
    rows = [out[i] for i in reversed(order)]
    return [r for r in rows if not kind or r.get("kind") == kind]


def _stems(t):
    return {w[:5] for w in re.findall(r"[a-z_][a-z0-9_]{2,}", str(t).lower())}


def similar_cases(text, kind=None, project=None, good_only=True, limit=3):
    """Past cases like this one (word overlap, free and local), best first: [(score, case)]."""
    q = _stems(text)
    if not q:
        return []
    hits = []
    for c in cases(kind=kind):
        if good_only and c.get("outcome") not in ("fixed", "passed", "helped"):
            continue
        w = _stems(" ".join(str(c.get(k, "")) for k in ("task", "signal", "finding", "hint")))
        if not w:
            continue
        score = len(q & w) / max(1, min(len(q), len(w)))
        if project and c.get("project") == project:
            score += 0.1
        if score >= 0.45:
            hits.append((round(score, 2), c))
    hits.sort(key=lambda x: -x[0])
    return hits[:limit]


def export_cases():
    """Training-ready pairs (chat format): what the local model did -> what the frontier model said -> the outcome."""
    rows = []
    for c in cases():
        if c.get("outcome") not in ("fixed", "passed", "helped"):
            continue
        if c["kind"] == "check":
            prompt = f"Task: {c.get('task', '')}\n\nChange:\n{c.get('attempt', '')}\n\nReview this change."
            reply = c.get("finding", "")
        elif c["kind"] == "rescue":
            prompt = f"Task: {c.get('task', '')}\n\nStuck because: {c.get('signal', '')}\n\nWhat should be done next?"
            reply = c.get("hint", "")
        elif c["kind"] == "factcheck":
            prompt = f"Question: {c.get('task', '')}\n\nCheck these claims against the sources."
            reply = c.get("finding", "")
        else:
            continue
        rows.append({"messages": [{"role": "user", "content": prompt}, {"role": "assistant", "content": reply}],
                     "meta": {"case": c["id"], "kind": c["kind"], "outcome": c.get("outcome"), "project": os.path.basename(c.get("project") or "")}})
    return rows


FACTS = os.path.join(DIR, "factchecks")
FACT_SYSTEM = (
    "You fact-check an answer written by a smaller local model. You get the user's question, the answer, and the SOURCES "
    "the model read (web search results and pages). Pick out the answer's checkable factual claims - numbers, prices, "
    "percentages, dates, names, quantities, medical, legal or financial statements - at most 12, the important ones first. "
    "For each, decide: 'supported' (a source says it), 'contradicted' (a source says otherwise), 'unsupported' (no source "
    "covers it; you may say if it matches general knowledge), or 'outdated' (time-sensitive and the sources are older or "
    "disagree). For prices, rates and anything that changes, judge ONLY by the sources - do not use your own memory. Note "
    "when sources disagree with each other. Answer with JSON only:\n"
    '{"claims": [{"claim": "short quote or paraphrase", "verdict": "supported|contradicted|unsupported|outdated", '
    '"correction": "the right value, if contradicted or outdated", "source": "which source (title or URL)", '
    '"note": "optional, e.g. sources disagree"}], "summary": "one sentence"}')
_fact_lock = threading.Lock()


def fact_path(fid):
    return os.path.join(FACTS, re.sub(r"[^\w-]", "_", fid)[:80] + ".json")


def fact_get(fid):
    try:
        return json.load(open(fact_path(fid), encoding="utf-8"))
    except (OSError, ValueError):
        return None


def fact_put(fid, d):
    os.makedirs(FACTS, exist_ok=True)
    with _fact_lock:
        with open(fact_path(fid), "w", encoding="utf-8") as f:
            json.dump(d, f)


FACT_SYSTEM2 = (
    "You independently challenge an answer written by a smaller local model. Do not just agree with it.\n"
    "You get the QUESTION, the ANSWER, its checkable CLAIMS (numbered), and EVIDENCE: passages from the sources the "
    "model read, labelled [S1], [S2]...\n"
    "1. Each claim: judge ONLY by the evidence (never your memory for prices, rates or anything that changes). "
    "c = contradicted (evidence says otherwise), u = unsupported (no evidence covers it), o = outdated (time-sensitive and the "
    "evidence is older, or sources disagree). Claims the evidence supports are just listed by number in ok.\n"
    "2. The conclusion: work out yourself what the evidence supports, then say whether the answer's main conclusion holds, "
    "partly holds or fails. Give up to 2 assumptions that, if false, would make it wrong; a counterexample or alternative "
    "explanation if one exists; and what evidence is missing for a confident answer.\n"
    "Be terse. Never restate supported claims. JSON only:\n"
    '{"ok":[1,2],"bad":[[3,"c|u|o","the right value or what is wrong","S2","short note"]],'
    '"concl":"holds|partly|fails","why":"one line","assume":["..."],"counter":"... or empty","gap":"... or empty"}')


def local_ask(prompt, max_tokens=600):
    """One question to the local model (free). Returns its text, or "" when Strata is not answering."""
    try:
        with urllib.request.urlopen("http://127.0.0.1:8080/v1/models", timeout=10) as r:
            model = (json.loads(r.read()).get("data") or [{}])[0].get("id")
        body = {"model": model, "max_tokens": max_tokens, "reasoning_effort": "none",
                "messages": [{"role": "user", "content": prompt}]}
        req = urllib.request.Request("http://127.0.0.1:8080/v1/chat/completions", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=180) as r:
            return json.loads(r.read())["choices"][0]["message"].get("content") or ""
    except Exception:      # noqa: BLE001
        return ""


def number_claims(answer):
    """The answer's checkable claims, numbered by the local model (free). [] when it cannot."""
    txt = local_ask("List the checkable factual claims in the text below: numbers, prices, percentages, dates, names, "
                    "quantities, and medical, legal or financial statements. At most 12, the most important first. Keep each "
                    "short and self-contained (include what the number is about). One per line as 'N. claim'. Nothing else."
                    "\n\nTEXT:\n" + answer[:10000], 700)
    claims = []
    for line in txt.splitlines():
        m = re.match(r"\s*(\d{1,2})[.)]\s+(.{6,300})", line)
        if m:
            claims.append(m.group(2).strip())
    return claims[:12]


def evidence_snippets(claims, sources, per_claim=2, width=480, budget=6000):
    """For each claim, the source passages that share its numbers and words (local, free), without overlaps, within a
    character budget. -> (text, n_passages)."""
    windows = []
    for k, src in enumerate(sources[:8], 1):
        t = re.sub(r"\s+", " ", str(src.get("text") or ""))
        title = str(src.get("title") or src.get("name") or "")[:90]
        for i in range(0, max(1, len(t)), width // 2):
            w = t[i:i + width]
            if len(w) > 40:
                windows.append((k, i, title, w))
    stop = {"about", "which", "their", "there", "would", "these", "current", "according"}
    def keys(x):
        nums = set(re.findall(r"\d[\d,.]*%?", x))
        words = {w[:6] for w in re.findall(r"[A-Za-z]{4,}", x.lower())} - stop
        return nums, words
    wkeys = [keys(w[3]) for w in windows]
    chosen = []
    def overlaps(idx):
        k, i = windows[idx][0], windows[idx][1]
        return any(windows[j][0] == k and abs(windows[j][1] - i) < width for j in chosen)
    for c in claims:
        cn, cw = keys(c)
        scored = sorted(((3 * len(cn & wn) + len(cw & ww), idx) for idx, (wn, ww) in enumerate(wkeys)), reverse=True)
        took = 0
        for score, idx in scored:
            if score < 3 or took >= per_claim:
                break
            if overlaps(idx):
                if any(windows[j][0] == windows[idx][0] and abs(windows[j][1] - windows[idx][1]) < width for j in chosen):
                    took += 1                      # this claim is already covered by a chosen passage
                continue
            chosen.append(idx)
            took += 1
    out, size = [], 0
    for idx in sorted(chosen, key=lambda j: (windows[j][0], windows[j][1])):
        k, _, title, w = windows[idx]
        if size + len(w) > budget:
            break
        out.append(f"[S{k}] {title}: …{w}…")
        size += len(w)
    return "\n".join(out), len(out)


CHAT_LESSONS = os.path.join(DIR, "chat_lessons.json")


def chat_lessons(active_only=False):
    try:
        items = json.load(open(CHAT_LESSONS, encoding="utf-8"))
    except (OSError, ValueError):
        items = []
    return [l for l in items if l.get("active") and not l.get("retired")] if active_only else items


def learn_chat(finding):
    """A fact check that caught a wrong or outdated claim becomes a chat lesson candidate (phrased by the local model, free);
    it turns active when a similar finding comes back."""
    rule = local_ask("A fact check found this problem in a chat answer. Turn it into ONE short, general rule for answering "
                     "future questions well (max 22 words, imperative, no specific numbers or names). Reply with the rule only."
                     "\n\nFinding: " + finding[:1500], 120).strip().strip('"').splitlines()
    rule = rule[0][:240] if rule and rule[0].strip() else ""
    if len(rule) < 25 or len(rule.split()) < 5:
        return None
    items = chat_lessons()
    q = _stems(rule)
    for l in items:
        w = _stems(l["text"])
        if q and w and len(q & w) / max(1, min(len(q), len(w))) >= 0.6:
            l["count"] = l.get("count", 1) + 1
            l["last"] = time.time()
            l["active"] = l["count"] >= 2 or l.get("active", False)
            break
    else:
        items.insert(0, {"id": "h" + uuid.uuid4().hex[:7], "text": rule, "count": 1, "active": False, "created": time.time(),
                         "last": time.time()})
    with open(CHAT_LESSONS, "w", encoding="utf-8") as f:
        json.dump(items[:60], f, indent=1)
    return rule


def factcheck(fid, question, answer, sources, on_demand=False):
    """Runs in a thread; the page polls fact_get(fid). Compact and adversarial: Qwen numbers the claims and Alter picks the
    source passages for them (both free, local); the judge returns only the problem claims plus a challenge of the
    conclusion. Falls back to sending whole pages when the local model cannot number the claims."""
    fact_put(fid, {"id": fid, "status": "checking", "time": time.time()})
    st = settings()
    try:
        claims = number_claims(answer)
        titles = {k: str(s.get("title") or s.get("name") or "")[:120] for k, s in enumerate(sources[:8], 1)}
        if claims and sources:
            ev, n_snip = evidence_snippets(claims, sources)
            mode = "compact"
        else:
            parts, total = [], 0
            for k, src in enumerate(sources[:8], 1):
                t = str(src.get("text") or "")[:6000]
                if total + len(t) > 30000:
                    break
                parts.append(f"[S{k}] {titles.get(k, '')}\n{t}")
                total += len(t)
            ev, n_snip, mode = "\n\n".join(parts), len(parts), "pages"
        if not claims:
            claims_txt = "(not numbered: pick the answer's up to 12 checkable claims yourself and number them)"
        else:
            claims_txt = "\n".join(f"{i}. {c}" for i, c in enumerate(claims, 1))
        user = (f"QUESTION:\n{question[:3000]}\n\nANSWER:\n{answer[:8000]}\n\nCLAIMS:\n{claims_txt}\n\nEVIDENCE"
                f" ({n_snip} passages):\n{ev or '(none: the model answered from its own knowledge)'}\n\nToday is {time.strftime('%Y-%m-%d')}.")
        model, why = choose_judge("medium", "fact check")
        r = call("fact check", user, system=FACT_SYSTEM2, tier="judge", session=None, max_tokens=6000, json_mode=True,
                 on_demand=on_demand, model=model)
        d = loads_lenient(r["text"])
        names = {"c": "contradicted", "u": "unsupported", "o": "outdated"}
        bad = {}
        for b in d.get("bad") or []:
            if isinstance(b, list) and b and str(b[0]).isdigit():
                n = int(b[0])
                bad[n] = {"verdict": names.get(str(b[1] if len(b) > 1 else "u")[:1], "unsupported"),
                          "correction": str(b[2] if len(b) > 2 else "")[:300], "source": str(b[3] if len(b) > 3 else "")[:60],
                          "note": str(b[4] if len(b) > 4 else "")[:300]}
        out = []
        count = len(claims) or max([0] + [int(x) for x in d.get("ok") or [] if str(x).isdigit()] + list(bad))
        for i in range(1, count + 1):
            text = claims[i - 1] if i <= len(claims) else f"Claim {i}"
            if i in bad:
                src = bad[i]["source"]
                k = int(src[1:]) if re.fullmatch(r"S\d+", src) else None
                out.append({"claim": text, **bad[i], "source": titles.get(k, src) if k else src})
            else:
                out.append({"claim": text, "verdict": "supported", "correction": "", "source": "", "note": ""})
        challenge = {"conclusion": d.get("concl") if d.get("concl") in ("holds", "partly", "fails") else "",
                     "why": str(d.get("why") or "")[:300], "assumptions": [str(a)[:200] for a in (d.get("assume") or [])][:2],
                     "counterexample": str(d.get("counter") or "")[:300], "gap": str(d.get("gap") or "")[:300]}
        rec = {"id": fid, "status": "done", "time": time.time(), "claims": out, "challenge": challenge,
               "summary": challenge["why"], "model": model, "why": why, "provider": st["provider"], "cost": r["cost"],
               "sent": r["id"], "sources": len(titles), "mode": mode, "tokens": {"in": r["in"], "out": r["out"]}}
        if bad:
            try:
                learn_chat("; ".join(f"claim '{out[n - 1]['claim']}' was {b['verdict']}: {b['correction'] or b['note']}"
                                     for n, b in bad.items() if 0 < n <= len(out)))
            except Exception as e:      # noqa: BLE001
                log(f"chat lesson: {e!r}")
        if bad or challenge["conclusion"] in ("partly", "fails"):
            rec["case"] = record_case("factcheck", task=question[:1500], finding=json.dumps({"bad": d.get("bad"), "concl": d.get("concl"),
                                      "why": d.get("why"), "gap": d.get("gap")})[:3000], model=model, cost=r["cost"])
        fact_put(fid, rec)
    except Refused as e:
        fact_put(fid, {"id": fid, "status": "not_run", "time": time.time(), "reason": str(e)})
    except Exception as e:      # noqa: BLE001
        fact_put(fid, {"id": fid, "status": "error", "time": time.time(), "reason": str(e)[:300]})