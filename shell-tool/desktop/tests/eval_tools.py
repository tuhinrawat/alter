"""eval_tools.py - does the chat pick the right tool for what a person asks? Only the choice is looked at: no tool is run.

    python -I eval_tools.py [repeats, default 2]
Uses the tool descriptions of shell_mcp.py and the notes the chat page really sends (read from richtext-live.js). Needs a loaded model.
"""
import json
import os
import re
import sys

SHELL = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, SHELL)
import shell_mcp                          # noqa: E402
from desktop import desktop as D          # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
# what is asked: the tools that are right, and words the task must carry over
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "tool_asks.json"), encoding="utf-8") as _f:
    ASKS = [(r["ask"], set(r["right"]), r["words"]) for r in json.load(_f)]
SEARCH = {"name": "web_search_exa", "description": "Search the web for any topic and get clean, ready-to-use content. Best for: finding current information, news, facts, people, companies.",
          "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}}


def note(js, name):
    """A text constant of the page, as the page builds it."""
    body = re.search(r"const " + name + r" = ((?:\"(?:[^\"\\]|\\.)*\"\s*\+?\s*)+);", js).group(1)
    return "".join(json.loads(x) for x in re.findall(r"\"(?:[^\"\\]|\\.)*\"", body))


def main():
    reps, good, n = int(sys.argv[1]) if len(sys.argv) > 1 else 2, 0, 0
    with open(os.path.join(os.path.dirname(SHELL), "ui-patch", "richtext-live.js"), encoding="utf-8") as f:
        js = f.read()
    system = "You are a helpful assistant." + note(js, "SHELL_NOTE") + note(js, "COMPUTER_NOTE")
    tools = [D.fn(t["name"], t["description"], t["inputSchema"].get("properties", {}), t["inputSchema"].get("required", [])) for t in [*shell_mcp.TOOLS, SEARCH]]
    for _ in range(reps):
        for ask, right, words in ASKS:
            m = D.chat([{"role": "system", "content": system}, {"role": "user", "content": ask}], tools, max_tokens=12000)
            c = (m.get("tool_calls") or [None])[0]
            name, args = (c["function"]["name"], c["function"].get("arguments") or "") if c else (None, "")
            ok = name in right and all(w in re.sub(r"\s*:\s*", ":", args.lower()) for w in words)
            good, n = good + ok, n + 1
            print(f"{'PASS' if ok else 'FAIL'}  {str(name):16} {ask[:70]:72} {' '.join((args or m.get('content') or '').split())[:150]}", flush=True)
    print(f"\n{good}/{n} right")
    return 0 if good == n else 1


if __name__ == "__main__":
    sys.exit(main())
