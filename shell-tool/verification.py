"""Summarize recorded Code checks without executing another command or model call."""

import hashlib
import json
import os
import re
import stat

from agent_tools import MAX_READ_BYTES, ToolError, resolve


def file_versions(project, paths):
    """Record bounded byte-level versions of the selected project files."""
    versions = {}
    for path in paths:
        try:
            full = resolve(project, path)
            info = os.stat(full)
            if info.st_size > MAX_READ_BYTES or not stat.S_ISREG(info.st_mode):
                versions[path] = None
                continue
            with open(full, "rb") as f:
                initial = os.fstat(f.fileno())
                data = f.read(MAX_READ_BYTES + 1)
                final = os.fstat(f.fileno())
            versions[path] = (hashlib.sha256(data).hexdigest()
                              if len(data) <= MAX_READ_BYTES and len(data) == initial.st_size == final.st_size
                              and initial.st_mtime_ns == final.st_mtime_ns else None)
        except FileNotFoundError:
            versions[path] = "missing"
        except (OSError, ToolError):
            versions[path] = None
    return versions


def latest_tracked_test(entries):
    for card in reversed(entries):
        if card.get("kind") == "verification":
            test = next((row for row in reversed(card["tests"]) if row.get("tracked")), None)
            if test:
                entry = next((e for e in reversed(entries) if e["id"] == test["id"]), None)
                return entry, card["id"]
    return None, None


def commit_test_result(entry):
    if entry["status"] in ("waiting", "running"):
        return {"status": entry["status"]}
    if entry.get("outcome_unknown"):
        return {"status": "incomplete", "detail": "The terminal host stopped before recording the result."}
    row = test_row(entry, entry["args"]["command"], 0, os.path.normcase(entry["args"]["cwd"]))
    return {key: row[key] for key in ("status", "detail", "exit", "count", "transcript") if key in row}


def current_test_files(project, entry, versions=None):
    outcome = entry["outcome"]
    before, after = outcome["test_files_start"], outcome["test_files_end"]
    now = file_versions(project, before) if versions is None else versions
    changed, during, unavailable = [], [], []
    for path, version in before.items():
        if version is not None and after[path] is not None and version != after[path]:
            during.append(path)
        elif version is not None and now.get(path) is not None and version != now[path]:
            changed.append(path)
        elif version == "missing" or None in (version, after[path], now.get(path)):
            unavailable.append(path)
    return {"id": entry["id"], "paths": list(before), "changed": changed, "during": during, "unavailable": unavailable}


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


# Only confirm plain execution requirements here. Timing, success and reporting
# requirements still depend on their own evidence.
_RUN_ONCE = re.compile(
    r"(?:(?:run|execute) (?:the test suite )?(?:exactly )?once (?:using|with) (?P<first>.+)|"
    r"(?:the )?test suite (?:is|was|must be) (?:run|executed) (?:exactly )?once (?:using|with) (?P<second>.+)|"
    r"(?:run|execute) (?P<last>.+?) (?:exactly )?once)",
    re.IGNORECASE,
)


def command_result(entry):
    outcome = entry.get("outcome") or {}
    if outcome.get("execution") == "not_run":
        return "command did not run"
    if entry.get("outcome_unknown") or outcome.get("interrupted") or entry.get("status") == "stopped":
        return "command interrupted; outcome unconfirmed"
    code = outcome.get("exit_code")
    if type(code) is not int:
        if entry.get("status") == "done" and isinstance(entry.get("args"), dict) and entry["args"].get("background"):
            return "command started in the background; completion unconfirmed"
        return "command execution unconfirmed"
    count = outcome.get("test_count")
    result = f"command executed, exit code {code}"
    if type(count) is int:
        result += f"; test runner reported {count} tests"
    if code or outcome.get("failed"):
        result += "; unsuccessful result"
    return result


def review_steps(entries):
    lines = []
    for entry in entries[-30:]:
        status = (command_result(entry) if entry.get("name") == "run_command"
                  else "done" if entry.get("status") == "done" else "error")
        lines.append(f"{entry.get('name')} {json.dumps(entry.get('args'), ensure_ascii=False)[:160]}: {status}")
    return "\n".join(lines)


def confirmed_test_runs(requirements, entries, project):
    confirmed = set()
    for ident, need in requirements:
        match = _RUN_ONCE.fullmatch(" ".join(need.strip().removesuffix(".").replace("`", "").split()))
        if not match:
            continue
        command = next(value for value in match.groups() if value is not None)
        if not test_runner(command):
            continue
        matching = [entry for entry in entries if entry.get("name") == "run_command"
                    and isinstance(entry.get("args"), dict)
                    and " ".join(str(entry["args"].get("command") or "").split()) == command
                    and (entry.get("outcome") or {}).get("execution") != "not_run"]
        if len(matching) != 1:
            continue
        entry = matching[0]
        outcome = entry.get("outcome") or {}
        count = outcome.get("test_count")
        if (type(count) is int and count > 0 and type(outcome.get("exit_code")) is int
                and outcome.get("start_cwd") == project and not entry["args"].get("background")
                and not entry.get("outcome_unknown") and not outcome.get("interrupted")
                and entry.get("status") in ("done", "error")):
            confirmed.add(ident)
    return confirmed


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
            if outcome.get("test_files_start") and set(outcome["test_files_start"]) == set(outcome.get("test_files_end") or {}):
                row.update(id=entry["id"], tracked=True)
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
