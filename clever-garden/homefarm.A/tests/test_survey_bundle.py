"""Marker survey and per-scan bundle adjustment on the simulated bridge (no hardware).

Tolerances (cameras about 450 mm above the bed, renders with noise):
- survey: marker centres within 0.5 mm of the truth after a rigid fit (the survey's frame is
  tied to the printed layout), the marker side within 0.2 mm; a ruler value 5 mm off is flagged
  and a correct one is not;
- bundle adjustment (marker weight 0.1 mm, survey quality): starting poses perturbed by 1 mm and
  0.1 deg are refined to within 0.3 mm and 0.03 deg of the true cam01 pose; a position without
  markers is flagged, not used.
"""

import json

import calib_synth as synth
import cv2
import numpy as np
import pytest
import rig_synth

from calib import survey_markers
from calib.survey_markers import kabsch
from scan import bundle_adjust, common

POSITIONS = [0.0, 75.0, 150.0, 225.0, 300.0]
SHIFT = {2: (3.0, 0.0), 8: (0.0, -2.0)}  # true markers off the printed layout


def _capture(rig, folder, positions, blank_at=None):
    rows = []
    rig.driver.home()
    for pos_idx, x_mm in enumerate(positions):
        rig.driver.move_to(x_mm)
        for cam in sorted(rig.cameras):
            image = rig.cameras[cam].capture()
            if blank_at == x_mm:
                image = np.full_like(image, 170)
            path = folder / "images" / cam / f"{pos_idx:03d}.jpg"
            path.parent.mkdir(parents=True, exist_ok=True)
            cv2.imencode(".jpg", image)[1].tofile(str(path))
            rows.append({"scan_id": folder.name, "pos_idx": pos_idx, "cmd_x_mm": x_mm, "cam_id": cam,
                         "file": path.relative_to(folder).as_posix()})
    common.write_csv(folder / common.MANIFEST_FILE, common.MANIFEST_COLUMNS, rows)
    return rows


def test_survey_recovers_marker_positions_and_flags_a_wrong_ruler_value(tmp_path, board_cfg):
    config_path, calib_dir = rig_synth.write_setup(tmp_path)
    config = json.loads(config_path.read_text(encoding="utf-8"))
    truth = rig_synth.true_marker_positions(config)
    for marker_id, (dx, dy) in SHIFT.items():
        truth[str(marker_id)] = [truth[str(marker_id)][0] + dx, truth[str(marker_id)][1] + dy, 0.0]
    config["bed_markers"]["positions_x_mm"] = {"3": truth["3"][0] + 5.0, "2": truth["2"][0]}
    config_path.write_text(json.dumps(config), encoding="utf-8")
    rig = rig_synth.Rig(config_path, board_sheet=synth.texture(board_cfg), marker_shift=SHIFT,
                        sag_mm=0, drift_y_mm=0, yaw_deg=0, roll_deg=0, backlash_mm=0, play_mm=0)
    _capture(rig, tmp_path / "scans" / "survey1", POSITIONS)

    code, out = synth.call(survey_markers, ["--config", config_path, "--scan", "survey1", "--calib-dir", calib_dir,
                                            "--square-mm", 35, "--confirm"])
    assert code == 0 and out["activated"] and out["ruler_flags"] == ["3"]
    survey = json.loads((calib_dir / f"marker_survey_{out['survey_id']}.json").read_text(encoding="utf-8"))
    ids = sorted(survey["markers"], key=int)
    found = np.array([survey["markers"][m]["xyz_mm"] for m in ids])
    true = np.array([truth[m] for m in ids])
    rotation, shift = kabsch(found, true)
    assert np.max(np.linalg.norm(found @ rotation.T + shift - true, axis=1)) < 0.5
    assert survey["marker_mm"] == pytest.approx(rig_synth.MARKER_MM, abs=0.2)
    assert all(v["sigma_mm"] is not None and v["sigma_mm"] < 1.0 for v in survey["markers"].values())
    assert json.loads(config_path.read_text(encoding="utf-8"))["bed_markers"]["survey_id"] == out["survey_id"]


def test_survey_needs_the_board_scale(tmp_path):
    config_path, calib_dir = rig_synth.write_setup(tmp_path)
    code, out = synth.call(survey_markers, ["--config", config_path, "--scan", "none", "--calib-dir", calib_dir])
    assert code == 4 and out["missing_keys"] == ["calibration.board.square_mm_measured"]


def test_bundle_adjust_refines_perturbed_poses_and_flags_blind_positions(tmp_path):
    # marker weight as from a survey (0.1 mm); with ruler-quality weights (1 mm) the free markers
    # let the fit trade marker spacing for rig height (about 1.2 mm on these renders)
    config_path, calib_dir = rig_synth.write_setup(tmp_path, bundle_adjust={
        "use_features": False, "huber_px": 1.0, "fix_intrinsics": True, "max_iterations": 50,
        "ruler_sigma_mm": 0.1})
    config = json.loads(config_path.read_text(encoding="utf-8"))
    rig = rig_synth.Rig(config_path)
    folder = tmp_path / "scans" / "ba1"
    positions = [0.0, 100.0, 200.0, 300.0, 250.0]
    truth = {}
    rig.driver.home()
    rows = _capture(rig, folder, positions, blank_at=250.0)
    rng = np.random.default_rng(5)
    stereo = rig_synth.stereo_calib(config["calibration"]["board"])
    images = []
    rig.driver.home()
    for pos_idx, x_mm in enumerate(positions):
        rig.driver.move_to(x_mm)
        truth[pos_idx] = rig.sim.camera_pose("cam01")
        for cam in ("cam01", "cam02"):
            rotation, translation = rig.sim.camera_pose(cam)
            turn = cv2.Rodrigues(np.radians(0.1) * rng.normal(size=3) / np.sqrt(3))[0]
            start_r = turn @ rotation
            start_t = start_r @ -(-rotation.T @ translation + rng.normal(size=3) / np.sqrt(3))
            row = next(r for r in rows if r["pos_idx"] == pos_idx and r["cam_id"] == cam)
            images.append({"file": row["file"], "cam_id": cam, "pos_idx": pos_idx, "cmd_x_mm": x_mm,
                           "pose_source": "rail_model", "R": start_r.tolist(), "t_mm": start_t.tolist(),
                           "rail_start": {"R": start_r.tolist(), "t_mm": start_t.tolist()}})
    (folder / common.POSES_FILE).write_text(json.dumps({"scan_id": "ba1", "images": images,
                                                        "stereo_calib_id": stereo["calib_id"]}), encoding="utf-8")
    code, out = synth.call(bundle_adjust, ["--config", config_path, "--scan", "ba1", "--calib-dir", calib_dir])
    assert code == 0 and out["flagged_positions"] == [4] and not out["alert"]
    assert out["marker_reproj_median_px"] < 0.5
    refined = json.loads((folder / common.POSES_FILE).read_text(encoding="utf-8"))["images"]
    for image in refined:
        if image["pos_idx"] == 4:
            assert image["ba_excluded"] and image["pose_source"] == "rail_model"
            continue
        assert image["pose_source"] == "ba"
        if image["cam_id"] == "cam01":
            rotation, translation = truth[image["pos_idx"]]
            centre = -rotation.T @ translation
            assert np.linalg.norm(np.array(image["centre_mm"]) - centre) < 0.3
            turn = cv2.Rodrigues(np.asarray(image["R"]) @ rotation.T)[0]
            assert np.degrees(np.linalg.norm(turn)) < 0.03
    plane = out["marker_plane"]
    assert plane["normal"] == pytest.approx([0, 0, 1], abs=1e-3) and abs(plane["d"]) < 0.5
    assert set(out["moved_from_rail"]) == {"0", "1", "2", "3"}  # JSON keys
    assert (folder / bundle_adjust.INITIAL_FILE).is_file()


def test_bundle_adjust_refuses_natural_features_for_now(tmp_path):
    config_path, calib_dir = rig_synth.write_setup(tmp_path, bundle_adjust={"use_features": True, "huber_px": 1.0,
                                                                             "fix_intrinsics": True,
                                                                             "max_iterations": 5, "ruler_sigma_mm": 1})
    folder = tmp_path / "scans" / "ba2"
    folder.mkdir(parents=True)
    (folder / common.POSES_FILE).write_text(json.dumps({"images": []}), encoding="utf-8")
    code, out = synth.call(bundle_adjust, ["--config", config_path, "--scan", "ba2", "--calib-dir", calib_dir])
    assert code == 4 and "use_features" in out["error"]
