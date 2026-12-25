"""Run Alter's fixed Markdown rules on text, with no project config or automatic writes."""

import difflib
import json
import os
from pathlib import Path
import shutil
import subprocess

import agent_tools as T

TOOLS = Path(__file__).resolve().with_name("markdown-tools")
CHECK_NAME = "Markdown"
DIFF_LIMIT = 60000


def is_markdown(path):
    return isinstance(path, str) and Path(path).suffix.lower() in (".md", ".markdown")


def unavailable(detail):
    return {"name": CHECK_NAME, "status": "not_run", "detail": detail}, None


def inspect(full, *, preview=False, context=False):
    """Return a verification row and an optional proposed change based on this snapshot."""
    try:
        text, cut = T.read_text(full)
    except (OSError, T.ToolError):
        return unavailable("The Markdown file could not be read.")
    if cut:
        return unavailable("The Markdown file is too large for this checker.")
    check, fixed = inspect_text(text, preview=preview, context=context)
    if check.get("fixable"):
        # The edit pipeline writes UTF-8. Only offer a fix when it can preserve
        # the file's encoding and its original snapshot.
        try:
            check["fixable"] = same_bytes(full, text)
        except OSError:
            check["fixable"] = False
        if not check["fixable"]:
            check["detail"] += " Automatic fixes require a current UTF-8 file without a BOM."
    return check, (text, fixed) if check.get("fixable") and isinstance(fixed, str) and fixed != text else None


def inspect_text(text, *, preview=False, context=False, reply=False):
    encoded = text.encode("utf-8")
    if len(encoded) > T.MAX_READ_BYTES:
        return unavailable("The Markdown text is too large for this checker.")
    node = shutil.which("node")
    if not node and os.name == "nt" and os.environ.get("ProgramFiles"):
        installed = Path(os.environ["ProgramFiles"]) / "nodejs" / "node.exe"
        if installed.is_file():
            node = str(installed)
    if not node or not (TOOLS / "node_modules" / "markdownlint" / "package.json").is_file():
        return unavailable("Install Node.js 22 or newer and the Alter Markdown tools, then check again.")

    cmd = [node, str(TOOLS / "check.mjs")]
    if preview:
        cmd.append("--fix-preview")
    if reply:
        cmd.append("--reply")
    try:
        result = subprocess.run(
            cmd, input=encoded, capture_output=True, cwd=TOOLS, timeout=15,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            env={key: value for key, value in os.environ.items() if key.upper() not in ("NODE_OPTIONS", "NODE_PATH")},
        )
        if result.returncode != 0:
            return unavailable("Markdown checker could not start. Check Node.js 22+ and reinstall Alter's Markdown tools.")
        report = json.loads(result.stdout)
    except subprocess.TimeoutExpired:
        return {"name": CHECK_NAME, "status": "incomplete", "detail": "Markdown check timed out."}, None
    except (OSError, ValueError):
        return {"name": CHECK_NAME, "status": "incomplete", "detail": "Markdown checker returned no usable result."}, None

    count = report["count"]
    issues = report["issues"]
    detail = f"{count} Markdown {'issue' if count == 1 else 'issues'} found." if count else "No Markdown issues found."
    if count > len(issues):
        detail += f" Showing the first {len(issues)}."
    if context and issues:
        lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
        for issue in issues:
            line = issue["line"]
            if 0 < line <= len(lines):
                issue["source"] = lines[line - 1][:300]
    check = {"name": CHECK_NAME, "status": "failed" if count else "passed", "detail": detail,
             "issues": issues, "fixable": report["fixable"]}
    return check, report.get("fixed")


def diff(path, old, new):
    """Include changes to the final newline in the approval card."""
    out = []
    for line in difflib.unified_diff(old.splitlines(keepends=True), new.splitlines(keepends=True),
                                     f"a/{path}", f"b/{path}"):
        out.append(line.rstrip("\r\n"))
        if not line.endswith(("\r", "\n")):
            out.append(r"\ No newline at end of file")
    return "\n".join(out)


def same_bytes(full, text):
    expected = text.encode("utf-8")
    with open(full, "rb") as file:
        return file.read(len(expected) + 1) == expected
