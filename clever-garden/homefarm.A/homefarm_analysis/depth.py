"""Depth from the stereo pair.

Purpose: rectify, disparity, depth; % empty pixels.
Input: cam01 and cam02 images, calibration, config.
Output: depth map and empty-pixel ratio.
On failure: status `failed`; does not stop color or the model steps.
Needs a model: no.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import numpy as np


def compute_depth(image_1: np.ndarray, image_2: np.ndarray, calib: dict, config: dict) -> dict:
    """Return {"status", "depth", "empty_ratio"}."""
    raise NotImplementedError("TODO: rectify, disparity, depth")
