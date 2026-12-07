"""phone_analysis.correct: the reference-free corrected branch (decision C38)."""

import csv
import hashlib
import json

import numpy as np
import pytest
from PIL import Image

from phone_analysis import common, correct

TOLERANCE = 1  # 8-bit levels: a known cast on grey comes back to neutral, and the inverse restores the input, within this


def cfg_block(**changes) -> dict:
    cfg = json.loads((common.REPO_ROOT / "config" / "config.example.json").read_text(encoding="utf-8"))["correction"]
    for path, value in changes.items():
        part, key = path.split("__")
        cfg[part][key] = value
    return cfg


def scene(seed: int = 0, shape=(60, 80)) -> np.ndarray:
    """A mid-range random image: no clipped or dark pixel, so every pixel votes."""
    return np.random.default_rng(seed).integers(40, 200, (*shape, 3), dtype=np.uint8)


def project(tmp_path, photos: dict, boxes: dict | None = None):
    """A config in tmp_path whose manifest pseudo-session holds `photos` ({file_id: PIL image})."""
    config = json.loads((common.REPO_ROOT / "config" / "config.example.json").read_text(encoding="utf-8"))
    raw = tmp_path / "raw"
    raw.mkdir()
    rows = []
    for file_id, image in photos.items():
        image.save(raw / f"{file_id}.png")
        rows.append({"file_id": file_id, "path": str(raw / f"{file_id}.png"), "class": "foliage_whole"})
    with open(tmp_path / "manifest.csv", "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, ["file_id", "path", "class"])
        writer.writeheader()
        writer.writerows(rows)
    config["paths"].update(sort_manifest_csv=str(tmp_path / "manifest.csv"), correction_work_root=str(tmp_path / "work"),
                           photo_correction_csv=str(tmp_path / "photo_correction.csv"), runs_root=str(tmp_path / "runs"),
                           phone_root=str(tmp_path / "phone"))
    config["correction"]["canopy_sources"] = {}
    if boxes is not None:
        (tmp_path / "boxes.json").write_text(json.dumps({"photos": {k: {"canopies": [{"box": b} for b in v]} for k, v in boxes.items()}}), encoding="utf-8")
        config["correction"]["canopy_sources"] = {"manifest": str(tmp_path / "boxes.json")}
    path = tmp_path / "config.json"
    common.write_json(path, config)
    return path, config


def digest(path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_none_returns_the_input_unchanged():
    rgb = scene()
    out, meta = correct.correct_array(rgb, cfg_block(white_balance__estimator="none", exposure__method="none"))
    assert np.array_equal(out, rgb) and meta["total_gains"] == [1.0, 1.0, 1.0] and meta["flags"] == []


def test_neutral_grey_stays_neutral():
    grey = np.full((40, 40, 3), 120, np.uint8)
    for name in correct.ESTIMATORS:
        out, meta = correct.correct_array(grey, cfg_block(white_balance__estimator=name))
        assert np.ptp(out.reshape(-1, 3), axis=1).max() == 0, name          # R = G = B on every pixel
        assert meta["wb_gains"] == pytest.approx([1, 1, 1])


def test_known_cast_on_grey_returns_to_neutral():
    grey = np.full((40, 40, 3), 120, np.uint8)
    cast = correct.apply_gains(grey, [1.3, 1.0, 0.75])
    assert np.ptp(cast.reshape(-1, 3), axis=1).max() > 20
    for name in correct.ESTIMATORS[1:]:
        out, meta = correct.correct_array(cast, cfg_block(white_balance__estimator=name, exposure__method="none"))
        assert np.abs(out.astype(int) - 120).max() <= TOLERANCE, name
        assert meta["wb_gains"] == pytest.approx([1 / 1.3, 1.0, 1 / 0.75], rel=0.02)
        assert meta["wb_gains"][1] == 1.0                                   # green gain is 1 by construction


def test_gain_limits_and_flags():
    grey = np.full((40, 40, 3), 120, np.uint8)
    cast = correct.apply_gains(grey, [1.0, 1.0, 0.3])                       # needs a blue gain of 3.3
    _, meta = correct.correct_array(cast, cfg_block(white_balance__estimator="grey_world", exposure__method="none"))
    assert meta["wb_gains"][2] == 2.0 and "wb_gain_limited" in meta["flags"]
    dark = np.full((40, 40, 3), 30, np.uint8)                               # median luminance far below the target
    _, meta = correct.correct_array(dark, cfg_block(white_balance__estimator="none"))
    assert meta["exposure_gain"] == 2.0 and "exposure_gain_limited" in meta["flags"]
    bright = np.full((40, 40, 3), 240, np.uint8)
    _, meta = correct.correct_array(bright, cfg_block(white_balance__estimator="none"))
    assert meta["exposure_gain"] == 0.5 and "exposure_gain_limited" in meta["flags"]


def test_exposure_reaches_the_target_inside_the_limits():
    rgb = np.full((40, 40, 3), 90, np.uint8)
    out, meta = correct.correct_array(rgb, cfg_block(white_balance__estimator="none"))
    assert "exposure_gain_limited" not in meta["flags"]
    assert correct.LINEAR_OF_8BIT[out[0, 0, 1]] == pytest.approx(0.18, abs=0.004)


def test_exposure_is_lowered_to_avoid_clipping():
    rgb = np.full((100, 100, 3), 60, np.uint8)
    rgb[:10] = 240                                                          # 10 % bright pixels: the plain gain would clip them
    out, meta = correct.correct_array(rgb, cfg_block(white_balance__estimator="none"))
    assert "exposure_reduced_to_avoid_clipping" in meta["flags"]
    assert meta["new_clipped_share"] <= 0.01 and out[:10].max() < 255
    assert 1.0 < meta["exposure_gain"] < 0.18 / correct.LINEAR_OF_8BIT[60]


def test_inverse_restores_the_uncorrected_pixels():
    for seed, cast in ((1, [1.2, 1.0, 0.85]), (2, [0.8, 1.0, 1.3])):
        rgb = correct.apply_gains(scene(seed), cast)
        out, meta = correct.correct_array(rgb, cfg_block(white_balance__estimator="grey_world"))
        untouched = ~(out == 255).any(axis=2) & ~(out == 0).any(axis=2)
        back = correct.invert(out, meta)
        assert untouched.mean() > 0.9
        assert np.abs(back.astype(int) - rgb.astype(int))[untouched].max() <= TOLERANCE


def test_background_estimator_ignores_canopy_boxes_and_falls_back():
    rgb = np.full((100, 100, 3), 120, np.uint8)
    rgb[20:80, 20:80] = (40, 160, 40)                                       # a green "canopy" on a grey background
    box = [[20, 20, 80, 80]]
    block = cfg_block(exposure__method="none")
    whole = correct.estimate(rgb, block, None, "grey_world")
    assert whole["wb_gains"][0] > 1.5                                       # the leaves vote: pushed toward magenta
    inside = correct.estimate(rgb, block, box, "background_grey_world")
    assert inside["pixel_set"] == "background" and inside["pixel_count"] == 100 * 100 - 60 * 60
    assert inside["wb_gains"] == pytest.approx([1, 1, 1]) and inside["flags"] == []
    none = correct.estimate(rgb, block, None, "background_grey_world")
    assert none["pixel_set"] == "whole_image" and "fallback_whole_image" in none["flags"]
    assert none["wb_gains"] == pytest.approx(whole["wb_gains"])
    tiny = correct.estimate(rgb, block, [[0, 0, 100, 97]], "background_shades_of_grey")   # 3 % background < 5 %
    assert tiny["flags"][:2] == ["fallback_whole_image", "background_too_small"]


def test_tool_keeps_the_srgb_image_and_the_grid(tmp_path):
    tall = Image.fromarray(scene(3, (90, 50)))                              # 50 wide, 90 high
    path, config = project(tmp_path, {"ph1": tall, "ph2": Image.fromarray(scene(4))}, boxes={"ph1": [[10, 10, 40, 60]]})
    srgb = correct.ensure_srgb(config, "manifest", "ph1", correct.photo_sources(config, "manifest")["ph1"])
    before = digest(srgb)
    assert correct.main(["--config", str(path), "--session", "manifest"]) == common.EXIT_OK
    assert digest(srgb) == before                                           # byte-identical after the tool ran
    assert (tmp_path / "runs" / config["correction"]["run_id"] / "CONTRACT.md").is_file()
    plain, info = correct.load("manifest", "ph1", "srgb", config)
    fixed, fixed_info = correct.load("manifest", "ph1", "corrected", config)
    assert plain.shape == fixed.shape == (90, 50, 3)                        # same size and orientation
    assert info["colour_level"] == "uncorrected" and fixed_info["colour_level"] == "corrected_reference_free_v1"
    meta = fixed_info["metadata"]
    assert meta["pixel_set"] == "background" and meta["srgb_sha256"] == before and meta["inverse"]["gains_linear_rgb"]
    with open(tmp_path / "photo_correction.csv", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert [r["photo_id"] for r in rows] == ["ph1", "ph2"] and rows[1]["flags"] == "fallback_whole_image"
    assert rows[0]["colour_level"] == "corrected_reference_free_v1"
    # a second run reuses the files and adds no row
    stamp = digest(correct.corrected_png(config, "manifest", "ph1"))
    assert correct.main(["--config", str(path), "--session", "manifest", "--photo", "ph1"]) == common.EXIT_OK
    assert digest(correct.corrected_png(config, "manifest", "ph1")) == stamp and digest(srgb) == before
    with open(tmp_path / "photo_correction.csv", encoding="utf-8", newline="") as handle:
        assert len(list(csv.DictReader(handle))) == 2


def test_exif_orientation_is_the_same_in_both_branches(tmp_path):
    image = Image.fromarray(scene(5, (40, 70)))                             # stored 70 wide x 40 high, shown rotated
    exif = Image.Exif()
    exif[274] = 6
    path, config = project(tmp_path, {})
    raw = tmp_path / "raw" / "rot.jpg"
    image.save(raw, exif=exif, quality=95)
    with open(tmp_path / "manifest.csv", "a", encoding="utf-8", newline="") as handle:
        handle.write(f"rot,{raw},foliage_whole\n")
    assert correct.main(["--config", str(path), "--session", "manifest"]) == common.EXIT_OK
    plain, _ = correct.load("manifest", "rot", "srgb", config)
    fixed, _ = correct.load("manifest", "rot", "corrected", config)
    assert plain.shape == fixed.shape == (70, 40, 3)


def test_changed_parameters_need_a_new_run_and_no_silent_source(tmp_path):
    path, config = project(tmp_path, {"ph1": Image.fromarray(scene(6))})
    with pytest.raises(common.ToolError):                                   # nothing corrected yet: no fallback to srgb
        correct.load("manifest", "ph1", "corrected", config)
    assert correct.main(["--config", str(path), "--session", "manifest"]) == common.EXIT_OK
    config["correction"]["exposure"]["target"] = 0.25
    common.write_json(path, config)
    assert correct.main(["--config", str(path), "--session", "manifest"]) == common.EXIT_BAD_CONFIG   # the contract declares other values
    assert correct.main(["--config", str(path), "--session", "manifest", "--photo", "nope"]) == common.EXIT_BAD_CONFIG


# ---------------------------------------------------------------- the scoring helpers (correct_validate)
def test_validation_colour_helpers_agree_with_colour_module():
    from phone_analysis import colour, correct_validate as cv_

    rng = np.random.default_rng(7)
    a, b = rng.integers(0, 256, (200, 3), dtype=np.uint8), rng.integers(0, 256, (200, 3), dtype=np.uint8)
    a[:5] = b[:5] = 128                                                     # greys: chroma 0 on both sides
    lab_a, lab_b = colour.srgb_to_lab(a), colour.srgb_to_lab(b)
    pairs = cv_.delta_e2000_pairs(lab_a, lab_b)
    assert np.allclose(pairs, [colour.delta_e2000(x, y) for x, y in zip(lab_a, lab_b)], atol=1e-9)
    assert np.allclose(cv_.linear_to_lab(correct.LINEAR_OF_8BIT[a]), lab_a, atol=1e-9)
    assert cv_.spearman([1, 2, 3, 4], [10, 20, 30, 50]) == pytest.approx(1.0) and cv_.spearman([1, 2, 3], [3, 2, 1]) == pytest.approx(-1.0)


def test_white_ring_of_a_printed_marker():
    import cv2

    from phone_analysis import correct_validate as cv_

    bc = {"aruco_dict": "DICT_5X5_50", "detect_long_side_px": 2016, "ring_inner": 1.1, "ring_outer": 1.27}
    page = np.full((700, 700, 3), 20, np.uint8)                             # black surround
    page[200:500, 200:500] = (230, 228, 226)                                # the white square, 300 px
    marker = cv2.aruco.generateImageMarker(cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_5X5_50), 3, 220)   # 220 / 300 = 0.733
    page[240:460, 240:460] = np.where(marker[..., None] > 0, np.array([230, 228, 226], np.uint8), 20)
    rings = cv_.white_rings(page, bc)
    assert len(rings) == 1 and len(rings[0]) > 5000
    assert (rings[0] == (230, 228, 226)).all()                              # only the white margin: no marker bit, no black surround
