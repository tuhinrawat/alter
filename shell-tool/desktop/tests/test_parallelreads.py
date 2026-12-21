"""test_parallelreads.py - Code mode reads several things in one step: read_files gives each file's lines as asked, says which file is missing
without failing the rest, and counts as having read them (so they may be edited); several read-only calls of one reply run together, a change
never does.

    python -I test_parallelreads.py
"""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SHELL = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [SHELL, os.path.join(SHELL, "pylib")]
import agent as A                   # noqa: E402


class Reads(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = os.path.realpath(t.name)
        for n in ("a.py", "b.py"):
            with open(os.path.join(self.root, n), "w") as f:
                f.write("".join(f"line {i}\n" for i in range(1, 51)))
        self.s = A.Session(self.root)

    def test_read_files(self):
        out, ok = A.do_tool(self.s, "read_files", {"files": [{"path": "a.py", "offset": 10, "limit": 3}, {"path": "b.py", "limit": 2}, {"path": "nope.py"}]}, "x")
        self.assertTrue(ok)
        a = out.split("=== b.py")[0]
        self.assertIn("line 10", a)
        self.assertIn("line 12", a)
        self.assertNotIn("line 13", a)
        self.assertIn("=== nope.py ===\nerror", out)
        self.assertIn(os.path.join(self.root, "a.py"), self.s.reads)
        self.assertIn(os.path.join(self.root, "b.py"), self.s.reads)
        self.assertFalse(A.do_tool(self.s, "read_files", {"files": []}, "y")[1])

    def test_reads_run_together_changes_do_not(self):
        calls = [{"id": f"c{i}", "function": {"name": n, "arguments": json.dumps(a)}}
                 for i, (n, a) in enumerate([("read_file", {"path": "a.py"}), ("search_files", {"pattern": "line 7"}), ("code_map", {}),
                                             ("edit_file", {"path": "a.py"}), ("run_command", {"command": "dir"})])]
        r = A.together(self.s, calls)
        self.assertEqual(sorted(r), ["c0", "c1", "c2"])
        self.assertTrue(all(ok for _, ok in r.values()))
        self.assertEqual(A.together(self.s, calls[:1]), {})              # one read alone runs as before

    def test_the_rule_is_on_for_everyone(self):
        import inspect
        src = inspect.getsource(A.system_prompt)                          # outside "if FAST:", so on for every session
        line = next(l for l in src.splitlines() if "Work in few steps" in l)
        self.assertTrue(line.startswith("    p += "), line)
        self.assertIn("with all of them, or several tool calls in one reply", src)


if __name__ == "__main__":
    unittest.main(verbosity=1)
