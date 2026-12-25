"""Check Chat Markdown and apply only reviewed fixes to registered deliverables."""

from pathlib import Path
import secrets
import shutil
import tempfile
import threading
import time

import artifacts
import markdown_check


TTL_SECONDS = 300
MAX_PROPOSALS = 24
lock = threading.Lock()
proposals = {}


def handle(method, path, one, body):
    if method != "POST" or path != "/chat-markdown" or not isinstance(body, dict):
        return 400, {"error": "Choose a Chat Markdown action."}
    action = body.get("action")
    if action == "reply":
        text = body.get("text")
        if not isinstance(text, str) or not text.strip():
            return 400, {"error": "There is no reply text to check."}
        try:
            check, _ = markdown_check.inspect_text(text, context=True, reply=True)
        except UnicodeError:
            return 400, {"error": "The reply text is not valid UTF-8."}
        return 200, {"check": {**check, "fixable": False}}

    identifier = body.get("id")
    item = artifacts.lookup(identifier)
    if not item or not markdown_check.is_markdown(item["path"]):
        return 404, {"error": "This Markdown deliverable is no longer available."}
    if action == "apply":
        return apply(identifier, item, body.get("proposal"))
    if action not in ("check", "preview"):
        return 400, {"error": "Choose Check Markdown or Fix Markdown."}

    check, change = markdown_check.inspect(item["path"], preview=action == "preview", context=True)
    if not change:
        return 200, {"check": check}
    old, new = change
    diff = markdown_check.diff(item["name"], old, new)
    if len(diff) > markdown_check.DIFF_LIMIT:
        return 400, {"error": "The proposed Markdown diff is too large to review in one approval."}
    now = time.monotonic()
    token = secrets.token_hex(16)
    with lock:
        for key in list(proposals):
            if proposals[key][0] <= now:
                del proposals[key]
        if len(proposals) >= MAX_PROPOSALS:
            del proposals[next(iter(proposals))]
        proposals[token] = (now + TTL_SECONDS, identifier, item["path"], old, new)
    return 200, {"check": check, "diff": diff, "proposal": token}


def apply(identifier, item, token):
    with lock:
        proposal = proposals.get(token) if isinstance(token, str) else None
        if not proposal or proposal[0] <= time.monotonic() or proposal[1:3] != (identifier, item["path"]):
            return 409, {"error": "This diff has expired or belongs to a different file. Open Fix Markdown again."}
        del proposals[token]
        path = Path(item["path"])
        old, new = proposal[3:]
        pending = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="", dir=path.parent,
                                             prefix=".alter-markdown-", delete=False) as handle:
                pending = Path(handle.name)
                handle.write(new)
            current = artifacts.lookup(identifier)
            if not current or current["path"] != str(path) or not markdown_check.same_bytes(path, old):
                return 409, {"error": "This file changed after the diff opened. Review a fresh diff before applying."}
            shutil.copymode(path, pending)
            pending.replace(path)
        except OSError:
            return 500, {"error": "Alter could not write this Markdown file."}
        finally:
            if pending:
                pending.unlink(missing_ok=True)
    check, _ = markdown_check.inspect(path, context=True)
    return 200, {"check": check, "applied": True}
