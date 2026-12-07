"""Difference hash (dHash) for near-duplicate counts and for matching Roboflow images to our photos.

The image is made grey, shrunk to (hash_size + 1) x hash_size, and each bit says whether a pixel is brighter
than its right neighbour (Krawetz 2013, "Kind of like that"). Distance = number of differing bits.
"""

import numpy as np
from PIL import Image


def dhash(image: Image.Image, hash_size: int = 16) -> np.ndarray:
    grey = image.convert("L").resize((hash_size + 1, hash_size), Image.LANCZOS)
    px = np.asarray(grey, np.int16)
    return (px[:, 1:] > px[:, :-1]).flatten()


def distance(a: np.ndarray, b: np.ndarray) -> int:
    return int(np.count_nonzero(a != b))
