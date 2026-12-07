"""The segmentation copy (Step 3 rev 2, section 3): what a model sees, never what is measured.

Two branches: a model may get an enhanced, resized copy so that it finds leaves better; every number
is read from the untouched sRGB working image. Enhancing the pixels that are measured would change
the measurement, so nothing in `colour`, `quality`, `texture` or `features` reads this copy.

- resize: the long side to the provider's input size;
- optional, each on/off in the config `segcopy` and written into the run's CONTRACT.md:
  brightness normalisation (CLAHE on L* or on HSV V) and a median filter. Defaults: off.
Masks made on the copy are mapped back to the original resolution with the returned scale.
"""

import cv2
import numpy as np
from PIL import Image


def make(image: Image.Image, long_side_px: int | None, cfg: dict) -> tuple[np.ndarray, float]:
    """-> (RGB uint8 array for the model, scale = copy / original).

    cfg: the config `segcopy` block: {"clahe": {"on", "channel": "L" | "V", "clip_limit", "tile_grid"},
    "median": {"on", "ksize"}}."""
    scale = 1.0 if not long_side_px else min(1.0, long_side_px / max(image.size))
    if scale < 1.0:
        image = image.resize((round(image.width * scale), round(image.height * scale)), Image.LANCZOS)
    rgb = np.asarray(image.convert("RGB"))
    clahe, median = cfg["clahe"], cfg["median"]
    if clahe["on"]:
        tool = cv2.createCLAHE(clipLimit=float(clahe["clip_limit"]), tileGridSize=(int(clahe["tile_grid"]),) * 2)
        if clahe["channel"] == "V":
            hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
            hsv[:, :, 2] = tool.apply(hsv[:, :, 2])
            rgb = cv2.cvtColor(hsv, cv2.COLOR_HSV2RGB)
        else:
            lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB)
            lab[:, :, 0] = tool.apply(lab[:, :, 0])
            rgb = cv2.cvtColor(lab, cv2.COLOR_LAB2RGB)
    if median["on"]:
        rgb = cv2.medianBlur(rgb, int(median["ksize"]))
    return np.ascontiguousarray(rgb), scale


def describe(cfg: dict) -> dict:
    """What was switched on, for a proposal's provider block and the CONTRACT.md."""
    return {"clahe": cfg["clahe"]["channel"] if cfg["clahe"]["on"] else "off", "median": cfg["median"]["ksize"] if cfg["median"]["on"] else "off"}
