import unittest
from csvparse import parse_csv_line


class Hidden(unittest.TestCase):
    def test_cases(self):
        self.assertEqual(parse_csv_line('a,"b,c",d'), ["a", "b,c", "d"])
        self.assertEqual(parse_csv_line('"he said ""hi""",x'), ['he said "hi"', "x"])
        self.assertEqual(parse_csv_line("a,,b"), ["a", "", "b"])
        self.assertEqual(parse_csv_line(""), [""])
        self.assertEqual(parse_csv_line(" a , b "), [" a ", " b "])
        self.assertEqual(parse_csv_line('"",x'), ["", "x"])
        self.assertEqual(parse_csv_line("a,"), ["a", ""])
    def test_unterminated(self):
        with self.assertRaises(ValueError):
            parse_csv_line('a,"b')
