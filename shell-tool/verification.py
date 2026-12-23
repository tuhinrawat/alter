"""Summarize recorded Code checks without executing another command or model call."""

import re


_TEST_COMMAND = re.compile(
    r"^\s*(?:(?:python(?:3|w)?(?:\.exe)?|py(?:\.exe)?)\s+(?:-[\w.]+\s+)*-m\s+"
    r"(?P<module>unittest|pytest)|(?P<pytest>pytest(?:\.exe)?)|"
    r"(?:npm(?:\.cmd)?|pnpm(?:\.cmd)?|yarn(?:\.cmd)?)\s+(?:run\s+)?test|"
    r"(?:go|cargo|dotnet)(?:\.exe)?\s+test|uv(?:\.exe)?\s+run\s+pytest|"
    r"jest|vitest|mocha|ctest|tox|nox|phpunit|rspec)(?=\s|$)",
    re.IGNORECASE,
)
_UNITTEST = re.compile(r"^Ran ([0-9]{1,9}) tests? in [\d.]+s\s*$", re.MULTILINE)
_PYTEST = re.compile(r"^=*[ \t]*(?:(?:[0-9]{1,9} \w+, )*)([0-9]{1,9}) passed\b[^\n]* in [\d.]+s", re.MULTILINE)
_ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")


def test_runner(command):
    """Identify a direct test invocation. Shell scripts and pipelines have ambiguous exit status."""
    if any(c in command for c in ";|&\r\n"):
        return None
    match = _TEST_COMMAND.match(command)
    if not match:
        return None
    module = match["module"]
    if module:
        return module.lower()
    if match["pytest"] or match.group(0).lower().endswith(" pytest"):
        return "pytest"
    return "project"


def test_count(command, output):
    runner = test_runner(command)
    if runner not in ("unittest", "pytest"):
        return None
    pattern = _UNITTEST if runner == "unittest" else _PYTEST
    cleaned = _ANSI.sub("", output)
    counts = pattern.findall(cleaned)
    if counts:
        return int(counts[-1])
    if runner == "pytest" and re.search(r"^=*[ \t]*no tests ran in [\d.]+s", cleaned, re.MULTILINE):
        return 0
    return None


def test_row(entry, command, last_edit, project):
    outcome = entry.get("outcome") or {}
    row = {"command": command[:400], "phase": (
        "Before the last edit" if last_edit and entry.get("time", 0) < last_edit else
        "After the last edit" if last_edit else "This run"),
    }
    code = outcome.get("exit_code")
    count = outcome.get("test_count")
    if outcome.get("execution") == "not_run":
        row.update(status="not_run", detail=outcome.get("reason"))
    elif entry.get("outcome_unknown") or outcome.get("interrupted") or entry.get("status") == "stopped":
        row.update(status="incomplete", detail="The command stopped before a complete result was recorded.")
    elif entry["args"].get("background"):
        row.update(status="incomplete", detail="See Tasks for the background job’s result.")
    elif type(code) is not int:
        row.update(status="incomplete", detail="A terminal exit status was unavailable.")
    else:
        diagnostic = next((d["text"].split("\n", 1)[0] for d in outcome.get("diagnostics", [])
                           if d.get("level") == "error" and d.get("text")), None)
        row.update(exit=code, transcript=outcome.get("transcript_id"), cwd=outcome.get("start_cwd"))
        if count == 0 and code in (0, 5) and not outcome.get("powershell_errors"):
            row.update(status="not_run", detail="The runner reported zero tests.")
        elif code != 0 or outcome.get("failed"):
            row.update(status="failed", detail=diagnostic)
        elif not outcome.get("start_cwd") or outcome["start_cwd"] != project:
            row.update(status="incomplete", detail="The command’s starting folder did not match this Code project.")
        elif type(count) is int and count > 0:
            row.update(status="passed", count=count)
        else:
            row.update(status="incomplete", detail="The command exited successfully. No test count was confirmed.")
    return row


def summarize(entries, changes, project, review=None):
    latest = {change["path"]: change for change in changes if not change.get("undone")}
    last_edit = max((change.get("time", 0) for change in changes), default=0)
    files = [{"path": path, "checks": change.get("checks", [])} for path, change in list(latest.items())[:12]]
    tests = []
    for entry in entries:
        args = entry.get("args")
        if entry.get("kind") != "tool" or entry.get("name") != "run_command" or not isinstance(args, dict):
            continue
        command = str(args.get("command") or "")
        if test_runner(command):
            tests.append(test_row(entry, command, last_edit, project))
    if not files and not tests:
        return None
    before = [row for row in tests if row["phase"] == "Before the last edit"]
    after = [row for row in tests if row["phase"] != "Before the last edit"]
    recent_tests = before[-3:] + after[-4:]
    return {"files": files, "file_count": len(latest), "tests": recent_tests, "test_runs": len(tests),
            "awaits_rerun": bool(last_edit and before and not after), "review": review or {"status": "not_run", "detail": "No request review was recorded for this run."}}
