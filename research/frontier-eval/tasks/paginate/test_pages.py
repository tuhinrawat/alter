import unittest
from pages import paginate


class PageTest(unittest.TestCase):
    def test_first(self):
        self.assertEqual(paginate([1, 2, 3], 1, 2), [1, 2])
