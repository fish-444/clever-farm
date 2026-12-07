"""Section 5: folds, leak check, blackout and the YOLO-seg label lines of the three draft leaf models.

Folds: one random 5-fold by photo (seed 42) over ALL photos of the run, computed once; each model uses the
subset of its photos, so the three models share identical fold lists. Classes: 0 = leaf, 1 = canopy (the canopy
box as a rectangle polygon; there is no canopy mask).
"""

import random

import cv2
import numpy as np

MODELS = {
    "foliage_variegated": {"groups": ["variegated"], "blackout": True},
    "foliage_non_variegated": {"groups": ["non_variegated"], "blackout": True},
    "foliage_combined": {"groups": ["variegated", "non_variegated"], "blackout": False},
}


class LeakError(ValueError):
    """The same photo is on both sides of a split."""


def make_folds(photo_ids: list[str], k: int, seed: int) -> list[dict]:
    keys = sorted(photo_ids)
    shuffled = keys[:]
    random.Random(seed).shuffle(shuffled)
    return [{"fold": i + 1, "val": sorted(shuffled[i::k]), "train": sorted(set(keys) - set(shuffled[i::k]))} for i in range(k)]


def subset(folds: list[dict], members: set[str]) -> list[dict]:
    """The same folds restricted to one model's photos."""
    return [{"fold": f["fold"], "val": [p for p in f["val"] if p in members], "train": [p for p in f["train"] if p in members]} for f in folds]


def check_leak(folds: list[dict]) -> None:
    for fold in folds:
        both = set(fold["train"]) & set(fold["val"])
        if both:
            raise LeakError(f"fold {fold['fold']}: {len(both)} photo(s) on both sides, e.g. {sorted(both)[:3]}")


def training_canopies(model: str, canopies: list[dict]) -> list[dict]:
    """Canopies that give labels to a model: trainable (canopy filter) and of the model's group(s)."""
    groups = MODELS[model]["groups"]
    return [c for c in canopies if c.get("train") and c.get("canopy_group") in groups]


def blackout(image: np.ndarray, fill_regions: list, keep_polygons: list, fill_rgb, keep_dilate_px: int) -> np.ndarray:
    """Flat fill over fill_regions (polygons, image pixels), never over the keep polygons (dilated)."""
    out = image.copy()
    h, w = out.shape[:2]
    fill = np.zeros((h, w), np.uint8)
    for poly in fill_regions:
        cv2.fillPoly(fill, [np.round(np.asarray(poly, np.float64)).astype(np.int32)], 1)
    keep = np.zeros((h, w), np.uint8)
    for poly in keep_polygons:
        cv2.fillPoly(keep, [np.round(np.asarray(poly, np.float64)).astype(np.int32)], 1)
    if keep_dilate_px > 0:
        keep = cv2.dilate(keep, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * keep_dilate_px + 1, 2 * keep_dilate_px + 1)))
    region = (fill > 0) & (keep == 0)
    out[region] = np.asarray(fill_rgb, out.dtype)
    return out


def rect(box, margin_share: float = 0.0) -> list[list[float]]:
    x1, y1, x2, y2 = box
    mx, my = margin_share * (x2 - x1), margin_share * (y2 - y1)
    return [[x1 - mx, y1 - my], [x2 + mx, y1 - my], [x2 + mx, y2 + my], [x1 - mx, y2 + my]]


def plan_photo(model: str, canopies: list[dict], leaves: dict, cfg: dict) -> dict:
    """One photo for one model -> {"labels": [(cls, polygon)], "fill": [polygons], "keep": [polygons]} in original pixels.

    canopies: the photo's canopies with `train`, `canopy_group`, `box`; leaves: {canopy_id: [polygon of each kept leaf]}.
    Group models fill every canopy that gives them no label (the other group, unknown, dropped): its box plus margin
    and its kept leaves. The combined model fills nothing."""
    mine = training_canopies(model, canopies)
    mine_ids = {c["canopy_id"] for c in mine}
    labels, keep = [], []
    for c in mine:
        for poly in leaves.get(c["canopy_id"], []):
            labels.append((0, poly))
            keep.append(poly)
        labels.append((1, rect(c["box"])))
    fill = []
    if MODELS[model]["blackout"]:
        for c in canopies:
            if c["canopy_id"] in mine_ids:
                continue
            fill.append(rect(c["box"], cfg["blackout"]["canopy_margin_share"]))
            fill.extend(leaves.get(c["canopy_id"], []))
    return {"labels": labels, "fill": fill, "keep": keep}


def yolo_seg_lines(labels: list, img_size: tuple[int, int]) -> list[str]:
    """(cls, polygon in pixels) -> YOLO-seg lines, normalised and clipped to [0, 1]."""
    w, h = img_size
    lines = []
    for cls, poly in labels:
        pts = np.asarray(poly, np.float64)
        pts[:, 0] = np.clip(pts[:, 0] / w, 0, 1)
        pts[:, 1] = np.clip(pts[:, 1] / h, 0, 1)
        if len(pts) >= 3:
            lines.append(f"{cls} " + " ".join(f"{x:.5f} {y:.5f}" for x, y in pts))
    return lines
