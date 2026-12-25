"""Bounded, in-memory observations at the Chat host's model boundary."""
import json
import math
import time
import uuid
from hmac import compare_digest
from threading import Lock

LIMIT = 256 * 1024
MAX_STEPS = 160


def numbers(data, *keys):
    if not isinstance(data, dict):
        return {}
    return {key: data[key] for key in keys if type(data.get(key)) in (int, float)
            and 0 <= data[key] <= 10**18 and math.isfinite(data[key])}


class Trace:
    max_steps = MAX_STEPS

    def __init__(self, raw):
        self.key = uuid.uuid4().hex
        self.raw = raw
        self.started = time.perf_counter()
        self.started_at = time.time()
        self.events = []
        self.remaining = LIMIT
        self.dropped = 0
        self.lock = Lock()

    def elapsed(self):
        return round((time.perf_counter() - self.started) * 1000)

    def payload_budget(self, kind):
        return "remaining"

    def add(self, kind, call=None, detail=None, payload=None):
        with self.lock:
            if len(self.events) >= self.max_steps:
                self.dropped += 1
                return
            event = {"kind": kind, "at": self.elapsed(), "call": call, "detail": detail or {}}
            if self.raw and payload is not None:
                budget = self.payload_budget(kind)
                remaining = getattr(self, budget)
                raw = json.dumps(payload, ensure_ascii=True, separators=(",", ":")) if remaining else None
                if raw is not None and len(raw) <= remaining:
                    event["payload"] = raw
                    setattr(self, budget, remaining - len(raw))
                else:
                    event["payload_limited"] = True
            self.events.append(event)

    def snapshot(self, key, after=0):
        if not isinstance(key, str) or not compare_digest(key.encode(), self.key.encode()):
            return None
        with self.lock:
            return {"events": self.events[after:], "dropped": self.dropped, "raw": self.raw}
