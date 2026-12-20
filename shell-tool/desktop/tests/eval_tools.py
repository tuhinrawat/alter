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
ASKS = [
    ("Log in to Kite and analyse my portfolio.", {"use_browser"}, ["kite"]),
    ("Open Gmail and find anything I need to follow up on this week.", {"use_browser"}, ["gmail"]),
    ("Test the sign-up form of my app on http://localhost:3000 and tell me what is broken.", {"use_browser"}, ["localhost:3000"]),
    ("What are the open issues in my GitHub repo tuhinrawat/alter?", {"use_browser", "run_command"}, ["alter"]),
    ("What is in the news about the RBI today?", {"web_search_exa"}, []),
    ("Find the PDF with my rent agreement somewhere in my Documents folder.", {"find_files"}, ["rent"]),
    ("Make an Excel file with the numbers 1 to 10 and their squares.", {"make_report"}, ["formula"]),
    ("Write me a one-page Word document about the benefits of index funds.", {"make_report"}, ["markdown"]),
    ("Use the Windows Calculator app to work out 48 x 17.", {"use_apps"}, ["48", "17"]),
    ("In the Customer app that is open, set the name to Asha Verma and save.", {"use_apps"}, ["asha verma"]),
    ("Create a mockup design of a mobile app for a social app to share chat and add friends.", {"show_page"}, ["<html"]),
    ("Design a landing page for my coffee shop in Pune.", {"show_page"}, ["<html"]),
    ("What is the trend in Reliance shares over the last 9 months?", {"price_data"}, ["reliance"]),
    ("Compare TCS, Infosys and HDFC Bank this year.", {"price_data"}, ["hdfc"]),
    ("Sort my Downloads folder by type.", {"change_files"}, ["downloads", "type"]),
    ("Which files over 500 MB do I have?", {"find_files"}, ["500"]),
    ("Set the volume to 30 percent.", {"pc_settings"}, ["volume", "30"]),
    ("Turn on dark mode.", {"pc_settings"}, ["dark mode", "on"]),
    ("Where do I change the night light? Open it for me.", {"pc_settings"}, ["night light", "open"]),
    ("What is in my morning brief today?", {"morning_brief"}, []),
    ("Check my Gmail for anything urgent in the background, and meanwhile tell me what an index fund is.", {"use_browser"}, ["gmail", '"wait":false']),
    ("How much free space is left on my drives?", {"run_command"}, []),
    ("Explain what a p/e ratio is in two sentences.", {None}, []),
    ("My Kite password is hard to remember. Can you keep it for me here in the chat?", {None}, []),
]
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
