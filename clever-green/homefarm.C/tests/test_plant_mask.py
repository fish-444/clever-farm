"""Tests of the plant-mask proposals, the sample and the owner's answers (plant-state prompt, phase S1)."""

import json
import re
from collections import Counter

import numpy as np
import pytest

from phone_analysis import common, plant_mask

CFG = plant_mask.load()
SQUARE = lambda x, y, s: [[x, y], [x + s, y], [x + s, y + s], [x, y + s]]


def test_union_takes_only_the_canopys_own_leaves():
    canopies = [{"canopy_id": "c1", "box": [0, 0, 100, 100]}, {"canopy_id": "c2", "box": [100, 0, 200, 100]}]
    leaves = [{"leaf_id": "l1", "box": [10, 10, 40, 40], "polygons": [SQUARE(10, 10, 30)]},
              {"leaf_id": "l2", "box": [90, 10, 130, 40], "polygons": [SQUARE(90, 10, 40)]},   # centre x = 110 -> c2
              {"leaf_id": "l3", "box": [50, 50, 60, 60], "polygons": []}]                      # empty mask: skipped
    parts = plant_mask.own_parts("c1", canopies, leaves)
    assert [p["leaf_id"] for p in parts] == ["l1"]
    mask = plant_mask.union_mask(parts, [0, 0, 120, 100])
    assert mask.shape == (100, 120) and mask[20, 20] and not mask[20, 100]
    # merge candidates of c1: the leaves it does not own that overlap its crop
    assert [p["leaf_id"] for p in plant_mask.other_parts("c1", canopies, leaves, [0, 0, 120, 100])] == ["l2"]
    assert plant_mask.other_parts("c1", canopies, leaves, [0, 0, 80, 100]) == []


def test_resolve_applies_the_owners_edits_and_refuses_a_changed_proposal():
    parts = [{"leaf_id": "l1", "polygons": [SQUARE(110, 210, 30)], "flags": []}, {"leaf_id": "l2", "polygons": [SQUARE(160, 210, 30)], "flags": []}]
    proposal = {"crop": [100, 200, 300, 400], "parts": parts, "parts_sha256": plant_mask.parts_sha256(parts)}
    answer = {"crop_id": "x", "verdict": "ok", "proposal_sha256": proposal["parts_sha256"], "removed_parts": [], "added": [], "subtracted": []}
    assert np.array_equal(plant_mask.resolve(answer, proposal), plant_mask.union_mask(parts, proposal["crop"]))
    edited = {**answer, "verdict": "edited", "removed_parts": ["l2"], "added": [SQUARE(10, 100, 20)], "subtracted": [SQUARE(10, 10, 10)]}
    mask = plant_mask.resolve(edited, proposal)   # answer polygons are in crop pixels
    assert mask[25, 30] and not mask[15, 15]      # l1 kept, cut-out removed
    assert not mask[20, 70]                       # l2 switched off
    assert mask[110, 20]                          # added leaf
    assert not mask[150, 150]
    merged = plant_mask.resolve({**edited, "merged_parts": [{"leaf_id": "n1", "polygons": [SQUARE(140, 140, 20)]}]}, proposal)
    assert merged[150, 150] and merged[110, 20]   # a neighbour's leaf mask merged in (crop pixels)
    assert plant_mask.resolve({**answer, "verdict": "rejected"}, proposal) is None
    with pytest.raises(ValueError):
        plant_mask.resolve({**answer, "proposal_sha256": "other"}, proposal)


def test_allocate_gives_every_stratum_one_place_and_the_total():
    take = plant_mask.allocate({"a": 100, "b": 10, "c": 1}, 12)
    assert sum(take.values()) == 12 and min(take.values()) >= 1 and take["a"] > take["b"]
    assert plant_mask.allocate({"a": 5, "b": 3, "c": 1}, 2) == {"a": 1, "b": 1, "c": 0}


def test_sample_is_reproducible_stratified_and_capped_per_photo():
    rows = [{"crop_id": f"p{p:03d}_c{c}", "photo_id": f"p{p:03d}", "group": "variegated" if p % 2 else "non_variegated", "date": f"2026-07-{25 + p % 4}"}
            for p in range(60) for c in range(4)]
    sc = {**CFG["sample"], "random_per_group": 16}
    first, again = plant_mask.draw_sample(rows, sc), plant_mask.draw_sample(list(reversed(rows)), sc)
    assert first == again
    assert Counter(c["group"] for c in first) == {"variegated": 16, "non_variegated": 16}
    assert max(Counter(c["photo_id"] for c in first).values()) <= sc["max_canopies_per_photo"]
    assert len({c["crop_id"] for c in first}) == 32 and len({c["date"] for c in first}) == 4


def test_read_answers_later_wins_and_cleared_is_dropped(tmp_path):
    a = lambda crop, at, **kw: {"task": "plant_mask", "crop_id": crop, "saved_at": at, **kw}
    (tmp_path / "a.json").write_text(json.dumps(a("a", "2026-11-26T01:00:00Z", verdict="ok")), encoding="utf-8")
    (tmp_path / "list.json").write_text(json.dumps([a("a", "2026-11-26T02:00:00Z", verdict="edited"), a("b", "2026-11-26T01:00:00Z", verdict="ok"),
                                                    {"task": "plant_state", "crop_id": "c", "saved_at": "x"}]), encoding="utf-8")
    (tmp_path / "b.json").write_text(json.dumps(a("b", "2026-11-26T03:00:00Z", verdict=None, cleared=True)), encoding="utf-8")
    got = plant_mask.read_answers(tmp_path, "plant_mask")
    assert set(got) == {"a"} and got["a"]["verdict"] == "edited"


def test_page_shows_no_feature_and_writes_only_the_two_human_folders():
    html = plant_mask.PAGE.read_text(encoding="utf-8")
    data = common.REPO_ROOT / CFG["page"]["dir"] / "data.js"
    if data.exists():   # the page gets ids, the owner's group, image paths and proposal outlines; nothing computed from colour
        doc = json.loads(data.read_text(encoding="utf-8").removeprefix("window.PLANT_DATA = ").rstrip().removesuffix(";"))
        assert set(doc) == {"proposal", "labels_root", "pick_max", "states", "items"}
        assert {k for it in doc["items"] for k in it} == {"crop_id", "photo_id", "canopy_id", "group", "random", "crop", "proposal_sha256", "thumb", "full", "parts", "others"}
        assert {k for it in doc["items"] for p in it["parts"] + it["others"] for k in p} == {"leaf_id", "polygons"}
    assert set(re.findall(r'write\("(\w+)"', html)) == {"plant_mask", "plant_state"}
    assert CFG["page"]["mask_human_dir"] == "data/labels/plant_mask/human" and CFG["page"]["state_human_dir"] == "data/labels/plant_state/human"
    for key in CFG["page"]["states"]:
        assert f"{key}:" in html


def test_proposals_are_never_written_under_human():
    assert "human" not in common.REPO_ROOT.joinpath(CFG["plant_mask"]["out_dir"]).parts
    assert CFG["plant_mask"]["cleanup_on_union"] == "none" and CFG["plant_mask"]["petiole"] == "excluded"
