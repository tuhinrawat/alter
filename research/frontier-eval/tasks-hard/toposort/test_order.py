import unittest
from order import build_order


class OrderTest(unittest.TestCase):
    def test_simple(self):
        self.assertEqual(build_order({"app": ["lib"]}), ["lib", "app"])
