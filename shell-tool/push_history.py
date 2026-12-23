"""Persistent, project-local receipts for confirmed Git push attempts."""

import json
import os
import threading
import time
import uuid

from git_push import RemoteError
from session_store import Checkpoint


lock = threading.Lock()
active = set()


def recent(project_dir):
    folder = os.path.join(project_dir, "pushes")
    try:
        names = sorted((name for name in os.listdir(folder) if name.endswith(".json")), reverse=True)
    except OSError:
        return []
    rows = []
    for name in names[:20]:
        with lock:
            try:
                with open(os.path.join(folder, name), encoding="utf-8") as file:
                    row = json.load(file)
            except (OSError, ValueError):
                continue
            if row["status"] == "pushing" and row["id"] not in active:
                row["status"] = "unknown"
        rows.append(row)
    return rows


def record(project_dir, destination, commits, send, log):
    folder = os.path.join(project_dir, "pushes")
    os.makedirs(folder, exist_ok=True)
    push_id, started = uuid.uuid4().hex, time.time_ns()
    path = os.path.join(folder, f"{started:020d}-{push_id}.json")
    row = {"id": push_id, "time": started / 1_000_000_000, "status": "pushing", **destination, "commits": commits}
    checkpoint = Checkpoint()
    saved = True
    status = "unknown"
    with lock:
        checkpoint.write(path, *checkpoint.snapshot(row))
        active.add(push_id)
    try:
        status = send()
    except RemoteError as error:
        if error.rejected:
            status = "failed"
        raise
    finally:
        with lock:
            try:
                checkpoint.write(path, *checkpoint.snapshot({**row, "status": status}))
            except OSError:
                saved = False
                log(f"could not save the outcome for push {push_id}")
            finally:
                active.discard(push_id)
    return status, saved
