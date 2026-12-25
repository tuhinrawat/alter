"""editcheck.py - checks that run by themselves after every change Code mode makes to a file, so a broken file is caught at once, whether
or not Qwen remembers to look.

Run by themselves (they only read the file; none runs the project's own code): Python's own syntax check, Node's syntax check for JavaScript,
JSON and TOML parsing, PowerShell's parser, and ruff when the project has it. Named, not run: the tests that cover the changed file, with the
command that runs them - tests run the project's code, so they go through run_command and the person's approval as before.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tomllib

import agent_tools as T
import markdown_check

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
TIMEOUT = 20


def _run(cmd, cwd):
    try:
        p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=TIMEOUT, creationflags=NO_WINDOW)
        return p.returncode, (p.stdout + p.stderr).strip()
    except (OSError, subprocess.TimeoutExpired) as e:
        return None, str(e)


def syntax(full, root):
    """-> (name of the check, None if fine or the problem) or None when there is no check for this kind of file."""
    ext = os.path.splitext(full)[1].lower()
    try:
        text, _ = T.read_text(full)
    except (T.ToolError, OSError):
        return None
    if ext in (".py", ".pyw"):
        try:
            compile(text, full, "exec", dont_inherit=True)
            return "Python syntax", None
        except SyntaxError as e:
            return "Python syntax", f"line {e.lineno}: {e.msg}" + (f"\n    {e.text.rstrip()}" if e.text else "")
    if ext == ".json":
        try:
            json.loads(text)
            return "JSON", None
        except ValueError as e:
            return "JSON", str(e)
    if ext == ".toml":
        try:
            tomllib.loads(text)
            return "TOML", None
        except tomllib.TOMLDecodeError as e:
            return "TOML", str(e)
    if ext in (".js", ".mjs", ".cjs") and shutil.which("node"):
        code, out = _run(["node", "--check", full], root)          # parses only; nothing runs
        if code is None:
            return None
        return "JavaScript syntax", None if code == 0 else _short(out.replace(full, os.path.basename(full)))
    if ext in (".ps1", ".psm1"):
        quoted = "'" + full.replace("'", "''") + "'"                  # a PowerShell string: quotes doubled, nothing expanded
        ps = (f"$e = $null; [void][System.Management.Automation.Language.Parser]::ParseFile({quoted}, [ref]$null, [ref]$e); "
              "$e | ForEach-Object { 'line ' + $_.Extent.StartLineNumber + ': ' + $_.Message }")
        code, out = _run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], root)
        if code is None:
            return None
        return "PowerShell syntax", out or None
    return None


def _short(text, room=700):
    lines = [l for l in text.splitlines() if l.strip() and not l.startswith("Node.js v")]
    return "\n".join(lines)[:room]


def ruff(full, root):
    """ruff, when the project has it (its own virtual environment, or on PATH with a config in the project). -> problems or None."""
    if not full.endswith((".py", ".pyw")):
        return None
    exe = next((p for p in (os.path.join(root, d, "Scripts", "ruff.exe") for d in (".venv", "venv", "env")) if os.path.isfile(p)), None)
    if not exe and shutil.which("ruff") and any(os.path.isfile(os.path.join(root, n)) for n in ("ruff.toml", ".ruff.toml", "pyproject.toml")):
        exe = shutil.which("ruff")
    if not exe:
        return None
    code, out = _run([exe, "check", "--quiet", "--output-format", "concise", full], root)
    if code in (None, 0):
        return None
    return _short(out.replace(os.path.realpath(root) + os.sep, ""), 900) or None


TEST_NAME = re.compile(r"(^|[\\/])(tests?|__tests__|spec)[\\/]|(^|[\\/])test_[^\\/]+\.py$|_test\.(py|go)$|\.(test|spec)\.[jt]sx?$", re.I)


def tests_for(root, rel):
    """Test files that mention the changed module, and the command that would run them. -> (files, command) or ([], "")."""
    stem = os.path.splitext(os.path.basename(rel))[0]
    if TEST_NAME.search(rel.replace("\\", "/")):
        found = [rel.replace("\\", "/")]                          # the change is in a test itself
    else:
        if len(stem) < 3 or stem in ("__init__", "index", "main", "utils", "util"):
            return [], ""
        hits = T.search(root, rf"\b{re.escape(stem)}\b", ".", None, max_hits=300)
        found = sorted({h.split(":", 1)[0] for h in hits.splitlines() if ":" in h and TEST_NAME.search(h.split(":", 1)[0])})[:8]
    if not found:
        return [], ""
    first = found[0]
    if first.endswith(".py"):
        has_pytest = any(os.path.isfile(os.path.join(root, n)) for n in ("pytest.ini", "conftest.py")) or (
            os.path.isfile(os.path.join(root, "pyproject.toml")) and "pytest" in open(os.path.join(root, "pyproject.toml"), encoding="utf-8", errors="replace").read())
        cmd = ("python -m pytest -q " + " ".join(found)) if has_pytest else ("python -m unittest " + " ".join(found))
    elif first.endswith(".go"):
        cmd = "go test ./" + os.path.dirname(first).replace("\\", "/")
    elif os.path.isfile(os.path.join(root, "package.json")):
        cmd = "npm test -- " + " ".join(found)
    else:
        cmd = ""
    return found, cmd


def inspect_edit(root, full, rel):
    """Return the existing tool message together with structured check outcomes."""
    checks = []
    try:
        if markdown_check.is_markdown(rel):
            check, _ = markdown_check.inspect(full)
            findings = "\n".join(
                f"Line {issue['line']} ({issue['rule']}): {issue['message']}"
                for issue in check.get("issues", [])[:5]
            )
            detail = "\n[Markdown check] " + check["detail"]
            return detail + ("\n" + findings if findings else ""), [check]
        parts, broken = [], False
        s = syntax(full, root)
        if s:
            name, problem = s
            checks.append({"name": name, "status": "failed" if problem else "passed", "detail": (problem or "")[:900]})
            if problem:
                broken = True
                parts.append(f"CHECK FAILED - {name}: the file is broken now. Fix this before anything else:\n{problem}")
            else:
                parts.append(f"{name}: OK")
        lint = None if broken else ruff(full, root)
        if lint:
            checks.append({"name": "ruff", "status": "failed", "detail": lint})
            parts.append(f"ruff found problems:\n{lint}")
        files, cmd = tests_for(root, rel)
        if files:
            parts.append(f"Tests that use this file: {', '.join(files)}" + (f". Run them before you finish: {cmd}" if cmd else ""))
        return ("\n[Checks after this change] " + "\n".join(parts) if parts else ""), checks
    except Exception as e:      # noqa: BLE001 - a check must never break the edit itself
        return f"\n[Checks after this change could not run: {type(e).__name__}]", checks + [
            {"name": "File checks", "status": "incomplete", "detail": type(e).__name__}]


def after_edit(root, full, rel):
    """What the checks found, for callers that only need the edit message."""
    return inspect_edit(root, full, rel)[0]
