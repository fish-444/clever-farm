"""POST /v1/measure on the D analysis server: one plant photo -> the per-plant values (R1 WP1, 2026-12-08).

Same request / response contract as homefarm.C docs/app_api.md §7 and the old C route POST /api/v1/measure, plus
``stage_status`` (R1 WP3). The analyse code is not copied: it is the shared package ``phone_analysis.measure`` in
homefarm.C, found through one env var, HOMEFARM_C_PATH (default: the sibling folder ../homefarm.C).
Nothing here reads the old alocasia-farm app, its database, its photo folder or its engine switch. Writes nothing.

Weights: canopy_detector_v14 + leaf_box_detector_v14 from homefarm.C models/registry.json, each checked against
its sha256 when loaded (the same check as D68; the registry is the source so the values match the C route).
Leaf stages: LEAF_STAGE_PROVIDER = local (default, our leaf-stage classifier, no key) | roboflow | off. Missing
weights, a missing key, a network failure or `off` never stops the measurement: the values come back with
stage_status model_missing | no_key | network_error | off.
"""

from __future__ import annotations

import math
import os
import sys
import threading
from pathlib import Path
from typing import Optional, Tuple

from pydantic import BaseModel, Field

ENV_C_PATH = "HOMEFARM_C_PATH"


def c_path() -> Path:
    return Path(os.environ.get(ENV_C_PATH) or Path(__file__).resolve().parents[2] / "homefarm.C")


def _import_shared():
    root = str(c_path())
    if root not in sys.path:
        sys.path.append(root)
    from phone_analysis.measure import colour_post, photo, service, v14
    return colour_post, photo, service, v14


class MeasureRequest(BaseModel):
    photo_path: str = Field(min_length=1, max_length=512)
    plant_id: str = Field(min_length=1, max_length=128)
    crop: Optional[str] = Field(default=None, max_length=64)


class Measurer:
    """The v14 detectors (+ stage provider) wired as the old app wires them, so the values are the same."""

    def __init__(self):
        colour_post, self.photo, self.service, v14 = _import_shared()
        self.local = v14.LocalV14Detector()                   # registry + sha256 checked here
        stage, status, why = v14.stage_detector()
        self.join = v14.StageJoinDetector(self.local, stage, why, status)
        self.enrich = colour_post.postprocess_enabled()
        wrap = colour_post.EnhancedDetector if self.enrich else (lambda d: d)
        self.top, self.stage = wrap(self.local), wrap(self.join)
        self.cam_height_cm = float(os.environ.get("CAM_HEIGHT_CM", "0") or 0)
        self.lock = threading.Lock()                          # one photo at a time: the models are not thread-safe

    @property
    def models(self):
        return self.local.models

    def describe(self) -> dict:
        return {"canopy_leaf": self.local.name, "stage": self.join.name}

    def _detect(self, image, detector=None):
        return self.photo.detect_boxes(image, detector or self.top, self.enrich)

    def measure(self, raw: bytes) -> Tuple[dict, str]:
        """-> (metrics, stage_status). Raises photo.PhotoError for an unreadable photo."""
        with self.lock:
            metrics, image, boxes_stage, img_area = self.photo.analyze_photo(raw, self._detect, self.top, self.stage)
            det_w = math.sqrt(img_area * (image.width / image.height)) if img_area else image.width
            box_to_px = (image.width / det_w) if det_w else 1.0
            metrics.update(self.photo.box_colour(image, boxes_stage, box_to_px))
            return metrics, self.join.status


def load_measurer() -> Tuple[Optional[Measurer], Optional[str]]:
    """(measurer, None) or (None, plain reason). Never falls back to fake answers."""
    try:
        return Measurer(), None
    except ImportError as exc:
        return None, f"shared measure code not found under {ENV_C_PATH}={c_path()}: {exc}"
    except Exception as exc:                                  # registry / sha256 / weights missing
        return None, f"measure models not ready: {exc}"
