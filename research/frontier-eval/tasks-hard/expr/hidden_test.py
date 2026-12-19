import unittest
import calc
from calc import evaluate


class Hidden(unittest.TestCase):
    def test_precedence(self):
        self.assertEqual(evaluate("2 + 3 * 4"), 14)
        self.assertEqual(evaluate("(2 + 3) * 4"), 20)
        self.assertEqual(evaluate("10 - 4 - 3"), 3)
        self.assertEqual(evaluate("2 * 3 / 4"), 1.5)
    def test_power(self):
        self.assertEqual(evaluate("2 ** 3 ** 2"), 512)
        self.assertEqual(evaluate("-2 ** 2"), -4)
        self.assertEqual(evaluate("(-2) ** 2"), 4)
        self.assertEqual(evaluate("2 ** -1"), 0.5)
    def test_unary(self):
        self.assertEqual(evaluate("--3"), 3)
        self.assertEqual(evaluate("-(1 + 2) * +2"), -6)
    def test_decimals(self):
        self.assertAlmostEqual(evaluate(".5 + 1.25"), 1.75)
        self.assertIsInstance(evaluate("6 * 7"), int)
    def test_errors(self):
        for bad in ["", "   ", "(1 + 2", "1 + 2)", "1 +", "2 3", "1 $ 2", "1 / 0", "1 / (2 - 2)", "*1"]:
            with self.assertRaises(ValueError, msg=repr(bad)):
                evaluate(bad)
    def test_no_eval(self):
        src = open(calc.__file__, encoding="utf-8").read()
        import re
        self.assertIsNone(re.search(r"(?<![.\w])(eval|exec|compile)\s*\(", src))
        self.assertIsNone(re.search(r"^\s*(import|from)\s+ast\b", src, re.M))
