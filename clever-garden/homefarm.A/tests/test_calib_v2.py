"""Calibration procedure v2 (11-20 addendum): settings lock, intrinsics checks, stereo still check,
recalibration status. Synthetic images, fake Pi, no hardware.

Tolerances: intrinsics focal length within 1 % of the synthetic camera and k1 within 0.02;
the held-out RMS is below the starting accept value 0.8 px.
"""

import json
from datetime import timedelta
from pathlib import Path
from typing import ClassVar

import calib_synth as synth
import cv2
import numpy as np
import pytest
import test_calib_remote as remote_test

from calib import activate, check_lock, new_session, report_event, solve, status, verify
from calib import lock as lock_mod
from calib import session as session_mod


def _intrinsics(config_path, tmp_path, pairs, count=24, mount="unmounted"):
    _, created = synth.call(new_session, ["--config", config_path, "--mode", "intrinsics", "--square-mm", 35,
                                          "--mount-state", mount])
    folder = Path(created["folder"])
    synth.fill_session(config_path, folder, [{"cam01": a, "cam02": b} for a, b in pairs[:count]])
    return created["session_id"], folder


def _solved_intrinsics(config_path, tmp_path, pairs):
    session_id, folder = _intrinsics(config_path, tmp_path, pairs)
    base = ["--config", config_path, "--session", session_id, "--mode", "intrinsics", "--cam"]
    synth.call(solve, [*base, "cam01"])
    code, out = synth.call(solve, [*base, "cam02"])
    return code, out, session_id, folder


def test_intrinsics_report_held_out_rms_model_choice_and_coverage(tmp_path, pairs):
    config_path = synth.write_config(tmp_path)
    code, out, _, folder = _solved_intrinsics(config_path, tmp_path, pairs)
    assert code == 0 and out["status"] == "pass" and out["mount_state"] == "unmounted"
    cam = out["cameras"]["cam01"]
    assert cam["rms_heldout_px"] < 0.8 and cam["dist_model"] in ("k5", "rational") and cam["good"]
    assert Path(cam["heatmap"]).is_file() and cam["tilt_deg"]["max"] > 10 and cam["distance_mm"]["min"] > 400
    result = json.loads((folder / "result.json").read_text(encoding="utf-8"))
    entry = result["cameras"]["cam01"]
    assert len(entry["views_held_out"]) == round(24 * 0.2) and entry["coverage_report"]["grid"] == [4, 4]
    assert np.array(entry["K"])[0, 0] == pytest.approx(synth.K1[0, 0], rel=0.01)
    assert entry["dist"][0] == pytest.approx(synth.D1[0], abs=0.02)
    assert [r["radius_to"] for r in entry["residual_by_radius"]] == [0.25, 0.5, 0.75, 1.0]
    assert result["geometry"]["cam01"] == {"width": 1280, "height": 720, "fourcc": "MJPG", "focus": "fixed"}
    assert set(result["gates"]) >= {"cam01.max_heldout_rms_px", "cam02.max_heldout_rms_px"}


def test_coverage_report_flags_an_empty_cell(tmp_path, pairs):
    config_path = synth.write_config(tmp_path)
    # only the first poses, which keep to the left part of the image
    session_id, folder = _intrinsics(config_path, tmp_path, [pairs[k] for k in (0, 4, 8, 12, 16, 20)])
    synth.call(solve, ["--config", config_path, "--session", session_id, "--mode", "intrinsics", "--cam", "cam01"])
    result = json.loads((folder / "result.json").read_text(encoding="utf-8"))
    report = result["cameras"]["cam01"]["coverage_report"]
    assert report["empty_cells"] and all(
        report["corners_per_cell"][r][c] == 0 for c, r in report["empty_cells"])


@pytest.fixture
def ticking_clock(monkeypatch):
    """Session ids have minute resolution: give every new session its own minute."""
    import itertools

    import calib.new_session as module

    minutes = itertools.count()

    class Clock(module.datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 11, 20, 10, 0) + timedelta(minutes=next(minutes))

    monkeypatch.setattr(module, "datetime", Clock)


def test_verify_after_mounting_marks_a_changed_focus_stale(tmp_path, pairs, ticking_clock):
    config_path = synth.write_config(tmp_path)
    calib_dir = tmp_path / "calib"
    calib_dir.mkdir()
    _, _, session_id, _ = _solved_intrinsics(config_path, tmp_path, pairs)
    code, done = synth.call(activate, ["--config", config_path, "--session", session_id, "--confirm",
                                       "--calib-dir", calib_dir])
    assert code == 0 and done["config_key"] == "calibration.intrinsics_current_id"
    synth.call(report_event, ["--config", config_path, "--event", "mounted", "--calib-dir", calib_dir])
    _, report = synth.call(status, ["--config", config_path, "--calib-dir", calib_dir])
    assert report["stages"]["intrinsics"]["status"] == "stale"  # mounted, not verified yet

    # five views with the true camera: holds
    check_id, _ = _intrinsics(config_path, tmp_path, pairs[:5], count=5, mount="mounted")
    code, out = synth.call(verify, ["--config", config_path, "--session", check_id, "--calib-dir", calib_dir])
    assert code == 0 and out["stale"] == []
    _, report = synth.call(status, ["--config", config_path, "--calib-dir", calib_dir])
    assert report["stages"]["intrinsics"]["status"] == "ok"

    # the stored focal length 2 % off (as if mounting turned the lens): stale
    stored = calib_dir / f"{done['calib_id']}.json"
    calib = json.loads(stored.read_text(encoding="utf-8"))
    for cam in calib["cameras"].values():
        cam["K"][0][0] *= 1.02
        cam["K"][1][1] *= 1.02
    stored.write_text(json.dumps(calib), encoding="utf-8")
    code, out = synth.call(verify, ["--config", config_path, "--session", check_id, "--calib-dir", calib_dir])
    assert code == 1 and out["stale"] == ["cam01", "cam02"]
    _, report = synth.call(status, ["--config", config_path, "--calib-dir", calib_dir])
    assert report["stages"]["intrinsics"]["status"] == "stale"
    assert report["stages"]["stereo"]["status"] == "missing"


def test_stereo_needs_mounted_cameras(tmp_path):
    config_path = synth.write_config(tmp_path)
    code, out = synth.call(new_session, ["--config", config_path, "--mode", "stereo", "--square-mm", 35])
    assert code == 4 and "mounted" in out["error"]


def test_stereo_still_check_rejects_a_moved_board(tmp_path, pairs):
    config_path = remote_test._config_with_paths(tmp_path)
    session_id, _ = remote_test._session(config_path, mode="stereo")
    pi = remote_test.FakePi(remote_test._frames(pairs), files={remote_test.SCRIPT: b"script"})
    argv = ["--config", config_path, "--session", session_id, "--cams", "cam01,cam02", "--calib-dir", tmp_path]
    code, out = synth.call(remote_test.remote_capture, argv, connect=remote_test._connect(pi))
    assert code == 0 and out["accepted"] and out["still_check"]["shift_px"] < 0.5

    # the board moves between cam01's first frame and its check frame
    moved = np.roll(pairs[0][0], 3, axis=1)
    frames = iter([pairs[0][0], pairs[0][1], moved])

    class MovingPi(remote_test.FakePi):
        def run(self, command, stdin=None):
            if "--out" in command:
                self.frames[remote_test.CAM_PATHS["cam01"]] = next(frames) if "cam01" in command else self.frames[
                    remote_test.CAM_PATHS["cam01"]]
            return super().run(command, stdin)

    pi = MovingPi(remote_test._frames(pairs), files={remote_test.SCRIPT: b"script"})
    code, out = synth.call(remote_test.remote_capture, argv, connect=remote_test._connect(pi))
    assert code == 0 and not out["accepted"] and out["still_check"]["shift_px"] > 0.5
    assert out["warning"] == session_mod.STILL_WARNING


def test_settings_lock_refuses_geometry_and_only_logs_photometric(tmp_path, pairs):
    config_path = remote_test._config_with_paths(tmp_path)
    calib_dir = tmp_path / "calib"
    argv = ["--config", config_path, "--cam", "cam01", "--calib-dir", calib_dir]

    class ReportingPi(remote_test.FakePi):
        settings: ClassVar[dict] = {"fourcc": "MJPG", "auto_focus": False, "exposure": 156,
                                    "white_balance": 4600, "gain": 0}

        def run(self, command, stdin=None):
            status, out, err = super().run(command, stdin)
            if command.startswith("python3"):
                reply = json.loads(out.strip().splitlines()[-1])
                out = json.dumps({**reply, **self.settings}) + "\n"
            return status, out, err

    pi = ReportingPi(remote_test._frames(pairs))
    code, out = synth.call(check_lock, argv, connect=remote_test._connect(pi))
    assert code == 0 and out["geometry_ok"] and out["photometric"]["exposure"] == 156

    pi.settings = {**pi.settings, "exposure": 300}  # photometric: logged, not refused
    code, out = synth.call(check_lock, argv, connect=remote_test._connect(pi))
    assert code == 0
    changes = [e for e in lock_mod.read_events(calib_dir) if e["event"] == "photometric_change"]
    assert [e["values"]["exposure"] for e in changes] == [156, 300]

    pi.settings = {**pi.settings, "fourcc": "YUYV"}  # geometry: refused, named
    code, out = synth.call(check_lock, argv, connect=remote_test._connect(pi))
    assert code == 4 and "cam01.fourcc" in out["error"] and out["geometry_diffs"][0]["key"] == "fourcc"
    assert lock_mod.read_events(calib_dir)[-1]["event"] == "geometry_mismatch"


def test_check_lock_enforces_filled_photometric_values(tmp_path, pairs):
    # D40 (owner 2026-11-22): null -> logged only; filled -> a different value is refused
    config_path = remote_test._config_with_paths(tmp_path)
    config = json.loads(Path(config_path).read_text(encoding="utf-8"))
    config["photometric"]["cam01"].update(exposure=156, white_balance=None, gain=0)
    Path(config_path).write_text(json.dumps(config), encoding="utf-8")
    calib_dir = tmp_path / "calib"
    argv = ["--config", config_path, "--cam", "cam01", "--calib-dir", calib_dir]

    class ReportingPi(remote_test.FakePi):
        settings: ClassVar[dict] = {"fourcc": "MJPG", "auto_focus": False, "exposure": 156,
                                    "white_balance": 5000, "gain": 0}

        def run(self, command, stdin=None):
            status, out, err = super().run(command, stdin)
            if command.startswith("python3"):
                reply = json.loads(out.strip().splitlines()[-1])
                out = json.dumps({**reply, **self.settings}) + "\n"
            return status, out, err

    pi = ReportingPi(remote_test._frames(pairs))
    code, out = synth.call(check_lock, argv, connect=remote_test._connect(pi))
    assert code == 0 and out["photometric_ok"] and out["photometric_enforced"] == ["exposure", "gain"]
    pi.settings = {**pi.settings, "white_balance": 6500}  # null in config: logged, not refused
    code, out = synth.call(check_lock, argv, connect=remote_test._connect(pi))
    assert code == 0
    pi.settings = {**pi.settings, "exposure": 300}  # filled: refused and named
    code, out = synth.call(check_lock, argv, connect=remote_test._connect(pi))
    assert code == 4 and "photometric.cam01.exposure" in out["error"]
    assert out["photometric_diffs"] == [{"key": "exposure", "fixed": 156, "current": 300}]
    assert lock_mod.read_events(calib_dir)[-1]["event"] == "photometric_mismatch"


def test_focus_lock_needs_autofocus_off():
    lock = {"width": 1280, "height": 720, "fourcc": "MJPG", "focus": "auto_disabled"}
    diffs, _ = lock_mod.compare(lock, {"auto_focus": True, "fourcc": None})
    assert [d["key"] for d in diffs] == ["focus"]
    assert lock_mod.compare({**lock, "focus": "fixed"}, {"auto_focus": True})[0] == []


def test_status_reports_missing_stages_and_owner_events(tmp_path):
    config_path = synth.write_config(tmp_path)
    calib_dir = tmp_path / "calib"
    calib_dir.mkdir()
    _, report = synth.call(status, ["--config", config_path, "--calib-dir", calib_dir])
    assert {s: v["status"] for s, v in report["stages"].items()} == {
        "intrinsics": "missing", "stereo": "missing", "rail": "missing", "marker_survey": "missing",
        "photometric": "missing", "flat_field": "missing", "color": "missing"}  # last three: prompt 05
    assert "flat_field.calib_id missing" in report["stages"]["color"]["reasons"]
    code, out = synth.call(report_event, ["--config", config_path, "--event", "knock", "--cam", "cam02",
                                          "--calib-dir", calib_dir])
    assert code == 0 and out["event"] == "knock" and out["cam"] == "cam02"
    code, _ = synth.call(report_event, ["--config", config_path, "--event", "photometric_change"])
    assert code == 4  # only owner events from this tool


def test_geometry_change_in_config_makes_a_calibration_stale(tmp_path, pairs):
    config_path = synth.write_config(tmp_path)
    calib_dir = tmp_path / "calib"
    calib_dir.mkdir()
    _, _, session_id, _ = _solved_intrinsics(config_path, tmp_path, pairs)
    synth.call(activate, ["--config", config_path, "--session", session_id, "--confirm", "--calib-dir", calib_dir])
    config = json.loads(config_path.read_text(encoding="utf-8"))
    config["camera_lock"]["cam02"]["width"] = 1920
    config_path.write_text(json.dumps(config), encoding="utf-8")
    _, report = synth.call(status, ["--config", config_path, "--calib-dir", calib_dir])
    stage = report["stages"]["intrinsics"]
    assert stage["status"] == "stale" and "camera_lock.cam02.width" in stage["reasons"][0]
    assert cv2 is not None  # (keeps the import used when tests are trimmed)
