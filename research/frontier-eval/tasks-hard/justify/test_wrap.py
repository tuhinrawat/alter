import unittest
from wrap import justify


class WrapTest(unittest.TestCase):
    def test_one_line(self):
        self.assertEqual(justify("hi there", 20), ["hi there"])
