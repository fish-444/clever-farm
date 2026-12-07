"""Step 3 (rev 2) tests: input prep, photo quality, per-instance mask clean-up, measurement pixels, colour
features, shape, GLCM texture, change gating, the feature tables, the H2 check. All on synthetic data.

Declared tolerances of these tests:
- Display P3 -> sRGB against an independent matrix computation: 2 levels (8-bit).
- Lab against published reference values: 0.02 (L*, a*, b* units); against scikit-image: 0.05.
- CIEDE2000 against the published pairs: 0.0001.
- A rasterised disc of radius 100 px: area within 1 % of pi r^2, circularity within 0.03 of 1, solidity within 0.02 of 1.
"""

import hashlib
import io
import json
import struct
from pathlib import Path

import cv2
import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFilter

from phone_analysis import colour, common, features, h2_check, masks, preprocess, quality, segcopy, texture
from test_step2 import call, page_answer, proposal, propose_demo, repo, save_answer  # noqa: F401  (repo is a fixture)

W, H = 400, 300


# ---------------------------------------------------------------- input prep
P3_TO_XYZ_D50 = np.array([[0.5151, 0.2920, 0.1571], [0.2412, 0.6922, 0.0666], [-0.0011, 0.0419, 0.7841]])   # columns: P3 red, green, blue
SRGB_TO_XYZ_D50 = np.array([[0.4361, 0.3851, 0.1431], [0.2225, 0.7169, 0.0606], [0.0139, 0.0971, 0.7141]])
GAMMA = round(2.2 * 256) / 256          # what a `curv` tag with one u8Fixed8 entry can hold


def display_p3_profile() -> bytes:
    """A minimal ICC v2 matrix / TRC profile with the Display P3 primaries (D50-adapted) and a 2.2 gamma curve."""
    s15 = lambda v: struct.pack(">i", int(round(v * 65536)))                                    # noqa: E731
    xyz = lambda v: b"XYZ " + b"\0" * 4 + b"".join(s15(c) for c in v)                           # noqa: E731
    text = b"Display P3 (test)\0"
    desc = b"desc" + b"\0" * 4 + struct.pack(">I", len(text)) + text + b"\0" * (4 + 4 + 2 + 1 + 67)
    curve = b"curv" + b"\0" * 4 + struct.pack(">I", 1) + struct.pack(">H", round(2.2 * 256)) + b"\0" * 2
    tags = [(b"desc", desc), (b"cprt", b"text" + b"\0" * 4 + b"test\0"), (b"wtpt", xyz((0.9642, 1.0, 0.8249))),
            (b"rXYZ", xyz(P3_TO_XYZ_D50[:, 0])), (b"gXYZ", xyz(P3_TO_XYZ_D50[:, 1])), (b"bXYZ", xyz(P3_TO_XYZ_D50[:, 2])),
            (b"rTRC", curve), (b"gTRC", curve), (b"bTRC", curve)]
    table, body, offset = struct.pack(">I", len(tags)), b"", 128 + 4 + 12 * len(tags)
    for name, data in tags:
        data += b"\0" * (-len(data) % 4)
        table += name + struct.pack(">II", offset + len(body), len(data))
        body += data
    header = (struct.pack(">I", 128 + len(table) + len(body)) + b"\0" * 4 + struct.pack(">I", 0x02400000) + b"mntrRGB XYZ "
              + struct.pack(">6H", 2026, 11, 23, 0, 0, 0) + b"acsp" + b"\0" * 4 + b"\0" * 4 + b"\0" * 4 + b"\0" * 4 + b"\0" * 8
              + struct.pack(">I", 0) + s15(0.9642) + s15(1.0) + s15(0.8249) + b"\0" * 4 + b"\0" * 16 + b"\0" * 28)
    assert len(header) == 128
    return header + table + body


def expected_srgb(p3: tuple) -> np.ndarray:
    """What a Display P3 pixel is in sRGB, computed without any colour-management library."""
    linear = (np.array(p3) / 255.0) ** GAMMA
    srgb_linear = np.clip(np.linalg.inv(SRGB_TO_XYZ_D50) @ (P3_TO_XYZ_D50 @ linear), 0, 1)
    encoded = np.where(srgb_linear <= 0.0031308, 12.92 * srgb_linear, 1.055 * srgb_linear ** (1 / 2.4) - 0.055)
    return np.round(encoded * 255)


def test_a_display_p3_image_converts_to_the_expected_srgb_values():
    colours = [(200, 120, 80), (60, 160, 90), (30, 60, 200), (128, 128, 128)]
    image = Image.new("RGB", (40, 10))
    for k, c in enumerate(colours):
        image.paste(c, (k * 10, 0, k * 10 + 10, 10))
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", icc_profile=display_p3_profile())
    out, info = preprocess.to_srgb(Image.open(io.BytesIO(buffer.getvalue())))
    assert info["source_profile"] == "Display P3 (test)" and info["profile_converted"] is True and info["flags"] == []
    got = np.asarray(out)
    for k, c in enumerate(colours):
        assert np.abs(got[5, k * 10 + 5].astype(int) - expected_srgb(c)).max() <= 2, (c, got[5, k * 10 + 5], expected_srgb(c))
    assert np.abs(got[5, 5].astype(int) - np.array(colours[0])).max() >= 8           # the conversion really changes a saturated colour
    # no profile: taken as sRGB, flagged, values untouched
    plain, info = preprocess.to_srgb(image)
    assert info["flags"] == ["profile_assumed_srgb"] and info["profile_converted"] is False and (np.asarray(plain) == np.asarray(image)).all()


def test_input_prep_applies_the_orientation_writes_a_png_and_leaves_raw_alone(repo):
    config = common.load(repo["config"])
    raw = repo["session"] / "raw" / "t1.jpg"
    exif = Image.Exif()
    exif[0x0110], exif[0x0112] = "TestPhone 1", 6                 # stored 400 x 300, to be shown 300 x 400
    Image.new("RGB", (W, H), (40, 110, 50)).save(raw, exif=exif)
    before = hashlib.sha256(raw.read_bytes()).hexdigest()
    out = preprocess.prepare(config, "20261101_s1", raw)
    assert out["png"] == repo["root"] / "data" / "work" / "20261101_s1" / "srgb" / "t1.png" and out["png"].is_file()
    assert (out["width"], out["height"]) == (H, W) and Image.open(out["png"]).size == (H, W) and Image.open(out["png"]).format == "PNG"
    assert out["source_format"] == "JPEG" and out["source_bit_depth"] == 8 and out["flags"] == ["profile_assumed_srgb"]
    assert out["exif"]["phone_model"] == "TestPhone 1" and out["raw_sha256"] == before
    assert hashlib.sha256(raw.read_bytes()).hexdigest() == before
    assert preprocess.read_rgb(out["png"]).shape == (W, H, 3)


# ---------------------------------------------------------------- photo quality and the segmentation copy
PIXELS = {"edge_band_px": 3, "clip_high": 250, "clip_low": 5, "dark_v_max": 0.08, "glare_v_min": 0.95, "glare_s_max": 0.15}


def textured(seed: int = 0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return np.clip(rng.normal((60, 120, 70), 25, (200, 200, 3)), 6, 240).astype(np.uint8)


def test_quality_values_move_the_right_way_and_never_judge():
    sharp = textured()
    blurred = np.asarray(Image.fromarray(sharp).filter(ImageFilter.GaussianBlur(3)))
    q_sharp, q_blur = quality.measure(sharp, PIXELS, 16), quality.measure(blurred, PIXELS, 16)
    assert q_blur["blur_laplacian_var"] < q_sharp["blur_laplacian_var"] / 5
    assert q_sharp["clipped_high_share"] == 0 and q_sharp["clipped_low_share"] == 0 and q_sharp["glare_share"] == 0
    patched = sharp.copy()
    patched[:50, :80] = 255                                      # a saturated patch: 4000 of 40000 pixels
    patched[150:, :100] = (0, 30, 0)                             # a patch with one channel at 0: 5000 pixels
    q = quality.measure(patched, PIXELS, 16)
    assert q["clipped_high_share"] == 0.1 and q["clipped_low_share"] == 0.125 and q["glare_share"] == 0.1
    assert q["brightness_mean"] > q_sharp["brightness_mean"] and sum(int(v) for v in q["brightness_hist"].split(";")) == 40000
    assert q["noise_std_background"] is None and q["background_px"] is None           # no background region given
    background = np.zeros((200, 200), bool)
    background[60:140, 120:] = True
    assert abs(quality.measure(sharp, PIXELS, 16, background)["noise_std_background"] - 17.3) < 2.5
    assert abs(q_sharp["illuminant_g"] - 120) < 1 and q_sharp["illuminant_label"] == "estimate_grey_world"
    assert not any(key in q for key in ("ok", "pass", "verdict", "good", "bad"))       # values only, no verdict


def test_the_segmentation_copy_is_resized_and_enhanced_only_when_switched_on():
    off = {"clahe": {"on": False, "channel": "L", "clip_limit": 2.0, "tile_grid": 8}, "median": {"on": False, "ksize": 3}}
    image = Image.fromarray(textured())
    copy, scale = segcopy.make(image, 100, off)
    assert copy.shape == (100, 100, 3) and scale == 0.5
    same, scale = segcopy.make(image, None, off)
    assert scale == 1.0 and (same == np.asarray(image)).all()
    on = {"clahe": {"on": True, "channel": "L", "clip_limit": 2.0, "tile_grid": 8}, "median": {"on": True, "ksize": 3}}
    assert (segcopy.make(image, None, on)[0] != same).any() and segcopy.describe(on) == {"clahe": "L", "median": 3}
    assert segcopy.describe(off) == {"clahe": "off", "median": "off"}


# ---------------------------------------------------------------- colour
def test_lab_conversion_matches_published_reference_pairs():
    """sRGB (D65) -> CIE L*a*b* of the sRGB primaries, white, black and mid grey.

    Reference values: Bruce Lindbloom, "CIE Color Calculator" and "RGB/XYZ Matrices"
    (http://www.brucelindbloom.com), sRGB with the D65 reference white. Cross-checked against
    scikit-image `skimage.color.rgb2lab` (illuminant D65, 2 degree observer).
    """
    reference = {(255, 0, 0): (53.2408, 80.0925, 67.2032), (0, 255, 0): (87.7347, -86.1827, 83.1793),
                 (0, 0, 255): (32.2970, 79.1875, -107.8602), (255, 255, 255): (100.0, 0.0, 0.0),
                 (0, 0, 0): (0.0, 0.0, 0.0), (128, 128, 128): (53.5850, 0.0, 0.0)}
    for rgb, lab in reference.items():
        got = colour.srgb_to_lab(np.array(rgb, np.uint8))
        assert np.allclose(got, lab, atol=0.02), (rgb, got, lab)
    from skimage.color import rgb2lab
    sample = np.random.default_rng(0).integers(0, 256, (200, 3), dtype=np.uint8)
    assert np.allclose(colour.srgb_to_lab(sample), rgb2lab(sample[None] / 255.0)[0], atol=0.05)
    chroma, hue = colour.chroma_hue(colour.srgb_to_lab(np.array([0, 255, 0], np.uint8)))
    assert abs(chroma - np.hypot(86.1827, 83.1793)) < 0.02 and abs(hue - 136.016) < 0.02


def test_ciede2000_matches_the_published_test_pairs():
    """Pairs 1-4 of Sharma, Wu and Dalal (2005), "The CIEDE2000 color-difference formula: implementation
    notes, supplementary test data, and mathematical observations", Color Research & Application 30(1), Table 1."""
    blue = (50.0, 0.0, -82.7485)
    for lab, expected in (((50.0, 2.6772, -79.7751), 2.0425), ((50.0, 3.1571, -77.2803), 2.8615),
                          ((50.0, 2.8361, -74.0200), 3.4412), ((50.0, -1.3802, -84.2814), 1.0000)):
        assert abs(colour.delta_e2000(lab, blue) - expected) < 1e-4
        assert abs(colour.delta_e2000(blue, lab) - expected) < 1e-4       # symmetric
    assert colour.delta_e2000((60, 10, 10), (60, 10, 10)) == 0
    from skimage.color import deltaE_ciede2000
    rng = np.random.default_rng(1)
    for _ in range(50):
        a, b = rng.uniform([0, -80, -80], [100, 80, 80]), rng.uniform([0, -80, -80], [100, 80, 80])
        assert abs(colour.delta_e2000(a, b) - float(deltaE_ciede2000(a, b))) < 1e-6


def test_hsv_normalised_rgb_and_vegetation_indices_match_hand_computed_values():
    hsv = colour.srgb_to_hsv(np.array([[255, 0, 0], [0, 255, 0], [0, 0, 255], [128, 128, 128], [100, 150, 50]], np.uint8))
    assert np.allclose(hsv[:3, 0], [0, 120, 240]) and np.allclose(hsv[:3, 1:], 1) and hsv[3, 1] == 0 and abs(hsv[3, 2] - 128 / 255) < 1e-9
    assert np.allclose(hsv[4], [90.0, 2 / 3, 150 / 255])                 # (100, 150, 50): hue 90, S = 100/150
    pixels = np.array([[100, 150, 50], [200, 100, 100]], np.uint8)
    assert np.allclose(colour.normalised_rgb(pixels), [[1 / 3, 1 / 2, 1 / 6], [1 / 2, 1 / 4, 1 / 4]])
    index = colour.vegetation_indices(pixels)
    # by hand, pixel 1: ExG = 2(1/2) - 1/3 - 1/6 = 0.5; ExR = 1.4/3 - 1/2; GLI = 150/450; VARI = 50/200; NGRDI = 50/250
    # by hand, pixel 2: ExG = 0.5 - 0.5 - 0.25; ExR = 0.7 - 0.25; GLI = -100/500; VARI = -100/200; NGRDI = -100/300
    assert np.allclose(index["exg"], [0.5, -0.25]) and np.allclose(index["exr"], [1.4 / 3 - 0.5, 0.45])
    assert np.allclose(index["gli"], [1 / 3, -0.2]) and np.allclose(index["vari"], [0.25, -0.5]) and np.allclose(index["ngrdi"], [0.2, -1 / 3])
    out = colour.stats(pixels)
    assert abs(out["exg_mean"] - 0.125) < 1e-9 and abs(out["vari_mean"] + 0.125) < 1e-9 and abs(out["g_norm_mean"] - 0.375) < 1e-9
    assert out["R_mean"] == 150 and out["R_p10"] == 110 and out["R_p90"] == 190 and out["n_px"] == 2
    black = colour.stats(np.array([[0, 0, 0], [100, 150, 50]], np.uint8))      # an undefined index is left out, not counted as 0
    assert abs(black["gli_mean"] - 1 / 3) < 1e-9 and abs(black["exg_mean"] - 0.25) < 1e-9
    empty = colour.stats(np.zeros((0, 3), np.uint8))
    assert empty["n_px"] == 0 and all(empty[k] is None for k in colour.STAT_KEYS)


def test_hue_statistics_are_circular():
    mean, median, std = colour._circular(np.array([359.0, 1.0, 358.0, 2.0]))
    assert min(mean, 360 - mean) < 0.01 and std < 2 and min(median, 360 - median) < 2     # not 180
    reds = np.array([[255, 0, 20], [255, 20, 0]] * 50, np.uint8)                          # HSV hues on both sides of 0 / 360
    out = colour.stats(reds)
    assert min(out["hsv_h_mean"], 360 - out["hsv_h_mean"]) < 1 and out["hsv_h_std"] < 10


def test_histograms_have_fixed_bins():
    cfg = {"hsv_h_bins": 36, "ab_bins": 32, "ab_range": [-80, 80]}
    out = colour.histograms(np.array([[0, 255, 0]] * 7 + [[255, 0, 0]] * 3, np.uint8), cfg)
    h = [int(v) for v in out["hist_hsv_h"].split(";")]
    assert len(h) == 36 and h[12] == 7 and h[0] == 3 and sum(h) == 10                     # hue 120 -> bin 12, hue 0 -> bin 0
    a = [int(v) for v in out["hist_a"].split(";")]
    assert len(a) == 32 and a[0] == 7 and a[31] == 3                                      # a* = -86 and +80: the end bins
    assert colour.histograms(np.zeros((0, 3), np.uint8), cfg) == {"hist_hsv_h": None, "hist_a": None, "hist_b": None}


def test_measurement_pixels_exclude_and_count_edge_clipped_dark_and_glare():
    rgb = np.full((60, 60, 3), (40, 110, 50), np.uint8)
    mask = np.zeros((60, 60), bool)
    mask[10:50, 10:50] = True
    rgb[20:25, 20:30] = (255, 255, 255)        # clipped: 50 px
    rgb[30:34, 20:30] = (245, 244, 240)        # glare (bright, unsaturated, not clipped): 40 px
    rgb[36:40, 20:30] = (10, 14, 10)           # very dark shadow: 40 px
    keep, counts = colour.usable_pixels(rgb, mask, PIXELS, glare=True)
    assert counts == {"excluded_edge_px": 40 * 40 - 34 * 34, "excluded_clipped_px": 50, "excluded_dark_px": 40, "excluded_glare_px": 40}
    assert keep.sum() == 34 * 34 - 130 and not keep[22, 25] and not keep[32, 25] and not keep[38, 25] and not keep[11, 11]
    keep, counts = colour.usable_pixels(rgb, mask, PIXELS, glare=False)        # variegated: a white patch is not glare
    assert counts["excluded_glare_px"] == 0 and keep.sum() == 34 * 34 - 90


VARIEGATION = {"single_tone_max_dE": 10.0, "kmeans_iterations": 20, "kmeans_max_px": 50000}


def test_variegation_split_two_tone_and_single_tone():
    rng = np.random.default_rng(2)
    green = np.clip(rng.normal((40, 110, 50), 4, (6000, 3)), 0, 255).astype(np.uint8)
    pale = np.clip(rng.normal((215, 220, 195), 4, (4000, 3)), 0, 255).astype(np.uint8)
    pixels = np.concatenate([green, pale])
    rng.shuffle(pixels)
    split = colour.variegation_split(pixels, VARIEGATION)
    assert split["tone"] == "two_tone" and abs(split["pattern_fraction"] - 0.4) < 0.005
    assert colour.stats(pixels[split["pattern"]])["L_med"] > colour.stats(pixels[~split["pattern"]])["L_med"] + 30   # pattern = pale
    one = colour.variegation_split(green, VARIEGATION)
    assert one["tone"] == "single_tone" and one["pattern"] is None and one["pattern_fraction"] is None
    assert one["cluster_dE"] < VARIEGATION["single_tone_max_dE"]


# ---------------------------------------------------------------- masks: per-instance clean-up, record, shape
def test_two_touching_leaf_masks_stay_two_and_a_hole_is_filled_and_a_speck_removed():
    left, right = np.zeros((100, 140), bool), np.zeros((100, 140), bool)
    left[20:80, 20:70] = True
    right[20:80, 71:120] = True                                   # one pixel apart: touching leaves
    clean_left, clean_right = masks.clean(left, 5, 9), masks.clean(right, 5, 9)
    assert not (clean_left & clean_right).any()                   # cleaned one at a time: still two leaves
    assert abs(int(clean_left.sum()) - int(left.sum())) <= 8 and abs(int(clean_right.sum()) - int(right.sum())) <= 8
    merged = masks.clean(left | right, 5, 9)                      # what must never be done: closing joins them into one
    assert cv2.connectedComponents((left | right).astype(np.uint8))[0] - 1 == 2
    assert cv2.connectedComponents(merged.astype(np.uint8))[0] - 1 == 1

    mask = np.zeros((200, 200), bool)
    mask[40:160, 40:160] = True
    mask[90:110, 90:110] = False               # a hole: a variegation patch the model left out
    mask[10:13, 10:13] = True                  # a speck
    cleaned = masks.clean(mask, open_px=5, close_px=9)
    assert cleaned[90:110, 90:110].all() and not cleaned[10:13, 10:13].any()
    assert abs(int(cleaned.sum()) - 120 * 120) <= 8
    assert masks.too_small(30, (400, 300), min_area_px=400, min_area_frac=0.0002)
    assert masks.too_small(500, (4000, 3000), min_area_px=400, min_area_frac=0.0002)      # 2400 px needed
    assert not masks.too_small(3000, (4000, 3000), min_area_px=400, min_area_frac=0.0002)


def test_kernel_sizes_fixed_or_proportional_to_the_leaf():
    cfg = {"kernel_mode": "fixed_px", "open_px": 5, "close_px": 9, "open_share": 0.02, "close_share": 0.04}
    assert masks.kernel_sizes(100.0, cfg) == (5, 9) and masks.kernel_sizes(1e6, cfg) == (5, 9)
    cfg["kernel_mode"] = "proportional"
    assert masks.kernel_sizes(np.pi * 50 ** 2, cfg) == (2, 4)             # equivalent diameter 100 px
    assert masks.kernel_sizes(np.pi * 500 ** 2, cfg) == (20, 40)          # ten times larger: ten times the kernel
    assert masks.kernel_sizes(np.pi * 10 ** 2, cfg) == (0, 1)             # a tiny mask: both steps off


def leaf_cfg(repo_config: Path | None = None, **mask) -> dict:
    cfg = json.loads((repo_config or common.REPO_ROOT / "config" / "config.example.json").read_text(encoding="utf-8"))["thresholds"]["leaf_colour"]
    cfg["mask"].update(mask)
    return cfg


def test_raw_and_clean_sizes_are_both_kept_and_a_lost_tip_is_flagged():
    mask = np.zeros((120, 220), bool)
    mask[40:70, 20:50] = True                  # the blade: 30 x 30 = 900 px
    mask[53:57, 50:170] = True                 # a thin tip: 4 x 120 = 480 px, which opening removes
    polygons = masks.mask_to_polygons(mask, 0.0, 0.0)
    cfg = leaf_cfg(kernel_mode="fixed_px", open_px=7, close_px=3, min_area_px=100, min_area_frac=0.0)
    out = features.prepare_mask(polygons, (220, 120), cfg, tomato_filters=False, score=None)
    assert out["removed"] is None and out["kernel"] == (7, 3)
    assert abs(out["raw_shape"]["area_px"] - 1380) <= 30 and abs(out["shape"]["area_px"] - 900) <= 30
    assert out["raw_shape"]["length_px"] > 140 and out["shape"]["length_px"] < 45
    assert out["change_large"] is True                             # 35 % of the area went: past the declared 10 %
    fields = features.shape_fields(out, (220, 120), None)
    assert fields["area_px_raw"] > fields["area_px_clean"] == fields["area_px"] and fields["length_px_raw"] > fields["length_px_clean"]
    blade = masks.mask_to_polygons(mask & (np.arange(220) < 50)[None, :], 0.0, 0.0)
    assert features.prepare_mask(blade, (220, 120), cfg, False, None)["change_large"] is False


def test_shape_of_a_disc_and_of_a_bar():
    yy, xx = np.mgrid[:260, :260]
    disc = (xx - 130) ** 2 + (yy - 130) ** 2 <= 100 ** 2
    shape = masks.shape(disc)
    assert abs(shape["area_px"] - np.pi * 100 ** 2) / (np.pi * 100 ** 2) < 0.01
    assert abs(shape["circularity"] - 1) < 0.03 and abs(shape["solidity"] - 1) < 0.02 and shape["eccentricity"] < 0.05
    assert abs(shape["length_px"] - 200) < 3 and abs(shape["width_px"] - 200) < 3 and shape["elongation"] < 1.02
    assert abs(shape["perimeter_px"] - 2 * np.pi * 100) / (2 * np.pi * 100) < 0.02 and abs(shape["convex_area_px"] - np.pi * 100 ** 2) / (np.pi * 100 ** 2) < 0.02
    assert abs(shape["centroid_x"] - 130) < 0.5 and abs(shape["centroid_y"] - 130) < 0.5
    bar = np.zeros((100, 400), bool)
    bar[40:60, 20:380] = True                  # 360 x 20: a rachis-like mask
    shape = masks.shape(bar)
    assert shape["elongation"] > 15 and shape["circularity"] < 0.3 and shape["eccentricity"] > 0.99 and shape["solidity"] > 0.98
    assert min(shape["orientation_deg"], 180 - shape["orientation_deg"]) < 1          # lying along x
    assert abs(masks.shape(bar.T)["orientation_deg"] - 90) < 1
    assert masks.touches_border(bar, (0, 0), (400, 100)) is False
    assert masks.touches_border(bar, (-20, 0), (360, 100)) is True      # its left end is at x = 0
    l_shape = np.zeros((100, 100), bool)
    l_shape[10:90, 10:30] = True
    l_shape[70:90, 10:90] = True
    assert masks.shape(l_shape)["solidity"] < 0.7                       # a concave shape is well below 1


def test_crop_mask_matches_the_full_raster():
    polygon = [[50.0, 40.0], [120.0, 45.0], [110.0, 100.0], [60.0, 95.0]]
    crop, (left, top) = masks.crop_mask([polygon], (400, 300), pad=10)
    full = masks.polygons_to_mask([polygon], (400, 300))
    back = np.zeros_like(full)
    back[top:top + crop.shape[0], left:left + crop.shape[1]] = crop
    assert (back == full).all() and (left, top) == (40, 30)


# ---------------------------------------------------------------- texture
def test_glcm_of_a_flat_patch_and_of_a_checker_patch():
    cfg = {"levels": 32, "distances_px": [1], "angles_deg": [0, 90]}
    full = np.ones((40, 40), bool)
    flat = texture.features(np.full((40, 40), 100, np.uint8), full, cfg)
    assert flat == {"glcm_contrast": 0.0, "glcm_energy": 1.0, "glcm_homogeneity": 1.0, "glcm_correlation": 1.0}     # the maxima
    yy, xx = np.mgrid[:40, :40]
    checker = (((yy + xx) % 2) * 255).astype(np.uint8)
    out = texture.features(checker, full, cfg)
    assert out["glcm_contrast"] == 31 ** 2 and abs(out["glcm_energy"] - np.sqrt(0.5)) < 1e-9             # every neighbour pair is 0 next to 31
    assert abs(out["glcm_homogeneity"] - 1 / (1 + 31 ** 2)) < 1e-9 and abs(out["glcm_correlation"] + 1) < 1e-9
    default = leaf_cfg()["texture"]
    assert texture.features(checker, full, default)["glcm_contrast"] > 100 > texture.features(np.full((40, 40), 100, np.uint8), full, default)["glcm_contrast"]
    # pixels outside the mask do not count: a flat leaf on a busy background is still flat
    busy = checker.copy()
    inside = np.zeros((40, 40), bool)
    inside[10:30, 10:30] = True
    busy[inside] = 100
    assert texture.features(busy, inside, cfg)["glcm_homogeneity"] == 1.0
    assert texture.features(busy, np.zeros((40, 40), bool), cfg) == {f"glcm_{k}": None for k in texture.PROPERTIES}


# ---------------------------------------------------------------- change over time
def plant_row(session, **changes):
    row = {"session_id": session, "plant_id": "alo_01", "photo_id": "", "mask_source": "human", "model_name": "", "model_version": "",
           "phone_model": "iPhone 15", "light": "lamp", "L_med": 40.0, "a_med": -30.0, "b_med": 25.0, "leaf_count": 4}
    row.update(changes)
    return row


def test_delta_e_is_null_with_a_reason_when_phone_model_or_light_differ():
    first = plant_row("20261101_s1")
    value, reason = features.delta_e_gate(first, plant_row("20261108_s2", L_med=45.0))
    assert reason is None and abs(value - colour.delta_e2000((40, -30, 25), (45, -30, 25))) < 1e-9
    assert features.delta_e_gate(first, plant_row("s2", phone_model="Galaxy S24")) == (None, "phone_model_differs")
    assert features.delta_e_gate(first, plant_row("s2", light="window")) == (None, "light_differs")
    assert features.delta_e_gate(first, plant_row("s2", light="")) == (None, "light_unknown")
    assert features.delta_e_gate(first, plant_row("s2", model_version="v2")) == (None, "model_version_differs")
    assert features.delta_e_gate(None, first) == (None, "no_previous_session")
    assert features.delta_e_gate(first, plant_row("s2", plant_id="unknown")) == (None, "plant_unknown")


def test_both_change_values_are_gated_against_the_previous_and_the_first_session():
    rows = [plant_row("20261115_s3", L_med=44.0, leaf_count=3), plant_row("20261101_s1"), plant_row("20261108_s2", light="window", leaf_count=5),
            plant_row("20261108_s2", plant_id="alo_02"), plant_row("20261122_s4", L_med=46.0, leaf_count=6)]
    features.recompute_over_time(rows)
    by = {(r["plant_id"], r["session_id"]): r for r in rows}
    s1, s2, s3, s4 = (by[("alo_01", s)] for s in ("20261101_s1", "20261108_s2", "20261115_s3", "20261122_s4"))
    assert s1["dE_reason"] == "no_previous_session" and s1["first_reason"] == "is_first_session" and s1["dE_first_uncorrected"] is None
    # s2 was taken under another light: neither value is computed, each with the reason
    assert (s2["dE_prev_uncorrected"], s2["dE_reason"], s2["dE_prev_session"]) == (None, "light_differs", "20261101_s1")
    assert (s2["dE_first_uncorrected"], s2["first_reason"], s2["leaf_count_diff_first"]) == (None, "light_differs", None)
    # s3: its previous session (s2) does not match, its first session (s1) does
    assert s3["dE_reason"] == "light_differs" and s3["first_reason"] is None and s3["first_session"] == "20261101_s1"
    assert abs(s3["dE_first_uncorrected"] - colour.delta_e2000((40, -30, 25), (44, -30, 25))) < 1e-9 and s3["leaf_count_diff_first"] == -1
    # s4: both match
    assert abs(s4["dE_prev_uncorrected"] - colour.delta_e2000((44, -30, 25), (46, -30, 25))) < 1e-9 and s4["leaf_count_diff_first"] == 2
    assert [r["leaf_count_keep"] for r in (s1, s2, s3, s4)] == [4, 5, 5, 6]                    # never goes down
    assert by[("alo_02", "20261108_s2")]["dE_reason"] == "no_previous_session"
    other_phone = [plant_row("s1"), plant_row("s2", phone_model="Galaxy S24"), plant_row("s3", model_version="v2")]
    features.recompute_over_time(other_phone)
    assert [(r["dE_reason"], r["first_reason"]) for r in other_phone[1:]] == [("phone_model_differs", "phone_model_differs"),
                                                                              ("phone_model_differs", "model_version_differs")]


# ---------------------------------------------------------------- feature tables, end to end
def paint_leaf_photo(repo: dict) -> None:
    """The foliage photo of the fixture with the demo scene painted on it; the first leaf is two-tone."""
    image = Image.new("RGB", (W, H), (25, 30, 28))
    pen = ImageDraw.Draw(image)
    w, h = W / 100, H / 100
    for x1, y1, x2, y2 in ((30, 30, 48, 50), (52, 34, 70, 52), (40, 54, 60, 72), (4, 4, 16, 16), (88, 88, 98, 98)):
        pen.ellipse([x1 * w, y1 * h, x2 * w, y2 * h], fill=(40, 110, 50))
    pen.rectangle([30 * w, 30 * h, 39 * w, 50 * h], fill=(25, 30, 28))
    pen.pieslice([30 * w, 30 * h, 48 * w, 50 * h], 90, 270, fill=(215, 220, 195))        # the left half of leaf 1 is pale
    image.save(repo["session"] / "raw" / "a1.png")
    (repo["session"] / "raw" / "a1.jpg").unlink()


def run_features(repo: dict, masks_arg: str, run_id: str, capsys) -> tuple[int, dict]:
    return call(features, ["--config", str(repo["config"]), "--session", "20261101_s1", "--masks", masks_arg, "--run-id", run_id], capsys)


def read_csv(repo: dict, name: str) -> list[dict]:
    return features.read_table(repo["root"] / "data" / "features" / name)


@pytest.fixture
def labelled(repo, capsys) -> dict:
    """The fixture session with a painted foliage photo and a finished human answer for it."""
    paint_leaf_photo(repo)
    propose_demo(repo, "foliage_leaf_mask", repo["session"], capsys)
    doc = proposal(repo, repo["session"], "foliage_leaf_mask", "a1")
    answer = page_answer(doc, {o["id"]: "accept" for o in doc["objects"] if o["cls"] == "leaf"})
    for o, stage in zip([o for o in answer["objects"] if o["cls"] == "leaf"], ("mature", "old", "shoot", "mature", "mature")):
        o["stage"] = stage
    save_answer(repo, answer)
    return repo


VALUE_KEYS = features.SHAPE_KEYS + features.STAT_KEYS + features.PIXEL_KEYS + features.TEXTURE_KEYS + ["a_rel", "b_rel", "g_rel", "exg_rel",
                                                                                                    "pattern_fraction", "hist_hsv_h"]


def test_leaf_rows_from_human_masks_and_no_values_for_a_dropped_leaf(labelled, capsys):
    raw_before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (labelled["session"] / "raw").iterdir()}
    code, out = run_features(labelled, "human", "r1", capsys)
    assert code == 0 and out["leaf_rows"] == 5 and out["kept"] == 3 and out["dropped_centre_plant"] == 2 and out["analysis_modes"] == {"centre_only": 1}
    rows = read_csv(labelled, "leaf_features.csv")
    assert list(rows[0]) == features.LEAF_COLUMNS
    kept = [r for r in rows if r["kept"] == "kept"]
    dropped = [r for r in rows if r["kept"] != "kept"]
    assert sorted(r["kept"] for r in dropped) == ["dropped:far_from_centre_canopy", "dropped:in_other_canopy"]
    for r in dropped:                          # a dropped leaf keeps its row and the reason, and has no value at all
        assert all(r[k] == "" for k in VALUE_KEYS)
    for r in rows:
        assert r["colour_level"] == "uncorrected" and r["value_status"] == "estimate" and r["mask_source"] == "human"
        assert r["group"] == "variegated" and r["model_name"] == "" and r["run_id"] == "r1" and r["analysis_mode"] == "centre_only"
    # the photo's plant_id belongs to the centre plant; a leaf of another canopy, or of none, is not that plant
    assert {(r["plant_id"], r["is_centre"], r["canopy_id"]) for r in kept} == {("alo_01", "true", "o001")}
    assert sorted((r["plant_id"], r["is_centre"], r["canopy_id"]) for r in dropped) == [("unknown", "false", ""), ("unknown", "false", "o005")]
    two_tone = next(r for r in kept if r["pattern_fraction"])
    assert abs(float(two_tone["pattern_fraction"]) - 0.5) < 0.06 and "variegation_split_assumed" in two_tone["flags"]
    assert float(two_tone["pattern_L_med"]) > 80 and float(two_tone["green_L_med"]) < 50 and float(two_tone["green_a_med"]) < -20
    plain = [r for r in kept if not r["pattern_fraction"]]
    assert len(plain) == 2 and all("single_tone" in r["flags"] and r["green_L_med"] == "" for r in plain)
    assert all(abs(float(r["L_med"]) - 40.9) < 1.5 and 120 < float(r["h_med"]) < 150 for r in plain)       # (40, 110, 50) is L* 40.9
    assert all(abs(float(r["G_mean"]) - 110) < 3 and abs(float(r["hsv_h_mean"]) - 128.6) < 3 and abs(float(r["exg_mean"]) - 0.65) < 0.03 for r in plain)
    assert all(abs(float(r["a_rel"])) < 2 and abs(float(r["g_rel"])) < 0.02 for r in kept)   # the green parts agree with the plant's median
    for r in plain:                            # shape, sizes and pixel counts are all there, in pixels
        assert float(r["area_px_raw"]) > 0 and float(r["area_px_clean"]) == float(r["area_px"]) and float(r["length_px_raw"]) > 0
        assert 0.9 < float(r["solidity"]) <= 1 and float(r["circularity"]) > 0.85 and 0 < float(r["area_frac"]) < 0.05
        assert 0 < float(r["dist_from_image_centre_frac"]) < 1 and float(r["dist_from_canopy_centre_px"]) > 0
        assert int(r["n_px_colour"]) > 0 and int(r["excluded_edge_px"]) > 0 and r["excluded_dark_px"] == "0"
        assert len(r["hist_hsv_h"].split(";")) == 36 and float(r["glcm_homogeneity"]) > 0.9             # a flat painted leaf
    assert [r["leaf_stage"] for r in rows] == ["mature", "old", "shoot", "mature", "mature"]
    assert set(out["by_stage"]) == {"mature", "old", "shoot"}

    plants = read_csv(labelled, "plant_summary.csv")
    assert len(plants) == 1 and list(plants[0]) == features.PLANT_COLUMNS
    assert plants[0]["leaves_used"] == "3" and plants[0]["leaf_count"] == "3" and plants[0]["is_centre"] == "true"
    assert plants[0]["dropped_centre_plant"] == "1"        # the far leaf; the neighbour's leaf is booked on the neighbour
    assert plants[0]["leaf_count_keep"] == "3" and plants[0]["leaf_count_keep_reason"] == ""
    assert plants[0]["dE_prev_uncorrected"] == "" and plants[0]["dE_reason"] == "no_previous_session" and plants[0]["first_reason"] == "is_first_session"

    photos = read_csv(labelled, "photo_quality.csv")              # every readable photo of the session, also the one without masks
    assert list(photos[0]) == features.QUALITY_COLUMNS and [p["photo_id"] for p in photos] == ["a1", "t1"]
    assert photos[0]["source_format"] == "PNG" and photos[1]["source_format"] == "JPEG" and photos[1]["phone_model"] == ""   # no EXIF in the fixture
    assert (photos[0]["width"], photos[0]["height"], photos[0]["source_bit_depth"]) == (str(W), str(H), "8")
    assert all(p["flags"] == "profile_assumed_srgb" and p["illuminant_label"] == "estimate_grey_world" and p["blur_laplacian_var"] for p in photos)
    assert photos[0]["noise_std_background"] != "" and photos[1]["noise_std_background"] == ""        # no canopy known for t1
    assert out["photos_in_quality_table"] == 2 and out["photos_skipped"] == [{"photo_id": "t1", "reason": "no finished human answer"}]

    contract = (labelled["root"] / "runs" / "r1" / "CONTRACT.md").read_text(encoding="utf-8")
    assert '`kernel_mode`: "proportional"' in contract and "uncorrected" in contract and "not confirmed by the owner" in contract
    assert "Two branches" in contract and '"on": false' in contract
    assert (labelled["root"] / "data" / "work" / "20261101_s1" / "srgb" / "a1.png").is_file()
    assert {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (labelled["session"] / "raw").iterdir()} == raw_before


def comparable(row: dict) -> dict:
    return {k: v for k, v in row.items() if k != "run_id"}


def test_an_enhanced_segmentation_copy_does_not_change_any_measured_value(labelled, capsys):
    assert run_features(labelled, "human", "off", capsys)[0] == 0
    plain = [comparable(r) for r in read_csv(labelled, "leaf_features.csv")]
    plain_quality = [comparable(r) for r in read_csv(labelled, "photo_quality.csv")]
    config = json.loads(labelled["config"].read_text(encoding="utf-8"))
    config["segcopy"]["clahe"]["on"], config["segcopy"]["median"]["on"] = True, True
    common.write_json(labelled["config"], config)
    code, out = run_features(labelled, "human", "on", capsys)
    assert code == 0 and out["segmentation_copy"] == {"clahe": "L", "median": 3}
    assert [comparable(r) for r in read_csv(labelled, "leaf_features.csv")] == plain            # same masks, same numbers
    assert [comparable(r) for r in read_csv(labelled, "photo_quality.csv")] == plain_quality


def test_running_a_session_twice_gives_the_same_row_count_in_every_table(labelled, capsys):
    assert run_features(labelled, "human", "r1", capsys)[0] == 0
    tables = ("leaf_features.csv", "plant_summary.csv", "photo_quality.csv")
    first = [len(read_csv(labelled, name)) for name in tables]
    code, out = run_features(labelled, "human", "r2", capsys)
    assert code == 0 and [len(read_csv(labelled, name)) for name in tables] == first == [5, 1, 2]
    assert {r["run_id"] for name in tables for r in read_csv(labelled, name)} == {"r2"}        # replaced, not appended
    code, out = run_features(labelled, "human", "r2", capsys)                                   # a contract is never overwritten
    assert code == common.EXIT_BAD_CONFIG and "CONTRACT.md" in out["error"]


def write_registry(repo: dict, entries: list) -> None:
    path = repo["root"] / "models" / "registry.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    common.write_json(path, entries)


def test_a_model_sourced_row_needs_a_registered_model_with_a_version(labelled, capsys):
    write_registry(labelled, [])
    code, out = run_features(labelled, "demo", "m1", capsys)
    assert code == common.EXIT_BAD_CONFIG and "not in the registry" in out["error"]
    write_registry(labelled, [{"name": "demo", "version": None}])
    code, out = run_features(labelled, "demo", "m2", capsys)
    assert code == common.EXIT_BAD_CONFIG and "no version" in out["error"]
    assert read_csv(labelled, "leaf_features.csv") == []

    write_registry(labelled, [{"name": "demo", "version": "v0", "status": "unscored"}])
    code, out = run_features(labelled, "demo", "m3", capsys)
    assert code == 0 and out["leaf_rows"] == 5
    rows = read_csv(labelled, "leaf_features.csv")
    assert {(r["mask_source"], r["model_name"], r["model_version"], r["model_status"]) for r in rows} == {("model", "demo", "v0", "unscored")}
    assert run_features(labelled, "human", "h1", capsys)[0] == 0          # human rows sit beside the model rows
    assert len(read_csv(labelled, "leaf_features.csv")) == 10


def test_a_null_parameter_stops_the_tool_and_names_the_key(labelled, capsys):
    config = json.loads(labelled["config"].read_text(encoding="utf-8"))
    config["thresholds"]["leaf_colour"]["mask"]["close_share"] = None
    config["thresholds"]["leaf_colour"]["pixels"]["dark_v_max"] = None
    common.write_json(labelled["config"], config)
    code, out = run_features(labelled, "human", "r1", capsys)
    assert code == common.EXIT_BAD_CONFIG
    assert out["missing_keys"] == ["thresholds.leaf_colour.mask.close_share", "thresholds.leaf_colour.pixels.dark_v_max"]


# ---------------------------------------------------------------- H2 check
def leaflet_answer(repo: dict, capsys, verdicts: list[str], tray_pos: int | None = None) -> None:
    propose_demo(repo, "tomato_leaf_check", repo["session"], capsys)
    doc = proposal(repo, repo["session"], "tomato_leaf_check", "t1")
    leaves = [o["id"] for o in doc["objects"] if o["cls"] != "canopy"]
    next(o for o in doc["objects"] if o["id"] == leaves[-1])["score"] = 0.2      # the last mask has a low model score
    doc["photo"]["tray_pos"] = tray_pos
    common.write_json(repo["session"] / "proposals" / "tomato_leaf_check" / "t1.json", doc)
    save_answer(repo, page_answer(doc, dict(zip(leaves, verdicts))))


def test_h2_shares_without_a_gate_give_no_verdict(repo, capsys):
    leaflet_answer(repo, capsys, ["whole_leaflet", "whole_leaflet", "merged", "fragment", "not_a_leaf"])
    code, out = call(h2_check, ["--config", str(repo["config"])], capsys)
    assert code == 0 and out["photos"] == 1 and out["plants"] == ["tom_01"] and out["per_tray"] == {}
    assert out["before_filters"]["masks"] == 5 and out["before_filters"]["not_a_leaf"]["share"] == 0.2
    assert out["before_filters"]["whole_leaflet"] == {"n": 2, "share": 0.4, "wilson95": h2_check.wilson(2, 5)}
    assert out["after_filters"]["masks"] == 4 and out["removed_by_filter"] == {"low_score": {"not_a_leaf": 1}}
    assert out["after_filters"]["not_a_leaf"]["share"] == 0.0
    assert out["gate"]["verdict"] is None and "not confirmed" in out["gate"]["reason"]
    low, high = h2_check.wilson(14, 100)
    assert 0.08 < low < 0.09 and 0.22 < high < 0.23                 # 14 of 100: about 8.5 % to 22.1 %


def test_tray_photos_are_reported_per_tray_with_the_m1_flag(repo, capsys):
    leaflet_answer(repo, capsys, ["whole_leaflet", "not_a_leaf", "whole_leaflet", "fragment", "merged"], tray_pos=5)
    out = call(h2_check, ["--config", str(repo["config"])], capsys)[1]
    assert list(out["per_tray"]) == ["tray_2"] and out["per_tray"]["tray_2"]["flags"] == ["m1_trained_on_this_tray"]
    assert out["per_tray"]["tray_2"]["photos"] == 1 and out["per_tray"]["tray_2"]["before_filters"]["masks"] == 5
    assert out["per_tray"]["tray_2"]["after_filters"]["not_a_leaf"] == out["after_filters"]["not_a_leaf"]
    leaflet_answer(repo, capsys, ["whole_leaflet"] * 5, tray_pos=2)                  # tray 1: M1 was not trained on it
    assert call(h2_check, ["--config", str(repo["config"])], capsys)[1]["per_tray"]["tray_1"]["flags"] == []


def test_a_failed_gate_says_fine_tune_needed_and_marks_h2_rows_below_gate(repo, capsys):
    config = json.loads(repo["config"].read_text(encoding="utf-8"))
    config["thresholds"]["tomato_leaf_check"]["max_not_a_leaf_share"] = 0.14        # as if the owner had confirmed it
    common.write_json(repo["config"], config)
    leaflet_answer(repo, capsys, ["whole_leaflet", "not_a_leaf", "not_a_leaf", "fragment", "merged"])
    code, out = call(h2_check, ["--config", str(repo["config"])], capsys)
    assert out["gate"]["verdict"] == "fail" and out["gate"]["message"] == "fine-tune needed"
    assert out["after_filters"]["not_a_leaf"]["share"] == 0.5

    # H2 rows of the session are then written with model_status = below_gate
    write_registry(repo, [{"name": "h2_tomato", "version": "test-1", "status": "unscored"}])
    path = repo["session"] / "proposals" / "tomato_leaf_check" / "t1.json"
    doc = json.loads(path.read_text(encoding="utf-8"))
    doc["provider"]["name"] = "h2_tomato"                          # the demo proposal stands in for an H2 one
    common.write_json(path, doc)
    code, out = run_features(repo, "h2_tomato", "h2", capsys)
    assert code == 0 and out["model_status"] == "below_gate"
    rows = read_csv(repo, "leaf_features.csv")
    assert rows and {r["model_status"] for r in rows} == {"below_gate"} and {r["crop"] for r in rows} == {"tomato"}
    assert all("trichome_grey" in r["flags"] for r in rows)         # tomato: the indices are reported, with the warning
    assert out["removed_by_filter"] == {"low_score": 1} and out["removed_by_filter_per_crop"] == {"tomato": {"low_score": 1}}
