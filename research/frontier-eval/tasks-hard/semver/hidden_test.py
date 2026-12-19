import unittest
from semver import compare, sort_versions


class Hidden(unittest.TestCase):
    def test_spec_order(self):
        order = ["1.0.0-alpha", "1.0.0-alpha.1", "1.0.0-alpha.beta", "1.0.0-beta", "1.0.0-beta.2", "1.0.0-beta.11",
                 "1.0.0-rc.1", "1.0.0"]
        for i in range(len(order) - 1):
            self.assertEqual(compare(order[i], order[i + 1]), -1, order[i])
            self.assertEqual(compare(order[i + 1], order[i]), 1, order[i])
    def test_numeric_core(self):
        self.assertEqual(compare("1.10.0", "1.9.0"), 1)
        self.assertEqual(compare("2.0.0", "10.0.0"), -1)
    def test_build_ignored(self):
        self.assertEqual(compare("1.0.0+abc", "1.0.0+xyz"), 0)
        self.assertEqual(compare("1.0.0-rc.1+b5", "1.0.0-rc.1"), 0)
    def test_ascii(self):
        self.assertEqual(compare("1.0.0-Beta", "1.0.0-alpha"), -1)
    def test_invalid(self):
        for bad in ["1.0", "1.0.0.0", "01.0.0", "1.0.0-01", "1.0.0-", "1.0.0-a..b", "v1.0.0", "a.b.c", "1.0.0+"]:
            with self.assertRaises(ValueError, msg=bad):
                compare(bad, "1.0.0")
    def test_zero_ok(self):
        self.assertEqual(compare("0.0.0-0", "0.0.0"), -1)
    def test_sort(self):
        data = ["1.0.0", "1.0.0-rc.1", "0.9.9", "1.0.0-alpha"]
        self.assertEqual(sort_versions(data), ["0.9.9", "1.0.0-alpha", "1.0.0-rc.1", "1.0.0"])
        self.assertEqual(data[0], "1.0.0")
