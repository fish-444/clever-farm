"""Leaf instances inside leaf boxes: the pure array steps shared by the Kaggle kernel and the tests.

- negative_points: for one box, the centres of the other boxes whose centre lies inside it;
- resolve_overlaps: each mask = its logit > threshold; a pixel claimed by several masks goes to the highest logit;
- largest_piece: keep the largest 8-connected piece of a mask.
numpy and OpenCV only (the kernel ships this file).
"""

import cv2
import numpy as np


def negative_points(boxes: list, index: int) -> list:
    """boxes: [[x1, y1, x2, y2], ...]. -> [[x, y], ...] centres of the other boxes that fall inside boxes[index]."""
    x1, y1, x2, y2 = boxes[index]
    out = []
    for j, b in enumerate(boxes):
        if j == index:
            continue
        cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        if x1 <= cx <= x2 and y1 <= cy <= y2:
            out.append([cx, cy])
    return out


def resolve_overlaps(logits: list, threshold: float = 0.0) -> tuple[list, list]:
    """logits: one H x W float array per box (same size). -> (masks: bool H x W per box, own_px: pixels each mask had
    before the resolution). Box count in = mask count out, always."""
    if not logits:
        return [], []
    stack = np.stack([np.asarray(l, np.float32) for l in logits])
    claimed = stack > threshold
    own_px = [int(c.sum()) for c in claimed]
    scored = np.where(claimed, stack, -np.inf)
    winner = np.argmax(scored, axis=0)
    any_claim = claimed.any(axis=0)
    masks = [(winner == i) & any_claim for i in range(len(logits))]
    return masks, own_px


def largest_piece(mask: np.ndarray) -> tuple[np.ndarray, int, int]:
    """-> (mask of the largest 8-connected piece, pieces before, pixels dropped)."""
    m = np.ascontiguousarray(mask, dtype=np.uint8)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
    if n <= 2:
        return mask.astype(bool), max(0, n - 1), 0
    areas = stats[1:, cv2.CC_STAT_AREA]
    keep = 1 + int(np.argmax(areas))
    out = labels == keep
    return out, n - 1, int(m.sum() - out.sum())
