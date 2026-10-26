"""Hidden tests, used only for grading. The agent never sees this file."""
import unittest

from listutils import chunks


class TestChunksHidden(unittest.TestCase):
    def test_partial_last_chunk(self):
        self.assertEqual(chunks([1, 2, 3, 4, 5], 2), [[1, 2], [3, 4], [5]])

    def test_size_larger_than_list(self):
        self.assertEqual(chunks([1, 2], 5), [[1, 2]])

    def test_empty_list(self):
        self.assertEqual(chunks([], 3), [])
