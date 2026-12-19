"""providers.py - every way Alter can reach a frontier model, and switching between them when one fails.

API keys (billed per use)            Subscriptions (no key; the plan's own limits apply)
  openrouter  OpenRouter               claude_cli  Claude Code CLI  (Claude Pro / Max)
  anthropic   Claude API               gemini_cli  Gemini CLI       (Google AI Pro / Ultra, or a free Google sign-in)
  openai      OpenAI API
  gemini      Google Gemini API
  custom      any OpenAI-compatible API (DeepSeek, xAI, Mistral, Groq, Together, a local server ...)

Failover: frontier.call() tries the providers in your order. A provider that is out of credit, refuses its key, is rate
limited, hits its plan limit or is down rests for a while (provider_state.json) and the SAME request goes to the next one,
with the same model family when that provider has it (Claude, Gemini, GPT), otherwise that provider's own judge model.
Keys stay in Windows Credential Manager (frontier_keys.py). Standard library only.
"""
import json
import os
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.request

REGISTRY = {
    "openrouter": {"label": "OpenRouter", "kind": "key", "help": "https://openrouter.ai/keys",
                   "note": "One key for hundreds of models, billed per token by OpenRouter."},
    "anthropic": {"label": "Claude API", "kind": "key", "help": "https://console.anthropic.com/settings/keys",
                  "note": "Anthropic's API, billed per token."},
    "openai": {"label": "OpenAI API", "kind": "key", "base": "https://api.openai.com/v1", "help": "https://platform.openai.com/api-keys",
               "note": "GPT models, billed per token by OpenAI. A ChatGPT subscription does not include API use."},
    "gemini": {"label": "Gemini API", "kind": "key", "base": "https://generativelanguage.googleapis.com/v1beta/openai",
               "help": "https://aistudio.google.com/apikey",
               "note": "Google's Gemini models via an AI Studio key (has a free tier). A Gemini app subscription is not an API key: use the Gemini CLI for that."},
    "custom": {"label": "Other (OpenAI-compatible)", "kind": "key",
               "note": "Any API that speaks the OpenAI chat format: DeepSeek, xAI, Mistral, Groq, Together, LM Studio... Give its address."},
    "claude_cli": {"label": "Claude subscription (Claude Code CLI)", "kind": "cli",
                   "note": "Uses your Claude plan; counts against its hourly and weekly limits, no per-token charge."},
    "gemini_cli": {"label": "Gemini subscription (Gemini CLI)", "kind": "cli",
                   "install": "npm install -g @google/gemini-cli   then run  gemini  once and sign in with Google",
                   "note": "Uses your Google AI plan (or the free tier) through the Gemini CLI; no per-token charge."},
}
ORDER = ["openrouter", "anthropic", "openai", "gemini", "custom", "claude_cli", "gemini_cli"]
DEFAULT_MODELS = {   # role -> model, per provider (you can change them in the Frontier panel)
    "openrouter": {"judge": "anthropic/claude-opus-5.5", "checker": "anthropic/claude-haiku-5.5"},
    "anthropic": {"judge": "claude-opus-5-5", "checker": "claude-haiku-5-5"},
    "openai": {"judge": "", "checker": ""},
    "gemini": {"judge": "", "checker": ""},
    "custom": {"judge": "", "checker": ""},
    "claude_cli": {"judge": "opus", "checker": "haiku"},
    "gemini_cli": {"judge": "auto", "checker": "auto"},      # auto: the Gemini CLI picks (Pro for hard prompts, Flash otherwise)
}
GEMINI_HOME = os.path.expanduser(r"~\.gemini")


# ------------------------------------------------------------------ which providers are usable, and resting ones
def cli_path(name):
    for c in (shutil.which(name), shutil.which(name + ".cmd"), os.path.expanduser(rf"~\.local\bin\{name}.exe"),
              os.path.expandvars(rf"%APPDATA%\npm\{name}.cmd")):
        if c and os.path.isfile(c):
            return c
    return None


def ready(prov, s, K):
    """(usable now?, why not)."""
    info = REGISTRY.get(prov)
    if not info:
        return False, "unknown provider"
    if info["kind"] == "cli":
        if not cli_path("claude" if prov == "claude_cli" else "gemini"):
            return False, "not installed"
        if prov == "gemini_cli" and not any(os.path.exists(os.path.join(GEMINI_HOME, f)) for f in ("oauth_creds.json", "google_accounts.json")) \
                and not os.environ.get("GEMINI_API_KEY"):
            return False, "not signed in"
    elif not K.get_key(prov):
        return False, "no key"
    if prov == "custom" and not (s.get("custom") or {}).get("base"):
        return False, "no address"
    if not (s["models"].get(prov) or {}).get("judge") and prov in ("openai", "gemini", "custom"):
        return False, "pick a judge model"
    return True, ""


def state(path):
    try:
        return json.load(open(path, encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def rest(path, prov, secs, why):
    st = state(path)
    st[prov] = {"until": time.time() + secs, "why": why, "since": time.time()}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(st, f, indent=1)


def clear(path, prov):
    st = state(path)
    if st.pop(prov, None) is not None:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(st, f, indent=1)


def resting(path, prov):
    r = state(path).get(prov)
    return r if r and r.get("until", 0) > time.time() else None


def chain(s, K, path):
    """The providers to try, in order: your primary first, then the others you set up (when failover is on)."""
    order = [p for p in (s.get("chain") or []) if p in REGISTRY]
    order = [s["provider"]] + [p for p in order + ORDER if p != s["provider"]]
    seen, out = set(), []
    for p in order:
        if p in seen:
            continue
        seen.add(p)
        ok, _ = ready(p, s, K)
        if ok and (p == s["provider"] or s.get("failover", True)) and p not in (s.get("disabled") or []):
            out.append(p)
    return out


def classify(err):
    """(rest seconds, reason) when the provider itself is the problem; None when the request is (try nothing else)."""
    e = err.lower()
    if re.search(r"maximum cost|max(imum)? (possible )?cost|afford", e):
        return 1800, "credit too low for a full-size call"
    if re.search(r"\b402\b|credit|insufficient_quota|billing|payment|balance|exceed your", e):
        return 6 * 3600, "out of credit"
    if re.search(r"\b401\b|\b403\b|invalid api key|refused the key|unauthori|permission denied|not allowed", e):
        return 12 * 3600, "key refused"
    if re.search(r"\b429\b|rate.?limit|too many requests|resource.?exhausted|quota", e):
        return 120, "rate limited"
    if re.search(r"usage limit|limit reached|hit your limit|reset at|weekly limit|try again later", e):
        return 3600, "plan limit reached"
    if re.search(r"\b5\d\d\b|overloaded|timed? ?out|could not reach|connection|unavailable|not installed", e):
        return 300, "not answering"
    if re.search(r"\b404\b|not found|does not exist|unknown model|no endpoints", e):
        return 0, "model not available here"
    return None


# ------------------------------------------------------------------ the same model, another provider
def _ver_dots(x):
    return re.sub(r"(\d)-(\d)", r"\1.\2", x)


def _ver_dashes(x):
    return re.sub(r"(\d)\.(\d)", r"\1-\2", x)


def translate(model, to, role, s):
    """The model to ask at provider `to` for a request meant for `model`: same family if `to` has it, else `to`'s own."""
    base = model.split("/")[-1].lower()
    own = (s["models"].get(to) or {}).get(role) or (s["models"].get(to) or {}).get("judge") or DEFAULT_MODELS[to][role]
    if "claude" in base or base in ("opus", "sonnet", "haiku", "fable"):
        tier = next((t for t in ("fable", "opus", "sonnet", "haiku") if t in base), "sonnet")
        if to == "openrouter":
            return "anthropic/" + _ver_dots(base) if base.startswith("claude") else own
        if to == "anthropic":
            return _ver_dashes(base) if base.startswith("claude") else own
        if to == "claude_cli":
            return tier if tier != "fable" else "opus"
    if "gemini" in base:
        if to == "openrouter":
            return "google/" + base
        if to in ("gemini", "gemini_cli"):
            return base
    if re.match(r"(gpt|o\d|chatgpt)", base):
        if to == "openrouter":
            return "openai/" + base
        if to == "openai":
            return base
    return own


# ------------------------------------------------------------------ calling them
def call_compat(base, key, model, system, user, max_tokens, json_mode, effort, title="Alter", newer_tokens=False):
    """An OpenAI-style chat completion (OpenAI, Gemini's compatibility endpoint, DeepSeek, xAI, Groq ...)."""
    body = {"model": model, "messages": ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": user}]}
    body["max_completion_tokens" if newer_tokens else "max_tokens"] = max_tokens
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    if effort:
        body["reasoning_effort"] = {"xhigh": "high", "max": "high"}.get(effort, effort)
    for attempt in (1, 2):
        req = urllib.request.Request(base.rstrip("/") + "/chat/completions", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}", "X-Title": title})
        try:
            with urllib.request.urlopen(req, timeout=600) as r:
                d = json.loads(r.read())
            break
        except urllib.error.HTTPError as e:
            msg = e.read()[:600].decode("utf-8", "replace")
            if e.code == 400 and attempt == 1 and re.search(r"reasoning|response_format|max_tokens|max_completion", msg):
                body.pop("reasoning_effort", None)              # a model without these options: ask again plainly
                if "response_format" in msg:
                    body.pop("response_format", None)
                if "max_tokens" in msg and "max_tokens" in body:
                    body["max_completion_tokens"] = body.pop("max_tokens")
                continue
            raise RuntimeError(f"HTTP {e.code}: {msg}")
    if d.get("error"):
        raise RuntimeError(str(d["error"])[:500])
    ch = (d.get("choices") or [{}])[0]
    u = d.get("usage") or {}
    return {"text": (ch.get("message") or {}).get("content") or "", "in": u.get("prompt_tokens", 0),
            "out": u.get("completion_tokens", 0), "finish": ch.get("finish_reason")}


def call_gemini_cli(model, system, user, timeout=900):
    exe = cli_path("gemini")
    if not exe:
        raise RuntimeError("the Gemini CLI (gemini) is not installed")
    prompt = (system + "\n\n" if system else "") + user
    # read-only (plan mode: no tool may run) and from an empty folder, so the judge never sees or touches your files
    args = [exe, "-p", "Follow the instructions in the input above and answer.", "--output-format", "json", "--approval-mode", "plan"]
    if model and model != "auto":
        args += ["-m", model]
    work = os.path.join(os.path.dirname(os.path.abspath(__file__)), "jobs", "gemini-empty")
    os.makedirs(work, exist_ok=True)
    p = subprocess.run(args, input=prompt, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
                       cwd=work, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    out = (p.stdout or "").strip()
    try:
        d = json.loads(out[out.index("{"):])
    except ValueError:
        raise RuntimeError((p.stderr or out or "no answer from the Gemini CLI").strip()[-500:])
    if d.get("error"):
        raise RuntimeError(str(d["error"])[:500])
    stats = d.get("stats") or {}
    toks = {"in": 0, "out": 0}
    for m in (stats.get("models") or {}).values():
        t = m.get("tokens") or {}
        toks["in"] += t.get("prompt", 0)
        toks["out"] += t.get("candidates", 0) + t.get("thoughts", 0)
    return {"text": d.get("response") or "", "in": toks["in"], "out": toks["out"], "finish": "end"}


def list_models(prov, s, K):
    """Model ids a provider offers (for the panel's pickers)."""
    if prov in ("openai", "gemini", "custom"):
        base = (s.get("custom") or {}).get("base") if prov == "custom" else REGISTRY[prov]["base"]
        req = urllib.request.Request(base.rstrip("/") + "/models", headers={"Authorization": f"Bearer {K.get_key(prov)}"})
        with urllib.request.urlopen(req, timeout=30) as r:
            d = json.loads(r.read())
        ids = sorted({re.sub(r"^models/", "", m.get("id") or m.get("name") or "") for m in d.get("data") or d.get("models") or []} - {""})
        if prov == "openai":
            ids = [i for i in ids if re.match(r"(gpt|o\d|chatgpt)", i) and not re.search(r"audio|realtime|tts|transcribe|image|search|embedding", i)]
        if prov == "gemini":
            ids = [i for i in ids if i.startswith("gemini") and not re.search(r"embedding|image|tts|live|audio", i)]
        return ids
    return []
