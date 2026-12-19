import unittest
from ledger import Ledger


class LedgerTest(unittest.TestCase):
    def test_transfer(self):
        l = Ledger(); l.open("a", "10.00"); l.open("b")
        l.transfer("a", "b", "2.50")
        self.assertEqual(l.balance("b"), 250)
