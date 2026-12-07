import json

import calib_synth as synth
import cv2
import numpy as np
import pytest
import rig_synth

from calib import bed_markers as markers_mod
from calib import board as board_mod
from calib import bundle, make_marker_strips
from calib import pose_from_markers as pose_tool
from calib.common import ToolError
from calib.pose_from_markers import pose_from_markers
from pi.hw.fake import SimDriver
from pi.hw.sim_rig import SimRig

# Camera centre error allowed, at about 450 mm above the markers. Each camera sees one strip of
# markers nearly in a row, so a single-camera pose is weak across the strip (synthetic errors
# up to about 5 mm and 0.6 deg). The joint rig pose of both cameras (both strips) is tight.
POSITION_MM, ANGLE_DEG = 7.0, 0.8
JOINT_MM, JOINT_DEG = 0.3, 0.05


def _setup(tmp_path):
    config_path, _ = rig_synth.write_setup(tmp_path)
    config = json.loads(config_path.read_text(encoding="utf-8"))
    return config, rig_synth.stereo_calib(config["calibration"]["board"])


@pytest.mark.parametrize(("motor", "tilt_deg"), [(0, (0, 0, 0)), (0, (-5, 2, -10)),
                                                 (150, (4, -3, 6)), (300, (2, -1.5, 3))])
def test_pose_from_markers_recovers_a_known_pose(tmp_path, motor, tilt_deg):
    config, calib = _setup(tmp_path)
    markers = markers_mod.settings(config)
    driver = SimDriver(rig_synth.TRAVEL, settle_s=0, sleep=lambda s: None)
    rotation = cv2.Rodrigues(np.radians(tilt_deg))[0] @ np.diag([1.0, -1.0, -1.0])
    rig = SimRig(driver, rig_synth.scene_for(config), calib, list(rig_synth.ORIGIN), rig_rotation=rotation,
                 noise=2.0)
    driver.home()
    driver.move_to(motor)
    detections = {}
    for cam, camera in rig.cameras.items():
        image = camera.capture()
        detections[cam] = markers_mod.detect(image, markers)
        camera.capture = lambda image=image: image
        true_rotation, true_translation = rig.camera_pose(cam)
        pose = pose_from_markers(camera.capture(), cam, calib, markers)
        assert pose is not None and pose.markers_used >= markers["min_visible_for_pose"]
        error = np.linalg.norm(pose.centre_mm - (-true_rotation.T @ true_translation))
        assert error < POSITION_MM
        angle = np.degrees(np.linalg.norm(cv2.Rodrigues(pose.rotation @ true_rotation.T)[0]))
        assert angle < ANGLE_DEG and pose.reproj_px < 0.5
        strip = "front" if cam == "cam01" else "back"
        assert set(pose.marker_ids) & set(markers["strips"][strip])  # each camera sees its own strip
    joint = bundle.rig_pose(calib, detections, markers)
    true_rotation, true_translation = rig.camera_pose("cam01")
    assert np.linalg.norm(joint["centre"] - (-true_rotation.T @ true_translation)) < JOINT_MM
    assert np.degrees(np.linalg.norm(cv2.Rodrigues(joint["rotation"] @ true_rotation.T)[0])) < JOINT_DEG


def test_too_few_markers_gives_none(tmp_path):
    config, calib = _setup(tmp_path)
    markers = {**markers_mod.settings(config), "min_visible_for_pose": 7}
    rig = rig_synth.Rig(rig_synth.write_setup(tmp_path / "b")[0], noise=0)
    rig.driver.home()
    assert pose_from_markers(rig.cameras["cam01"].capture(), "cam01", calib, markers) is None


def test_pose_tool_prints_the_camera_centre(tmp_path):
    config_path, calib_dir = rig_synth.write_setup(tmp_path)
    rig = rig_synth.Rig(config_path, sag_mm=0, drift_y_mm=0, yaw_deg=0, roll_deg=0, backlash_mm=0,
                        play_mm=0, noise=0)
    rig.driver.home()
    image = tmp_path / "shot.jpg"
    board_mod.write_image(image, rig.cameras["cam01"].capture())
    code, out = synth.call(pose_tool, ["--config", config_path, "--image", image, "--cam", "cam01",
                                       "--calib-dir", calib_dir])
    assert code == 0 and out["markers_used"] >= 4
    assert np.allclose(out["centre_mm"], rig_synth.ORIGIN, atol=POSITION_MM)


def test_unmeasured_markers_are_refused_with_the_keys_to_fill(tmp_path):
    config_path, calib_dir = rig_synth.write_setup(tmp_path, measured=False)
    config = json.loads(config_path.read_text(encoding="utf-8"))
    keys = ["bed_markers.marker_mm_measured", "bed_markers.strips.front.y_mm",
            "bed_markers.strips.front.x_start_mm", "bed_markers.strips.back.y_mm",
            "bed_markers.strips.back.x_start_mm"]
    with pytest.raises(ToolError, match=", ".join(keys)):
        markers_mod.settings(config)
    code, out = synth.call(pose_tool, ["--config", config_path, "--image", tmp_path / "none.jpg",
                                       "--cam", "cam01", "--calib-dir", calib_dir])
    assert code == 4 and out["missing_keys"] == keys
    # with a ruler value for every front marker, the front strip no longer needs x_start_mm
    config["bed_markers"]["positions_x_mm"] = {str(i): 25.0 + 90 * i for i in range(6)}
    assert "bed_markers.strips.front.x_start_mm" not in markers_mod.needed_keys(config["bed_markers"])


def test_positions_come_from_ruler_values_or_the_printed_spacing(tmp_path):
    config, _ = _setup(tmp_path)
    markers = markers_mod.settings(config)
    assert markers["source"] == "nominal"
    assert markers["positions_mm"]["7"] == [25.0 + 90, 280.0, 0.0]
    config["bed_markers"]["positions_x_mm"] = {"7": 116.5}
    config["bed_markers"]["z_offset_mm"] = 2.0
    markers = markers_mod.settings(config)
    assert markers["source"] == "nominal+ruler" and markers["positions_mm"]["7"] == [116.5, 280.0, 2.0]


def test_bed_dictionary_must_differ_from_the_board(tmp_path):
    config, _ = _setup(tmp_path)
    config["bed_markers"]["dictionary"] = config["calibration"]["board"]["dictionary"]
    with pytest.raises(ToolError, match="must differ"):
        markers_mod.settings(config)


def test_make_marker_strips_prints_both_strips_at_nominal_size_and_spacing(tmp_path):
    config_path = synth.write_config(tmp_path)  # works before anything is measured
    code, out = synth.call(make_marker_strips, ["--config", config_path, "--out-dir", tmp_path / "out"])
    assert code == 0 and out["sheets"] == {"front": [[0, 1, 2], [3, 4, 5]], "back": [[6, 7, 8], [9, 10, 11]]}
    pdf = tmp_path / "out" / out["files"][0].rsplit("/", 1)[1]
    data = pdf.read_bytes()
    assert data.startswith(b"%PDF-") and data.rstrip().endswith(b"%%EOF") and b"/Count 5" in data  # 4 strip sheets + the colour slot (prompt 05)
    config = json.loads(config_path.read_text(encoding="utf-8"))
    markers = markers_mod.settings(config, measured=False)
    assert config["bed_markers"]["dictionary"] != config["calibration"]["board"]["dictionary"]
    px_per_mm = config["calibration"]["board"]["dpi"] / 25.4
    found = {}
    for name in out["files"][1:]:
        found.update(markers_mod.detect(board_mod.read_image(tmp_path / "out" / name.rsplit("/", 1)[1]), markers))
    assert sorted(found) == markers["ids"]
    side_mm = np.linalg.norm(found[0][1] - found[0][0]) / px_per_mm
    assert abs(side_mm - config["bed_markers"]["marker_mm_nominal"]) < 0.3
    spacing_mm = (found[1].mean(axis=0) - found[0].mean(axis=0))[0] / px_per_mm
    assert abs(spacing_mm - config["bed_markers"]["spacing_mm_nominal"]) < 0.3
    slot = config["color_ref"]["slot"]
    slot_png = next(n for n in out["files"] if n.endswith("_color_slot.png"))
    seen = markers_mod.detect(board_mod.read_image(tmp_path / "out" / slot_png.rsplit("/", 1)[1]),
                              {**markers, "ids": [slot["marker_id"]]})
    assert list(seen) == [slot["marker_id"]]
    position = out["color_ref_position_snippet"]["color_ref"]["position"]
    assert position["marker_id"] == slot["marker_id"] and position["patch_size_mm"] == slot["patch_size_mm"]
