import unittest
from text import slugify


class Hidden(unittest.TestCase):
    def test_cases(self):
        for a, b in [("  Héllo, Wörld!! ", "hello-world"), ("Already-slugged", "already-slugged"), ("a---b", "a-b"), ("--x--", "x"),
                     ("Ñandú 2024", "nandu-2024"), ("!!!", ""), ("", ""), ("Crème brûlée", "creme-brulee"), ("A_B c", "a-b-c"), ("ÀÉÎÕÜ", "aeiou")]:
            self.assertEqual(slugify(a), b, a)
