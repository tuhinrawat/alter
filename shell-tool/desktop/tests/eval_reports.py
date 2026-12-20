"""eval_reports.py - can the local model ask for a correct Excel or Word file? Judged by what stands in the file. Made-up data only.

    python -I eval_reports.py [repeats, default 2]
Files go to a temporary folder and are not opened. Needs a loaded model; costs nothing.
"""
import json
import os
import re
import sys
import tempfile
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
import reports as R                     # noqa: E402
import shell_mcp                        # noqa: E402
from desktop import desktop as D        # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
t = next(t for t in shell_mcp.TOOLS if t["name"] == "make_report")
TOOLS = [D.fn(t["name"], t["description"], t["inputSchema"]["properties"], t["inputSchema"]["required"])]
HOLD = "INFY 10 shares, average 1500, now 1620; TCS 4 shares, average 3900, now 3510; HDFC Bank 12 shares, average 1600, now 1712; ITC 50 shares, average 410, now 455"


def sheet(made):
    """-> (number of formulas, every figure worked out in the file)"""
    s = made["sheets"]
    return sum("parts" in c for x in s for c in x["cols"]), {round(v, 4) for x in s for r in [*x["rows"], x["total"] or []] for v in r if isinstance(v, (int, float))}


# what is asked: the figures that must stand in the file (rupees, or a share as 0.x), whether it needs formulas, or words for a Word file
ASKS = {
    "holdings": (f"Put my holdings in an Excel file with invested amount, current value, profit and profit percent, and totals: {HOLD}.", [15000, 54700 + 0, 1200, -1560, 1344, 2250, 3234, 0.08], True),
    "expenses with a chart": ("Make an Excel sheet of my expenses with each one's share of the total and a pie chart: rent 30000, food 12000, travel 8000.", [0.6, 0.24, 0.16], True),
    "loan table": ("Make an Excel file comparing three loans by simple interest (amount x rate x years): A 500000 at 9% for 3 years, B 500000 at 8.5% for 4 years, C 400000 at 10% for 3 years. Show the interest and the total to pay.",
                   [135000, 170000, 120000, 635000, 670000, 520000], True),
    "word": ("Write a one-page Word document on why index funds suit beginners, with two headings, a bullet list and a small comparison table.", ["index", "<w:tbl>", 'w:val="Heading', "<w:numPr>"], None),
}
ASKS["holdings"] = (ASKS["holdings"][0], [15000, 15600, 19200, 20500, 70300, 73534, 3234, -1560, 0.08], True)


def main():
    reps, good, n = int(sys.argv[1]) if len(sys.argv) > 1 else 2, 0, 0
    real = R.tidy_sheet
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        R.DIR, R.office = tmp, lambda *a, **k: {"away": "not asked here"}
        for _ in range(reps):
            for name, (ask, want, formulas) in ASKS.items():
                made, files, tries, text = {"sheets": []}, [], 0, ""
                R.tidy_sheet = lambda *a: made["sheets"].append(real(*a)) or made["sheets"][-1]
                msgs = [{"role": "system", "content": "You are a helpful assistant."}, {"role": "user", "content": ask}]
                while tries < 4 and not files:                         # it may put right what the tool refused
                    m = D.chat(msgs, TOOLS, max_tokens=8000)
                    c = (m.get("tool_calls") or [None])[0]
                    if not c:
                        text = m.get("content") or ""
                        break
                    tries, made["sheets"] = tries + 1, []
                    try:
                        text, failed = R.tool(json.loads(c["function"]["arguments"]), files.append)
                    except ValueError:
                        text = "error: not valid JSON"
                    msgs += [{"role": "assistant", "content": "", "tool_calls": [c]}, {"role": "tool", "tool_call_id": c["id"], "content": text}]
                if formulas is None:
                    body = zipfile.ZipFile(files[0]).read("word/document.xml").decode() if files and files[0].endswith(".docx") else ""
                    miss = [w for w in want if w.lower() not in body.lower()]
                else:
                    k, have = sheet(made) if files else (0, set())
                    miss = [w for w in want if not any(abs(w - h) < 0.006 for h in have)] + (["formulas"] if formulas and not k else [])
                ok = bool(files) and not miss and "CHECK FAILED" not in text
                good, n = good + ok, n + 1
                print(f"{'PASS' if ok else 'FAIL'}  {name:22} {tries} call(s)  {'missing ' + str(miss) if miss else ''}  {' '.join(re.sub(r'Saved as.*?[.]xlsx|Saved as.*?[.]docx', '', text).split())[:260]}", flush=True)
    print(f"\n{good}/{n} right")
    return 0 if good == n else 1


if __name__ == "__main__":
    sys.exit(main())
