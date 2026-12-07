"""phone_analysis.organ_attach: attachment decisions, continuations, lean data and overlaps on synthetic geometry."""

import numpy as np

from phone_analysis import occlusion
from phone_analysis import organ_attach as oa

AC = {"tangent_window_widths": 2, "tangent_window_min_px": 20,
      "blade": {"touch_widths": 1.0, "max_gap_widths": 6.0, "distance_scale_widths": 2.0, "keypoint_support_widths": 2.0},
      "base": {"touch_widths": 1.5, "max_gap_widths": 12.0, "max_gap_line_share": 0.5},
      "continuation": {"max_gap_widths": 15.0, "max_angle_deg": 60, "max_width_ratio": 2.0, "distance_scale_widths": 5.0},
      "tie_share": 0.8, "front_back": {"min_overlap_px": 20, "ring_widths": 3.0, "ring_min_px": 12}, "lean_positions": [0, 0.5, 1]}


def leaf(leaf_id, x0, y0, x1, y1):
    poly = [np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1]], float)]
    return {"leaf_id": leaf_id, "polygons": poly, "centroid": oa.polygon_centroid(poly)}


UP = occlusion.resample([[100, 300], [100, 100]])          # drawn base (bottom) -> blade (top)


def test_end_touching_a_leaf_is_visible_evidence():
    r = oa.blade_end(UP, 10, [leaf("L1", 60, 20, 140, 100)], [], None, {}, 1.0, AC)
    assert r["status"] == "visible_evidence" and r["target"] == "L1" and r["candidates"][0]["hypothesis_path"] is None


def test_end_short_of_a_leaf_is_inferred_with_a_path():
    r = oa.blade_end(UP, 10, [leaf("L1", 60, 20, 140, 70)], [], None, {}, 1.0, AC)     # gap 30 px = 3 widths
    assert r["status"] == "inferred" and r["candidates"][0]["path_status"] == "inferred" and abs(r["candidates"][0]["gap_px"] - 30) < 1


def test_two_equal_leaves_are_unresolved_and_far_leaf_gives_no_attachment():
    two = [leaf("L1", 60, 20, 99, 100), leaf("L2", 101, 20, 140, 100)]
    r = oa.blade_end(UP, 10, two, [], None, {}, 1.0, AC)
    assert r["status"] == "unresolved" and r["outcome"] == "competing_candidates"
    far = oa.blade_end(UP, 10, [leaf("L1", 300, 0, 400, 50)], [], None, {}, 1.0, AC)
    assert far["status"] == "unresolved" and far["outcome"] == "no_supported_attachment" and not far["candidates"]


def test_owner_blade_base_point_breaks_a_tie():
    two = [leaf("L1", 60, 20, 99, 100), leaf("L2", 101, 20, 140, 100)]
    pts = [{"kind": "blade_base", "leaf_id": "L2", "xy": [102, 101]}]
    r = oa.blade_end(UP, 10, two, pts, None, {}, 1.0, AC)
    assert r["target"] == "L2" and r["status"] == "visible_evidence"


def test_base_end_visible_hidden_and_missing():
    assert oa.base_end(UP, 10, {"xy": [100, 305], "visibility": "visible"}, AC)["status"] == "visible_evidence"
    hidden = oa.base_end(UP, 10, {"xy": [100, 305], "visibility": "hidden_by_pot_or_soil"}, AC)
    assert hidden["status"] == "inferred" and hidden["candidates"][0]["path_status"] == "inferred"
    assert oa.base_end(UP, 10, None, AC)["outcome"] == "no_plant_base_point"
    assert oa.base_end(UP, 10, {"xy": [100, 900], "visibility": "visible"}, AC)["status"] == "unresolved"


def test_continuation_joins_collinear_pieces_only():
    a = {"axial_id": "a1", "width_px": 10, "line": occlusion.resample([[100, 400], [100, 250]])}
    b = {"axial_id": "a2", "width_px": 10, "line": occlusion.resample([[100, 200], [100, 50]])}
    c = {"axial_id": "a3", "width_px": 10, "line": occlusion.resample([[105, 240], [300, 240]])}     # turns 90 degrees
    found = {(x["from"], x["to"]) for x in oa.continuations([a, b, c], AC)}
    assert ("a1", "a2") in found and ("a1", "a3") not in found and ("a2", "a1") not in found
    rec = [x for x in oa.continuations([a, b], AC) if x["from"] == "a1"][0]
    assert rec["status"] == "inferred" and rec["hypothesis_path"][0] == [100.0, 250.0]


def test_lean_angles_and_sag_sign():
    straight = oa.lean(UP, 10, AC, None)
    assert all(abs(v) < 1e-6 for v in straight["angle_from_vertical_deg"].values())
    assert abs(straight["sag"]["px"]) < 1e-6 and straight["curvature"]["total_turning_deg"] < 1e-6
    bent = occlusion.resample([[100, 300], [100, 200], [200, 250]])                                 # up, then right and down
    r = oa.lean(bent, 10, AC, [100, 300])
    assert r["angle_from_vertical_deg"]["0"] == 0.0 and r["angle_from_vertical_deg"]["1"] > 90
    assert r["sag"]["px"] > 0 and r["curvature"]["total_turning_deg"] > 90


def test_overlap_of_a_line_over_a_leaf_gives_values_with_unresolved_status():
    shape = (200, 200)
    native = np.tile(np.linspace(0, 1, 100, dtype=np.float32), (100, 1))      # nearer to the right
    organs_list = [{"id": "L1", "kind": "leaf", "box": oa.poly_box([[[20, 20], [120, 20], [120, 180], [20, 180]]], shape), "width_px": None},
                   {"id": "a1", "kind": "line", "box": oa.line_box([[60, 100], [190, 100]], 8, shape), "width_px": 8}]
    out = oa.overlaps(organs_list, shape, native, (200, 200), [0, 0, 200, 200], AC["front_back"], 1.0)
    assert len(out) == 1 and out[0]["status"] == "unresolved" and out[0]["overlap_px"] > 300
    assert out[0]["values"]["nearer_by_depth"] == "a1"                       # the line's ring lies further right
