"""Temporary Code turn traces, independent of the saved session and analytics."""
from contextlib import contextmanager
import time

from reply_trace import Trace, numbers


def milliseconds(started):
    return round((time.perf_counter() - started) * 1000)


class CodeTrace(Trace):
    max_steps = 600

    def __init__(self, raw):
        super().__init__(raw)
        self.request_remaining = 384 * 1024
        self.call_count = 0
        self.engine = None
        self.done = False

    def payload_budget(self, kind):
        return "request_remaining" if kind == "request" else super().payload_budget(kind)

    def next_call(self):
        with self.lock:
            self.call_count += 1
            return self.call_count

    def finish(self, outcome):
        self.add("finished", detail={"outcome": outcome})
        with self.lock:
            self.done = True


class ModelCall:
    def __init__(self, trace, body, purpose, waiting_since):
        self.trace = trace
        self.number = trace.next_call()
        self.started = time.perf_counter()
        self.first_seen = False
        self.report = {}
        self.output = None
        detail = {"name": purpose, "messages": len(body["messages"])}
        if waiting_since is not None:
            detail["queue_ms"] = milliseconds(waiting_since)
        trace.add("request", self.number, detail, payload=body)

    def received(self, response):
        self.trace.add("response", self.number, {"status": getattr(response, "status", None),
                                                 "elapsed_ms": milliseconds(self.started)})

    def observe(self, data):
        if isinstance(data.get("usage"), dict):
            report = data["usage"]
            self.report.update(numbers(report, "prompt_tokens", "completion_tokens"))
            self.report.update(numbers(report.get("prompt_tokens_details"), "cached_tokens"))
        self.report.update(numbers(data.get("timings"), "prompt_ms", "predicted_ms", "decode_ms"))

    def first(self):
        if not self.first_seen:
            self.first_seen = True
            self.trace.add("first", self.number, {"elapsed_ms": milliseconds(self.started)})

    def end(self, failed=False, stopped=False):
        self.trace.add("output", self.number, {**self.report, "elapsed_ms": milliseconds(self.started),
                                               "failed": failed, "stopped": stopped}, payload=self.output)


@contextmanager
def model_call(trace, body, purpose, *, waiting_since=None, stopped=lambda: False):
    if trace is None:
        yield None
        return
    call = ModelCall(trace, body, purpose, waiting_since)
    try:
        yield call
    except BaseException as error:
        call.report.update(numbers({"status": getattr(error, "code", None)}, "status"))
        call.end(failed=not stopped(), stopped=stopped())
        raise
    else:
        call.end(stopped=stopped())
