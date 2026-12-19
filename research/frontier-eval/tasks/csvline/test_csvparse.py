import unittest
from csvparse import parse_csv_line


class CsvTest(unittest.TestCase):
    def test_plain(self):
        self.assertEqual(parse_csv_line("a,b"), ["a", "b"])
