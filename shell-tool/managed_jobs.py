"""Metadata reported by an approved project command's output."""

import os
import re
from collections import defaultdict
from urllib.parse import urlsplit, urlunsplit


_LIMIT = 8
_LINE_LIMIT = 4096
_LOCAL_URL = re.compile(
    r"https?://(?:localhost|127\.0\.0\.1|\[::1\]|0\.0\.0\.0):[0-9]{1,5}"
    r"(?=[/?#\s\x1b'\"<>.,);]|$)(?:[/?#][^\s\x1b'\"<>]*)?",
    re.IGNORECASE,
)
ARTIFACT_MARKER = "ALTER_ARTIFACT: "


class JobOutput:
    """Keep startup details even after the log grows beyond the displayed tail."""

    def __init__(self, cwd, project=None):
        self.cwd = os.path.realpath(cwd)
        self.project = project
        self.previews = {}
        self.artifacts = []
        self.partial = ""

    def feed(self, text, *, final=False):
        lines = (self.partial + text).split("\n")
        self.partial = "" if final else lines.pop()[:_LINE_LIMIT + 1]
        for line in lines:
            if len(line) > _LINE_LIMIT:
                continue
            for match in _LOCAL_URL.finditer(line):
                if len(self.previews) >= _LIMIT:
                    break
                # A punctuation delimiter can end a printed URL, but cannot
                # turn a different authority (e.g. localhost:8000.example) into one.
                if line[match.end():match.end() + 1] in (".", ",", ")", ";"):
                    following = line[match.end() + 1:match.end() + 2]
                    if following and not following.isspace():
                        continue
                parts = urlsplit(match.group().rstrip(".,);"))
                try:
                    port = parts.port
                except ValueError:
                    continue
                if port == 0:
                    continue
                netloc = f"127.0.0.1:{port}" if parts.hostname == "0.0.0.0" else parts.netloc
                url = urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))
                self.previews.setdefault(url, port)
            if self.project and line.startswith(ARTIFACT_MARKER) and len(self.artifacts) < _LIMIT:
                self.record_artifact(line[len(ARTIFACT_MARKER):].strip())

    def record_artifact(self, path):
        if not path:
            return
        try:
            root = os.path.normcase(self.cwd)
            candidate = os.path.abspath(os.path.join(self.cwd, path))
            if os.path.commonpath((root, os.path.normcase(candidate))) != root:
                return
            full = os.path.realpath(candidate)
            if (os.path.commonpath((root, os.path.normcase(full))) == root and os.path.exists(full)
                    and full not in self.artifacts):
                self.artifacts.append(full)
        except (OSError, ValueError):
            pass


def job_rows(jobs, limit=20):
    """List all live jobs and a bounded recent history of completed ones."""
    live, finished = [], []
    ports = defaultdict(set)
    for job in reversed(jobs):
        proc = job["proc"]
        code = proc.poll() if proc is not None else job["exit"]
        running = code is None
        dest = live if running else finished
        if not running and len(dest) >= limit:
            continue
        output = job["reported"]
        urls = list(output.previews.items()) if running else []
        for _, port in urls:
            ports[port].add(job["id"])
        dest.append({
            "id": job["id"], "command": job["command"][:200], "cwd": job["cwd"],
            "project": output.project, "branch": job["branch"], "running": running,
            "exit": code, "stopped": bool(job.get("stopped")), "started": job["started"],
            "artifacts": list(output.artifacts), "previews": urls,
        })
    for row in live:
        row["previews"] = [{"url": url, "port": port, "conflict": len(ports[port]) > 1}
                           for url, port in row["previews"]]
    return live + finished
