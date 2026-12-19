import unittest
from ledger import Ledger
from money import parse_amount, format_amount
from report import statement


class Hidden(unittest.TestCase):
    def setUp(self):
        self.l = Ledger(); self.l.open("a", "100.00"); self.l.open("b"); self.l.open("c"); self.l.open("d")
    def test_parse_exact(self):
        self.assertEqual(parse_amount("0.29"), 29)
        self.assertEqual(parse_amount("19.99"), 1999)
        self.assertEqual(parse_amount("1.1"), 110)
        for bad in ["1.005", "-1", "abc", ""]:
            with self.assertRaises(ValueError, msg=bad):
                parse_amount(bad)
    def test_format(self):
        self.assertEqual(format_amount(-150), "-1.50")
        self.assertEqual(format_amount(5), "0.05")
        self.assertEqual(format_amount(-5), "-0.05")
    def test_split_total(self):
        self.l.split("a", ["b", "c", "d"], "10.00")
        self.assertEqual([self.l.balance(x) for x in "bcd"], [334, 333, 333])
        self.assertEqual(self.l.balance("a"), 9000)
    def test_failed_transfer_atomic(self):
        with self.assertRaises(ValueError):
            self.l.transfer("a", "b", "500.00")
        self.assertEqual(self.l.balance("a"), 10000)
        with self.assertRaises(Exception):
            self.l.transfer("a", "nobody", "1.00")
        self.assertEqual(self.l.balance("a"), 10000)
    def test_failed_split_atomic(self):
        with self.assertRaises(Exception):
            self.l.split("a", ["b", "nobody"], "10.00")
        self.assertEqual(self.l.balance("a"), 10000)
        self.assertEqual(self.l.balance("b"), 0)
        with self.assertRaises(ValueError):
            self.l.split("b", ["c", "d"], "1.00")
        self.assertEqual(self.l.balance("c"), 0)
    def test_statement(self):
        self.l.transfer("a", "b", "0.10"); self.l.transfer("a", "b", "0.20")
        s = statement(self.l, "a")
        self.assertIn("to b: -0.10", s); self.assertIn("to b: -0.20", s); self.assertIn("balance: 99.70", s)
