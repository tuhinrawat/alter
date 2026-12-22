"""Bound Code-mode prompt excerpts while keeping the existing tool result for display."""

import os


def enabled():
    return os.environ.get("ALTER_TOOL_OBSERVATIONS") == "on"


class Observation(str):
    def __new__(cls, display, prompt):
        value = super().__new__(cls, display)
        value.prompt = prompt
        return value


def with_prompt(display, prompt):
    return Observation(display, prompt) if len(prompt) < len(display) else display


def excerpt(rows, start, budget):
    """Use whole rows and put the exact omitted line interval between them."""
    head, tail = [], []
    left = max(0, (budget - 65) * 2 // 3)
    right = max(0, budget - 65 - left)
    for row in rows:
        if len(row) + 1 > left:
            break
        head.append(row)
        left -= len(row) + 1
    for row in reversed(rows[len(head):]):
        if len(row) + 1 > right:
            break
        tail.append(row)
        right -= len(row) + 1
    omitted = len(rows) - len(head) - len(tail)
    if not omitted:
        return "\n".join(rows)
    a, b = start + len(head), start + len(rows) - len(tail) - 1
    return "\n".join(head + [f"[… omitted original lines {a}–{b} …]"] + tail[::-1])
