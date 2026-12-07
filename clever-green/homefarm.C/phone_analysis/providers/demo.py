"""Synthetic provider for tests and for trying the pages without any model. Not a detector.

With prompt boxes: one ellipse mask inside every leaf box (canopy boxes get no mask).
Without: a fixed scene laid out from the image size (a centre canopy with three leaves, a
neighbour canopy with one leaf, one far leaf).
"""

import math

from PIL import Image


def _ellipse(x1: float, y1: float, x2: float, y2: float, points: int = 24) -> list[list[float]]:
    cx, cy, rx, ry = (x1 + x2) / 2, (y1 + y2) / 2, (x2 - x1) / 2, (y2 - y1) / 2
    return [[cx + rx * math.cos(2 * math.pi * k / points), cy + ry * math.sin(2 * math.pi * k / points)]
            for k in range(points)]


def _box(cls: str, x1: float, y1: float, x2: float, y2: float) -> dict:
    return {"cls": cls, "conf": 1.0, "x1": x1, "y1": y1, "x2": x2, "y2": y2, "area": (x2 - x1) * (y2 - y1)}


class DemoProvider:
    name = "demo"
    info = {"model": "synthetic demo output, not a model", "public_untuned": True, "weights_sha256": None}

    def detect(self, image: Image.Image, prompts: list[dict] | None = None) -> dict:
        width, height = image.size
        if prompts is None:
            w, h = width / 100, height / 100
            prompts = [_box("canopy", 25 * w, 25 * h, 75 * w, 75 * h),
                       _box("leaf", 30 * w, 30 * h, 48 * w, 50 * h), _box("leaf", 52 * w, 34 * h, 70 * w, 52 * h),
                       _box("leaf", 40 * w, 54 * h, 60 * w, 72 * h),
                       _box("canopy", 0, 0, 20 * w, 20 * h), _box("leaf", 4 * w, 4 * h, 16 * w, 16 * h),
                       _box("leaf", 88 * w, 88 * h, 98 * w, 98 * h)]
        boxes = [dict(b) for b in prompts]
        masks = [None if b["cls"].lower() == "canopy" else [_ellipse(b["x1"], b["y1"], b["x2"], b["y2"])]
                 for b in boxes]
        return {"boxes": boxes, "masks": masks, "img_size": (width, height)}
