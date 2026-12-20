"""test_computer.py - the Computer panel's backend: nothing happens without a yes, and Stop works while a card is waiting.

    python -I test_computer.py
The real terminal_host.ask() is used; the helper and the model are stand-ins, so no window and no model are needed.
"""
import json
import os
import sys
import threading
import time
import unittest

SHELL = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, SHELL)
sys.path.insert(1, os.path.join(SHELL, "pylib"))
import terminal_host as H      # noqa: E402
import computer as C           # noqa: E402

SAVE = {"ref": "s1e1", "role": "Button", "name": "Save", "value": None, "enabled": True, "actions": ["press"]}


class FakeHelper:
    def __init__(self):
        self.acts = []

    def ask(self, op, **kw):
        if op == "windows":
            return {"windows": [{"hwnd": 1, "app": "Demo", "title": "Demo", "blocked": False, "minimized": False},
                                {"hwnd": 2, "app": "chrome", "title": "", "blocked": True, "minimized": False}]}
        if op == "read":
            return {"app": "Demo", "title": "Demo", "controls": [SAVE], "more": 0}
        self.acts.append(kw)
        return {"done": "pressed", "finished": True}


def call(name, **a):
    return {"content": "", "tool_calls": [{"id": "t", "type": "function", "function": {"name": name, "arguments": json.dumps(a)}}]}


class ComputerTest(unittest.TestCase):
    def setUp(self):
        H.log = lambda *_: None
        H.session = type("S", (), {"cwd": "C:\\"})()
        H.denied.clear()
        C.init(H)
        C.task, C.helper = None, FakeHelper()
        replies = iter([call("press", ref="s1e1", why="save it"), call("finish", done=True, summary="saved"), {"content": '{"reached": true, "why": "it shows saved"}'}])
        C.D.chat = lambda *a, **k: next(replies)

    def until(self, cond):
        end = time.monotonic() + 10
        while not cond():
            self.assertLess(time.monotonic(), end, "timed out")
            time.sleep(0.005)

    def begin(self):
        self.assertEqual(C.start({"hwnd": 1, "goal": "save"})[0], 200)
        self.until(lambda: H.pending)
        (item,) = H.pending.values()
        self.assertEqual((item["kind"], item["command"], item["goal"]), ("desktop", 'Press "Save" (Button) in Demo', "save"))
        self.assertEqual(C.helper.acts, [], "acted before the answer")
        return item

    def answer(self, item, decision):
        item["decision"] = decision
        item["event"].set()
        self.until(lambda: not C.task["running"])

    def test_allow(self):
        self.answer(self.begin(), "allow")
        self.assertEqual(len(C.helper.acts), 1)
        self.assertTrue(C.task["done"] and C.task["verified"])
        json.dumps(C.status())

    def test_deny_ends_the_task_and_is_not_remembered(self):
        self.answer(self.begin(), "deny")
        self.assertEqual((C.helper.acts, C.task["done"]), ([], False))
        self.assertIn("declined", C.task["summary"])
        replies = iter([call("press", ref="s1e1", why="again")])
        C.D.chat = lambda *a, **k: next(replies)
        self.answer(self.begin(), "deny")

    def test_stop_while_a_card_waits(self):
        self.begin()
        C.stop()
        self.until(lambda: not C.task["running"])
        self.assertEqual((C.helper.acts, H.pending), ([], {}))
        self.assertIn("stopped", C.task["summary"])

    def test_one_at_a_time_and_blocked_windows(self):
        item = self.begin()
        self.assertEqual(C.start({"hwnd": 1, "goal": "x"})[0], 409)
        self.answer(item, "deny")
        self.assertEqual(C.start({"hwnd": 2, "goal": "x"})[0], 400)
        self.assertEqual(C.start({"hwnd": 1, "goal": " "})[0], 400)


if __name__ == "__main__":
    threading.excepthook = lambda a: sys.stderr.write(f"thread error: {a.exc_value!r}\n")
    unittest.main(verbosity=2)
