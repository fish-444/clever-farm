"""Leaf colour numbers.

Purpose: gray card normalisation, specular removal, indices; upper/lower leaves via height.
Input: image, config; SAM masks optional.
Output: colour indices.
On failure: status `failed`; independent of depth.
Needs a model: no (SAM masks optional).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import numpy as np


def color_indices(image: np.ndarray, config: dict, masks: list | None = None) -> dict:
    """Return {"status", "indices": {...}}."""
    raise NotImplementedError("TODO: gray card normalisation and colour indices")
