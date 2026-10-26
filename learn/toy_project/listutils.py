"""Small helpers for working with lists."""


def chunks(items, size):
    """Split items into consecutive lists of length `size`.

    The last chunk may be shorter. `size` must be a positive integer.
    """
    if size <= 0:
        raise ValueError("size must be positive")
    return [items[i:i + size] for i in range(0, len(items) - size + 1, size)]


def flatten(nested):
    """Flatten one level of nesting: [[1, 2], [3]] -> [1, 2, 3]."""
    return [x for group in nested for x in group]
