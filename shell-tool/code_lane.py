"""An opt-in local inference queue for Code turns and their synchronous checks."""

from contextlib import contextmanager
from contextvars import ContextVar
import os
import threading
import time

from code_memory import MemoryGuard
import metrics


class Cancelled(OSError):
    """A queued Code request was stopped before dispatch."""


class InferenceLane:
    def __init__(self, promote_after=30, clock=time.monotonic, memory=None):
        self.promote_after = promote_after
        self.clock = clock
        self.memory = memory if memory is not None else MemoryGuard(clock=clock)
        self.condition = threading.Condition()
        self.foreground = None
        self.pending = []
        self.active = False

    def focus(self, owner):
        with self.condition:
            self.foreground = owner
            self.condition.notify_all()

    def wake(self):
        with self.condition:
            self.condition.notify_all()

    def next_ticket(self, eligible, priority, now):
        if not eligible:
            return None
        first = eligible[0]
        if not priority or now - first[1] >= self.promote_after:
            return first
        return next((ticket for ticket in eligible if ticket[0] == self.foreground), first)

    @contextmanager
    def acquire(self, owner, *, priority, stopped, queued, memory_guard=False):
        started = self.clock()
        ticket = (owner, started, object())
        waited = False
        memory_started, memory_wait = None, 0.0
        with self.condition:
            self.pending.append(ticket)
            try:
                while True:
                    if stopped():
                        raise Cancelled("Code inference stopped while queued")
                    now = self.clock()
                    reason = ""
                    if memory_guard and any(item[0] != self.foreground for item in self.pending):
                        reason = self.memory.reason(self.condition)
                    held = reason and owner != self.foreground
                    if held and memory_started is None:
                        memory_started = now
                    if not held and memory_started is not None:
                        memory_wait += now - memory_started
                        memory_started = None
                    eligible = [item for item in self.pending if item[0] == self.foreground] if reason else self.pending
                    if not self.active and self.next_ticket(eligible, priority, now) is ticket:
                        self.active = True
                        lane = "foreground" if owner == self.foreground else "background"
                        break
                    queued(reason if held else "Waiting for Qwen" if not priority or owner == self.foreground else
                           "Waiting for Qwen · background turn")
                    waited = True
                    self.condition.wait(timeout=0.25)
            finally:
                self.pending.remove(ticket)
                self.condition.notify_all()
        try:
            yield (self.clock() - started if waited else None), lane, memory_wait
        finally:
            with self.condition:
                self.active = False
                self.condition.notify_all()


lane = InferenceLane()
checking = ContextVar("code_check_session", default=None)


@contextmanager
def check_scope(session):
    token = checking.set(session)
    try:
        yield
    finally:
        checking.reset(token)


@contextmanager
def slot(session, purpose):
    mode = os.environ.get("ALTER_CODE_SCHEDULING", "off")
    if session is None or mode not in ("fifo", "priority"):
        yield
        return
    before = session.phase
    try:
        guard = mode == "priority" and os.environ.get("ALTER_CODE_MEMORY_GUARD") == "on"
        with lane.acquire(session.owner or session.id, priority=mode == "priority", stopped=lambda: session.stop,
                          queued=lambda status: setattr(session, "phase", status), memory_guard=guard) as (wait, role, memory_wait):
            rid = getattr(session, "mrid", "")
            if wait is not None and rid:
                metrics.event(rid, "inference_queue", purpose, secs=wait, lane=role, memory_wait_s=round(memory_wait, 2))
            session.phase = before
            yield
    finally:
        if session.phase.startswith("Waiting for Qwen"):
            session.phase = before
