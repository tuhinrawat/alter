"""Terminal results and the full output retained for recent commands."""

import re
import tempfile
import time
from itertools import islice

import tool_observations as observations


_ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
_COMPILER = re.compile(r"^\s*(?P<path>.+?)(?:\(\d+(?:,\d+)?\)|:\d+(?::\d+)?):\s*"
                       r"(?P<level>(?:fatal |syntax )?error|warning)\b", re.I)
_ERROR = re.compile(r"^\s*(?:FAILED\s+\S|FAIL\s+\S|FAIL:|ERROR:|ERROR\s+\S|E\s+\S|"
                    r"Traceback \(most recent call last\):|npm\s+(?:ERR!|error\b)|\S+(?:Error|Exception):)", re.I)
_WARNING = re.compile(r"^\s*(?:warning\s*:|npm\s+warn\b)", re.I)


def diagnostics(text):
    """Find diagnostic headers and nearby continuation lines in the original output."""
    lines = text.split("\n")
    groups = {"error": [], "warning": []}
    for index, line in enumerate(lines):
        cleaned = _ANSI.sub("", line)
        compiler = _COMPILER.match(cleaned)
        if compiler:
            level = "warning" if compiler["level"].lower() == "warning" else "error"
        elif _ERROR.match(cleaned):
            level = "error"
        elif _WARNING.match(cleaned):
            level = "warning"
        else:
            continue
        group = groups[level]
        if len(group) == 4:
            continue
        end = index + 1
        while end < min(index + 5, len(lines)) and lines[end].strip() and lines[end].startswith((" ", "\t")):
            end += 1
        item = {"level": level, "start_line": index + 1, "end_line": end,
                "text": _ANSI.sub("", "\n".join(lines[index:end]))}
        if len(item["text"]) > 700:
            item["text"] = item["text"][:699] + "…"
        if compiler:
            item["path"] = compiler["path"].strip()[:500]
        group.append(item)
        if len(groups["error"]) == 4 and len(groups["warning"]) == 4:
            break
    return (groups["error"] + groups["warning"])[:4]


def result_text(text, outcome, limit, *, compact=False, preview="", numbered=False):
    status = f"exit code {outcome['exit_code']}"
    if outcome["powershell_errors"]:
        status += f", {outcome['powershell_errors']} PowerShell error(s)"
    if outcome["interrupted"]:
        status += ", terminal restarted"
    status += f", {outcome['seconds']:.1f} s, folder: {outcome['cwd']}"
    receipt = ""
    if outcome["transcript_id"]:
        run_id = outcome["transcript_id"]
        receipt = f"\nFull transcript: Terminal run {run_id}."
        if compact:
            receipt += f' Read original lines with read_output(run_id="{run_id}", start_line=N).'
    details = ""
    for item in outcome["diagnostics"]:
        span = str(item["start_line"])
        if item["start_line"] != item["end_line"]:
            span += f"–{item['end_line']}"
        details += f"\n{item['level'].capitalize()} (output lines {span}):\n{item['text']}\n"
    if compact and outcome["failed"]:
        limit = min(limit, 5500)
    room = max(0, limit - len(details) - len(status) - len(receipt) - len(preview) - 100)
    if numbered:
        rows = [f"{n}: {line}" for n, line in enumerate(text.split("\n"), 1)]
        text = observations.excerpt(rows, 1, room)
    elif len(text) > room:
        head = room // 2
        tail = room - head
        text = text[:head] + f"\n… [{len(text) - room} characters omitted] …\n" + (text[-tail:] if tail else "")
    body = (text if text.strip() else "(no output)") + preview
    if not details and not outcome["failed"]:
        return f"{body}\n[{status}]{receipt}"
    return f"[{status}]{receipt}{details}\n{body}"


def model_result(display, original, outcome, *, preview=""):
    if not observations.enabled() or not outcome["transcript_id"] or len(display) <= 3800:
        return display
    prompt = result_text(original, outcome, 3800, compact=True, preview=preview, numbered=True)
    return observations.with_prompt(display, prompt)


class Transcript:
    def __init__(self, lock):
        self.lock = lock
        self.rev = 0
        self.entries = []
        self.outputs = {}

    def add(self, **entry):
        with self.lock:
            self.rev += 1
            entry.update(rev=self.rev, output=entry.get("output", ""), started=time.time())
            self.entries.append(entry)
            for old in self.entries[:-60]:
                self._close_output(old["id"])
            del self.entries[:-60]
            return entry

    def update(self, entry, **fields):
        with self.lock:
            self.rev += 1
            entry.update(fields, rev=self.rev)

    def append(self, entry, text):
        with self.lock:
            out = entry["output"] + text
            self.update(entry, output=out if len(out) <= 60000 else "…" + out[-60000:])

    def complete(self, entry, text, code, errors, restarted, seconds, cwd, owner=None, *, output=None, evidence=None):
        findings = diagnostics(text)
        if text and output is None:
            try:
                output = tempfile.TemporaryFile(mode="w+t", encoding="utf-8", newline="")
                output.write(text)
                output.flush()
            except OSError:
                if output is not None:
                    output.close()
                output = None
        failed = restarted or code != 0 or errors > 0
        with self.lock:
            retained = bool(text) and output is not None and any(row is entry for row in self.entries)
            if retained:
                self._close_output(entry["id"])
                self.outputs[entry["id"]] = (output, owner)
            elif output is not None:
                output.close()
            outcome = {"failed": failed, "exit_code": code, "powershell_errors": errors, "interrupted": restarted,
                       "seconds": round(seconds, 1), "cwd": cwd, "transcript_id": entry["id"] if retained else None,
                       "diagnostics": findings, "paths": list(dict.fromkeys(d["path"] for d in findings if "path" in d)),
                       **(evidence or {})}
            self.update(entry, status="failed" if failed else "done", exit=code, secs=round(seconds, 1),
                        cwd_after=cwd, outcome=outcome)
        return outcome

    def read(self, run_id, *, owner=None, start_line=1, count=None):
        with self.lock:
            record = self.outputs.get(run_id)
            if record is None or (owner is not None and owner != record[1]):
                return None
            output = record[0]
            output.seek(0)
            if count is None:
                return output.read()
            rows = islice(output, start_line - 1, start_line - 1 + count)
            return "".join(rows)

    def available(self, run_id, owner=None):
        with self.lock:
            record = self.outputs.get(run_id)
            return record is not None and (owner is None or owner == record[1])

    def _close_output(self, run_id):
        record = self.outputs.pop(run_id, None)
        if record is not None:
            record[0].close()

    def since(self, rev, *, full=False):
        with self.lock:
            return {"rev": self.rev, "entries": [dict(entry) for entry in self.entries if full or entry["rev"] > rev]}

    def clear(self):
        with self.lock:
            for run_id in list(self.outputs):
                self._close_output(run_id)
            self.entries.clear()
            self.rev += 1
