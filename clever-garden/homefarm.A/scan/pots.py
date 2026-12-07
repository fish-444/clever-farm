"""Pot detection and pot positions in the bed frame (used by `scan.loop` and `phone.ingest`).

The real pot detector is not decided. `PotDetector` is the interface; `DarkDiscDetector` is a
simple placeholder (dark round blobs, settings in config `pot_detector`, all `_validated:
false`) so the loops can be tested with synthetic images. No model is trained here.
Positions: each detection's pixel ray is cut with the plane z = `pot_plane_z_mm` (bed frame).
Detections from different views closer than `consistent_mm` belong to one pot. A pot counts as
located when `min_views` views see it and they agree within `consistent_mm`.
Everything here is an `estimate`. Lengths in mm.
"""

from abc import ABC, abstractmethod

import cv2
import numpy as np


class PotDetector(ABC):
    @abstractmethod
    def detect(self, image: np.ndarray) -> list[tuple[float, float]]:
        """Pot centres in the image, pixels."""


class DarkDiscDetector(PotDetector):
    """Placeholder: dark, round blobs. Marker squares are masked out first."""

    def __init__(self, settings: dict, markers: dict | None = None) -> None:
        self.settings = settings
        self.markers = markers

    def detect(self, image: np.ndarray) -> list[tuple[float, float]]:
        gray = image if image.ndim == 2 else cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        mask = (gray <= self.settings["max_grey"]).astype(np.uint8)
        if self.markers is not None:
            from calib.bed_markers import detect as detect_markers

            for quad in detect_markers(gray, self.markers).values():
                centre = quad.mean(axis=0)
                grown = centre + (quad - centre) * 1.6  # the quiet zone and the black border
                cv2.fillPoly(mask, [np.round(grown).astype(np.int32)], 0)
        count, _, stats, centroids = cv2.connectedComponentsWithStats(mask, connectivity=8)
        found = []
        for label in range(1, count):
            area = stats[label, cv2.CC_STAT_AREA]
            if area < self.settings["min_area_px"]:
                continue
            width, height = stats[label, cv2.CC_STAT_WIDTH], stats[label, cv2.CC_STAT_HEIGHT]
            circularity = area / (np.pi / 4 * width * height)  # 1 for a filled ellipse in its box
            if circularity >= self.settings["min_circularity"] and 0.5 < width / height < 2:
                found.append((float(centroids[label][0]), float(centroids[label][1])))
        return found


def to_plane(points_px: list[tuple[float, float]], matrix, dist, rotation, translation,
             plane_z: float) -> np.ndarray:
    """Bed (x, y) of image points on the plane z = plane_z; (N, 2)."""
    if not points_px:
        return np.zeros((0, 2))
    rays = cv2.undistortPoints(np.asarray(points_px, np.float64).reshape(-1, 1, 2),
                               np.asarray(matrix, float), np.asarray(dist, float)).reshape(-1, 2)
    rays = np.hstack([rays, np.ones((len(rays), 1))]) @ np.asarray(rotation, float)  # rows: R^T ray
    centre = -np.asarray(rotation, float).T @ np.asarray(translation, float)
    scale = (plane_z - centre[2]) / rays[:, 2]
    return (centre + rays * scale[:, None])[:, :2]


def ray(point_px, matrix, dist, rotation, translation) -> tuple[np.ndarray, np.ndarray]:
    """(camera centre, unit direction) of one pixel's viewing ray in the bed frame."""
    direction = cv2.undistortPoints(np.asarray(point_px, np.float64).reshape(1, 1, 2),
                                    np.asarray(matrix, float), np.asarray(dist, float)).ravel()
    direction = np.asarray(rotation, float).T @ np.array([direction[0], direction[1], 1.0])
    return -np.asarray(rotation, float).T @ np.asarray(translation, float), direction / np.linalg.norm(direction)


def cluster(sightings: list[dict], consistent_mm: float) -> list[dict]:
    """Group sightings ({view, xy, ...}) of the same pot: greedy, nearest cluster within reach.

    One view adds at most one sighting to a pot.
    """
    pots: list[dict] = []
    for sighting in sightings:
        best, best_distance = None, consistent_mm
        for pot in pots:
            if sighting["view"] in {s["view"] for s in pot["sightings"]}:
                continue
            distance = float(np.linalg.norm(np.mean([s["xy"] for s in pot["sightings"]], axis=0) - sighting["xy"]))
            if distance <= best_distance:
                best, best_distance = pot, distance
        if best is None:
            pots.append({"sightings": [sighting]})
        else:
            best["sightings"].append(sighting)
    for number, pot in enumerate(sorted(pots, key=lambda p: tuple(np.mean([s["xy"] for s in p["sightings"]], axis=0)))):
        xy = np.array([s["xy"] for s in pot["sightings"]])
        pot["pot_id"] = number
        pot["xy_mm"] = xy.mean(axis=0).tolist()
        pot["views"] = len(xy)
        pot["spread_mm"] = float(np.linalg.norm(xy - xy.mean(axis=0), axis=1).max())
    return sorted(pots, key=lambda p: p["pot_id"])


def located(pot: dict, min_views: int, consistent_mm: float) -> bool:
    return pot["views"] >= min_views and pot["spread_mm"] <= consistent_mm


def triangulate(pot: dict) -> np.ndarray | None:
    """Closest point to the sightings' rays (needs `ray` = (centre, direction) on each); None
    with fewer than two rays."""
    rays = [s["ray"] for s in pot["sightings"] if s.get("ray") is not None]
    if len(rays) < 2:
        return None
    system, right = np.zeros((3, 3)), np.zeros(3)
    for centre, direction in rays:
        across = np.eye(3) - np.outer(direction, direction)
        system += across
        right += across @ centre
    return np.linalg.solve(system, right)
