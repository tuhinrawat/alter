"""Sample Strata memory on demand for background Code admission."""

from contextvars import copy_context
import threading
import time

import metrics
import model_backend
LIMITS = (("RAM", "ram_used", "ram_total", 90, 85), ("VRAM", "gpu_mem_used", "gpu_mem_total", 97, 94))


def percent(sample, used_key, total_key):
    used, total = sample.get(used_key), sample.get(total_key)
    if type(used) not in (int, float) or type(total) not in (int, float):
        return None
    if not (0 <= used <= total <= (1 << 63) and total > 0):
        return None
    return used / total * 100


class MemoryGuard:
    """Keep the last useful readings with hysteresis. State belongs to the lane lock."""

    def __init__(self, read=None, *, clock=time.monotonic, interval=2, max_age=5, initial_wait=2):
        self.read = read if read is not None else lambda: metrics.read_hardware(model_backend.base() + "/metrics")
        self.clock, self.interval, self.max_age, self.initial_wait = clock, interval, max_age, initial_wait
        self.started = None
        self.checked = None
        self.readings = {}

    def record(self, sample, now):
        for name, used, total, high, low in LIMITS:
            value = percent(sample, used, total)
            if value is None:
                continue
            before = self.readings.get(name)
            held = bool(before and before[2] and now - before[0] <= self.max_age)
            self.readings[name] = (now, value, value > low if held else value >= high)

    def _sample(self, condition):
        sample = {}
        try:
            sample = self.read()
        finally:
            with condition:
                self.checked = self.clock()
                self.started = None
                if isinstance(sample, dict):
                    self.record(sample, self.checked)
                condition.notify_all()

    def reason(self, condition):
        """Called with the lane condition held. Network reads never hold the queue lock."""
        now = self.clock()
        if self.started is None and (self.checked is None or now - self.checked >= self.interval):
            self.started = now
            threading.Thread(target=copy_context().run, args=(self._sample, condition), daemon=True).start()

        held = [f"{name} {value:.0f}%" for name, (at, value, high) in self.readings.items()
                if high and now - at <= self.max_age]
        if held:
            return "Waiting for Qwen · memory pressure (" + ", ".join(held) + ")"
        if self.checked is None and self.started is not None and now - self.started < self.initial_wait:
            return "Waiting for Qwen · checking memory"
        return ""
