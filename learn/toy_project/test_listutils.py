import unittest

from listutils import chunks, flatten


class TestChunks(unittest.TestCase):
    def test_even_split(self):
        self.assertEqual(chunks([1, 2, 3, 4], 2), [[1, 2], [3, 4]])

    def test_bad_size(self):
        with self.assertRaises(ValueError):
            chunks([1, 2], 0)


class TestFlatten(unittest.TestCase):
    def test_flatten(self):
        self.assertEqual(flatten([[1, 2], [3]]), [1, 2, 3])


if __name__ == "__main__":
    unittest.main()
