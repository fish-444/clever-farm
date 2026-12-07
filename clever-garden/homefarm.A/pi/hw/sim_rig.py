"""Simulated bridge rig: fake camera frames of the bed for a `SimDriver` position.

Purpose: let the rail calibration and the scan run with no hardware (tests, dry runs).
The scene is a flat picture lying in the bed plane (z = 0): the bed markers, plus anything a
test pastes on. Lengths in mm, bed frame as in `docs/frames.md`.
All poses here are made-up test inputs, not homefarm measurements.
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from pi.hw.base import Camera
from pi.hw.fake import SimDriver

LOOKING_DOWN = np.diag([1.0, -1.0, -1.0])  # bed -> camera: image x along bed x, camera z down
PAPER, BED_GREY, OUTSIDE_GREY = 255, 170, 110
QUIET_ZONE = 0.25  # white border around a marker, as a share of its side
MM_PER_CM = 10


@dataclass
class SimScene:
    """Picture of the bed plane seen from above: column along +x, row along -y."""

    texture: np.ndarray
    px_per_mm: float
    left_mm: float  # bed x of the left edge
    top_mm: float  # bed y of the top edge

    def paste(self, image: np.ndarray, left_mm: float, top_mm: float, width_mm: float) -> None:
        """Lay a grey picture on the bed: its top-left corner at bed (left_mm, top_mm)."""
        width = round(width_mm * self.px_per_mm)
        height = round(width * image.shape[0] / image.shape[1])
        col = round((left_mm - self.left_mm) * self.px_per_mm)
        row = round((self.top_mm - top_mm) * self.px_per_mm)
        self.texture[row:row + height, col:col + width] = cv2.resize(
            image, (width, height), interpolation=cv2.INTER_AREA)

    def disc(self, x_mm: float, y_mm: float, radius_mm: float, grey: int) -> None:
        """A filled round blob (a pot seen from above) centred at bed (x_mm, y_mm)."""
        centre = (round((x_mm - self.left_mm) * self.px_per_mm), round((self.top_mm - y_mm) * self.px_per_mm))
        cv2.circle(self.texture, centre, round(radius_mm * self.px_per_mm), int(grey), -1, cv2.LINE_AA)


def render_plane(scene: SimScene, matrix: np.ndarray, dist: np.ndarray, rotation: np.ndarray,
                 translation: np.ndarray, size: tuple[int, int], rays: np.ndarray | None = None,
                 noise: float = 0.0, rng: np.random.Generator | None = None) -> np.ndarray:
    """BGR image of the flat scene (z = 0) for a camera with pose X_cam = R @ X_bed + t."""
    width, height = size
    if rays is None:
        rays = pixel_rays(matrix, dist, size)
    ray_bed = rays @ rotation  # rows: R^T @ ray
    centre = -rotation.T @ translation
    depth = -centre[2] / ray_bed[:, 2]
    points = centre + ray_bed * depth[:, None]
    map_x = ((points[:, 0] - scene.left_mm) * scene.px_per_mm - 0.5).astype(np.float32)
    map_y = ((scene.top_mm - points[:, 1]) * scene.px_per_mm - 0.5).astype(np.float32)
    map_x[depth <= 0] = -1
    texture = cv2.GaussianBlur(scene.texture, (0, 0), 1.0)
    image = cv2.remap(texture, map_x.reshape(height, width), map_y.reshape(height, width),
                      cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=OUTSIDE_GREY)
    if noise:
        noisy = image + (rng or np.random.default_rng(0)).normal(0, noise, image.shape)
        image = np.clip(noisy, 0, 255).astype(np.uint8)
    return cv2.cvtColor(image, cv2.COLOR_GRAY2BGR)


def pixel_rays(matrix: np.ndarray, dist: np.ndarray, size: tuple[int, int]) -> np.ndarray:
    """Viewing ray (x, y, 1) of every pixel, lens distortion removed."""
    width, height = size
    grid = np.stack(np.meshgrid(np.arange(width, dtype=np.float32),
                                np.arange(height, dtype=np.float32)), axis=-1)
    rays = cv2.undistortPoints(grid.reshape(-1, 1, 2), np.asarray(matrix, float),
                               np.asarray(dist, float)).reshape(-1, 2)
    return np.hstack([rays, np.ones((len(rays), 1))]).astype(np.float64)


def bed_scene(markers: dict, bed_mm: list[float], px_per_mm: float = 4.0,
              margin_mm: float = 80.0) -> SimScene:
    """The bed with its markers. `markers`: `calib.bed_markers.settings` (positions set).

    The markers are drawn where `positions_mm` puts them (the scene is flat, z is ignored).
    """
    width = round((bed_mm[0] + 2 * margin_mm) * px_per_mm)
    height = round((bed_mm[1] + 2 * margin_mm) * px_per_mm)
    scene = SimScene(np.full((height, width), BED_GREY, np.uint8), px_per_mm,
                     -margin_mm, bed_mm[1] + margin_mm)
    dictionary = cv2.aruco.getPredefinedDictionary(getattr(cv2.aruco, markers["dictionary"]))
    side = float(markers["marker_mm"])
    side_px = round(side * px_per_mm)
    border = round(side * QUIET_ZONE * px_per_mm)
    outer = (side_px + 2 * border) / px_per_mm
    for marker_id in markers["ids"]:
        x_mm, y_mm = markers["positions_mm"][str(marker_id)][:2]
        image = cv2.aruco.generateImageMarker(dictionary, marker_id, side_px)
        image = cv2.copyMakeBorder(image, border, border, border, border, cv2.BORDER_CONSTANT,
                                   value=PAPER)
        scene.paste(image, x_mm - outer / 2, y_mm + outer / 2, outer)
    return scene


class SimCamera(Camera):
    """One camera of the simulated rig; renders the scene from where the carriage really is."""

    def __init__(self, rig: SimRig, cam_id: str, noise: float = 0.0, seed: int = 0) -> None:
        self.rig = rig
        self.cam_id = cam_id
        entry = rig.calib["cameras"][cam_id]
        self.matrix = np.asarray(entry["K"], float)
        self.dist = np.asarray(entry["dist"], float)
        self.size = tuple(rig.calib["image_size"])
        self.noise = noise
        self._rng = np.random.default_rng(seed)
        self._rays: np.ndarray | None = None
        self.controls = {"auto_exposure": True, "exposure": 156.0,
                         "auto_white_balance": True, "white_balance": 4600.0, "gain": 0.0,
                         "width": self.size[0], "height": self.size[1], "fourcc": "MJPG",
                         "auto_focus": False}
        self.control_log: list[dict] = []

    def capture(self) -> np.ndarray:
        if self._rays is None:
            self._rays = pixel_rays(self.matrix, self.dist, self.size)
        rotation, translation = self.rig.camera_pose(self.cam_id)  # X_cam = R @ X_bed + t
        return render_plane(self.rig.scene, self.matrix, self.dist, rotation, translation, self.size,
                            self._rays, self.noise, self._rng)

    def get_controls(self) -> dict:
        return dict(self.controls)

    def set_controls(self, values: dict) -> None:
        self.controls.update(values)
        self.control_log.append(dict(values))


class SimRig:
    """Driver + scene + the two cameras of a stereo calibration (`calib`: a stereo result).

    `origin_mm`: bed position of the cam01 optical centre at motor x = 0.
    `axes`: 3x3, motor axes (rail x, then two axes across it) written in the bed frame;
    default: aligned with the bed. The driver's injected offset is in these axes.
    `rig_rotation`: bed -> cam01 rotation at x = 0; default: looking straight down. The driver's
    injected bridge rotation turns the whole rig about the cam01 centre.
    """

    def __init__(self, driver: SimDriver, scene: SimScene, calib: dict, origin_mm: list[float],
                 axes: np.ndarray | None = None, rig_rotation: np.ndarray | None = None,
                 noise: float = 0.0) -> None:
        self.driver = driver
        self.scene = scene
        self.calib = calib
        self.origin = np.asarray(origin_mm, float)
        self.axes = np.eye(3) if axes is None else np.asarray(axes, float)
        self.rig_rotation = LOOKING_DOWN if rig_rotation is None else np.asarray(rig_rotation, float)
        self.cameras = {cam: SimCamera(self, cam, noise, seed)
                        for seed, cam in enumerate(sorted(calib["cameras"]))}

    def rig_centre(self) -> np.ndarray:
        """True bed position of the cam01 optical centre now."""
        x_mm = self.driver.position()
        return self.origin + self.axes @ (np.array([x_mm, 0.0, 0.0]) + self.driver.true_offset())

    def rig_rotation_now(self) -> np.ndarray:
        """True bed -> cam01 rotation now."""
        return self.rig_rotation @ self.driver.true_rotation().T

    def camera_pose(self, cam_id: str) -> tuple[np.ndarray, np.ndarray]:
        rotation = self.rig_rotation_now()
        translation = -rotation @ self.rig_centre()
        if cam_id != min(self.calib["cameras"]):
            stereo_r = np.asarray(self.calib["stereo"]["R"], float)
            stereo_t = np.asarray(self.calib["stereo"]["T_cm"], float) * MM_PER_CM
            rotation, translation = stereo_r @ rotation, stereo_r @ translation + stereo_t
        return rotation, translation
