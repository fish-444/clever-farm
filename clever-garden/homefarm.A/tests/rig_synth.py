"""Simulated bridge rig for the tests: made-up geometry, no hardware, no waiting.

One rail axis (x). cam01 and cam02 hang from the bridge 150 mm apart across the bed (y), so the
stereo baseline runs along bed y (D19). Two marker strips along the long bed edges (D27).
Lengths in mm, bed frame as in docs/frames.md. None of these numbers is a homefarm value.
"""

import json
from pathlib import Path

import calib_synth as synth
import cv2
import numpy as np

from pi.hw.fake import FakeSensor, SimDriver
from pi.hw.sim_rig import LOOKING_DOWN, SimRig, bed_scene

STEREO_ID = "test_stereo_000000"
MARKER_MM = 30.0
STRIP_Y = {"front": 20.0, "back": 280.0}
STRIP_X_START = 25.0
SPACING_MM = 90.0
TRAVEL = 300.0
PARK_X = 0.0
GAP_MM = 150.0  # cam01 -> cam02 along bed +y
ORIGIN = (100.0, 75.0, 450.0)  # cam01 centre at motor x = 0
# injected rail errors at full travel (made up)
SAG_MM, DRIFT_Y_MM, YAW_DEG, ROLL_DEG, BACKLASH_MM, PLAY_MM = 3.0, 1.0, 0.3, 0.1, 0.4, 0.05
BOARD_TOP_LEFT = (130.0, 240.0)  # where a test may lay the ChArUco sheet on the bed
R_STEREO = cv2.Rodrigues(np.radians([0.4, -0.3, 0.5]))[0]
# cam02 centre in cam01 coordinates: bed +y is camera -y when looking straight down
T_STEREO = -R_STEREO @ (LOOKING_DOWN @ np.array([0.0, GAP_MM, 0.0]))


def stereo_calib(board_cfg: dict) -> dict:
    """A stereo result for the synthetic cameras of calib_synth (not solved, written down)."""
    return {
        "calib_id": STEREO_ID,
        "mode": "stereo",
        "board": {**{k: board_cfg[k] for k in ("type", "dictionary", "squares_x", "squares_y")},
                  "square_mm_measured": float(board_cfg["square_mm_nominal"])},
        "image_size": list(synth.SIZE),
        "cameras": {"cam01": {"K": synth.K1.tolist(), "dist": synth.D1.tolist()},
                    "cam02": {"K": synth.K2.tolist(), "dist": synth.D2.tolist()}},
        "stereo": {"R": R_STEREO.tolist(), "T_cm": (T_STEREO / 10).tolist(),
                   "baseline_cm": GAP_MM / 10, "rectification": {"axis": "vertical"}},
        "status": "pass",
    }


def true_marker_positions(config: dict) -> dict[str, list[float]]:
    block = config["bed_markers"]
    return {str(i): [STRIP_X_START + k * SPACING_MM, STRIP_Y[s], 0.0]
            for s in ("front", "back") for k, i in enumerate(block["strips"][s]["ids"])}


def write_setup(folder: Path, measured: bool = True, driver: str | None = "sim",
                travel: float | None = TRAVEL, park: float | None = PARK_X, **scan_changes) -> tuple[Path, Path]:
    """Config (motion, bed markers and the active stereo calibration set) and the calib folder."""
    folder.mkdir(parents=True, exist_ok=True)
    config_path = synth.write_config(folder, current_id=STEREO_ID)
    config = json.loads(config_path.read_text(encoding="utf-8"))
    config["motion"].update(driver=driver, x_travel_mm=travel, park_x_mm=park)
    config["rig"]["camera_gap_spacing_mm"] = GAP_MM
    if measured:
        block = config["bed_markers"]
        block["marker_mm_measured"] = MARKER_MM
        block["spacing_mm_nominal"] = SPACING_MM
        for strip, y_mm in STRIP_Y.items():
            block["strips"][strip].update(y_mm=y_mm, x_start_mm=STRIP_X_START)
    config["scan"]["root"] = (folder / "scans").as_posix()
    config["scan"].update(scan_changes)
    config_path.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    calib_dir = folder / "calib"
    calib_dir.mkdir(exist_ok=True)
    calib = stereo_calib(config["calibration"]["board"])
    (calib_dir / f"{STEREO_ID}.json").write_text(json.dumps(calib), encoding="utf-8")
    return config_path, calib_dir


def scene_for(config: dict, shifts: dict | None = None):
    """The bed as the cameras see it; `shifts` {id: (dx, dy)} moves markers off the printed layout."""
    from calib import bed_markers as markers_mod

    markers = markers_mod.settings(config, measured=False)
    markers["positions_mm"] = true_marker_positions(config)
    for marker_id, (dx, dy) in (shifts or {}).items():
        x, y, z = markers["positions_mm"][str(marker_id)]
        markers["positions_mm"][str(marker_id)] = [x + dx, y + dy, z]
    markers["marker_mm"] = MARKER_MM
    return bed_scene(markers, config["scan"]["bed_mm"])


class Rig:
    """Driver, cameras and sensor of a simulated rig, plus the settle waits it was asked for."""

    def __init__(self, config_path: Path, sag_mm=SAG_MM, drift_y_mm=DRIFT_Y_MM, yaw_deg=YAW_DEG,
                 roll_deg=ROLL_DEG, backlash_mm=BACKLASH_MM, play_mm=PLAY_MM, noise=2.0,
                 board_sheet=None, pots: list[tuple[float, float, float]] = (), marker_shift=None) -> None:
        config = json.loads(config_path.read_text(encoding="utf-8"))
        self.waits: list[float] = []
        self.driver = SimDriver(config["motion"]["x_travel_mm"], config["motion"]["settle_s"],
                                sleep=self.waits.append, sag_mm=sag_mm, drift_y_mm=drift_y_mm,
                                yaw_deg=yaw_deg, roll_deg=roll_deg, backlash_mm=backlash_mm,
                                play_mm=play_mm, seed=3)
        scene = scene_for(config, marker_shift)
        if board_sheet is not None:
            scene.paste(board_sheet, *BOARD_TOP_LEFT, board_sheet.shape[1] / synth.TEXTURE_PX_PER_MM)
        for x_mm, y_mm, radius in pots:
            scene.disc(x_mm, y_mm, radius, 40)
        self.scene = scene
        self.sim = SimRig(self.driver, scene, stereo_calib(config["calibration"]["board"]),
                          list(ORIGIN), noise=noise)
        self.cameras = self.sim.cameras
        self.sensor = FakeSensor(24.5, 61.0)

    def true_centre(self, x_mm: float) -> list[float]:
        """Where cam01 really is at a commanded position, backlash and play left out."""
        return [ORIGIN[0] + x_mm, ORIGIN[1] + self.driver.drift_at(x_mm),
                ORIGIN[2] - self.driver.sag_at(x_mm)]
