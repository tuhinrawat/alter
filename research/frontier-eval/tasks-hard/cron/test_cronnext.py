import unittest
from datetime import datetime
from cronnext import next_run


class CronTest(unittest.TestCase):
    def test_every_minute(self):
        self.assertEqual(next_run("* * * * *", datetime(2026, 1, 1, 10, 0, 30)), datetime(2026, 1, 1, 10, 1))
