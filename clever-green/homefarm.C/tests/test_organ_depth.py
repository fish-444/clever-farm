"""phone_analysis.organ_depth / providers.depth: coordinates, sampling and agreement on synthetic maps (no model)."""

import numpy as np

from phone_analysis import organ_depth as od
from phone_analysis.providers import depth as backends

SAMPLING = {"step_px": 1, "profile_parts": 3, "exclude_inside_leaf_masks": True, "exclude_inside_other_axial": True,
            "exclude_inside_owner_exclude": True}


def test_photo_native_round_trip_with_two_scales():
    xy = np.array([[0, 0], [2999, 3999], [1234.5, 777.25]])
    uv = backends.photo_to_native(xy, (3000, 4000), (686, 518))
    assert np.allclose(backends.native_to_photo(uv, (3000, 4000), (686, 518)), xy)
    assert np.allclose(backends.photo_to_native([[1499.5, 1999.5]], (3000, 4000), (686, 518)), [[258.5, 342.5]])   # centre -> centre


def test_bilinear_is_exact_on_a_ramp():
    v, u = np.mgrid[0:40, 0:60]
    native = (2.0 * u + 0.5 * v).astype(np.float32)
    uv = np.array([[10.25, 3.5], [0, 0], [58.9, 38.1]])
    assert np.allclose(backends.bilinear(native, uv), 2 * uv[:, 0] + 0.5 * uv[:, 1], atol=1e-4)


def test_agreement_recovers_scale_and_shift():
    rng = np.random.default_rng(0)
    ref = rng.random((50, 70)).astype(np.float32)
    a = od.agreement(ref, (ref - 0.3) / 2)
    assert abs(a["scale"] - 2) < 1e-4 and abs(a["shift"] - 0.3) < 1e-4 and a["pearson_after_fit"] > 0.9999 and a["spearman"] > 0.9999


def _ramp(photo_wh, native_hw):
    h, w = native_hw
    v, u = np.mgrid[0:h, 0:w]
    return (u / w).astype(np.float32)               # nearer to the right


def test_line_points_on_a_leaf_or_another_line_are_left_out():
    photo_wh, native_hw = (400, 200), (100, 200)
    native = _ramp(photo_wh, native_hw)
    item = {"crop": [100, 0, 300, 200]}            # a 200 x 200 crop of the 400 x 200 photo
    answer = {"axial": [{"axial_id": "a1", "organ": "petiole", "width_px": 6, "points": [[10, 100], [190, 100]]},
                        {"axial_id": "a2", "organ": "petiole", "width_px": 6, "points": [[100, 10], [100, 190]]}],
              "exclude": []}
    leaf = [{"leaf_id": "L1", "polygons": [[[150, 80], [195, 80], [195, 120], [150, 120]]]}]
    out = od.item_samples(native, photo_wh, item, answer, leaf, SAMPLING)
    a1 = out["lines"][0]["centreline"]
    assert a1["points"] == 181
    assert 40 <= a1["left_out"]["leaf"] <= 42           # x 150..190 lies inside the leaf box
    assert 5 <= a1["left_out"]["other_axial"] <= 8      # the crossing with a2 (width 6)
    assert a1["points_used"] == a1["points"] - a1["left_out"]["leaf"] - a1["left_out"]["other_axial"]   # the two blocks do not overlap here
    # used points lie left of the leaf (photo x < 250), so their median is below the ramp value there
    assert a1["along_line"]["median"] < (250 + 0.5) / 400
    prof = a1["profile_base_to_blade"]
    assert prof[0]["median"] < prof[1]["median"] and prof[2]["n"] < prof[0]["n"]   # base -> blade goes right (nearer); blade third mostly under the leaf
    assert out["lines"][0]["band_region"]["native_cells"] > 0 and out["lines"][0]["band_pixels_left_out"] > 0
    assert out["leaves"][0]["n"] > 0 and out["leaves"][0]["median"] > a1["along_line"]["median"]


def test_owner_exclude_region_is_left_out():
    photo_wh, native_hw = (200, 200), (100, 100)
    native = _ramp(photo_wh, native_hw)
    answer = {"axial": [{"axial_id": "a1", "organ": "petiole", "width_px": 4, "points": [[10, 50], [190, 50]]}],
              "exclude": [[[0, 0], [60, 0], [60, 199], [0, 199]]]}
    out = od.item_samples(native, photo_wh, {"crop": [0, 0, 200, 200]}, answer, [], SAMPLING)
    c = out["lines"][0]["centreline"]
    assert 49 <= c["left_out"]["exclude"] <= 52 and c["left_out"]["leaf"] == 0 and not out["leaf_masks_available"]
