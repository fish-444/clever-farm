"""Detector. The ONLY place a detector is called.

Purpose: single call point for the detector (YOLO11 now, replaceable);
truss -> `visible_trusses`, `first_seen`. Tomato weights only on tomato pots.
Input: image, model from the registry, config.
Output: detections.
On failure: no model -> status `skipped_no_model`; does not stop height/grade.
Needs a model: yes. Import the detector library inside the function.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import numpy as np


def detect(image: np.ndarray, model: dict | None, config: dict) -> dict:
    """Return {"status", "visible_trusses", "first_seen"}."""
    raise NotImplementedError("TODO: run the truss detector")
