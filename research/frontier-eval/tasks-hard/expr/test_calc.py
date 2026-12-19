import unittest
from calc import evaluate


class CalcTest(unittest.TestCase):
    def test_add(self):
        self.assertEqual(evaluate("1 + 2"), 3)
