import time
import unittest
from datetime import datetime as D
from cronnext import next_run


class Hidden(unittest.TestCase):
    def test_basic(self):
        self.assertEqual(next_run("30 9 * * *", D(2026, 3, 1, 9, 30)), D(2026, 3, 2, 9, 30))
        self.assertEqual(next_run("*/15 * * * *", D(2026, 3, 1, 9, 50)), D(2026, 3, 1, 10, 0))
        self.assertEqual(next_run("0 0 1 1 *", D(2026, 6, 1)), D(2027, 1, 1))
    def test_month_end_and_leap(self):
        self.assertEqual(next_run("0 12 31 * *", D(2026, 4, 1)), D(2026, 5, 31, 12, 0))
        self.assertEqual(next_run("0 0 29 2 *", D(2026, 3, 1)), D(2028, 2, 29))
    def test_dow(self):
        # 2026-03-02 is a Monday
        self.assertEqual(next_run("0 9 * * 1-5", D(2026, 3, 6, 10, 0)), D(2026, 3, 9, 9, 0))
        self.assertEqual(next_run("0 9 * * 7", D(2026, 3, 2)), D(2026, 3, 8, 9, 0))
    def test_dom_or_dow(self):
        # day 15 OR any Friday; 2026-03-06 is a Friday
        self.assertEqual(next_run("0 0 15 * 5", D(2026, 3, 1)), D(2026, 3, 6))
        self.assertEqual(next_run("0 0 15 * 5", D(2026, 3, 13, 1)), D(2026, 3, 15))
    def test_ranges_steps(self):
        self.assertEqual(next_run("10-20/5 8,17 * * *", D(2026, 3, 1, 8, 20)), D(2026, 3, 1, 17, 10))
    def test_errors(self):
        for bad in ["* * * *", "60 * * * *", "* 24 * * *", "5-1 * * * *", "*/0 * * * *", "x * * * *", "0 0 32 * *", "* * * 13 *", "* * * * 8"]:
            with self.assertRaises(ValueError, msg=bad):
                next_run(bad, D(2026, 1, 1))
    def test_impossible(self):
        with self.assertRaises(ValueError):
            next_run("0 0 31 2 *", D(2026, 1, 1))
    def test_fast(self):
        t = time.time()
        next_run("59 23 29 2 1", D(2026, 1, 1))
        self.assertLess(time.time() - t, 1.0)
