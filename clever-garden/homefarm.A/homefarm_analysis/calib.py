"""Stereo calibration.

The calibration itself is done by the `calib/` package (see `docs/calibration.md`), which
writes calib/<calib_id>.json. This stub is kept for the analysis pipeline's step list; it will
load the current calibration. Every focus or plate change starts a new calibration (`calib_id`).
Needs a model: no.
"""

from pathlib import Path


def calibrate(image_dir: Path, config: dict, out_dir: Path) -> str:
    """Calibrate the stereo pair, write calib/<calib_id>.json and return calib_id."""
    raise NotImplementedError("TODO: ChArUco stereo calibration")
