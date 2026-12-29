"""test_critic.py - the look at work in progress: long runs only by default, at most a few times, and only with evidence from the record. No model needed.

    python -I test_critic.py
"""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SHELL = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [SHELL, os.path.join(SHELL, "pylib")]
import critic as C                  # noqa: E402

STEPS = [{"kind": "tool", "name": "run_command", "args": {"command": "python -m unittest"}, "status": "error", "result": "FAILED (failures=2) test_total expected 10 got 11"},
         {"kind": "assistant", "text": "The tests fail, let me look at invoice.py."}, {"kind": "tool", "name": "edit_file", "args": {"path": "test_invoice.py", "old": "x", "new": "y"}, "status": "done", "result": "edited test_invoice.py"}]


class Look(unittest.TestCase):
    def says(self, reply):
        real = C.D.chat
        self.addCleanup(lambda: setattr(C.D, "chat", real))
        C.D.chat = lambda *a, **k: {"content": reply if isinstance(reply, str) else json.dumps(reply)}

    def test_problems_need_evidence_from_the_record(self):
        rec = C.record(STEPS)
        self.says({"on_track": False, "problems": [{"kind": "weakens_tests", "evidence": "edited test_invoice.py"}, {"kind": "repeats", "evidence": "ran the same thing five times"}, {"kind": "made_up", "evidence": "edited test_invoice.py"}], "direction": "Fix invoice.py instead."})
        self.assertEqual(C.look("Fix the totals.", rec), ([("weakens_tests", "edited test_invoice.py")], "Fix invoice.py instead."))

    def test_nothing_goes_out_when_on_track_or_unclear(self):
        rec = C.record(STEPS)
        for reply in ({"on_track": True, "problems": [{"kind": "repeats", "evidence": "edited test_invoice.py"}], "direction": "x"}, {"on_track": False, "problems": [], "direction": "x"},
                      {"on_track": False, "problems": [{"kind": "repeats", "evidence": "edited test_invoice.py"}], "direction": ""}, "", "no", "[]", {"on_track": "no"}):
            self.says(reply)
            self.assertEqual(C.look("Fix the totals.", rec), ([], ""), reply)

    def test_record_keeps_the_newest_and_leaves_big_contents_out(self):
        many = [{"kind": "tool", "name": "read_file", "args": {"path": f"f{n}.py", "content": "x" * 5000}, "status": "done", "result": f"content of f{n}"} for n in range(400)]
        rec = C.record(many)
        self.assertLessEqual(len(rec), C.ROOM + 200)
        self.assertIn("399. read_file", rec)
        self.assertIn("earlier steps left out", rec)
        self.assertNotIn("x" * 200, rec)

    def test_due(self):
        real = C.EVERY
        self.addCleanup(lambda: setattr(C, "EVERY", real))
        C.EVERY = 0
        self.assertFalse(C.due({}, 50))
        C.EVERY = -1
        self.assertEqual([C.due({}, n) for n in (C.LONG - 1, C.LONG)], [False, True])
        C.EVERY = 5
        self.assertEqual([C.due({"critic_at": 0}, n) for n in (4, 5)], [False, True])
        self.assertFalse(C.due({"critic_at": 5}, 9))
        self.assertFalse(C.due({"critiques": C.MOST}, 99))

    def test_the_note_leaves_the_decision_to_the_worker(self):
        t = C.note([("untested", "edited invoice.py")], "Run the tests.")
        self.assertTrue(t.startswith("[From Alter's reviewer, not the user") and "can be mistaken" in t and "Run the tests." in t)


if __name__ == "__main__":
    unittest.main(verbosity=1)
