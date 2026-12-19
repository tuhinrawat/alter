import unittest
from wrap import justify


class Hidden(unittest.TestCase):
    def test_classic(self):
        self.assertEqual(justify("This is an example of text justification.", 16),
                         ["This    is    an", "example  of text", "justification."])
    def test_left_extra(self):
        self.assertEqual(justify("What must be acknowledgment shall be", 16),
                         ["What   must   be", "acknowledgment  ", "shall be"])
    def test_uneven(self):
        self.assertEqual(justify("a b c d e", 6), ["a  b c", "d e"])
    def test_long_word(self):
        self.assertEqual(justify("abcdefghij xy", 4), ["abcd", "efgh", "ij  ", "xy"])
    def test_whitespace(self):
        self.assertEqual(justify("  one\n\ttwo   three ", 9), ["one   two", "three"])
        self.assertEqual(justify("   ", 5), [])
    def test_errors(self):
        with self.assertRaises(ValueError):
            justify("a", 0)
