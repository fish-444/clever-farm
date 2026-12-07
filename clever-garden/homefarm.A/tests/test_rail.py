"""Rail calibration on the simulated one-axis bridge (made-up sag, drift, yaw, roll, backlash).

Tolerances (cam01 about 450 mm above the markers, renders with noise): the fitted model must
give the true bridge position at every rail position within 1.0 mm in x, y and height, and
the height error may vary along the rail by at most 0.3 mm (the renders give a common height
bias of about 0.5 mm, from marker corner detection); the fitted height range must match the injected sag within 0.5 mm; the
fitted yaw range must match the injected yaw within 0.05 degrees; the measured backlash
(difference between the two approach directions) must match the injected one within 0.15 mm.
"""

import csv
import json
from pathlib import Path

import calib_synth as synth
import numpy as np
import pytest
import rig_synth

from calib import activate, new_session, rail_capture, rail_model, solve, status, verify
from calib.rail_solve import pair_error_table

XY_MM, Z_MM, Z_SPREAD_MM, YAW_DEG, BACKLASH_MM = 1.0, 0.5, 0.3, 0.05, 0.15


@pytest.fixture(scope="module")
def rail_run(tmp_path_factory, board_cfg):
    """One rail session: captured, solved; shared by the tests below (rendering takes seconds)."""
    folder = tmp_path_factory.mktemp("rail")
    config_path, calib_dir = rig_synth.write_setup(folder)
    config = json.loads(config_path.read_text(encoding="utf-8"))
    config["rail_calibration"]["step_mm"] = 75
    config["rail_calibration"]["shots_per_position"] = 2
    config_path.write_text(json.dumps(config, indent=2), encoding="utf-8")
    rig = rig_synth.Rig(config_path, board_sheet=synth.texture(board_cfg))
    _, created = synth.call(new_session, ["--config", config_path, "--mode", "rail"])
    session_id = created["session_id"]
    capture = synth.call(rail_capture, ["--config", config_path, "--session", session_id,
                                        "--calib-dir", calib_dir], driver=rig.driver, cameras=rig.cameras)
    solved = synth.call(solve, ["--config", config_path, "--session", session_id, "--mode", "rail",
                                "--calib-dir", calib_dir])
    return {"config": config_path, "calib_dir": calib_dir, "rig": rig, "session": session_id,
            "folder": Path(created["folder"]), "capture": capture, "solved": solved}


def test_capture_visits_both_directions_settles_and_parks(rail_run):
    code, out = rail_run["capture"]
    assert code == 0 and out["positions"] == 5 and out["visits"] == 10 and out["shots"] == 20
    rig = rail_run["rig"]
    assert rig.waits == [1.5] * (1 + 2 * 10 + 1)  # home, approach + target per visit, park
    assert rig.driver.position() == rig_synth.PARK_X and out["parked_x_mm"] == rig_synth.PARK_X
    code, progress = synth.call(status, ["--config", rail_run["config"], "--session", rail_run["session"]])
    assert code == 0 and progress["done"] and progress["needed"] == 20


def test_rail_fit_recovers_sag_drift_yaw_and_backlash(rail_run):
    code, out = rail_run["solved"]
    assert code == 0 and out["status"] == "reported" and out["positions_without_pose"] == []
    result = json.loads((rail_run["folder"] / "result.json").read_text(encoding="utf-8"))
    assert result["mode"] == "rail" and result["gates"] == {} and result["stereo_calib_id"] == rig_synth.STEREO_ID
    rig = rail_run["rig"]
    errors = np.array([rail_model.predict(result, row["cmd_x_mm"])[0] - rig.true_centre(row["cmd_x_mm"])
                       for row in result["positions"]])
    assert np.all(np.abs(errors) < XY_MM) and np.ptp(errors[:, 2]) < Z_SPREAD_MM
    assert out["height_range_mm"] == pytest.approx(rig_synth.SAG_MM, abs=Z_MM)
    assert out["y_drift_range_mm"] == pytest.approx(rig_synth.DRIFT_Y_MM, abs=0.3)
    assert out["yaw_range_deg"] == pytest.approx(rig_synth.YAW_DEG, abs=YAW_DEG)
    assert out["backlash_x_mm"] == pytest.approx(rig_synth.BACKLASH_MM, abs=BACKLASH_MM)
    assert out["max_height_dev_pos_idx"] == 4  # the far end sags most
    assert out["scale"] == pytest.approx(1, abs=0.01)
    assert out["board_shots"] > 0  # the board lay in view: used as the pose source there
    assert [r["spacing_mm"] for r in out["pair_error"]] == [20, 30, 45, 50, 75, 100, 125, 150]  # 20, 45 added 2026-11-21


def test_report_has_one_row_per_position_and_no_gate(rail_run):
    with (rail_run["folder"] / "rail_report.csv").open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert [int(r["pos_idx"]) for r in rows] == list(range(5))
    assert {"cmd_x_mm", "meas_z_mm", "z_dev_mm", "y_drift_mm", "roll_deg", "pitch_deg", "yaw_deg",
            "repeat_std_mm", "dir_diff_x_mm", "resid_mm", "pose_source"} <= set(rows[0])
    assert {r["pose_source"] for r in rows} <= {"board", "markers", "board+markers"}
    _, out = rail_run["solved"]
    assert "none" in out["gate"] and out["worst_pos_idx"] in range(5)


def test_verify_and_activate_a_rail_result(rail_run):
    argv = ["--config", rail_run["config"], "--session", rail_run["session"]]
    code, checked = synth.call(verify, argv)
    assert code == 0 and checked["gate"] == "none" and checked["leave_one_out_max_mm"] < 5
    code, done = synth.call(activate, [*argv, "--calib-dir", rail_run["calib_dir"], "--confirm"])
    assert code == 0 and done["config_key"] == "calibration.rail_current_id"
    assert (rail_run["calib_dir"] / f"{done['calib_id']}_rail_report.csv").is_file()
    config = json.loads(rail_run["config"].read_text(encoding="utf-8"))
    assert config["calibration"]["rail_current_id"] == done["calib_id"]
    assert config["calibration"]["current_id"] == rig_synth.STEREO_ID  # stereo stays active


def test_fit_on_exact_poses_is_exact():
    xs = np.array([0, 50, 100, 150, 200], float)
    sag = 4.0 * (xs / 200) ** 2
    measured = np.column_stack([100 + xs * 1.01, 80 + 0.005 * xs, 400 - sag])
    model = rail_model.fit_line(xs, measured)
    model["rig_rotation"] = np.eye(3).tolist()
    residuals = measured - rail_model.line_predict(model, xs)
    rail = {"model": model, "residual_table": rail_model.table_1d(xs, residuals),
            "rotation_table": rail_model.table_1d(xs, np.zeros((5, 3)))}
    assert model["scale"] == pytest.approx(1.01, abs=1e-3)  # the sag adds a little slope in z
    for x, truth in zip(xs, measured):
        assert rail_model.predict(rail, x)[0] == pytest.approx(truth, abs=1e-9)
    middle = rail_model.predict(rail, 25)[0][2]  # linear between 0 and 50
    assert middle == pytest.approx(400 - 4.0 * (50 / 200) ** 2 / 2, abs=1e-9)
    assert rail_model.to_motor(rail, 100 + 75 * 1.01) == pytest.approx(75)


def test_pair_error_shrinks_with_spacing():
    rows = pair_error_table([30, 150], focal_px=1050, height_mm=400, sigma_x_mm=0.1, sigma_rot_deg=0.02)
    assert rows[0]["disparity_err_px"] == rows[1]["disparity_err_px"]
    assert rows[0]["depth_err_cm"] == pytest.approx(rows[1]["depth_err_cm"] * 5, rel=1e-2)


def test_rail_capture_refuses_null_values_and_undecided_hardware(tmp_path):
    config_path, calib_dir = rig_synth.write_setup(tmp_path, measured=False, driver=None, travel=None)
    _, created = synth.call(new_session, ["--config", config_path, "--mode", "rail"])
    argv = ["--config", config_path, "--session", created["session_id"], "--calib-dir", calib_dir]
    code, out = synth.call(rail_capture, argv)
    assert code == 4 and "bed_markers.marker_mm_measured" in out["error"]
    assert "bed_markers.strips.front.y_mm" in out["missing_keys"]

    config_path, calib_dir = rig_synth.write_setup(tmp_path / "b", driver=None, travel=None, park=None)
    _, created = synth.call(new_session, ["--config", config_path, "--mode", "rail"])
    argv = ["--config", config_path, "--session", created["session_id"], "--calib-dir", calib_dir]
    code, out = synth.call(rail_capture, argv)
    assert code == 4 and out["missing_keys"] == ["motion.park_x_mm"]

    config = json.loads(config_path.read_text(encoding="utf-8"))
    config["motion"].update(driver="dc_timed", x_travel_mm=100, park_x_mm=0)  # was "stepper" (removed)
    config_path.write_text(json.dumps(config), encoding="utf-8")
    code, out = synth.call(rail_capture, argv)
    assert code == 4 and "motion.home_end" in out["error"] and "motion.dc.home_drive_s" in out["error"]


def test_rail_needs_an_active_stereo_calibration(tmp_path):
    config_path, calib_dir = rig_synth.write_setup(tmp_path)
    config = json.loads(config_path.read_text(encoding="utf-8"))
    config["calibration"]["current_id"] = None
    config_path.write_text(json.dumps(config), encoding="utf-8")
    _, created = synth.call(new_session, ["--config", config_path, "--mode", "rail"])
    code, out = synth.call(rail_capture, ["--config", config_path, "--session", created["session_id"],
                                          "--calib-dir", calib_dir, "--home-only"])
    assert code == 4 and out["missing_keys"] == ["calibration.current_id"]
