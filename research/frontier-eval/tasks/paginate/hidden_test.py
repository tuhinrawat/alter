import unittest
from pages import paginate, page_count


class Hidden(unittest.TestCase):
    def test_pages(self):
        items = list(range(1, 8))
        self.assertEqual(paginate(items, 1, 3), [1, 2, 3]); self.assertEqual(paginate(items, 3, 3), [7]); self.assertEqual(paginate(items, 4, 3), [])
    def test_count(self):
        self.assertEqual(page_count(7, 3), 3); self.assertEqual(page_count(6, 3), 2); self.assertEqual(page_count(0, 3), 0); self.assertEqual(page_count(1, 10), 1)
    def test_invalid(self):
        with self.assertRaises(ValueError): paginate([1], 0, 1)
        with self.assertRaises(ValueError): paginate([1], 1, 0)
        with self.assertRaises(ValueError): page_count(5, 0)
