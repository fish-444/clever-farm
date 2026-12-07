"""Scan plan, run (simulated rig), poses and COLMAP export. No hardware."""

import json
from pathlib import Path

import calib_synth as synth
import cv2
import numpy as np
import pytest
import rig_synth

from calib import activate, new_session, rail_capture, solve
from scan import common, export_colmap, plan, poses
from scan import run as scan_run

PLANE_Z_MM = 250.0  # plan for a plane well above the bed, so the bed needs several positions


@pytest.fixture(scope="module")
def setup(tmp_path_factory):
    """A config with an active stereo and an active rail calibration (simulated rig)."""
    folder = tmp_path_factory.mktemp("scan")
    config_path, calib_dir = rig_synth.write_setup(folder, plane_z_mm=PLANE_Z_MM)
    config = json.loads(config_path.read_text(encoding="utf-8"))
    config["rail_calibration"].update(step_mm=150, shots_per_position=1)
    config_path.write_text(json.dumps(config, indent=2), encoding="utf-8")
    rig = rig_synth.Rig(config_path)
    _, created = synth.call(new_session, ["--config", config_path, "--mode", "rail"])
    argv = ["--config", config_path, "--session", created["session_id"]]
    synth.call(rail_capture, [*argv, "--calib-dir", calib_dir], driver=rig.driver, cameras=rig.cameras)
    synth.call(solve, [*argv, "--mode", "rail", "--calib-dir", calib_dir])
    code, _ = synth.call(activate, [*argv, "--calib-dir", calib_dir, "--confirm"])
    assert code == 0
    return config_path, calib_dir


def _args(setup, scan_id):
    config_path, calib_dir = setup
    return ["--config", config_path, "--scan", scan_id, "--calib-dir", calib_dir]


def test_plan_meets_the_overlap_target_and_reports_y_coverage(setup):
    code, out = synth.call(plan, _args(setup, "p1"))
    assert code == 0 and out["positions"] >= 3
    target = out["overlap_target"]
    assert out["overlap_x"] >= target - 1e-9
    rows = common.read_csv(Path(out["plan_file"]))
    assert [int(r["pos_idx"]) for r in rows] == list(range(len(rows)))
    assert list(rows[0]) == common.PLAN_COLUMNS and "cmd_y_mm" not in rows[0]
    # independent check: neighbours along the rail are closer than (1 - target) x footprint
    xs = np.sort([float(r["bed_x_mm"]) for r in rows])
    assert np.all(np.diff(xs) <= out["footprint_mm"][0] * (1 - target) + 1e-6)
    # y: the two cameras sit about the gap apart across the bed and together cover it or say what not
    cam_y = out["camera_y_mm"]
    assert cam_y["cam02"] - cam_y["cam01"] == pytest.approx(rig_synth.GAP_MM, abs=3)
    covered = sum(b - a for a, b in out["y_coverage"]) + sum(b - a for a, b in out["y_uncovered_mm"])
    assert covered == pytest.approx(300, abs=0.05)


def test_plan_refuses_null_travel(tmp_path):
    config_path, calib_dir = rig_synth.write_setup(tmp_path, travel=None)
    code, out = synth.call(plan, ["--config", config_path, "--calib-dir", calib_dir])
    assert code == 4 and out["missing_keys"] == ["motion.x_travel_mm"]


def test_plan_refuses_without_a_rail_calibration(tmp_path):
    config_path, calib_dir = rig_synth.write_setup(tmp_path)
    code, out = synth.call(plan, ["--config", config_path, "--calib-dir", calib_dir])
    assert code == 4 and out["missing_keys"] == ["calibration.rail_current_id"]


def test_run_poses_and_colmap_export(setup):
    config_path, _ = setup
    synth.call(plan, _args(setup, "s1"))
    rig = rig_synth.Rig(config_path)
    before = {cam: camera.get_controls() for cam, camera in rig.cameras.items()}
    code, ran = synth.call(scan_run, _args(setup, "s1"), driver=rig.driver, cameras=rig.cameras,
                           sensor=rig.sensor, clock=lambda: 0)
    assert code == 0 and ran["images"] == 2 * ran["positions"]
    assert rig.waits == [1.5] * (ran["positions"] + 2)  # home, each position, park
    assert rig.driver.position() == rig_synth.PARK_X and ran["parked_x_mm"] == rig_synth.PARK_X
    for cam, camera in rig.cameras.items():
        assert camera.control_log[0] == {"auto_exposure": False, "exposure": before[cam]["exposure"],
                                         "auto_white_balance": False,
                                         "white_balance": before[cam]["white_balance"]}
        assert camera.get_controls() == before[cam]  # restored at the end

    folder = Path(ran["manifest_file"]).parent
    manifest = common.read_csv(folder / common.MANIFEST_FILE)
    assert list(manifest[0]) == common.MANIFEST_COLUMNS
    assert [r["cam_id"] for r in manifest[:2]] == ["cam01", "cam02"]
    # carriage sensor aht_upper since 2026-11-21 (D20 settled): one reading per position, on both rows
    assert all(r["pose_source"] == "" and r["temp_c"] == "24.5" for r in manifest)
    code, again = synth.call(scan_run, _args(setup, "s1"), driver=rig.driver, cameras=rig.cameras,
                             sensor=rig.sensor)
    assert code == 4 and "already run" in again["error"]

    code, posed = synth.call(poses, _args(setup, "s1"))
    assert code == 0 and posed["images"] == len(manifest) and posed["pose_source"]["none"] == 0
    filled = common.read_csv(folder / common.MANIFEST_POSES_FILE)
    assert {r["pose_source"] for r in filled} <= {"pnp", "rail_model"}
    assert posed["occlusion"]["below_min"] == 0 and posed["occlusion"]["share_below_min"] == 0

    code, exported = synth.call(export_colmap, _args(setup, "s1"))
    assert code == 0 and exported["images"] == len(manifest) and exported["skipped_no_pose"] == 0
    cameras, images = _parse_colmap(folder / "colmap")
    assert sorted(cameras) == [1, 2] and len(images) == len(manifest)
    assert (folder / "colmap" / "points3D.txt").is_file()
    stored = json.loads((folder / common.POSES_FILE).read_text(encoding="utf-8"))["images"]
    for image, pose in zip(images, stored):
        assert (folder / "images" / image["name"]).is_file()
        assert np.allclose(_rotation(image["q"]), pose["R"], atol=1e-8)
        assert np.allclose(image["t"], pose["t_mm"])


def _parse_colmap(folder: Path) -> tuple[dict, list[dict]]:
    cameras = {}
    for line in (folder / "cameras.txt").read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            parts = line.split()
            cameras[int(parts[0])] = {"model": parts[1], "size": (int(parts[2]), int(parts[3])),
                                      "params": [float(p) for p in parts[4:]]}
    lines = [line for line in (folder / "images.txt").read_text(encoding="utf-8").split("\n")
             if not line.startswith("#")]
    images = []
    for first, second in zip(lines[::2], lines[1::2]):
        parts = first.split()
        assert second == "" and len(parts) == 10 and int(parts[8]) in cameras
        values = [float(p) for p in parts[1:8]]
        images.append({"q": values[:4], "t": values[4:], "name": parts[9]})
    return cameras, images


def _rotation(q: list[float]) -> np.ndarray:
    w, x, y, z = q
    return np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)],
        [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)],
        [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)],
    ])


def test_run_refuses_without_hardware(setup):
    synth.call(plan, _args(setup, "s2"))
    config_path, _ = setup
    rig = rig_synth.Rig(config_path)
    code, out = synth.call(scan_run, _args(setup, "s2"), driver=rig.driver)
    assert code == 4 and "not wired" in out["error"]


def test_run_refuses_a_changed_geometry_setting_and_parks_after_an_error(setup):
    synth.call(plan, _args(setup, "s3"))
    config_path, _ = setup
    rig = rig_synth.Rig(config_path)
    rig.cameras["cam02"].controls["width"] = 640
    code, out = synth.call(scan_run, _args(setup, "s3"), driver=rig.driver, cameras=rig.cameras)
    assert code == 4 and "cam02.width" in out["error"] and rig.waits == []  # refused before moving

    rig = rig_synth.Rig(config_path)
    rig.cameras["cam01"].exposure_changed = True
    rig.cameras["cam01"].controls["exposure"] = 300.0  # photometric: not a reason to refuse

    class Broken(Exception):
        pass

    def fail():
        raise Broken("camera unplugged")

    rig.cameras["cam02"].capture = fail
    with pytest.raises(Broken):
        scan_run.run(_namespace(setup, "s3"), driver=rig.driver, cameras=rig.cameras, clock=lambda: 0)
    assert rig.driver.position() == rig_synth.PARK_X  # parked although the capture failed


def _namespace(setup, scan_id):
    from scan.common import parser

    return parser("run", "test").parse_args([str(a) for a in _args(setup, scan_id)])


def test_occlusion_summary_counts_covered_strip_markers(tmp_path):
    """Half of each strip covered everywhere, and everything covered from x = 200 on."""
    from calib import bed_markers as markers_mod

    config_path, calib_dir = rig_synth.write_setup(tmp_path)
    config = json.loads(config_path.read_text(encoding="utf-8"))
    markers = markers_mod.settings(config)
    covered = {3, 4, 5, 9, 10, 11}
    rig = rig_synth.Rig(config_path)
    folder = tmp_path / "scans" / "occ"
    rows, expected = [], {}
    rig.driver.home()
    for pos_idx, x_mm in enumerate([0.0, 100.0, 200.0, 300.0]):
        rig.driver.move_to(x_mm)
        for cam in ("cam01", "cam02"):
            image = rig.cameras[cam].capture()
            found = markers_mod.detect(image, markers)
            hide = set(found) if x_mm >= 200 else covered & set(found)
            for marker_id in hide:
                quad = found[marker_id]
                grown = quad.mean(axis=0) + (quad - quad.mean(axis=0)) * 1.8
                cv2.fillPoly(image, [np.round(grown).astype(np.int32)], (170, 170, 170))
            expected[f"{cam}:{pos_idx}"] = len(set(found) - hide)
            path = folder / "images" / cam / f"{pos_idx:03d}.jpg"
            path.parent.mkdir(parents=True, exist_ok=True)
            cv2.imencode(".jpg", image)[1].tofile(str(path))
            rows.append({"scan_id": "occ", "pos_idx": pos_idx, "cmd_x_mm": x_mm, "cam_id": cam,
                         "file": path.relative_to(folder).as_posix()})
    common.write_csv(folder / common.MANIFEST_FILE, common.MANIFEST_COLUMNS, rows)
    code, out = synth.call(poses, ["--config", config_path, "--scan", "occ", "--calib-dir", calib_dir])
    assert code == 0
    stored = json.loads((folder / common.POSES_FILE).read_text(encoding="utf-8"))["occlusion"]
    assert stored["markers_seen_per_image"] == expected
    assert out["occlusion"]["below_min"] == 4 and out["occlusion"]["share_below_min"] == 0.5
    assert out["occlusion"]["x_range_below_min_mm"] == [200.0, 300.0]
    assert out["pose_source"] == {"pnp": 4, "rail_model": 0, "none": 4}
