"""ChArUco board: build it from config, find its corners in an image, judge one image.

Written with `cv2.aruco` (`CharucoBoard`, `CharucoDetector`); no T-Prox code was available here.
Units: board lengths in mm, image points in pixels.
"""

from dataclasses import dataclass

import cv2
import numpy as np

from calib.common import EXIT_BAD_CONFIG, ToolError


def build_board(board_cfg: dict, square_mm: float | None = None) -> cv2.aruco.CharucoBoard:
    """Board with squares of `square_mm` (default: nominal). The marker keeps its nominal ratio."""
    if board_cfg["type"] != "charuco":
        raise ToolError(EXIT_BAD_CONFIG, f"unsupported board type: {board_cfg['type']}")
    dictionary_id = getattr(cv2.aruco, board_cfg["dictionary"], None)
    if dictionary_id is None:
        raise ToolError(EXIT_BAD_CONFIG, f"unknown ArUco dictionary: {board_cfg['dictionary']}")
    nominal = float(board_cfg["square_mm_nominal"])
    square = float(square_mm) if square_mm is not None else nominal
    marker = float(board_cfg["marker_mm_nominal"]) * square / nominal
    return cv2.aruco.CharucoBoard(
        (board_cfg["squares_x"], board_cfg["squares_y"]), square, marker,
        cv2.aruco.getPredefinedDictionary(dictionary_id),
    )


@dataclass
class Detection:
    corners: np.ndarray  # (N, 2) float32, pixels
    ids: np.ndarray  # (N,) int, ChArUco corner ids
    markers: int
    sharpness: float | None  # variance of the Laplacian over the board area; None without markers


def to_gray(image: np.ndarray) -> np.ndarray:
    return image if image.ndim == 2 else cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)


def detect(image: np.ndarray, board: cv2.aruco.CharucoBoard) -> Detection:
    gray = to_gray(image)
    corners, ids, marker_corners, _ = cv2.aruco.CharucoDetector(board).detectBoard(gray)
    if ids is None or len(ids) == 0:
        corners, ids = np.zeros((0, 2), np.float32), np.zeros((0,), np.int32)
    else:
        corners, ids = corners.reshape(-1, 2).astype(np.float32), ids.reshape(-1).astype(np.int32)
    sharpness = None
    if marker_corners is not None and len(marker_corners) > 0:
        points = np.concatenate([m.reshape(-1, 2) for m in marker_corners])
        x0, y0 = np.floor(points.min(axis=0)).astype(int).clip(min=0)
        x1, y1 = np.ceil(points.max(axis=0)).astype(int)
        sharpness = float(cv2.Laplacian(gray[y0:y1 + 1, x0:x1 + 1], cv2.CV_64F).var())
    return Detection(corners, ids, 0 if marker_corners is None else len(marker_corners), sharpness)


def cells_hit(corners: np.ndarray, image_size: tuple[int, int], grid: list[int]) -> list[list[int]]:
    """Grid cells `[col, row]` (0-based) that contain at least one corner."""
    if len(corners) == 0:
        return []
    width, height = image_size
    cols = np.clip((corners[:, 0] / width * grid[0]).astype(int), 0, grid[0] - 1)
    rows = np.clip((corners[:, 1] / height * grid[1]).astype(int), 0, grid[1] - 1)
    return sorted({(int(c), int(r)) for c, r in zip(cols, rows)}, key=lambda cell: (cell[1], cell[0]))


ADVICE = {
    "ok": "good, counted",
    "no_board": "board not found, put the whole board in view",
    "blurred": "hold still, image blurred",
    "too_few_corners": "show more of the board or come closer, too few corners",
}


def check(image: np.ndarray, board: cv2.aruco.CharucoBoard, gates: dict) -> tuple[dict, Detection]:
    """Judge one image. Returns the report fields (without `file`) and the detection."""
    found = detect(image, board)
    height, width = image.shape[:2]
    if found.markers == 0:
        verdict = "no_board"
    elif found.sharpness is not None and found.sharpness < gates["min_sharpness"]:
        verdict = "blurred"
    elif len(found.ids) < gates["min_corners_per_view"]:
        verdict = "too_few_corners"
    else:
        verdict = "ok"
    report = {
        "corners": len(found.ids),
        "cells_hit": [list(cell) for cell in cells_hit(found.corners, (width, height), gates["coverage_grid"])],
        "sharpness": None if found.sharpness is None else round(found.sharpness, 1),
        "verdict": verdict,
        "advice": ADVICE[verdict],
    }
    return report, found


def read_image(path) -> np.ndarray:
    """Read an image file (works with non-ASCII Windows paths)."""
    try:
        data = np.fromfile(str(path), dtype=np.uint8)
    except OSError as exc:
        raise ToolError(EXIT_BAD_CONFIG, f"cannot read image: {path}") from exc
    image = cv2.imdecode(data, cv2.IMREAD_COLOR) if data.size else None
    if image is None:
        raise ToolError(EXIT_BAD_CONFIG, f"cannot read image: {path}")
    return image


def write_image(path, image: np.ndarray) -> None:
    ok, data = cv2.imencode(path.suffix, image)
    if not ok:
        raise OSError(f"cannot encode image: {path}")
    data.tofile(str(path))
