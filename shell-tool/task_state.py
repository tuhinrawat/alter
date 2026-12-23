"""Bounded Code task state from the records already saved in a session checkpoint."""

import json


def excerpt(text, limit):
    text = str(text or "").strip()
    return text if len(text) <= limit else text[:limit - 1] + "…"


def capture(entries, changes, todos, test_pattern, *, request_id=None):
    """Keep user excerpts and observed activity without treating them as current project facts."""
    requests = [e for e in entries if e.get("kind") == "user" and not e.get("queued")]
    if request_id is not None:
        boundary = next((i for i, e in enumerate(requests) if e.get("id") == request_id), len(requests))
        requests = requests[:boundary]
    user_text = [str(e.get("text") or "").partition("\n\n[Attached file:")[0] for e in requests]
    state = {}
    if user_text:
        state["first_session_request"] = excerpt(user_text[0], 640)
        if len(user_text) > 1:
            state["recent_prior_requests"] = [excerpt(text, 320) for text in user_text[1:][-2:]]

    paths = dict.fromkeys(excerpt(change.get("path"), 120) for change in reversed(changes) if not change.get("undone"))
    if paths:
        state["recorded_edit_paths"] = list(paths)[:6]
    if todos:
        state["recorded_todos"] = [{"text": excerpt(todo.get("text"), 120), "status": excerpt(todo.get("status"), 20)}
                                   for todo in todos[:6]]

    checks, interrupted = [], []
    for entry in reversed(entries):
        if entry.get("kind") != "tool":
            continue
        args = entry.get("args")
        command = str(args.get("command") or "") if isinstance(args, dict) else ""
        outcome = entry.get("outcome") or {}
        if entry.get("outcome_unknown") or outcome.get("interrupted"):
            if len(interrupted) < 4:
                action = command or (args.get("path") if isinstance(args, dict) else None)
                interrupted.append({"tool": excerpt(entry.get("name"), 60), "action": excerpt(action, 150), "outcome": "unknown"})
        elif (len(checks) < 2 and entry.get("name") == "run_command" and test_pattern.search(command)
              and type(outcome.get("exit_code")) is int and outcome.get("test_count") != 0):
            exit_code = outcome["exit_code"]
            check = {"command": excerpt(command, 150), "exit_code": exit_code,
                     "result": "failed" if exit_code or outcome.get("failed") else "passed"}
            if outcome.get("diagnostics"):
                diagnostic = outcome["diagnostics"][0]
                check["diagnostic"] = excerpt(diagnostic["text"], 300)
                check["output_line"] = diagnostic["start_line"]
            checks.append(check)
        if len(checks) == 2 and len(interrupted) == 4:
            break
    if checks:
        state["recorded_test_results"] = checks
    if interrupted:
        state["interrupted_actions"] = interrupted
    return state


def prompt(state):
    return ("[Alter Code task state]\n"
            "Historical excerpts and observed results from this session. Follow the latest user instructions, "
            "read current files before acting, and verify effects before retrying any action whose outcome is unknown. "
            "Recorded tests apply to the state tested at that time.\n" + json.dumps(state, ensure_ascii=False))
