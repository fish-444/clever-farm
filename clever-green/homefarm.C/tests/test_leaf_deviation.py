"""Leaf self-deviation v2.1 on synthetic leaves (decision C40)."""

import cv2
import numpy as np
import pytest

from phone_analysis import leaf_deviation as ld

H, W = 300, 400
YY, XX = np.mgrid[:H, :W]
MASK = ((XX - 200) / 170) ** 2 + ((YY - 150) / 120) ** 2 <= 1
PATCH = MASK & ((XX - 200) ** 2 + (YY - 150) ** 2 < 40 ** 2)


@pytest.fixture(scope="module")
def params():
    return ld.load_params()


def leaf(base=(60, 120, 50), seed=0):
    img = np.zeros((H, W, 3), float)
    img[:] = base
    return img + np.random.default_rng(seed).normal(0, 2, img.shape)


def run(img, params, mask=MASK):
    return ld.measure(np.clip(img, 0, 255).astype(np.uint8), mask, params)


def test_uniform_green_has_no_deviation(params):
    r = run(leaf(), params)
    assert r["measured"] and r["version"] == "v2.1"
    assert r["abnormal"] == 0 and r["fractions"]["normal"] > 0.99
    assert len(r["edge_centre"]["profile"]) == 10 and len(r["tip_base"]["profile"]) == 10
    assert len(r["params_sha256"]) == 64


def test_yellow_rim_is_yellow_and_sits_at_the_edge(params):
    img = leaf()
    dist = cv2.distanceTransform(MASK.astype(np.uint8), cv2.DIST_L2, 5)
    img[MASK & (dist < 0.15 * dist.max())] = (170, 165, 45)
    r = run(img, params)
    assert 0.15 < r["fractions"]["yellow"] < 0.3
    assert r["fractions"]["brown"] == 0 and r["fractions"]["pale"] == 0
    assert r["edge_centre"]["yellow_edge"] > 0.5 and r["edge_centre"]["yellow_centre"] == 0
    assert r["edge_centre"]["profile"][0]["yellow"] > 0.9 and r["edge_centre"]["profile"][-1]["yellow"] == 0


def test_bright_low_chroma_patch_is_pattern_or_sheen_not_abnormal(params):
    img = leaf()
    img[PATCH] = (190, 200, 190)
    r = run(img, params)
    assert r["abnormal"] == 0
    assert r["fractions"]["pattern_or_sheen"] == pytest.approx(PATCH.sum() / MASK.sum(), abs=0.01)


def test_brightness_gradient_alone_gives_about_zero_abnormal(params):
    img = leaf() * (0.75 + 0.5 * XX / W)[..., None]
    r = run(img, params)
    assert r["abnormal"] < 0.01
    assert r["shading"]["L_std_after"] < r["shading"]["L_std_before"]


def test_darker_patch_is_shade_not_brown(params):
    img = leaf()
    img[PATCH] = (35, 72, 30)                      # same hue, darker
    r = run(img, params)
    assert r["fractions"]["brown"] == 0 and r["abnormal"] == 0
    assert r["fractions"]["shade_or_dark"] == pytest.approx(PATCH.sum() / MASK.sum(), abs=0.01)


def test_brown_patch_needs_the_hue_to_move_toward_red(params):
    img = leaf()
    img[PATCH] = (120, 85, 45)
    r = run(img, params)
    assert r["fractions"]["brown"] == pytest.approx(PATCH.sum() / MASK.sum(), abs=0.01)
    assert r["blobs"]["brown"]["count"] == 1


def test_tip_is_the_narrow_end(params):
    # teardrop: wide at the left, pointed at the right
    t = (XX - 40) / 320.0
    half = 110 * np.sqrt(np.clip(t, 0, 1)) * (1 - np.clip(t, 0, 1)) * 2.2
    mask = (t >= 0) & (t <= 1) & (np.abs(YY - 150) <= half)
    r = run(leaf(), params, mask)
    tip = r["tip_base"]["tip"]
    assert tip["tip_xy"][0] > tip["base_xy"][0]          # the narrow end of this shape is the right one


def test_empty_mask_is_not_measured(params):
    r = ld.measure(np.zeros((10, 10, 3), np.uint8), np.zeros((10, 10), bool), params)
    assert r["measured"] is False and r["reason"]


def test_resolve_overlaps_gives_the_overlap_to_the_higher_confidence_leaf():
    a = np.zeros((10, 10), bool); a[:, :6] = True
    b = np.zeros((10, 10), bool); b[:, 4:] = True
    out, moved = ld.resolve_overlaps([a, b], [0.6, 0.9])
    assert moved == [20, 0]
    assert out[1][:, 4:6].all() and not out[0][:, 4:6].any()
    assert not (out[0] & out[1]).any()


def _two_leaves():
    a = np.zeros((60, 60), bool); a[10:50, 5:35] = True      # left leaf
    b = np.zeros((60, 60), bool); b[10:50, 25:55] = True     # right leaf; overlap = columns 25..34
    return a, b


def test_overlap_goes_to_the_leaf_in_front_even_with_lower_confidence():
    a, b = _two_leaves()
    depth = np.zeros((60, 60), np.float32)
    depth[b] = 5.0                                            # b nearer everywhere, including the overlap
    depth[a & ~b] = 1.0
    out, moved, pairs = ld.resolve_overlaps_by_depth([a, b], [0.9, 0.4], depth, ring_px=5, min_overlap_px=10, min_ring_px=10)
    assert pairs[0]["front"] == 1 and pairs[0]["decided_by"] == "depth"
    assert out[1][10:50, 25:35].all() and not out[0][10:50, 25:35].any()
    assert moved == [400, 0]
    assert not (out[0] & out[1]).any()


def test_overlap_falls_back_to_confidence_without_a_depth_ring():
    a, b = _two_leaves()
    out, moved, pairs = ld.resolve_overlaps_by_depth([a, b], [0.4, 0.9], np.ones((60, 60), np.float32), ring_px=5,
                                                      min_overlap_px=10, min_ring_px=10_000)
    assert pairs[0]["decided_by"] == "confidence" and pairs[0]["front"] == 1
    assert moved == [400, 0]


def test_flat_depth_is_a_tie_and_uses_confidence():
    a, b = _two_leaves()
    out, moved, pairs = ld.resolve_overlaps_by_depth([a, b], [0.9, 0.4], np.ones((60, 60), np.float32), ring_px=5,
                                                      min_overlap_px=10, min_ring_px=10)
    assert pairs[0]["decided_by"] == "confidence" and pairs[0]["front"] == 0
    assert moved == [0, 400]


def test_params_sha_changes_with_a_threshold(params):
    other = {**params, "thresholds": {**params["thresholds"], "T_h_red_deg": {"value": 20.0, "status": "proposed"}}}
    assert ld.params_sha256(other) != ld.params_sha256(params)


def test_mask_solidity_low_for_an_edge_crescent_high_for_a_blade():
    blade = np.zeros((100, 100), np.uint8)
    cv2.ellipse(blade, (50, 50), (40, 25), 30, 0, 360, 1, -1)
    crescent = np.zeros((100, 100), np.uint8)
    cv2.ellipse(crescent, (50, 50), (40, 25), 30, 0, 200, 1, 4)
    assert ld.mask_solidity(blade.astype(bool)) > 0.9
    assert ld.mask_solidity(crescent.astype(bool)) < 0.43
    assert ld.mask_solidity(np.zeros((5, 5), bool)) == 0.0
