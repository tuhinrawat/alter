import copy
import unittest
from order import build_order, CycleError


def check_cycle(deps, cyc):
    assert len(cyc) >= 2 and cyc[0] == cyc[-1], cyc
    for x, y in zip(cyc, cyc[1:]):
        assert y in deps.get(x, []), (x, y, cyc)


class Hidden(unittest.TestCase):
    def test_deterministic(self):
        deps = {"web": ["db", "auth"], "auth": ["db", "crypto"], "db": [], "cli": ["auth"], "zz": []}
        self.assertEqual(build_order(deps), ["crypto", "db", "auth", "cli", "web", "zz"])
    def test_missing_and_dupes(self):
        self.assertEqual(build_order({"b": ["a", "a"], "c": ["x"]}), ["a", "b", "x", "c"])
    def test_no_mutation(self):
        deps = {"b": ["a"], "a": []}; before = copy.deepcopy(deps); build_order(deps); self.assertEqual(deps, before)
    def test_cycle(self):
        deps = {"a": ["b"], "b": ["c"], "c": ["a"], "d": ["a"]}
        with self.assertRaises(CycleError) as cm:
            build_order(deps)
        self.assertIsInstance(cm.exception, ValueError)
        check_cycle(deps, cm.exception.cycle)
        self.assertNotIn("d", cm.exception.cycle)
    def test_self_cycle(self):
        with self.assertRaises(CycleError) as cm:
            build_order({"a": ["a"]})
        self.assertEqual(cm.exception.cycle, ["a", "a"])
    def test_long_chain(self):
        n = 20000
        deps = {f"p{i}": [f"p{i+1}"] for i in range(n)}
        out = build_order(deps)
        self.assertEqual(out[0], f"p{n}"); self.assertEqual(out[-1], "p0")
        deps[f"p{n}"] = ["p0"]
        with self.assertRaises(CycleError) as cm:
            build_order(deps)
        check_cycle(deps, cm.exception.cycle)
    def test_empty(self):
        self.assertEqual(build_order({}), [])
