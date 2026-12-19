import unittest
from semver import compare


class SemverTest(unittest.TestCase):
    def test_basic(self):
        self.assertEqual(compare("1.0.0", "2.0.0"), -1)
