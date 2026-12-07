"""Phone-photo mode on synthetic photos (made-up phone camera, no EXIF in the renders).

Tolerances: focal length estimated from the markers within 3 %; pot positions within 8 mm;
coarse heights within 10 mm of the true 0 (the discs lie on the plane z = 0).
"""

import json
import struct

import calib_synth as synth
import numpy as np
import pytest
import rig_synth

from calib import board as board_mod
from phone import ingest
from pi.hw.sim_rig import render_plane

SIZE = (1600, 1200)
FOCAL = 1400.0
K = np.array([[FOCAL, 0, 800], [0, FOCAL, 600], [0, 0, 1]])
POTS = [(150.0, 110.0, 25.0), (330.0, 190.0, 25.0)]
FOCAL_REL, POSITION_MM, HEIGHT_MM = 0.03, 8.0, 10.0


def look_at(centre, target) -> tuple[np.ndarray, np.ndarray]:
    """Pose X_cam = R @ X_bed + t of a camera at `centre` looking at `target`, image x along bed x."""
    forward = np.asarray(target, float) - centre
    forward /= np.linalg.norm(forward)
    right = np.cross(forward, [0, 1.0, 0])
    right /= np.linalg.norm(right)
    down = np.cross(forward, right)
    rotation = np.vstack([right, down, forward])
    return rotation, -rotation @ np.asarray(centre, float)


def _photos(tmp_path, count=3, straight=False):
    config_path, _ = rig_synth.write_setup(tmp_path)
    config = json.loads(config_path.read_text(encoding="utf-8"))
    scene = rig_synth.scene_for(config)
    for x, y, r in POTS:
        scene.disc(x, y, r, 40)
    places = [(80, 150, 620), (250, 150, 650), (420, 150, 620)]
    paths = []
    for k, centre in enumerate(places[:count]):
        target = (centre[0], 150, 0) if straight else (250, 150, 0)
        rotation, translation = look_at(np.array(centre, float), target)
        image = render_plane(scene, K, np.zeros(5), rotation, translation, SIZE, noise=1.5)
        path = tmp_path / f"photo_{k}.jpg"
        board_mod.write_image(path, image)
        paths.append(path)
    return config_path, paths


def _call(config_path, paths, tmp_path):
    return synth.call(ingest, ["--config", config_path, "--root", tmp_path / "phone", "--session", "p1",
                               "--photos", *paths])


def test_three_photos_give_pot_positions_and_coarse_heights(tmp_path):
    config_path, paths = _photos(tmp_path)
    code, out = _call(config_path, paths, tmp_path)
    assert code == 0 and len(out["photos"]) == 3
    assert {p["focal_source"] for p in out["photos"]} == {"marker_homography"}
    assert out["photos"][0]["focal_px"] == pytest.approx(FOCAL, rel=FOCAL_REL)
    assert len(out["pots"]) == len(POTS)
    for pot, truth in zip(sorted(out["pots"], key=lambda p: p["xy_mm"][0]), POTS):
        assert np.linalg.norm(np.array(pot["xy_mm"]) - truth[:2]) < POSITION_MM
        assert pot["estimate"] and pot["photos"] >= 2 and abs(pot["height_mm"]) < HEIGHT_MM
    stored = json.loads((tmp_path / "phone" / "p1" / "pots.json").read_text(encoding="utf-8"))
    assert stored["pots"] == out["pots"]


@pytest.mark.parametrize("count", [0, 4])
def test_wrong_number_of_photos_is_refused(tmp_path, count):
    config_path, paths = _photos(tmp_path, count=min(count, 3))
    paths = paths + paths[:1] if count == 4 else []
    code, out = _call(config_path, paths, tmp_path)
    assert code == 4 and out["photos"] == count


def test_photo_without_markers_is_named(tmp_path):
    config_path, paths = _photos(tmp_path, count=2)
    blank = tmp_path / "blank.jpg"
    board_mod.write_image(blank, np.full((600, 800, 3), 170, np.uint8))
    code, out = _call(config_path, [paths[0], blank], tmp_path)
    assert code == 1 and [f["file"] for f in out["failed"]] == [blank.as_posix()]


def test_straight_down_photos_without_exif_cannot_give_a_focal_length(tmp_path):
    config_path, paths = _photos(tmp_path, count=1, straight=True)
    code, out = _call(config_path, paths, tmp_path)
    assert code == 1 and "slant" in out["error"]


def test_exif_35mm_focal_length_is_read():
    def entry(tag, kind, value):
        return struct.pack("<HHI", tag, kind, 1) + value

    exif_ifd = struct.pack("<H", 1) + entry(0xA405, 3, struct.pack("<HH", 26, 0)) + b"\0\0\0\0"
    ifd0_offset = 8
    exif_offset = ifd0_offset + 2 + 12 + 4
    ifd0 = struct.pack("<H", 1) + entry(0x8769, 4, struct.pack("<I", exif_offset)) + b"\0\0\0\0"
    tiff = b"II*\0" + struct.pack("<I", ifd0_offset) + ifd0 + exif_ifd
    app1 = b"Exif\0\0" + tiff
    jpeg = b"\xff\xd8\xff\xe1" + struct.pack(">H", len(app1) + 2) + app1 + b"\xff\xd9"
    assert ingest.exif_focal_35mm(jpeg) == 26.0
    assert ingest.exif_focal_35mm(b"\xff\xd8\xff\xd9") is None
