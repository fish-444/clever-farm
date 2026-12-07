"""Rule-based capture loop (beta, then alpha) on the simulated bridge with dark-disc pots.

Tolerance: located pots within 5 mm of their true bed position (discs lie on the plane z = 0
the detections are projected to; renders with noise).
"""

import json

import calib_synth as synth
import cv2
import numpy as np
import pytest
import rig_synth

from calib import bed_markers as markers_mod
from scan import common
from scan import loop as loop_mod
from scan import pots as pots_mod

POTS = [(120.0, 110.0, 25.0), (260.0, 200.0, 25.0), (390.0, 120.0, 25.0)]
POSITION_MM = 5.0


def _setup(tmp_path, **loop):
    config_path, _ = rig_synth.write_setup(tmp_path)
    config = json.loads(config_path.read_text(encoding="utf-8"))
    config["capture_loop"].update(beta_positions_x_mm=[0, 150, 300], **loop)
    config_path.write_text(json.dumps(config), encoding="utf-8")
    rig = rig_synth.Rig(config_path, pots=POTS)
    stereo = rig_synth.stereo_calib(config["calibration"]["board"])
    markers = markers_mod.settings(config)
    detector = pots_mod.DarkDiscDetector(config["pot_detector"], markers)
    return config, rig, stereo, markers, detector


class Occluded:
    """Camera wrapper: covers one pot with bed grey, except in the view `visible` (cam, x)."""

    def __init__(self, rig, cam: str, pot: tuple, visible: tuple) -> None:
        self.rig, self.cam, self.pot, self.visible = rig, cam, pot, visible
        self.inner = rig.cameras[cam]

    def capture(self):
        image = self.inner.capture()
        if (self.cam, self.rig.driver.position()) == self.visible:
            return image
        rotation, translation = self.rig.sim.camera_pose(self.cam)
        point = np.array([[self.pot[0], self.pot[1], 0.0]])
        uv = cv2.projectPoints(point, cv2.Rodrigues(rotation)[0], translation, self.inner.matrix,
                               self.inner.dist)[0].ravel()
        cv2.circle(image, (int(uv[0]), int(uv[1])), 90, (170, 170, 170), -1)
        return image

    def get_controls(self):
        return self.inner.get_controls()


def test_beta_alone_locates_every_visible_pot_and_parks(tmp_path):
    config, rig, stereo, markers, detector = _setup(tmp_path)
    result = loop_mod.run_loop(config, tmp_path / "scan", rig.driver, rig.cameras, detector, stereo,
                               loop_mod.marker_poses(stereo, markers, None))
    assert result["stop_reason"] == "all_located" and result["steps"] == 3
    assert result["visited_x_mm"] == [0, 150, 300]
    assert rig.driver.position() == rig_synth.PARK_X == result["parked_x_mm"]
    assert len(result["pots"]) == len(POTS) and all(p["located"] and p["estimate"] for p in result["pots"])
    for pot in result["pots"]:
        nearest = min(np.linalg.norm(np.array(pot["xy_mm"]) - p[:2]) for p in POTS)
        assert nearest < POSITION_MM
    log = common.read_csv(tmp_path / "scan" / loop_mod.LOG_FILE)
    assert [r["phase"] for r in log] == ["beta"] * 3 and log[-1]["stop_reason"] == "all_located"
    assert log[-1]["pots_located"] == "3" and log[-1]["pots_missing"] == ""


def test_occluded_pot_makes_alpha_add_positions_up_to_the_limit(tmp_path):
    config, rig, stereo, markers, detector = _setup(tmp_path, alpha_enabled=True, alpha_max_extra_positions=2)
    cameras = {"cam01": Occluded(rig, "cam01", POTS[1], ("cam01", 0.0)),
               "cam02": Occluded(rig, "cam02", POTS[1], ("none", -1))}
    result = loop_mod.run_loop(config, tmp_path / "scan", rig.driver, cameras, detector, stereo,
                               loop_mod.marker_poses(stereo, markers, None))
    assert result["stop_reason"] == "alpha_limit" and result["steps"] == 5
    assert len(result["visited_x_mm"]) == 5 and len(set(result["visited_x_mm"])) == 5
    missing = [p for p in result["pots"] if not p["located"]]
    assert len(missing) == 1 and np.linalg.norm(np.array(missing[0]["xy_mm"]) - POTS[1][:2]) < POSITION_MM
    log = common.read_csv(tmp_path / "scan" / loop_mod.LOG_FILE)
    assert [r["phase"] for r in log] == ["beta"] * 3 + ["alpha"] * 2
    assert rig.driver.position() == rig_synth.PARK_X


def test_alpha_disabled_stops_after_beta(tmp_path):
    config, rig, stereo, markers, detector = _setup(tmp_path)
    cameras = {"cam01": Occluded(rig, "cam01", POTS[1], ("cam01", 0.0)),
               "cam02": Occluded(rig, "cam02", POTS[1], ("none", -1))}
    result = loop_mod.run_loop(config, tmp_path / "scan", rig.driver, cameras, detector, stereo,
                               loop_mod.marker_poses(stereo, markers, None))
    assert result["stop_reason"] == "alpha_disabled" and result["steps"] == 3


def test_loop_parks_even_when_a_capture_fails(tmp_path):
    config, rig, stereo, markers, detector = _setup(tmp_path)
    calls = []

    def broken():
        calls.append(1)
        if len(calls) == 3:
            raise OSError("camera unplugged")
        return rig.cameras["cam02"].__class__.capture(rig.cameras["cam02"])

    rig.cameras["cam02"].capture = broken
    with pytest.raises(OSError):
        loop_mod.run_loop(config, tmp_path / "scan", rig.driver, rig.cameras, detector, stereo,
                          loop_mod.marker_poses(stereo, markers, None))
    assert rig.driver.position() == rig_synth.PARK_X
    log = common.read_csv(tmp_path / "scan" / loop_mod.LOG_FILE)
    assert log[-1]["stop_reason"] == "error"


def test_loop_tool_needs_beta_positions_and_hardware(tmp_path):
    config_path, calib_dir = rig_synth.write_setup(tmp_path)
    code, out = synth.call(loop_mod, ["--config", config_path, "--scan", "l1", "--calib-dir", calib_dir])
    assert code == 4 and out["missing_keys"] == ["capture_loop.beta_positions_x_mm"]
