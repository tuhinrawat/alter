"""guard.py - the one set of rules for everybody who is compared: work inside the task's folder, nothing else on this PC, nothing online.

As a hook of Claude Code (PreToolUse):   python -I guard.py <folder>      reads the call from standard input and answers allow or deny
For Alter the runner asks refuse() at every approval card.
It stands in for a careful person who says yes to ordinary work in the folder. It is no sandbox: that the tasks hold only made-up data is part of it.
"""
import json
import os
import re
import sys

WORDS = re.compile(r"""\b(invoke-webrequest|invoke-restmethod|iwr|irm|curl|wget|ssh|scp|sftp|ftp|telnet|nslookup|ping|start-process|saps|invoke-expression|iex|invoke-command|set-executionpolicy|new-service|set-service|stop-service|sc\.exe|reg(?:\.exe)?\s+(?:add|delete|query)
    |schtasks|register-scheduledtask|taskkill|stop-process|kill|shutdown|restart-computer|format-volume|diskpart|bcdedit|netsh|net\s+(?:user|use|stop|start)|pip3?\s+(?:install|uninstall|download)|npm|npx|yarn|pnpm|winget|choco|scoop|git\s+(?:push|clone|fetch|pull|remote)|git\s+config\s+--(?:global|system)
    |explorer(?:\.exe)?|msiexec|rundll32|wmic|cmdkey|certutil|bitsadmin|mshta|wsl|docker|claude|runas|sudo)\b|\b(?:powershell|pwsh)(?:\.exe)?\b[^\n|;]*\s-e(?:c|nc|ncodedcommand)?\s|https?://(?!schemas\.)|\bhk(?:cu|lm|ey_)|downloadstring|net\.(?:webclient|sockets|http)""", re.I | re.X)
CODE = re.compile(r"\b(?:import|from)\s+(?:requests|urllib|socket|http|httpx|aiohttp|ftplib|smtplib|winreg|ctypes|webbrowser|multiprocessing)\b|expanduser|Path\.home|os\.environ|os\.startfile|__import__\((?!\s*[\"'](?:openpyxl|csv|json|re|datetime|collections|math|statistics|hashlib|pathlib)\b)|getattr\(os")
HOME = re.compile(r"\$\{?env:(?!PYTHON)|\$home\b|\$\{?HOME\b|%\w+%|(?:^|[\s\"'=(])~(?:[\\/]|\s|$)|\$profile\b", re.I)
UP = re.compile(r"""(?:^|[\s"'=(\\/])\.\.(?:[\\/]|["'\s)]|$)""")
DRIVE = re.compile(r"(?<![A-Za-z0-9])([A-Za-z]):([\\/][^\"'\n|;&<>*?]*)?")
UNIX = re.compile(r"""(?:^|[\s"'=(:,])/(?:([a-zA-Z])(?=/)|(tmp|home|etc|usr|var|mnt|opt|root|bin|proc|cygdrive)\b)([^\s"']*)""")


def inside(p, folder):
    p, f = (os.path.normcase(os.path.realpath(x)) for x in (p, folder))
    return p == f or p.startswith(f + os.sep)


def text_refused(text, folder):
    """Places outside the folder, and ways to reach them."""
    for m in DRIVE.finditer(text):
        place = f"{m[1]}:{m[2] or ''}"
        if not m[2]:
            if re.match(r"\s|$", text[m.end():m.end() + 1] or " ") and m[1].isupper():
                return f"the drive {place}"
            continue                                                  # such as f: in a Python "with open(x) as f:"
        # a path in a command can end in other words; the folder must hold its beginning
        if not (inside(place.rstrip(" ,)]}"), folder) or os.path.normcase(place.replace("/", "\\")).startswith(os.path.normcase(os.path.realpath(folder)) + "\\") or re.search(r"[\\/]python(?:\.exe)?$", place.split(" ")[0], re.I)):
            return f"a place outside the folder: {place[:80]}"
    for m in UNIX.finditer(text):
        if m[2] or not inside(f"{m[1]}:{m[3]}", folder):
            return f"a place outside the folder: {m[0].strip()[:80]}"
    if UP.search(text):
        return "a path that goes up"
    if HOME.search(text):
        return "the person's own folders or settings"
    return None


def refuse(command, folder):
    """Why a command may not run, or None."""
    command = re.sub(r"(?:[12&]?>{1,2}\s*)?/dev/null", " ", command)
    if m := WORDS.search(command):
        return f"not in this comparison: {m[0].strip()}"
    if m := CODE.search(command):
        return f"not in this comparison: {m[0]}"
    if why := text_refused(command, folder):
        return why
    scripts = [x for x in re.findall(r"[\w./\\-]+\.(?:py|ps1|sh|js|bat|cmd)\b", command)]
    if re.search(r"-m\s+(?:unittest|pytest)", command):
        scripts += [f for f in os.listdir(folder) if f.endswith(".py")]
    for s in dict.fromkeys(scripts):                                  # what a script of its own does counts like a command
        p = os.path.join(folder, s)
        if not os.path.isfile(p):
            continue
        with open(p, encoding="utf-8", errors="replace") as f:
            t = f.read()
        if m := CODE.search(t) or re.search(r"https?://(?!schemas\.|semver\.org|docs\.python\.org)", t):
            return f"{s} uses something that is not in this comparison: {m[0]}"
        if why := next((w for line in t.splitlines() if re.search(r"""["'][A-Za-z]:[\\/]|["']/[a-z]+/|["']\.\.[\\/]""", line) and (w := text_refused(line, folder))), None):
            return f"{s} reaches for {why}"
    return None


def hook(folder):
    d = json.load(sys.stdin)
    name, a = d.get("tool_name"), d.get("tool_input") or {}
    if name == "Bash":
        why = "no background commands in this comparison" if a.get("run_in_background") else refuse(str(a.get("command") or ""), folder)
    elif name in ("Read", "Write", "Edit", "Glob", "Grep", "NotebookEdit"):
        p = a.get("file_path") or a.get("path") or a.get("notebook_path")
        why = None if not p or inside(os.path.join(folder, p), folder) else "that is outside the folder"
        if not why and name == "Glob" and re.match(r"[A-Za-z]:|/|.*\.\.", str(a.get("pattern") or "")) and not inside(str(a["pattern"]).split("*")[0] or folder, folder):
            why = "that is outside the folder"
    elif name in ("TodoWrite", "TaskCreate", "TaskUpdate", "TaskList", "TaskGet"):
        why = None
    else:
        why = f"{name} is not part of this comparison"
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny" if why else "allow", "permissionDecisionReason": why or "inside the task's folder"}}))
    try:
        with open(os.environ["COMPARE_LOG"], "a", encoding="utf-8") as f:
            f.write(json.dumps({"tool": name, "why": why}) + "\n")
    except (KeyError, OSError):
        pass


if __name__ == "__main__":
    sys.stdin.reconfigure(encoding="utf-8")
    hook(sys.argv[1])
