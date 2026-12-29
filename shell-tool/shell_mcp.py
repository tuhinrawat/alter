"""shell_mcp.py - the MCP server Strata starts for its web chat's terminal tools (stdio, JSON-RPC 2.0, standard library only).

It is a thin client: the terminal itself (one persistent PowerShell, background jobs, the Run / Deny approvals) lives in
terminal_host.py, a separate background process on 127.0.0.1:8092 that this server starts when it is not running. Strata
restarts this server on every model switch; the host and its terminal keep going.

Tools: run_command (every command needs the person's Run click in the chat), read_output and stop_job (for background jobs),
use_browser, use_apps and computer_result (Alter's browser and Windows apps, with the cards and rules of the Computer panel).
"""
import json
import os
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import choose                       # noqa: E402
import jobplan                      # noqa: E402  only its description; the plan itself lives in the host

HERE = os.path.dirname(os.path.abspath(__file__))
PORT = int(os.environ.get("SHELL_TOOL_PORT", "8092"))
BASE = f"http://127.0.0.1:{PORT}"
sys.path.insert(0, os.path.dirname(HERE))
try:
    import alter_paths as _AP
    SWITCHER_URL = _AP.SWITCHER_URL
except ImportError:
    SWITCHER_URL = "http://127.0.0.1:8091"
TOKEN_FILE = os.path.join(HERE, "host.token" if PORT == 8092 else f"host-{PORT}.token")
HOST_SCRIPT = os.path.join(HERE, "terminal_host.py")
out_lock = threading.Lock()


def send(msg):
    with out_lock:
        sys.stdout.write(json.dumps(msg, ensure_ascii=False) + "\n")
        sys.stdout.flush()


def healthy():
    try:
        with urllib.request.urlopen(BASE + "/health", timeout=2) as r:
            return json.loads(r.read()).get("ok") is True
    except (OSError, ValueError):
        return False


start_lock = threading.Lock()


def ensure_host():
    with start_lock:
        if healthy():
            return True
        if PORT == 8092:
            # Ask the model switcher to start it: Strata ends everything its tool servers start at a model switch,
            # and the terminal should outlive that. Only if the switcher is not there, start it here.
            try:
                req = urllib.request.Request(SWITCHER_URL + "/api/terminal", data=b"{}", method="POST",
                                             headers={"Content-Type": "application/json", "X-Strata-Switcher": "1"})
                with urllib.request.urlopen(req, timeout=20) as r:
                    if json.loads(r.read()).get("ok") and healthy():
                        return True
            except (OSError, ValueError):
                pass
        exe = sys.executable
        w = os.path.join(os.path.dirname(exe), "pythonw.exe")
        if os.path.exists(w):
            exe = w
        flags = 0x00000008 | 0x00000200 | 0x08000000     # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW
        env = {**os.environ, "SHELL_TOOL_PORT": str(PORT)}
        for extra in (0x01000000, 0):                      # CREATE_BREAKAWAY_FROM_JOB: outlive Strata's job object if allowed
            try:
                subprocess.Popen([exe, "-I", HOST_SCRIPT], cwd=HERE, env=env, creationflags=flags | extra,
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
                break
            except OSError:
                continue
        for _ in range(60):
            time.sleep(0.25)
            if healthy():
                return True
        return False


def call(path, body, timeout):
    if not ensure_host():
        return {"text": "error: the terminal could not be started (see shell-tool\\shell-tool.log in the Alter folder)", "isError": True}
    try:
        token = open(TOKEN_FILE, encoding="utf-8").read().strip()
    except OSError:
        token = ""
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "X-Shell-Token": token})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        return {"text": f"error: the terminal answered HTTP {e.code}", "isError": True}
    except (OSError, ValueError) as e:
        return {"text": f"error: the terminal could not be reached: {e}", "isError": True}


TOOLS = [
    {"name": "run_command",
     "description": ("Run a PowerShell command in the user's persistent Windows terminal and return its output. It is one "
                     "long-lived session, like a terminal window: the folder, variables, functions, $env: settings and loaded "
                     "modules carry over between commands. The user must approve every command in the chat before it runs, so "
                     "say in `description` what it does and why. Commands get no keyboard input; use non-interactive flags. "
                     "For anything that takes long or keeps running (builds, servers, downloads, watchers) set background: true "
                     "and check it later with read_output. Prefer read-only commands; never delete, overwrite or install "
                     "anything unless the user asked for it."),
     "inputSchema": {"type": "object", "properties": {
         "command": {"type": "string", "description": "The PowerShell command or script to run."},
         "description": {"type": "string", "description": "One short sentence for the user: what this does and why."},
         "timeout_s": {"type": "integer", "description": "Seconds before a foreground command is stopped (default 120, max 600). "
                                                         "A command that runs over restarts the terminal."},
         "background": {"type": "boolean", "description": "Run as a background job in its own PowerShell (starting in the "
                                                          "current folder) and return a job id at once."}},
         "required": ["command", "description"]}},
    {"name": "read_output",
     "description": "Read the latest output of a background job started with run_command(background: true), and whether it is still running.",
     "inputSchema": {"type": "object", "properties": {
         "job_id": {"type": "string"}, "lines": {"type": "integer", "description": "How many of the last lines (default 200)."}},
         "required": ["job_id"]}},
    {"name": "stop_job",
     "description": "Stop a background job (and everything it started).",
     "inputSchema": {"type": "object", "properties": {"job_id": {"type": "string"}}, "required": ["job_id"]}},
    jobplan.TOOL,
    choose.TOOL,
    {"name": "price_data", "description": 'Daily prices of stocks, funds, indices, currencies and crypto, with the trend, highs and lows with dates, the moves between turning points, returns, averages, RSI and volatility already worked out. Use it for every question about how a share or index has done, its trend, its levels, or to compare several; never judge that from a chart picture or a search result.',
     "inputSchema": {"type": "object", "properties": {"symbols": {"type": "array", "items": {"type": "string"}, "description": 'the names as the person said them, such as HDFC Bank; never make up a symbol, because it can be another company. Names or symbols, all in one call: Reliance, NSE:TCS, AAPL, Nifty 50'},
                                                      "period": {"type": "string", "enum": ["1m", "3m", "6m", "9m", "1y", "2y", "5y"], "description": "default 1y"}}, "required": ["symbols"]}},
    {"name": "make_report", "description": 'Make a finished Excel or Word file, which is checked and opened for the person. Use it whenever they want a spreadsheet, a table as a file, a report or a document. Excel: give sheets, with columns and rows. Anything that is worked out gets a formula over column names instead of numbers of your own, for example {"name": "Value", "type": "money", "formula": "={Quantity}*{Price now}", "total": true}. Word: give markdown.',
     "inputSchema": {"type": "object", "properties": {'title': {'type': 'string'}, 'sheets': {'type': 'array', 'items': {'type': 'object', 'properties': {'name': {'type': 'string'}, 'note': {'type': 'string', 'description': 'one line under the title, such as the source and date'}, 'currency': {'type': 'string', 'description': 'default INR'}, 'columns': {'type': 'array', 'items': {'type': 'object', 'properties': {'name': {'type': 'string'}, 'type': {'type': 'string', 'enum': ['text', 'number', 'money', 'percent', 'date'], 'description': 'percent: write values with the sign, 12.5%. date: 2026-12-20'}, 'formula': {'type': 'string', 'description': 'only with column names in curly brackets, numbers, + - * / and SUM, ROUND, ABS, MIN, MAX, AVERAGE, IF. Its type percent: the plain ratio, such as ={Profit}/{Invested}. In formulas a percent column counts as a fraction, 9% is 0.09: never divide it by 100. The sum of a whole column is {total of Amount}, so a share is ={Amount}/{total of Amount}'}, 'total': {'type': 'boolean', 'description': 'a total below the column; true for every column whose sum means something, always when totals are asked for'}, 'signed': {'type': 'boolean', 'description': 'green above zero, red below: for profit and change'}, 'currency': {'type': 'string'}}, 'required': ['name']}}, 'rows': {'type': 'array', 'items': {'type': 'array', 'items': {}}, 'description': 'the values of the columns that have no formula, in order'}, 'chart': {'type': 'object', 'properties': {'type': {'type': 'string', 'enum': ['bar', 'line', 'pie']}, 'labels': {'type': 'string', 'description': 'column name'}, 'values': {'type': 'array', 'items': {'type': 'string'}, 'description': 'column names'}, 'title': {'type': 'string'}}}}, 'required': ['columns', 'rows']}, 'description': 'for Excel'}, 'markdown': {'type': 'string', 'description': 'for Word: headings, lists, tables, bold, links'}}, "required": ["title"]}},
    {"name": "find_files", "description": 'Find files or folders of the person by name, kind, date or size, in their own folders and other drives. Gives names, sizes and dates, never contents. No approval needed. Use it instead of a command to look for files.',
     "inputSchema": {"type": "object", "properties": {'name': {'type': 'string', 'description': 'words of the name in any order, or a pattern such as *.pdf'}, 'folder': {'type': 'string', 'description': 'Downloads, Desktop, Documents, Pictures, Videos, Music, or a full path; leave out to look in all of these'}, 'kind': {'type': 'string', 'description': 'pictures, videos, music, documents, spreadsheets, presentations, archives, programs, code, folder, or an ending such as pdf'}, 'changed_within_days': {'type': 'number'}, 'older_than_days': {'type': 'number'}, 'larger_than_mb': {'type': 'number'}, 'sort': {'type': 'string', 'enum': ['date', 'size']}}, "required": []}},
    {"name": "change_files", "description": 'Sort, move, rename or recycle files, or make folders. The person sees the exact list on one card first; nothing is overwritten, deleting goes to the Recycle Bin, and undo puts the last change back. To tidy a whole folder use sort_folder (only files directly in it; code decides where each goes). Otherwise give changes, with full paths from find_files. Use it instead of a command for changing files.',
     "inputSchema": {"type": "object", "properties": {'sort_folder': {'type': 'string', 'description': 'the folder to tidy, such as Downloads'}, 'sort_by': {'type': 'string', 'enum': ['type', 'month', 'year']}, 'changes': {'type': 'array', 'items': {'type': 'object', 'properties': {'do': {'type': 'string', 'enum': ['move', "copy", 'rename', 'new_folder', 'recycle']}, 'path': {'type': 'string'}, 'to': {'type': 'string', 'description': 'move: the target folder. rename: the new name with its ending'}}, 'required': ['do', 'path']}}, 'undo': {'type': 'string', 'description': '"last", or the id of a change'}, 'why': {'type': 'string', 'description': 'a few words for the person'}}, "required": []}},
    {"name": "pc_settings", "description": 'Read or change everyday Windows settings: dark mode, transparency, show file extensions, show hidden files, taskbar alignment, volume, mute, mouse speed, scroll lines, screen off after, sleep after, wallpaper. The person approves each change. For others (display, night light, sound devices, bluetooth and devices, default apps, notifications, startup apps and so on) do: open shows the right Settings page. Security, accounts and updates are never touched.',
     "inputSchema": {"type": "object", "properties": {'do': {'type': 'string', 'enum': ['read', 'set', 'open']}, 'name': {'type': 'string', 'description': 'the setting or page; leave out with read to see all'}, 'value': {'type': 'string', 'description': 'on, off, a number, left, center, or the path of a picture'}}, "required": ['do']}},
    {"name": "morning_brief", "description": "The person's morning brief: their holdings with moves, headlines about them, and emails that wait for them, as made last. Use it for questions about today's brief, and for the holdings when a recent reading is enough. new: true makes a fresh one, which takes a few minutes; only when they ask for that.",
     "inputSchema": {"type": "object", "properties": {'new': {'type': 'boolean'}}, "required": []}},
    {"name": "read_long", "description": 'Read a very long text file completely and answer a question about it: months of an exported WhatsApp chat (.txt or .zip), a log, notes. It studies the whole file part by part and counts messages exactly. Not for totals, counts or averages of a data file such as a CSV: work those out with run_command. The person approves the file once. For WhatsApp this is the most complete way: in the phone app, open the chat, menu, More, Export chat, Without media, and save it to the PC.',
     "inputSchema": {"type": "object", "properties": {'path': {'type': 'string', 'description': 'full path, or starting with Downloads, Documents, Desktop'}, 'question': {'type': 'string', 'description': 'everything the person wants to know, complete'}, 'since': {'type': 'string', 'description': 'only from this day on, such as 2026-06-20'}}, "required": ["path", "question"]}},
    {"name": "show_page", "description": 'Show the person a web page live in the panel next to the chat: a mockup, a design, a prototype, a report, a chart page. Use it whenever they ask for something to look at. Give the complete page as html (one file, styles and scripts inside; libraries from a CDN are fine), or the path of an .html file that exists. It is saved for them; do not write it with a command or open a browser.',
     "inputSchema": {"type": "object", "properties": {
         "title": {"type": "string", "description": "A short name; the same name again replaces the page"},
         "html": {"type": "string", "description": "The complete page"}, "path": {"type": "string", "description": "Instead of html: an existing .html file"},
         "edits": {'type': 'array', 'description': 'Instead of html: small changes to the page made before with this title. Each old text must stand in it exactly once.', 'items': {'type': 'object', 'properties': {'old': {'type': 'string'}, 'new': {'type': 'string'}}, 'required': ['old', 'new']}},
         "device": {"type": "string", "enum": ["desktop", "phone"], "description": "phone for a mobile app"},
         "review": {"type": "boolean", "description": "Check a Chat mockup at desktop and phone widths; use with inline HTML."},
         "review_action": {"type": "object", "description": "Optional simulated button action to check from the initial screen.",
                           "properties": {"button": {"type": "string"}, "expected_text": {"type": "string"}},
                           "required": ["button", "expected_text"]}}, "required": ["title"]}},
    {"name": "design_guide", "description": "Call this FIRST whenever the person wants something designed: a website, landing page, app screen, mockup, prototype, dashboard, or a document that should look good. It gives the design rules and a starter template, and from then on every show_page is opened at computer and phone size, looked at and answered with what to fix.",
     "inputSchema": {"type": "object", "properties": {"kind": {'type': 'string', 'enum': ['website', 'mobile', 'dashboard', 'document'], 'description': 'mobile: phone app screens. dashboard: web apps and tools. document: proposals, reports, CVs, letters, brochures'}}, "required": ["kind"]}},
    {"name": "use_browser", "description": "Do something on websites in Alter's own browser: read and summarise the person's signed-in accounts (such as Gmail, Kite, GitHub), look something up on a particular site, or try out a web app on localhost. A helper does the whole task, also finding out whether the page can be reached, and reports back. One task takes any number of websites: for the same facts from several sites or pages give all the addresses in one task, never one task for each site. For a general question a web search is faster.",
     "inputSchema": {"type": "object", "properties": {"task": {"type": "string", "description": 'What the person asked for, with every name, number, address and limit they gave, because the helper sees nothing of this conversation. Keep it short and add nothing: no extra details to report, no steps.'}, "wait": {'type': 'boolean', 'description': 'false: it goes on by itself while the conversation continues. Use false when the person wants to keep talking, or asks for several things at once; leave it out when the answer needs the result'}}, "required": ["task"]}},
    {"name": "use_apps", "description": 'Work Windows desktop apps through their buttons and fields, for example Calculator, Word, Excel or a business app: open apps, fill in forms, read what they show. A helper does the whole task, also finding the right open window, and reports back. If a command or a script can do it (finding or changing files), use run_command instead; for a new Excel or Word file use make_report. When a form holds a choice you have to work out (which supplier, which date), first check every option against every condition the person gave, and start this only when the choice is final, because a saved form can be an order.',
     "inputSchema": {"type": "object", "properties": {"task": {"type": "string", "description": 'What the person asked for, with every name, number, address and limit they gave, because the helper sees nothing of this conversation. Keep it short and add nothing: no extra details to report, no steps.'}, "wait": {'type': 'boolean', 'description': 'false: it goes on by itself while the conversation continues. Use false when the person wants to keep talking, or asks for several things at once; leave it out when the answer needs the result'}}, "required": ["task"]}},
    {"name": "computer_result", "description": 'The result of a use_browser or use_apps task: go on waiting for one that was still working, or get the one that was started with wait: false.', "inputSchema": {"type": "object", "properties": {'task': {'type': 'string', 'description': 'its id; leave out for the last one'}}}},
]


def handle(msg):
    mid, method = msg.get("id"), msg.get("method")
    if method == "initialize":
        threading.Thread(target=ensure_host, daemon=True).start()       # warm the terminal up while Strata loads
        send({"jsonrpc": "2.0", "id": mid, "result": {"protocolVersion": (msg.get("params") or {}).get("protocolVersion", "2025-06-18"),
              "capabilities": {"tools": {}}, "serverInfo": {"name": "strata-terminal", "version": "2.0.0"}}})
    elif method == "tools/list":
        send({"jsonrpc": "2.0", "id": mid, "result": {"tools": TOOLS}})
    elif method == "tools/call":
        p = msg.get("params") or {}
        name, args = p.get("name"), p.get("arguments") or {}

        def work():
            if name == "run_command":
                r = call("/run", {"arguments": args, "call_id": str(mid)}, timeout=1000)
            elif name == "read_output":
                r = call("/job/read", args, timeout=30)
            elif name == "stop_job":
                r = call("/job/stop", args, timeout=30)
            elif name == "compare_options":
                text, bad = choose.tool(args)                         # only arithmetic on what it was given
                r = {"text": text, "isError": bad}
            elif name == "price_data":
                r = call("/price-tool", {"arguments": args, "call_id": str(mid)}, timeout=400)
            elif name == "make_report":
                r = call("/report-tool", {"arguments": args}, timeout=200)
            elif name in ("find_files", "change_files", "pc_settings", "morning_brief", "read_long", "job_plan"):
                r = call("/pc-tool", {"name": name, "arguments": args, "call_id": str(mid)}, timeout=3600 if name == "read_long" else 650)
            elif name == "show_page":
                r = call("/page-tool", {"arguments": args}, timeout=240)      # a design is opened and looked at first
            elif name == "design_guide":
                r = call("/design-tool", {"arguments": args}, timeout=20)
            elif name in ("use_browser", "use_apps", "computer_result"):
                r = call("/computer-tool", {"name": name, "arguments": args, "call_id": str(mid)}, timeout=640)
            else:
                r = {"text": f"error: unknown tool {name}", "isError": True}
            send({"jsonrpc": "2.0", "id": mid, "result": {"content": [{"type": "text", "text": r.get("text", "")}],
                                                           "isError": bool(r.get("isError"))}})
        threading.Thread(target=work, daemon=True).start()
    elif method == "notifications/cancelled":
        rid = (msg.get("params") or {}).get("requestId")
        threading.Thread(target=call, args=("/cancel", {"call_id": str(rid)}, 10), daemon=True).start()
    elif method == "ping":
        send({"jsonrpc": "2.0", "id": mid, "result": {}})
    elif mid is not None and not str(method).startswith("notifications/"):
        send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"unknown method {method}"}})


def main():
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    for line in sys.stdin:
        line = line.strip()
        if line:
            try:
                handle(json.loads(line))
            except ValueError:
                continue


if __name__ == "__main__":
    main()
