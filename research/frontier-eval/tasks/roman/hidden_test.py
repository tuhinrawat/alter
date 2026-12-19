import unittest
from roman import to_roman, from_roman


class Hidden(unittest.TestCase):
    def test_values(self):
        for n, r in [(1, "I"), (4, "IV"), (9, "IX"), (14, "XIV"), (40, "XL"), (90, "XC"), (400, "CD"), (900, "CM"), (1994, "MCMXCIV"), (3999, "MMMCMXCIX"), (2024, "MMXXIV")]:
            self.assertEqual(to_roman(n), r)
            self.assertEqual(from_roman(r), n)
    def test_roundtrip(self):
        for n in range(1, 4000):
            self.assertEqual(from_roman(to_roman(n)), n)
    def test_range(self):
        for bad in (0, -1, 4000):
            with self.assertRaises(ValueError):
                to_roman(bad)
    def test_non_int(self):
        with self.assertRaises((ValueError, TypeError)):
            to_roman(2.5)
    def test_invalid(self):
        for bad in ("", "IIII", "VV", "IC", "MMMM", "iv", "ABC", "XM"):
            with self.assertRaises(ValueError):
                from_roman(bad)
