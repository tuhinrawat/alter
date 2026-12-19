"""skills_mcp.py - gives Strata's chat the skills installed in the Integrations panel (stdio MCP, standard library only).

A skill is a folder in <Alter>\\integrations\\skills\\<name>\\ with a SKILL.md: a short front matter (name, description)
and instructions. The model sees one line per enabled skill in the list_skills tool description and loads the full
instructions only when a task needs them (read_skill), so skills cost almost nothing until used. Scripts inside a skill
are never run by this server; the model can only propose them as terminal commands, which need your Run click.
"""
import json
import os
import re
import sys

import os as _os, sys as _sys  # noqa: E401
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))
import alter_paths as AP  # noqa: E402  where Alter and Strata live (alter.json)
ROOT = AP.INTEGRATIONS
SKILLS = os.path.join(ROOT, "skills")
INSTALLED = os.path.join(ROOT, "installed.json")
MAX_READ = 60000


def front(text):
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n", text, re.S)
    meta = {}
    if m:
        for line in m.group(1).splitlines():
            k, _, v = line.partition(":")
            if k.strip() and v.strip():
                meta[k.strip().lower()] = v.strip().strip("'\"")
    return meta


def enabled():
    try:
        state = {s["name"]: s.get("enabled", True) for s in json.load(open(INSTALLED, encoding="utf-8")).get("skills", [])}
    except (OSError, ValueError, KeyError):
        state = {}
    out = []
    if not os.path.isdir(SKILLS):
        return out
    for name in sorted(os.listdir(SKILLS)):
        p = os.path.join(SKILLS, name, "SKILL.md")
        if os.path.isfile(p) and state.get(name, True):
            meta = front(open(p, encoding="utf-8", errors="replace").read(4000))
            out.append({"name": name, "title": meta.get("name", name), "description": meta.get("description", "")[:300]})
    return out


def listing():
    sk = enabled()
    return "\n".join(f"- {s['name']}: {s['description']}" for s in sk) or "(no skills installed)"


def read_skill(name, file=None):
    base = os.path.realpath(os.path.join(SKILLS, name))
    if not name or os.path.dirname(base) != os.path.realpath(SKILLS) or not os.path.isdir(base):
        return f"error: no skill called {name!r}. Installed:\n{listing()}"
    if not any(s["name"] == name for s in enabled()):
        return f"error: the skill {name!r} is switched off in the Integrations panel"
    target = os.path.realpath(os.path.join(base, file or "SKILL.md"))
    if not target.startswith(base + os.sep) or not os.path.isfile(target):
        files = [os.path.relpath(os.path.join(d, f), base) for d, _, fs in os.walk(base) for f in fs][:200]
        return f"error: no file {file!r} in this skill. Files:\n" + "\n".join(files)
    text = open(target, encoding="utf-8", errors="replace").read()
    if file in (None, "SKILL.md"):
        files = [os.path.relpath(os.path.join(d, f), base) for d, _, fs in os.walk(base) for f in fs if f != "SKILL.md"][:100]
        if files:
            text += "\n\n[Other files in this skill (read them with read_skill and file=...): " + ", ".join(files) + "]"
    return text[:MAX_READ] + ("\n[cut: the file is longer]" if len(text) > MAX_READ else "")


def tools():
    return [
        {"name": "list_skills", "description": "Skills are expert instructions for particular kinds of tasks. Installed skills:\n"
         + listing() + "\nWhen a task matches one, call read_skill with its name BEFORE doing the task and follow it. "
         "Call list_skills to see skills installed since this chat began.",
         "inputSchema": {"type": "object", "properties": {}}},
        {"name": "read_skill", "description": "Load a skill's instructions (SKILL.md), or one of its other files with `file`.",
         "inputSchema": {"type": "object", "properties": {"name": {"type": "string"}, "file": {"type": "string"}},
                         "required": ["name"]}},
    ]


def send(msg):
    sys.stdout.write(json.dumps(msg, ensure_ascii=True) + "\n")
    sys.stdout.flush()


def main():
    for line in sys.stdin:
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        mid, method, p = msg.get("id"), msg.get("method"), msg.get("params") or {}
        if mid is None:
            continue
        if method == "initialize":
            send({"jsonrpc": "2.0", "id": mid, "result": {"protocolVersion": p.get("protocolVersion", "2025-06-18"),
                  "capabilities": {"tools": {}}, "serverInfo": {"name": "strata-skills", "version": "1"}}})
        elif method == "tools/list":
            send({"jsonrpc": "2.0", "id": mid, "result": {"tools": tools()}})
        elif method == "tools/call":
            a = p.get("arguments") or {}
            text = listing() if p.get("name") == "list_skills" else read_skill(a.get("name", ""), a.get("file")) \
                if p.get("name") == "read_skill" else f"error: unknown tool {p.get('name')}"
            send({"jsonrpc": "2.0", "id": mid, "result": {"content": [{"type": "text", "text": text}],
                                                           "isError": text.startswith("error:")}})
        elif method == "ping":
            send({"jsonrpc": "2.0", "id": mid, "result": {}})
        else:
            send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"unknown method {method}"}})


if __name__ == "__main__":
    main()
