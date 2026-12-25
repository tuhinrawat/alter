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


def inspect(full, *, preview=False):
    """Return a verification row and an optional proposed change based on this snapshot."""
    def unavailable(detail):
        return {"name": CHECK_NAME, "status": "not_run", "detail": detail}, None

    try:
        text, cut = T.read_text(full)
    except (OSError, T.ToolError):
        return unavailable("The Markdown file could not be read.")
    if cut:
        return unavailable("The Markdown file is too large for this checker.")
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
    try:
        result = subprocess.run(
            cmd, input=text.encode("utf-8"), capture_output=True, cwd=TOOLS, timeout=15,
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
    fixable = report["fixable"]
    if fixable:
        # The normal edit pipeline writes UTF-8. Only offer an automated fix
        # when it can preserve the file's encoding and its original snapshot.
        try:
            fixable = same_bytes(full, text)
        except OSError:
            fixable = False
        if not fixable:
            detail += " Automatic fixes require a current UTF-8 file without a BOM."
    check = {"name": CHECK_NAME, "status": "failed" if count else "passed", "detail": detail,
             "issues": issues, "fixable": fixable}
    fixed = report.get("fixed")
    return check, (text, fixed) if fixable and isinstance(fixed, str) and fixed != text else None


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
