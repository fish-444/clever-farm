"""Tests of the relative colour features inside a plant mask (plant-state prompt, phase S2)."""

import json

import cv2
import numpy as np

from phone_analysis import colour, common, plant_mask, plant_state

CFG = plant_mask.load()
FC = CFG["features"]
LEAF = json.loads((common.REPO_ROOT / "config" / "config.json").read_text(encoding="utf-8"))["thresholds"]["leaf_colour"]
PIXELS, VARIEGATION = LEAF["pixels"], LEAF["variegation"]
SQ = lambda x, y, s: [[x, y], [x + s, y], [x + s, y + s], [x, y + s]]
GREEN, BROWN, CREAM, GLARE = (60, 120, 50), (120, 75, 40), (225, 220, 195), (246, 246, 246)
CAST_TOLERANCE = 0.02   # allowed change of an off-colour share under a global colour cast (absolute)


def plant(size=400, seed=0):
    """A noisy green disc on a grey table. -> (rgb, mask)"""
    rng = np.random.default_rng(seed)
    rgb = np.full((size, size, 3), 128, np.int16)
    mask = np.zeros((size, size), np.uint8)
    cv2.circle(mask, (size // 2, size // 2), size * 3 // 8, 1, -1)
    rgb[mask.astype(bool)] = GREEN
    rgb += rng.integers(-4, 5, rgb.shape, dtype=np.int16)
    return np.clip(rgb, 0, 255).astype(np.uint8), mask.astype(bool)


def paint(rgb, mask, centre, radius, value):
    spot = np.zeros(mask.shape, np.uint8)
    cv2.circle(spot, centre, radius, 1, -1)
    spot = spot.astype(bool) & mask
    out = rgb.copy()
    out[spot] = value
    return out, spot


def measure(rgb, mask, group="non_variegated", boxes=()):
    return plant_state.measure(rgb, mask, group, FC, PIXELS, VARIEGATION, boxes)


def test_vector_delta_e_is_the_scalar_one():
    rng = np.random.default_rng(1)
    lab = np.column_stack([rng.uniform(0, 100, 200), rng.uniform(-60, 60, 200), rng.uniform(-60, 60, 200)])
    lab[0] = [50, 0, 0]
    for ref in ([45.0, -30.0, 35.0], [50.0, 0.0, 0.0]):
        want = np.array([colour.delta_e2000(ref, p) for p in lab])
        assert np.allclose(plant_state.delta_e2000_to(lab, ref), want, atol=1e-3)


def test_reference_is_the_median_of_the_green_measured_pixels():
    rgb, mask = plant()
    row, _ = measure(rgb, mask)
    keep, _ = colour.usable_pixels(rgb, mask, PIXELS, glare=True)
    want = np.median(colour.srgb_to_lab(rgb[keep]), axis=0)
    assert np.allclose([row["ref_L"], row["ref_a"], row["ref_b"]], want, atol=1e-3)
    assert row["measured_px"] == keep.sum() and row["tone"] == "not_split"
    assert row["offcolour_share_k10"] == 0 and abs(row["dE_p50"]) < 3


def test_pattern_pixels_are_split_off_and_never_count_as_pale():
    rgb, mask = plant()
    rgb, spot = paint(rgb, mask, (200, 200), 60, CREAM)            # a cream pattern in the middle of a variegated plant
    row, layers = measure(rgb, mask, "variegated")
    assert row["tone"] == "two_tone" and abs(row["pattern_share"] - spot.sum() / mask.sum()) < 0.03
    assert layers["pattern"][200, 200] and not layers["pattern"][200, 60]
    assert row["offcolour_share_k10"] < 0.01                       # the pattern is not off-colour: it is not measured at all
    assert row["measured_px"] < row["usable_px"]
    same, _ = measure(rgb, mask, "non_variegated")                  # without the split the same pixels do count
    assert same["offcolour_share_k10"] > 0.15 and same["toward_pale_k10"] > 0.9


def test_brown_tip_gives_offcolour_share_at_the_edge_in_one_component():
    rgb, mask = plant()
    rgb, spot = paint(rgb, mask, (200, 60), 30, BROWN)             # top edge of the disc (the disc spans y = 50..350)
    row, layers = measure(rgb, mask, boxes=[[150, 40, 250, 140], [150, 250, 250, 350]])
    share = spot.sum() / mask.sum()
    assert abs(row["offcolour_share_k10"] - share) < 0.01 and abs(row["offcolour_share_k20"] - share) < 0.01
    assert row["toward_brown_k10"] > 0.95 and row["toward_pale_k10"] < 0.05 and row["toward_yellow_k10"] < 0.05
    assert row["edge_share_k10"] > 5 * row["inside_share_k10"] and row["edge_share_k10"] > share
    assert row["comp_count_k10"] == 1 and row["comp_max_of_offcolour_k10"] > 0.95 and abs(row["comp_max_share_k10"] - share) < 0.01
    assert row["leafbox_n"] == 2 and row["leafbox_max_k10"] > 0.1 and row["leafbox_med_k10"] < row["leafbox_max_k10"]
    assert layers["tint"][70, 200] == 1 and layers["tint"][200, 200] == 0
    assert plant_state.check_image(rgb, mask, layers, FC["check_image"]).size == (400, 400)


def test_global_colour_cast_leaves_the_relative_features_nearly_unchanged():
    rgb, mask = plant()
    rgb, _ = paint(rgb, mask, (200, 60), 30, BROWN)
    cast = np.clip(rgb.astype(np.float64) * [1.10, 1.0, 0.90] + [6, 0, -4], 0, 255).astype(np.uint8)   # warmer light on the whole image
    a, _ = measure(rgb, mask)
    b, _ = measure(cast, mask)
    assert abs(a["ref_b"] - b["ref_b"]) > 2                         # the absolute reference does move
    for k in FC["offcolour_k"]:
        assert abs(a[f"offcolour_share_k{k}"] - b[f"offcolour_share_k{k}"]) <= CAST_TOLERANCE
    assert abs(a["toward_brown_k10"] - b["toward_brown_k10"]) <= CAST_TOLERANCE
    assert abs(a["edge_share_k10"] - b["edge_share_k10"]) <= CAST_TOLERANCE


def test_glare_pixels_are_excluded_not_counted_as_pale():
    rgb, mask = plant()
    rgb, spot = paint(rgb, mask, (200, 200), 40, GLARE)
    row, _ = measure(rgb, mask)
    assert row["excluded_glare_px"] == spot.sum() and row["offcolour_share_k5"] < 0.01
    assert row["measured_px"] == row["usable_px"] == mask.sum() - row["excluded_edge_px"] - spot.sum()


def test_parameters_are_declared_and_hashed():
    assert FC["status"] == "proposed" and FC["check_image"]["k"] in FC["offcolour_k"]
    sha = plant_state.params_sha256(FC, PIXELS, VARIEGATION)
    assert sha != plant_state.params_sha256({**FC, "edge_band_share": 0.2}, PIXELS, VARIEGATION)
    assert sha == plant_state.params_sha256({**FC, "_note": "x"}, PIXELS, VARIEGATION)
    assert plant_state.wilson(0, 64)[0] == 0 and plant_state.wilson(32, 64) == [0.381, 0.619]


# ---------------------------------------------------------------- leaf unit
FL = CFG["features_leaf"]
RECT = lambda x1, y1, x2, y2: [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]
DARK_GREEN, LIGHT_GREEN = (40, 90, 45), (110, 170, 80)


def two_leaves(colours=(DARK_GREEN, LIGHT_GREEN), seed=0):
    """Two touching rectangular leaves, each in its own colour, on a grey table. -> (rgb, label, leaves)"""
    leaves = [{"leaf_id": "a", "source": "own", "polygons": [RECT(20, 20, 200, 380)]}, {"leaf_id": "b", "source": "own", "polygons": [RECT(200, 20, 380, 380)]}]
    label = plant_state.leaf_label_map((400, 400), leaves)
    rgb = np.full((400, 400, 3), 128, np.int16)
    for i, c in enumerate(colours, start=1):
        rgb[label == i] = c
    rgb += np.random.default_rng(seed).integers(-4, 5, rgb.shape, dtype=np.int16)
    return np.clip(rgb, 0, 255).astype(np.uint8), label, leaves


def measure_leaves(rgb, label, leaves, group="non_variegated"):
    return plant_state.measure_leaves(rgb, label, leaves, group, FL, PIXELS, VARIEGATION)


def test_leaf_unit_keeps_the_same_numbers_as_the_plant_unit():
    same = ("percentiles", "histogram", "offcolour_k", "direction", "edge_band_share", "component_min_px", "check_image")
    assert all(FL[k] == FC[k] for k in same) and FL["unit"] == "leaf"


def test_leaves_of_different_green_are_not_off_colour_in_the_leaf_unit():
    rgb, label, leaves = two_leaves()
    plant_row, _ = measure(rgb, label > 0)                           # one reference for the plant: one of the two leaves is "off"
    assert plant_row["offcolour_share_k10"] > 0.4
    row, leaf_rows, _ = measure_leaves(rgb, label, leaves)
    assert row["offcolour_share_k10"] == 0 and row["leaf_n"] == row["leaf_measured_n"] == 2
    assert [r["offcolour_share_k10"] for r in leaf_rows] == [0, 0] and leaf_rows[0]["ref_L"] < leaf_rows[1]["ref_L"]
    assert row["leafref_dE_max"] > 10 and row["leafref_px_share_k5"] == 1.0     # the difference between the leaves is kept, apart
    assert row["measured_px"] == sum(r["measured_px"] for r in leaf_rows)


def test_brown_tip_in_the_leaf_unit_sits_on_one_leaf_and_at_its_edge():
    rgb, label, leaves = two_leaves()
    rgb, spot = paint(rgb, label == 2, (290, 30), 30, BROWN)         # top edge of leaf b, the lighter one (brown is darker than it)
    row, leaf_rows, layers = measure_leaves(rgb, label, leaves)
    assert leaf_rows[0]["offcolour_share_k10"] == 0 and leaf_rows[1]["offcolour_share_k10"] > 0.01
    assert abs(row["offcolour_share_k10"] - spot.sum() / (label > 0).sum()) < 0.01
    assert row["toward_brown_k10"] > 0.95 and row["edge_share_k10"] > 3 * row["inside_share_k10"]   # the spot (r 30) is wider than the band (21 px)
    assert row["leaf_max_k10"] == leaf_rows[1]["offcolour_share_k10"] and row["leaf_med_k10"] < row["leaf_max_k10"]
    assert row["comp_count_k10"] == 1 and layers["tint"][35, 290] == 1 and layers["tint"][200, 110] == 0


def test_a_pale_leaf_is_measured_and_only_the_patch_is_pattern():
    rgb, label, leaves = two_leaves(colours=(DARK_GREEN, (170, 190, 160)))        # leaf b is pale all over: one tone
    rgb, patch = paint(rgb, label == 1, (110, 200), 50, CREAM)                    # leaf a: green with a cream patch
    row, leaf_rows, layers = measure_leaves(rgb, label, leaves, "variegated")
    assert leaf_rows[0]["tone"] == "two_tone" and leaf_rows[1]["tone"] == "single_tone"
    assert layers["pattern"][200, 110] and not layers["pattern"][200, 300] and not layers["pattern"][60, 110]
    assert leaf_rows[1]["measured"] and leaf_rows[1]["measured_px"] == leaf_rows[1]["usable_px"]
    assert abs(row["pattern_share"] - patch.sum() / (label > 0).sum()) < 0.02 and row["offcolour_share_k10"] < 0.01
    assert row["leaf_two_tone_n"] == 1


def test_overlap_goes_to_the_smaller_leaf_and_cut_outs_to_no_leaf():
    leaves = [{"polygons": [RECT(0, 0, 100, 100)]}, {"polygons": [RECT(60, 60, 120, 120)]}]
    label = plant_state.leaf_label_map((150, 150), leaves, [RECT(0, 0, 10, 10)])
    assert label[80, 80] == 2 and label[30, 30] == 1 and label[110, 110] == 2 and label[5, 5] == 0 and label[130, 130] == 0


def test_plant_leaves_add_up_to_the_resolved_mask():
    parts = [{"leaf_id": "l1", "polygons": [SQ(110, 210, 60)], "flags": []}, {"leaf_id": "l2", "polygons": [SQ(150, 240, 80)], "flags": []},
             {"leaf_id": "l3", "polygons": [SQ(250, 350, 20)], "flags": []}]
    proposal = {"crop": [100, 200, 300, 400], "parts": parts, "parts_sha256": plant_mask.parts_sha256(parts)}
    answer = {"crop_id": "x", "verdict": "edited", "proposal_sha256": proposal["parts_sha256"], "removed_parts": ["l3"],
              "merged_parts": [{"leaf_id": "n1", "polygons": [SQ(5, 150, 30)]}], "added": [SQ(150, 5, 40)], "subtracted": [SQ(20, 20, 15)]}
    leaves, cut = plant_state.plant_leaves(answer, proposal)
    assert [(l["leaf_id"], l["source"]) for l in leaves] == [("l1", "own"), ("l2", "own"), ("n1", "merged"), ("x_drawn01", "drawn")]
    label = plant_state.leaf_label_map((200, 200), leaves, cut)
    assert np.array_equal(label > 0, plant_mask.resolve(answer, proposal))


def test_a_leaf_with_too_few_measured_pixels_is_not_measured():
    leaves = [{"leaf_id": "a", "source": "own", "polygons": [RECT(20, 20, 200, 200)]}, {"leaf_id": "tiny", "source": "drawn", "polygons": [RECT(250, 250, 262, 262)]}]
    label = plant_state.leaf_label_map((300, 300), leaves)
    rgb = np.full((300, 300, 3), 128, np.uint8)
    rgb[label > 0] = GREEN
    row, leaf_rows, _ = measure_leaves(rgb, label, leaves)
    assert leaf_rows[1]["reason"] == "too_few_measured_px" and not leaf_rows[1]["measured"]
    assert row["leaf_n"] == 2 and row["leaf_measured_n"] == 1 and row["measured_px"] == leaf_rows[0]["measured_px"]
