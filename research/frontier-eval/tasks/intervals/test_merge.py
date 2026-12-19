import unittest
from merge import merge_intervals


class MergeTest(unittest.TestCase):
    def test_one(self):
        self.assertEqual(merge_intervals([[1, 2]]), [[1, 2]])
