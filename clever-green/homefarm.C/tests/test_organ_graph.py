"""phone_analysis.organ_graph on synthetic masks with known centrelines (prompt of 2026-11-29, section 4.5)."""

import numpy as np
import pytest

pytest.importorskip("skan")   # installed in .venvs/homefarm_c (C39); run these tests with that interpreter

from phone_analysis import organ_graph as og   # noqa: E402

PRUNE = {"prune": {"spur_ratio": 1.0, "support_min_px": 6}}


def nodes(g, kind):
    return [n for n in g["endpoints" if kind == "e" else "junction_regions"]]


def test_straight_bar_one_path_two_ends():
    mask = og.line_mask((60, 200), [[20, 30], [180, 30]], 12)
    rec = og.axial_record(mask, og.Frame(), [], None, PRUNE)
    g = rec["skeleton_raw"]
    assert len(g["paths"]) == 1 and len(nodes(g, "e")) == 2 and not g["junction_regions"]
    ends = sorted(e["xy"][0] for e in g["endpoints"])
    assert ends[0] <= 26 and ends[1] >= 174                                   # within half a width of the drawn ends
    assert abs(g["paths"][0]["length_px"] - 160) <= 12
    assert 9 <= g["paths"][0]["width_px"]["med"] <= 15                       # image-plane width of the drawn 12 px line


def test_curved_path_is_ordered_and_follows_the_arc():
    t = np.linspace(0, np.pi, 60)
    arc = np.stack([100 + 70 * np.cos(t), 100 + 70 * np.sin(t)], 1)
    rec = og.axial_record(og.line_mask((200, 200), arc, 8), og.Frame(), [], None, PRUNE)
    path = rec["skeleton_pruned"]["paths"][0]
    assert len(rec["skeleton_pruned"]["paths"]) == 1
    assert abs(path["length_px"] - np.pi * 70) / (np.pi * 70) < 0.06
    xy = np.asarray(path["coords"])
    radius = np.hypot(xy[:, 0] - 100, xy[:, 1] - 100)
    assert np.abs(radius - 70).max() < 4                                      # every centreline point on the arc
    angle = np.arctan2(xy[:, 1] - 100, xy[:, 0] - 100)
    steps = np.diff(angle)
    assert (steps >= -1e-9).all() or (steps <= 1e-9).all()                    # ordered along the arc


def test_crossing_gives_one_merged_junction_region_and_four_branches():
    mask = og.line_mask((200, 200), [[20, 100], [180, 100]], 10) | og.line_mask((200, 200), [[100, 20], [100, 180]], 10)
    g = og.axial_record(mask, og.Frame(), [], None, PRUNE)["skeleton_raw"]
    assert len(g["junction_regions"]) == 1                                   # neighbouring junction pixels merged
    j = g["junction_regions"][0]["xy"]
    assert abs(j[0] - 100) <= 3 and abs(j[1] - 100) <= 3
    assert len(g["endpoints"]) == 4 and len(g["paths"]) == 4
    assert all(p["kind"] == "junction_endpoint" for p in g["paths"])


def test_gap_from_an_occluder_is_never_bridged():
    mask = og.line_mask((60, 220), [[10, 30], [210, 30]], 10)
    mask[:, 100:120] = False                                                  # a leaf in front hides 20 px
    rec = og.axial_record(mask, og.Frame(), [], None, PRUNE)
    g = rec["skeleton_raw"]
    assert len(g["paths"]) == 2 and len(g["endpoints"]) == 4
    for p in g["paths"]:
        xs = np.asarray(p["coords"])[:, 0]
        assert not ((xs >= 100) & (xs < 120)).any()                          # no centreline point in the gap


def test_pruning_keeps_a_short_true_branch_and_drops_a_spur():
    bar = og.line_mask((120, 240), [[10, 60], [230, 60]], 20)                 # parent: radius about 10
    branch = og.line_mask((120, 240), [[120, 60], [120, 25]], 8)              # sticks out 25 px beyond the parent's edge
    rec = og.axial_record(bar | branch, og.Frame(), [], None, PRUNE)
    side = [d for d in rec["pruning"] if not d["pruned"] and d["protrusion_px"] > 15]
    assert side, rec["pruning"]                                               # the short real branch is kept
    bump = bar.copy()
    bump[47:51, 60:64] = True                                                 # a 3-4 px bulge on the edge makes a spur
    rec = og.axial_record(bump, og.Frame(), [], None, PRUNE)
    raw, pruned = rec["skeleton_raw"], rec["skeleton_pruned"]
    assert len(raw["paths"]) == 3                                             # the spur is in the raw skeleton (kept in the record)
    assert [d["pruned"] for d in rec["pruning"]].count(True) == 1
    assert len(pruned["paths"]) < len(raw["paths"])
    # the same spur is kept when an owner keypoint sits at its end
    spur = next(p for p in raw["paths"] if p["path_id"] == next(d for d in rec["pruning"] if d["pruned"])["path_id"])
    coords = np.asarray(spur["coords"])
    end = coords[-1] if spur["src"].startswith("j") else coords[0]
    kept = og.axial_record(bump, og.Frame(), [end.tolist()], None, PRUNE)
    assert not any(d["pruned"] for d in kept["pruning"])


def test_short_branch_alone_is_not_pruned_for_being_short():
    bar = og.line_mask((80, 240), [[10, 40], [230, 40]], 6)                   # thin parent: radius about 3
    stub = og.line_mask((80, 240), [[120, 40], [120, 25]], 4)                 # 15 px stub: short, but well out of the parent
    rec = og.axial_record(bar | stub, og.Frame(), [], None, PRUNE)
    assert not any(d["pruned"] for d in rec["pruning"])


def test_exclusion_region_removes_candidate_lines():
    mask = og.line_mask((60, 220), [[10, 30], [210, 30]], 10)
    exclusion = og.polygon_mask((60, 220), [[[150, 0], [220, 0], [220, 60], [150, 60]]])
    rec = og.axial_record(mask, og.Frame(), [], exclusion, PRUNE)
    assert rec["excluded_skeleton_px"] > 40
    for p in rec["skeleton_raw"]["paths"]:
        assert (np.asarray(p["coords"])[:, 0] < 150).all()


def test_coordinates_round_trip_through_crop_and_resize():
    frame = og.Frame(x0=812, y0=1430, scale=0.37)
    photo = np.array([[812.0, 1430.0], [2900.5, 3999.25], [1000.0, 2000.0]])
    assert np.allclose(frame.to_photo(frame.to_item(photo)), photo)
    mask = og.line_mask((60, 200), [[20, 30], [180, 30]], 12)
    rec = og.axial_record(mask, og.Frame(x0=500, y0=700), [], None, PRUNE)
    xs = [e["xy"][0] for e in rec["skeleton_raw"]["endpoints"]]
    ys = [e["xy"][1] for e in rec["skeleton_raw"]["endpoints"]]
    assert min(xs) >= 500 + 14 and max(xs) <= 500 + 186 and all(abs(y - 730) <= 2 for y in ys)   # crop offset added back


def test_blade_candidates_owner_points_win_and_geometry_is_labelled():
    blade = og.polygon_mask((200, 200), [[[60, 40], [140, 40], [150, 120], [100, 170], [50, 120]]])
    frame = og.Frame(x0=1000, y0=2000)
    near_end = [[1100.0, 2178.0]]                                             # an axial end just below the blade's lower point
    got = og.blade_candidates(blade, frame, near_end, {}, {"base_max_gap_share": 0.5})
    assert got["base"]["provenance"] == "geometric_candidate" and abs(got["base"]["xy"][1] - 2169) <= 3
    assert got["tip"]["provenance"] == "geometric_candidate" and got["tip"]["xy"][1] < 2060
    owner = og.blade_candidates(blade, frame, near_end, {"base": [1101, 2168], "tip": [1090, 2041]}, {"base_max_gap_share": 0.5})
    assert owner["base"] == {"xy": [1101.0, 2168.0], "provenance": "human"} and owner["tip"]["provenance"] == "human"
    far = og.blade_candidates(blade, frame, [[1900.0, 2900.0]], {}, {"base_max_gap_share": 0.5})
    assert far["base"] is None and far["tip"] is None                         # no axial end near: no candidate


def test_tip_candidate_on_the_crop_border_is_flagged():
    blade = og.polygon_mask((200, 200), [[[60, 0], [140, 0], [150, 120], [100, 170], [50, 120]]])   # cut by the top edge
    got = og.blade_candidates(blade, og.Frame(), [[100.0, 178.0]], {}, {"base_max_gap_share": 0.5})
    assert got["tip"]["flags"] == ["on_crop_border"]
