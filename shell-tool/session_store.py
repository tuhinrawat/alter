"""Ordered atomic session snapshots and recovery of interrupted tool turns."""

import copy
import json
import os
import tempfile
import threading


class Checkpoint:
    def __init__(self):
        self.lock = threading.Lock()
        self.latest, self.written = 0, 0

    def snapshot(self, data):
        with self.lock:
            self.latest += 1
            return self.latest, copy.deepcopy(data)

    def write(self, path, revision, payload):
        tmp = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", suffix=".tmp",
                                             dir=os.path.dirname(path), delete=False) as f:
                tmp = f.name
                json.dump(payload, f)
            with self.lock:
                if revision > self.written:
                    os.replace(tmp, path)
                    tmp = None
                    self.written = revision
        finally:
            if tmp is not None:
                try:
                    os.remove(tmp)
                except OSError:
                    pass


def recover_messages(messages):
    """Close incomplete tool turns without treating their side effects as known."""
    repaired = []
    pending = {}

    def close_turn():
        for call_id in pending:
            repaired.append({"role": "tool", "tool_call_id": call_id,
                             "content": "Interrupted before a result was recorded. The outcome is unknown. Inspect the current state before retrying any action."})
        pending.clear()

    for message in messages:
        if message.get("role") == "tool":
            pending.pop(message.get("tool_call_id"), None)
        else:
            close_turn()
            if message.get("role") == "assistant":
                pending.update((call["id"], None) for call in message.get("tool_calls") or [] if call.get("id"))
        repaired.append(message)
    close_turn()
    return repaired
