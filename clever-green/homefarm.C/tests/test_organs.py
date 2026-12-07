"""phone_analysis.organs: answers, line keys and one item's graph from a page-shaped answer (phase G1)."""

import json

import pytest

pytest.importorskip("skan")

from phone_analysis import organs   # noqa: E402

CFG = organs.load()


def answer(**over):
    base = {"schema": "alocasia-organs-human-1", "task": "alocasia_organs", "item_id": "x_c01", "photo_id": "x", "canopy_id": "x_c01",
            "crop": [1000, 2000, 1300, 2400], "status": "labelled", "axial": [], "plant_base": None, "blade_points": [], "exclude": [],
            "saved_at": "2026-11-29T05:00:00.000Z"}
    return {**base, **over}


def test_line_key_matches_the_page_string():
    # the page builds JSON.stringify([points, width]); this string was produced by organ_page.html in headless Edge
    assert organs.line_key([[1060, 2601], [1060, 2279], [1003, 1931]], 27) == "[[[1060,2601],[1060,2279],[1003,1931]],27]"


def test_read_answers_later_wins_and_cleared_removes(tmp_path):
    folder = tmp_path / "human"
    folder.mkdir()
    (folder / "a.json").write_text(json.dumps(answer(saved_at="2026-11-29T05:00:00Z", status="no_petiole_visible")), encoding="utf-8")
    (folder / "list.json").write_text(json.dumps([answer(saved_at="2026-11-29T06:00:00Z"), answer(item_id="y_c01", saved_at="2026-11-29T06:00:00Z"),
                                                  answer(item_id="y_c01", cleared=True, saved_at="2026-11-29T07:00:00Z")]), encoding="utf-8")
    cfg = {**CFG, "page": {**CFG["page"], "human_dir": str(folder)}}
    got = organs.read_answers(cfg)
    assert set(got) == {"x_c01"} and got["x_c01"]["status"] == "labelled"


def test_item_graph_keeps_pieces_apart_and_returns_photo_pixels():
    item = {"item_id": "x_c01", "photo_id": "x", "canopy_id": "x_c01", "kind": "canopy", "crop": [1000, 2000, 1300, 2400]}
    a = answer(axial=[{"axial_id": "a1", "organ": "petiole", "points": [[150, 390], [150, 300]], "width_px": 10, "blade_leaf_id": "x_l001", "proposal": None},
                      {"axial_id": "a2", "organ": "petiole", "points": [[150, 260], [150, 200]], "width_px": 10, "blade_leaf_id": "x_l001", "proposal": None},
                      {"axial_id": "a3", "organ": "axial_unknown", "points": [[20, 380], [20, 300]], "width_px": 8, "blade_leaf_id": None, "proposal": None}],
               plant_base={"xy": [150, 395], "visibility": "hidden_by_pot_or_soil"},
               exclude=[[[0, 280], [60, 280], [60, 400], [0, 400]]])
    parts = [{"leaf_id": "x_l001", "polygons": [[[90, 40], [210, 40], [200, 180], [150, 200], [100, 180]]]}]
    g = organs.item_graph(CFG, item, a, parts)
    pieces = {x["axial_id"]: x for x in g["axial"]}
    assert len(pieces) == 3 and all(len(pieces[k]["skeleton_pruned"]["paths"]) == 1 for k in ("a1", "a2"))   # the hidden gap is not bridged
    ys = [e["xy"][1] for k in ("a1", "a2") for e in pieces[k]["skeleton_pruned"]["endpoints"]]
    assert not any(2262 < y < 2298 for y in ys)                                  # nothing between the two visible pieces
    assert all(1140 <= e["xy"][0] <= 1160 for k in ("a1", "a2") for e in pieces[k]["skeleton_pruned"]["endpoints"])   # crop offset added
    assert pieces["a3"]["skeleton_raw"]["paths"] == [] and pieces["a3"]["flags"] == ["human_line_in_exclude_region"]
    blade = g["blades"][0]
    assert blade["base"]["provenance"] == "geometric_candidate" and abs(blade["base"]["xy"][1] - 2200) <= 3   # nearest axial end: a2's top
    assert blade["tip"]["provenance"] == "geometric_candidate"
