"""Masks as polygons.

Every mask in this flow is stored as a list of polygons, each a list of `[x, y]` points in image
pixels (EXIF orientation applied). Polygons are what the label pages draw and edit and what the
COCO and YOLO exports hold. Holes are not kept: a leaf mask must include its variegation pattern.
"""

import cv2
import numpy as np

Polygon = list[list[float]]


def mask_to_polygons(mask: np.ndarray, tolerance_px: float, min_part_share: float,
                     offset: tuple[int, int] = (0, 0)) -> list[Polygon]:
    """Outer contours of a boolean mask, simplified to `tolerance_px`.

    Parts smaller than `min_part_share` x the largest part are dropped (specks).
    `offset`: the (x, y) of the mask's top-left pixel in the image, for a cropped mask.
    """
    contours, _ = cv2.findContours(np.ascontiguousarray(mask, dtype=np.uint8), cv2.RETR_EXTERNAL,
                                   cv2.CHAIN_APPROX_SIMPLE)
    contours = [c for c in contours if len(c) >= 3]
    if not contours:
        return []
    areas = [cv2.contourArea(c) for c in contours]
    floor = max(areas) * min_part_share
    polygons = []
    for contour, area in sorted(zip(contours, areas), key=lambda pair: -pair[1]):
        if area <= 0 or area < floor:
            continue
        simple = cv2.approxPolyDP(contour, tolerance_px, True) if tolerance_px > 0 else contour
        if len(simple) < 3:
            continue
        polygons.append([[float(x + offset[0]), float(y + offset[1])] for x, y in simple.reshape(-1, 2)])
    return polygons


def polygons_to_mask(polygons: list[Polygon], img_size: tuple[int, int]) -> np.ndarray:
    """Boolean mask (height x width) of the filled polygons. `img_size` is (width, height)."""
    width, height = img_size
    mask = np.zeros((height, width), np.uint8)
    for polygon in polygons:
        cv2.fillPoly(mask, [np.round(np.asarray(polygon, np.float64)).astype(np.int32)], 1)
    return mask.astype(bool)


def polygon_area(polygon: Polygon) -> float:
    """Area in px^2 (shoelace)."""
    points = np.asarray(polygon, np.float64)
    x, y = points[:, 0], points[:, 1]
    return float(abs(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))) / 2)


def polygons_box(polygons: list[Polygon]) -> list[float]:
    """`[x1, y1, x2, y2]` around all polygons."""
    points = np.concatenate([np.asarray(p, np.float64) for p in polygons])
    return [float(points[:, 0].min()), float(points[:, 1].min()), float(points[:, 0].max()), float(points[:, 1].max())]


# ---------------------------------------------------------------------------------------------
# Step 3: clean-up, filters and shape. A leaf is worked on as a crop of the photo (its bounding box
# plus a margin), so that a 12-36 MP photo with many leaves stays cheap.

def crop_mask(polygons: list[Polygon], img_size: tuple[int, int], pad: int) -> tuple[np.ndarray, tuple[int, int]]:
    """The filled polygons as a boolean crop, and the crop's (x, y) offset in the photo."""
    width, height = img_size
    x1, y1, x2, y2 = polygons_box(polygons)
    left, top = max(0, int(np.floor(x1)) - pad), max(0, int(np.floor(y1)) - pad)
    right, bottom = min(width, int(np.ceil(x2)) + 1 + pad), min(height, int(np.ceil(y2)) + 1 + pad)
    mask = np.zeros((max(bottom - top, 1), max(right - left, 1)), np.uint8)
    for polygon in polygons:
        points = np.round(np.asarray(polygon, np.float64) - [left, top]).astype(np.int32)
        cv2.fillPoly(mask, [points], 1)
    return mask.astype(bool), (left, top)


def _disc(diameter_px: int) -> np.ndarray:
    size = max(1, int(diameter_px))
    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (size, size))


def kernel_sizes(area_px: float, cfg: dict) -> tuple[int, int]:
    """(opening, closing) disc diameters in pixels for one mask. cfg: `thresholds.leaf_colour.mask`.

    `kernel_mode` = `fixed_px`: `open_px`, `close_px` as given.
    `kernel_mode` = `proportional`: `open_share`, `close_share` x the mask's equivalent diameter
    (2 sqrt(area / pi)), so that a small leaflet and a large leaf, or a 3024 px and a 6048 px photo of
    the same leaf, are treated alike. A result below 2 px switches that step off.
    """
    if cfg["kernel_mode"] == "proportional":
        diameter = 2.0 * np.sqrt(max(area_px, 0.0) / np.pi)
        return int(round(cfg["open_share"] * diameter)), int(round(cfg["close_share"] * diameter))
    return int(cfg["open_px"]), int(cfg["close_px"])


def clean(mask: np.ndarray, open_px: int, close_px: int) -> np.ndarray:
    """ONE instance mask: opening, then closing, then every hole inside an outer contour filled.

    Opening (erosion, dilation) removes specks; closing (dilation, erosion) closes glare holes and
    gaps; hole filling keeps pale variegation inside the leaf. `open_px` / `close_px` are the diameters
    of the disc used; below 2 that step is off.
    Never give this the merged mask of several leaves: closing would join touching leaves into one.
    Separating touching leaves is the instance model's job, not morphology's.
    The crop must have at least `close_px` of margin around the mask (see `crop_mask`).
    """
    work = mask.astype(np.uint8)
    if open_px > 1:
        work = cv2.morphologyEx(work, cv2.MORPH_OPEN, _disc(open_px))
    if close_px > 1:
        work = cv2.morphologyEx(work, cv2.MORPH_CLOSE, _disc(close_px))
    contours, _ = cv2.findContours(work, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    filled = np.zeros_like(work)
    cv2.drawContours(filled, contours, -1, 1, thickness=cv2.FILLED)
    return filled.astype(bool)


def too_small(area_px: float, img_size: tuple[int, int], min_area_px: float, min_area_frac: float) -> bool:
    """Below the minimum area, given in pixels and as a fraction of the image area (either one drops it)."""
    return area_px < min_area_px or area_px < min_area_frac * img_size[0] * img_size[1]


def touches_border(mask: np.ndarray, offset: tuple[int, int], img_size: tuple[int, int]) -> bool:
    """True when the mask has a pixel on the first or last row or column of the photo."""
    ys, xs = np.nonzero(mask)
    if not len(xs):
        return False
    x1, y1, x2, y2 = xs.min() + offset[0], ys.min() + offset[1], xs.max() + offset[0], ys.max() + offset[1]
    return bool(x1 <= 0 or y1 <= 0 or x2 >= img_size[0] - 1 or y2 >= img_size[1] - 1)


def shape(mask: np.ndarray) -> dict:
    """Shape of a mask in pixels: area, length and width (the minimum-area rectangle of its largest
    part), elongation = length / width, circularity = 4 pi A / P^2 (1 for a disc), number of parts.

    Area is the pixel count of the whole mask. Circularity uses the largest part's contour, lightly
    simplified (1 px) so that the pixel staircase does not inflate the perimeter.
    """
    contours, _ = cv2.findContours(mask.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    contours = [c for c in contours if len(c) >= 3]
    empty = {"area_px": int(mask.sum()), "length_px": None, "width_px": None, "elongation": None, "circularity": None, "parts": 0,
             "perimeter_px": None, "convex_area_px": None, "solidity": None, "eccentricity": None, "orientation_deg": None,
             "centroid_x": None, "centroid_y": None}
    if not contours:
        return empty
    largest = max(contours, key=cv2.contourArea)
    (_, _), (side_a, side_b), _ = cv2.minAreaRect(largest)
    length, width = max(side_a, side_b), min(side_a, side_b)
    smooth = cv2.approxPolyDP(largest, 1.0, True)
    perimeter, area = cv2.arcLength(smooth, True), cv2.contourArea(smooth)
    hull_area = cv2.contourArea(cv2.convexHull(largest))
    part_area = cv2.contourArea(largest)
    ys, xs = np.nonzero(mask)
    # second moments of the mask pixels: eccentricity of the equivalent ellipse and the direction of its long axis
    cov = np.cov(np.stack([xs, ys]).astype(np.float64)) if len(xs) > 1 else np.zeros((2, 2))
    minor, major = np.sort(np.linalg.eigvalsh(cov))
    return {**empty, "length_px": float(length), "width_px": float(width),
            "elongation": float(length / width) if width > 0 else None,
            "circularity": float(4 * np.pi * area / perimeter ** 2) if perimeter > 0 else None, "parts": len(contours),
            "perimeter_px": float(perimeter), "convex_area_px": float(hull_area),
            "solidity": float(part_area / hull_area) if hull_area > 0 else None,
            "eccentricity": float(np.sqrt(max(0.0, 1.0 - minor / major))) if major > 0 else None,
            "orientation_deg": float(np.degrees(0.5 * np.arctan2(2 * cov[0, 1], cov[0, 0] - cov[1, 1])) % 180),
            "centroid_x": float(xs.mean()), "centroid_y": float(ys.mean())}
