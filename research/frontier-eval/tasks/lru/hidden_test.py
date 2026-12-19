import unittest
from cache import LRUCache


class Hidden(unittest.TestCase):
    def test_evict_order(self):
        c = LRUCache(2); c.put("a", 1); c.put("b", 2); c.get("a"); c.put("c", 3)
        self.assertIsNone(c.get("b")); self.assertEqual(c.get("a"), 1); self.assertEqual(c.get("c"), 3)
    def test_update_no_evict(self):
        c = LRUCache(2); c.put("a", 1); c.put("b", 2); c.put("a", 10)
        self.assertEqual(len(c), 2); self.assertEqual(c.get("a"), 10); self.assertEqual(c.get("b"), 2)
        c.put("c", 3); self.assertIsNone(c.get("a"))
    def test_missing(self):
        self.assertIsNone(LRUCache(1).get("x"))
    def test_capacity(self):
        for bad in (0, -1, 1.5):
            with self.assertRaises(ValueError):
                LRUCache(bad)
    def test_capacity_one(self):
        c = LRUCache(1); c.put(1, "x"); c.put(2, "y")
        self.assertIsNone(c.get(1)); self.assertEqual(c.get(2), "y"); self.assertEqual(len(c), 1)
