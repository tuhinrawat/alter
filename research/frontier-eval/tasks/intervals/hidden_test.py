import unittest
from merge import merge_intervals


class Hidden(unittest.TestCase):
    def test_cases(self):
        self.assertEqual(merge_intervals([[1, 3], [2, 6], [8, 10], [15, 18]]), [[1, 6], [8, 10], [15, 18]])
        self.assertEqual(merge_intervals([[1, 4], [4, 5]]), [[1, 5]])
        self.assertEqual(merge_intervals([[5, 6], [1, 2]]), [[1, 2], [5, 6]])
        self.assertEqual(merge_intervals([]), [])
        self.assertEqual(merge_intervals([[1, 10], [2, 3], [4, 5]]), [[1, 10]])
    def test_no_mutation(self):
        data = [[3, 4], [1, 2]]; merge_intervals(data); self.assertEqual(data, [[3, 4], [1, 2]])
    def test_invalid(self):
        with self.assertRaises(ValueError):
            merge_intervals([[3, 1]])
