"""Synthetic calibration images for the tests: the configured board seen by known cameras.

No camera, no network. Lengths in mm, angles in degrees, images 8-bit grey.
The values below describe the made-up test cameras; they are not homefarm settings.
"""

import contextlib
import functools
import io
import json
from pathlib import Path

import cv2
import numpy as np

from calib import board as board_mod
from calib import session as session_mod

EXAMPLE = Path(__file__).resolve().parent.parent / "config" / "config.example.json"

TEXTURE_PX_PER_MM = 4
TEXTURE_MARGIN_MM = 10  # white paper around the printed board
BACKGROUND = 110

SIZE = (1280, 720)
K1 = np.array([[900.0, 0, 630.0], [0, 905.0, 365.0], [0, 0, 1]])
D1 = np.array([-0.12, 0.05, 0.0005, -0.0005, 0.0])
K2 = np.array([[910.0, 0, 650.0], [0, 912.0, 350.0], [0, 0, 1]])
D2 = np.array([-0.10, 0.04, -0.0005, 0.0005, 0.0])
BASELINE_MM = 60.0
# Camera 2 pose relative to camera 1: X2 = R_STEREO @ X1 + T_STEREO
R_STEREO = cv2.Rodrigues(np.radians([0.5, -1.5, 0.3]))[0]
T_STEREO = np.array([-BASELINE_MM, 0.0, 0.0])


def texture(board_cfg: dict) -> np.ndarray:
    """The printed sheet: the board (nominal size) with a white margin."""
    board = board_mod.build_board(board_cfg)
    square_px = board_cfg["square_mm_nominal"] * TEXTURE_PX_PER_MM
    size = (board_cfg["squares_x"] * square_px, board_cfg["squares_y"] * square_px)
    image = board.generateImage(size, marginSize=0)
    margin = TEXTURE_MARGIN_MM * TEXTURE_PX_PER_MM
    image = cv2.copyMakeBorder(image, margin, margin, margin, margin, cv2.BORDER_CONSTANT, value=255)
    return cv2.GaussianBlur(image, (0, 0), 1.0)  # soften edges before the image is minified


@functools.cache
def _pixel_rays(matrix_bytes: bytes, dist_bytes: bytes) -> np.ndarray:
    """Viewing ray (x, y, 1) of every pixel, lens distortion removed. One per camera."""
    matrix = np.frombuffer(matrix_bytes).reshape(3, 3)
    width, height = SIZE
    grid = np.stack(np.meshgrid(np.arange(width, dtype=np.float32),
                                np.arange(height, dtype=np.float32)), axis=-1)
    rays = cv2.undistortPoints(grid.reshape(-1, 1, 2), matrix, np.frombuffer(dist_bytes)).reshape(-1, 2)
    return np.hstack([rays, np.ones((len(rays), 1), np.float32)]).astype(np.float64)


def render(sheet: np.ndarray, matrix: np.ndarray, dist: np.ndarray, rotation: np.ndarray,
           translation: np.ndarray) -> np.ndarray:
    """Image of the sheet for a camera with `matrix`/`dist`; board pose X_cam = R @ X_board + t."""
    width, height = SIZE
    rays = _pixel_rays(matrix.tobytes(), dist.tobytes())
    # Intersect each pixel ray with the board plane (z = 0 in board coordinates).
    ray_board = rays @ rotation  # rows: R^T @ ray
    origin_board = rotation.T @ translation
    depth = origin_board[2] / ray_board[:, 2]
    points = ray_board * depth[:, None] - origin_board
    map_x = ((points[:, 0] + TEXTURE_MARGIN_MM) * TEXTURE_PX_PER_MM - 0.5).astype(np.float32)
    map_y = ((points[:, 1] + TEXTURE_MARGIN_MM) * TEXTURE_PX_PER_MM - 0.5).astype(np.float32)
    map_x[depth <= 0] = -1
    return cv2.remap(sheet, map_x.reshape(height, width), map_y.reshape(height, width),
                     cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=BACKGROUND)


def pose(board_cfg: dict, centre_mm: tuple[float, float, float],
         tilt_deg: tuple[float, float, float]) -> tuple[np.ndarray, np.ndarray]:
    """Board pose in camera 1 with the board centre at `centre_mm`, rotated by `tilt_deg`."""
    rotation = cv2.Rodrigues(np.radians(tilt_deg))[0]
    half = np.array([board_cfg["squares_x"], board_cfg["squares_y"], 0]) * board_cfg["square_mm_nominal"] / 2
    return rotation, np.asarray(centre_mm, float) - rotation @ half


def poses(board_cfg: dict, count: int) -> list[tuple[np.ndarray, np.ndarray]]:
    """`count` different poses spread over the image, fixed by a seed."""
    rng = np.random.default_rng(7)
    columns, rows = (-190, -60, 70, 200), (-85, 0, 85)
    result = []
    for k in range(count):
        centre = (columns[k % 4] + rng.uniform(-15, 15), rows[(k // 4) % 3] + rng.uniform(-10, 10),
                  rng.uniform(470, 560))
        tilt = (rng.uniform(-25, 25), rng.uniform(-25, 25), rng.uniform(-12, 12))
        result.append(pose(board_cfg, centre, tilt))
    return result


def render_pair(sheet: np.ndarray, rotation: np.ndarray, translation: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    first = render(sheet, K1, D1, rotation, translation)
    second = render(sheet, K2, D2, R_STEREO @ rotation, R_STEREO @ translation + T_STEREO)
    return first, second


def call(module, argv: list[str], **kwargs) -> tuple[int, dict]:
    """Run a tool's `main`; stdout must be exactly one JSON object on one line."""
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        code = module.main([str(arg) for arg in argv], **kwargs)
    text = buffer.getvalue()
    assert text.endswith("\n") and text.count("\n") == 1, f"stdout is not one line: {text!r}"
    result = json.loads(text)
    assert isinstance(result, dict) and result["exit_code"] == code
    return code, result


def write_config(folder: Path, **calibration_changes) -> Path:
    """Copy of the example config with the session root inside `folder`."""
    config = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    config["calibration"]["session_root"] = (folder / "sessions").as_posix()
    config["transfer"]["ssh_key_path"] = "C:/nowhere/test_key"
    config["calibration"].update(calibration_changes)
    path = folder / "config.json"
    path.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    return path


def fill_session(config_path: Path, session_folder: Path, images: list[dict[str, np.ndarray]]) -> None:
    """Store images as session captures (what calib.remote_capture does after the download)."""
    config = json.loads(config_path.read_text(encoding="utf-8"))
    for number, capture in enumerate(images, start=1):
        files = {}
        for cam, image in capture.items():
            files[cam] = session_folder / "images" / cam / f"{number:03d}.jpg"
            files[cam].parent.mkdir(parents=True, exist_ok=True)
            board_mod.write_image(files[cam], image)
        session_mod.add_capture(config, session_folder, files)
