import json
from pathlib import Path

import calib_synth as synth
import numpy as np
import pytest

from calib import activate, new_session, solve, verify
from calib.solve import _drop_outliers, holdout_indexes

SQUARE_MM = 35.0  # the synthetic sheet is rendered at the nominal size


def _session(config_path, mode, images, square_mm=SQUARE_MM) -> tuple[str, Path]:
    argv = ["--config", config_path, "--mode", mode, "--mount-state", "mounted" if mode == "stereo" else "unmounted"]
    if square_mm is not None:
        argv += ["--square-mm", square_mm]
    _, result = synth.call(new_session, argv)
    folder = Path(result["folder"])
    synth.fill_session(config_path, folder, images)
    return result["session_id"], folder


def _intrinsics_images(pairs, count=None):
    return [{"cam01": first} for first, _ in pairs[:count]]


def _stereo_images(pairs):
    return [{"cam01": first, "cam02": second} for first, second in pairs]


def test_intrinsics_recovers_focal_length_and_passes_gates(config_path, pairs):
    session_id, folder = _session(config_path, "intrinsics", _intrinsics_images(pairs))
    code, out = synth.call(solve, ["--config", config_path, "--session", session_id,
                                   "--mode", "intrinsics", "--cam", "cam01"])
    assert code == 0 and out["status"] == "pass" and all(g["pass"] for g in out["gates"].values())
    assert out["gates_validated"] is False

    result = json.loads((folder / "result.json").read_text(encoding="utf-8"))
    cam = result["cameras"]["cam01"]
    matrix = np.array(cam["K"])
    assert matrix[0, 0] == pytest.approx(synth.K1[0, 0], rel=0.02)
    assert matrix[1, 1] == pytest.approx(synth.K1[1, 1], rel=0.02)
    true_h_fov = np.degrees(2 * np.arctan(synth.SIZE[0] / (2 * synth.K1[0, 0])))
    assert cam["fov_deg"]["horizontal"] == pytest.approx(true_h_fov, rel=0.02)
    assert cam["fov_deg"]["label"] == "measured"
    assert set(cam) >= {"device_path", "K", "dist", "rms_px", "views_used", "views_dropped", "coverage_cells"}
    assert result["calib_id"].startswith(session_id + "_") and len(result["calib_id"]) == len(session_id) + 7
    assert result["mode"] == "intrinsics" and result["image_size"] == list(synth.SIZE)
    assert result["board"]["square_mm_measured"] == SQUARE_MM and len(result["config_hash"]) == 64
    assert "stereo" not in result


def test_second_camera_is_added_to_the_same_result(config_path, pairs):
    images = [{"cam01": first} for first, _ in pairs[:16]] + [{"cam02": second} for _, second in pairs[:16]]
    session_id, folder = _session(config_path, "intrinsics", images)
    base = ["--config", config_path, "--session", session_id, "--mode", "intrinsics", "--cam"]
    synth.call(solve, base + ["cam01"])
    synth.call(solve, base + ["cam02"])
    result = json.loads((folder / "result.json").read_text(encoding="utf-8"))
    assert sorted(result["cameras"]) == ["cam01", "cam02"]
    assert {name.split(".")[0] for name in result["gates"]} == {"cam01", "cam02"}
    assert np.array(result["cameras"]["cam02"]["K"])[0, 0] == pytest.approx(synth.K2[0, 0], rel=0.02)


def test_too_few_views_fails_the_gate_and_cannot_be_activated(config_path, pairs, tmp_path):
    session_id, _ = _session(config_path, "intrinsics", _intrinsics_images(pairs, count=6))
    code, out = synth.call(solve, ["--config", config_path, "--session", session_id,
                                   "--mode", "intrinsics", "--cam", "cam01"])
    assert code == 1 and out["status"] == "fail"
    assert out["gates"]["cam01.min_views"] == {"limit": 15, "value": 6, "pass": False}

    code, out = synth.call(activate, ["--config", config_path, "--session", session_id, "--confirm",
                                      "--calib-dir", tmp_path / "calib"])
    assert code == 1 and "cam01.min_views" in out["failed_gates"]
    assert not (tmp_path / "calib").exists()
    assert json.loads(config_path.read_text(encoding="utf-8"))["calibration"]["current_id"] is None


def test_solve_refuses_without_measured_square(config_path, pairs):
    session_id, folder = _session(config_path, "intrinsics", _intrinsics_images(pairs, count=3),
                                  square_mm=None)
    code, out = synth.call(solve, ["--config", config_path, "--session", session_id,
                                   "--mode", "intrinsics", "--cam", "cam01"])
    assert code == 4 and "square_mm_measured" in out["error"]
    assert not (folder / "result.json").exists()


def test_solve_refuses_wrong_mode(config_path):
    _, result = synth.call(new_session, ["--config", config_path, "--mode", "intrinsics", "--square-mm", 35])
    code, _ = synth.call(solve, ["--config", config_path, "--session", result["session_id"],
                                 "--mode", "stereo"])
    assert code == 4


def test_stereo_recovers_baseline_and_verify_passes(config_path, pairs, tmp_path):
    session_id, folder = _session(config_path, "stereo", _stereo_images(pairs))
    code, out = synth.call(solve, ["--config", config_path, "--session", session_id, "--mode", "stereo"])
    assert code == 0 and out["status"] == "pass"
    assert out["stereo"]["baseline_cm"] == pytest.approx(synth.BASELINE_MM / 10, rel=0.02)

    result = json.loads((folder / "result.json").read_text(encoding="utf-8"))
    stereo = result["stereo"]
    assert set(stereo) >= {"R", "T_cm", "baseline_cm", "rms_px", "pairs_used", "epipolar_mean_px",
                           "epipolar_max_px", "rectification"}
    assert set(stereo["rectification"]) >= {"R1", "R2", "P1", "P2", "Q", "roi1", "roi2"}
    assert stereo["T_cm"][0] == pytest.approx(synth.T_STEREO[0] / 10, rel=0.02)
    assert stereo["pairs_held_out"] and not set(stereo["pairs_held_out"]) & set(stereo["pairs_dropped"])
    assert stereo["pairs_used"] + len(stereo["pairs_held_out"]) + len(stereo["pairs_dropped"]) == len(pairs)

    code, checked = synth.call(verify, ["--config", config_path, "--session", session_id])
    limit = json.loads(config_path.read_text(encoding="utf-8"))["calibration"]["gates"]["stereo"]["max_epipolar_px"]
    assert code == 0 and checked["gate"]["pass"] and checked["epipolar_mean_px"] < limit
    assert checked["epipolar_mean_px"] == stereo["epipolar_mean_px"]
    assert checked["epipolar_max_px"] >= checked["epipolar_mean_px"]
    assert Path(checked["preview_file"]).stat().st_size > 0

    # activation: refused without --confirm, then written
    argv = ["--config", config_path, "--session", session_id, "--calib-dir", tmp_path / "calib"]
    code, refused = synth.call(activate, argv)
    assert code == 4 and "--confirm" in refused["error"] and not (tmp_path / "calib").exists()
    (tmp_path / "calib").mkdir()
    code, done = synth.call(activate, argv + ["--confirm"])
    assert code == 0 and done["calib_id"] == result["calib_id"]
    stored = json.loads((tmp_path / "calib" / f"{done['calib_id']}.json").read_text(encoding="utf-8"))
    assert stored == result
    assert json.loads(config_path.read_text(encoding="utf-8"))["calibration"]["current_id"] == done["calib_id"]


def test_verify_needs_a_stereo_result(config_path):
    _, result = synth.call(new_session, ["--config", config_path, "--mode", "stereo", "--square-mm", 35, "--mount-state", "mounted"])
    code, _ = synth.call(verify, ["--config", config_path, "--session", result["session_id"]])
    assert code == 4


def test_outliers_above_factor_times_median_are_dropped():
    kept, dropped = _drop_outliers([1, 2, 3, 4], np.array([0.10, 0.12, 0.11, 0.40]), 2)
    assert kept == [1, 2, 3] and dropped == [4]


def test_holdout_is_fixed_and_follows_the_ratio():
    indexes = list(range(1, 26))
    held = holdout_indexes(indexes, 0.2)
    assert held == [5, 10, 15, 20, 25] and held == holdout_indexes(indexes, 0.2)
