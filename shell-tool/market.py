"""market.py - searches the open catalogs for the Integrations panel: skills (skills.sh) and connectors (the official MCP registry).

Nothing is installed by searching. A skill is only taken from a GitHub repository, and can be read before it is installed: what a
skill says is instructions to the model, and install counts can be faked (copies of well-known skills on throwaway sites rank high).
The registry checks that a publisher owns the domain or GitHub account in the connector's name; it does not check what it does.
"""
import io
import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor

SKILLS_API = "https://skills.sh/api/search"
REGISTRY = "https://registry.modelcontextprotocol.io/v0.1/servers"
UA = {"User-Agent": "alter-integrations"}
MAX_REPO = 120 << 20
SOURCE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9._-]{1,100}$")      # a GitHub owner has no dot: "x.surge.sh/y" is not one
# publishers that are the maker of the thing or long established; everything else is shown with its name and a word of care
KNOWN = {"anthropics", "vercel-labs", "vercel", "github", "microsoft", "google", "googleworkspace", "google-gemini", "cloudflare", "expo", "shadcn", "supabase", "stripe", "figma", "getsentry", "cursor",
         "openai", "huggingface", "nvidia", "addyosmani", "mattpocock", "obra", "wshobson", "coreyhaines31", "remotion-dev", "browser-use", "firecrawl", "notionhq", "atlassian"}
PICKS = {
    "Design": ["anthropics/skills/frontend-design", "vercel-labs/agent-skills/web-design-guidelines", "nextlevelbuilder/ui-ux-pro-max-skill/ui-ux-pro-max", "anthropics/skills/canvas-design",
               "anthropics/skills/theme-factory", "wshobson/agents/tailwind-design-system"],
    "Documentation and writing": ["anthropics/skills/doc-coauthoring", "addyosmani/agent-skills/documentation-and-adrs", "github/awesome-copilot/documentation-writer", "coreyhaines31/marketingskills/copywriting"],
    "Diagrams and slides": ["cathrynlavery/diagram-design/diagram-design", "github/awesome-copilot/excalidraw-diagram-generator", "getsentry/skills/presentation-creator"],
    "Coding and testing": ["mattpocock/skills/code-review", "anthropics/skills/webapp-testing", "vercel-labs/agent-skills/vercel-react-best-practices", "addyosmani/web-quality-skills/accessibility"],
    "Research and growth": ["mattpocock/skills/research", "coreyhaines31/marketingskills/seo-audit"],
}
_cache, _lock = {}, threading.Lock()


class MarketError(Exception):
    pass


def get(url, limit=8 << 20, timeout=25):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
            data = r.read(limit + 1)
    except urllib.error.HTTPError as e:
        raise MarketError(f"{urllib.parse.urlsplit(url).hostname} answered HTTP {e.code}")
    except OSError as e:
        raise MarketError(f"{urllib.parse.urlsplit(url).hostname} could not be reached ({e})")
    if len(data) > limit:
        raise MarketError("that download is too large")
    return data


def cached(key, secs, make):
    with _lock:
        hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < secs:
        return hit[1]
    v = make()
    with _lock:
        _cache[key] = (time.monotonic(), v)
        while len(_cache) > 60:
            _cache.pop(next(iter(_cache)))
    return v


# ------------------------------------------------------------------ skills
def skill_item(source, skill, installs=None):
    owner = source.split("/")[0].lower()
    return {"kind": "skill", "id": f"{source}/{skill}", "source": source, "skill": skill, "name": skill.replace("-", " "), "installs": installs, "known": owner in KNOWN, "publisher": source.split("/")[0],
            "url": f"https://github.com/{source}"}


def find_skills(q):
    d = json.loads(get(f"{SKILLS_API}?q={urllib.parse.quote(q)}&limit=40"))
    out = [skill_item(x["source"], x["skillId"], x.get("installs")) for x in d.get("skills", [])
           if isinstance(x, dict) and SOURCE.match(str(x.get("source") or "")) and re.fullmatch(r"[\w.-]{1,80}", str(x.get("skillId") or ""))]
    # the catalog's own order is by fit; well-known publishers first within it
    return sorted(out, key=lambda x: not x["known"])


def repo_zip(source):
    if not SOURCE.match(source or ""):
        raise MarketError("skills are only installed from GitHub")
    return cached(("zip", source), 900, lambda: get(f"https://codeload.github.com/{source}/zip/HEAD", MAX_REPO, 120))


def front(text):
    m = re.match(r"^\ufeff?---\s*\n(.*?)\n---", text, re.S)
    out, key = {}, None
    for line in (m.group(1).splitlines() if m else []):
        k = re.match(r"^([A-Za-z][\w-]*):\s*(.*)$", line)
        if k:
            key = k[1].lower()
            out[key] = "" if k[2] in (">", "|", ">-", "|-") else k[2].strip().strip("'\"")
        elif key and line.startswith((" ", "\t")):                    # a description over several lines
            out[key] = (out[key] + " " + line.strip()).strip()
    return out


def skill_files(source, skill):
    """The one skill's files from its repository: {path: bytes}, SKILL.md at the top."""
    z = zipfile.ZipFile(io.BytesIO(repo_zip(source)))
    names = [n for n in z.namelist() if not n.endswith("/")]
    roots = [n[:-len("SKILL.md")] for n in names if n.endswith("/SKILL.md")]
    fit = [r for r in roots if r.rstrip("/").split("/")[-1].lower() == skill.lower()] or \
          [r for r in roots if front(z.read(r + "SKILL.md").decode("utf-8", "replace")).get("name", "").lower() == skill.lower()]
    if not fit:
        raise MarketError(f"{source} has no skill called {skill} any more")
    r = min(fit, key=len)                                           # a repository can hold copies for several programs
    files = {n[len(r):]: z.read(n) for n in names if n.startswith(r) and z.getinfo(n).file_size < (5 << 20)}
    top = names[0].split("/")[0] + "/"
    lic = next((n for n in names if re.fullmatch(re.escape(top) + r"LICEN[SC]E(\.\w+)?", n, re.I)), None)
    if lic and not any(k.upper().startswith("LICENSE") for k in files):
        files["LICENSE-of-the-repository.txt"] = z.read(lic)
    return files


SCRIPTS = (".py", ".js", ".mjs", ".ts", ".sh", ".ps1", ".bat", ".cmd", ".rb", ".exe", ".dll")


def look(source, skill):
    """What a skill is, before it is installed."""
    files = skill_files(source, skill)
    text = files["SKILL.md"].decode("utf-8", "replace")
    lic = next((v.decode("utf-8", "replace") for k, v in files.items() if k.upper().startswith("LICENSE")), "")
    m = front(text)
    return {**skill_item(source, skill), "title": m.get("name") or skill, "about": m.get("description", "")[:900], "text": text[:60000], "files": sorted(files)[:200],
            "scripts": sum(f.lower().endswith(SCRIPTS) for f in files), "license": (m.get("license") or lic.strip().split("\n")[0] or "not stated")[:120],
            "restricted": bool(re.search(r"all rights reserved", lic, re.I) and not re.search(r"permission is hereby granted|apache license", lic, re.I))}


# ------------------------------------------------------------------ connectors
def publisher(name):
    """com.figma.mcp/mcp -> figma.com (the registry checked the domain); io.github.someone/x -> someone on GitHub."""
    ns = name.split("/")[0].split(".")
    if ns[:2] == ["io", "github"] and len(ns) > 2:
        return f"{ns[2]} on GitHub"
    return ".".join(reversed(ns[:2])) if len(ns) > 1 else name


def short(name):
    ns, _, last = name.partition("/")
    return last if last and last.lower() not in ("mcp", "server", "mcp-server") else ns.split(".")[1] if "." in ns else name


def server_item(s):
    """A registry entry as the panel needs it: one way to run it, and the keys it wants. None when Alter cannot run it."""
    name, secrets = str(s.get("name") or ""), []
    it = {"kind": "server", "id": name, "name": (s.get("title") or short(name)).strip()[:60], "about": str(s.get("description") or "")[:400], "publisher": publisher(name), "version": str(s.get("version") or ""),
          "url": (s.get("repository") or {}).get("url") or s.get("websiteUrl") or "", "known": False}
    r = next((x for x in s.get("remotes") or [] if x.get("type") == "streamable-http" and re.match(r"^https://[^\s{}]+$", str(x.get("url") or ""))), None)
    if r:
        for h in r.get("headers") or []:
            v = str(h.get("value") or "")
            secrets.append({"key": h.get("name") or "Authorization", "header": h.get("name") or "Authorization", "prefix": "Bearer " if v.lower().startswith("bearer ") or (h.get("name") or "").lower() == "authorization" else "",
                            "label": str(h.get("description") or h.get("name") or "Key")[:120], "optional": not h.get("isRequired")})
        return {**it, "run": {"kind": "url", "url": r["url"]}, "secrets": secrets}
    p = next((x for x in s.get("packages") or [] if x.get("registryType") == "npm" and (x.get("transport") or {}).get("type", "stdio") == "stdio"
              and re.fullmatch(r"(@[a-z0-9][\w.-]*/)?[a-z0-9][\w.-]*", str(x.get("identifier") or ""))), None)
    if not p:
        return None
    for e in p.get("environmentVariables") or []:
        secrets.append({"key": e.get("name"), "label": str(e.get("description") or e.get("name"))[:160], "optional": not e.get("isRequired")})
    args = [str(a.get("value")) for a in p.get("packageArguments") or [] if a.get("type") == "positional" and a.get("value")]
    v = str(p.get("version") or "")
    return {**it, "run": {"kind": "command", "command": "npx", "args": ["-y", p["identifier"] + (f"@{v}" if re.fullmatch(r"[\w.+-]+", v) else ""), *args]}, "secrets": [x for x in secrets if x["key"]]}


def find_servers(q):
    d = json.loads(get(f"{REGISTRY}?search={urllib.parse.quote(q)}&version=latest&limit=60"))
    out = {}
    for row in d.get("servers", []):
        if (row.get("_meta") or {}).get("io.modelcontextprotocol.registry/official", {}).get("status", "active") != "active":
            continue
        it = server_item(row.get("server") or {})
        if it and it["id"] not in out:
            out[it["id"]] = it
    word = re.sub(r"[^a-z0-9]", "", q.lower())
    # the maker's own connector first (figma.com for "figma"), then those with the word in their name
    for it in out.values():
        it["known"] = bool(word) and not it["publisher"].endswith("on GitHub") and it["publisher"].split(".")[0].replace("-", "") == word
    return sorted(out.values(), key=lambda x: (not x["known"], word not in re.sub(r"[^a-z0-9]", "", x["name"].lower())))[:40]


def search(q):
    """Both catalogs at once; one that is down does not take the other with it."""
    q = " ".join(str(q or "").split())[:80]
    if len(q) < 2:
        return {"q": q, "skills": [], "servers": [], "problems": []}
    out, bad = {"q": q}, []
    with ThreadPoolExecutor(2) as ex:
        jobs = {"skills": ex.submit(cached, ("skills", q.lower()), 600, lambda: find_skills(q)), "servers": ex.submit(cached, ("servers", q.lower()), 600, lambda: find_servers(q))}
        for k, j in jobs.items():
            try:
                out[k] = j.result()
            except (MarketError, ValueError, KeyError, TypeError, AttributeError) as e:
                out[k] = []
                bad.append(str(e) if isinstance(e, MarketError) else f"the {k} catalog answered in a way Alter does not know")
    return {**out, "problems": bad}


def picks():
    return [{"group": g, "skills": [skill_item(*i.rsplit("/", 1)) for i in ids]} for g, ids in PICKS.items()]
