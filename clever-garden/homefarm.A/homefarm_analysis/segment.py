"""Leaf segmentation.

Purpose: SAM 2.1 masks; tomato weights only for tomato pots; stock SAM for
lettuce/foliage.
Input: image, model from the registry, config.
Output: masks.
On failure: no model -> status `skipped_no_model`; does not stop the other steps.
Needs a model: yes. Import the model library inside the function.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import numpy as np


def segment(image: np.ndarray, model: dict | None, config: dict) -> dict:
    """Return {"status", "masks": [...]}."""
    raise NotImplementedError("TODO: run SAM 2.1")
