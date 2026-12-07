"""`analysis.mode` (owner decision C19): `all_canopies` analyses every canopy as its own plant,
`centre_only` only the plant at the image centre. The leaf-to-canopy rule is the same in both, so the
centre_only result must equal the all_canopies rows with is_centre = true.
"""

import json

import phone_analysis.centre_plant as centre_plant
from phone_analysis import common, export_labels, features
from test_step2 import call, page_answer, proposal, propose_demo, repo, save_answer  # noqa: F401  (fixtures)
from test_step3 import labelled, paint_leaf_photo, read_csv, run_features  # noqa: F401  (labelled is a fixture)

W = H = 1000


def obj(cx, cy, w, h, cls="leaf"):
    return {"cls": cls, "box": [cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2]}


SCENE = [obj(500, 500, 400, 400, "canopy"), obj(480, 480, 80, 80), obj(560, 540, 80, 80, "truss"),     # the centre plant
         obj(120, 120, 220, 220, "canopy"), obj(100, 100, 90, 90), obj(250, 150, 60, 60),               # a neighbour; one leaf just outside it
         obj(950, 950, 60, 60)]                                                                         # far from every canopy


def test_all_canopies_keeps_every_plant_and_centre_only_is_its_is_centre_part():
    both = centre_plant.select(SCENE, (W, H), mode="all_canopies")
    centre = centre_plant.select(SCENE, (W, H), mode="centre_only")
    assert both["canopy"] == centre["canopy"] == 0 and both["mode"] == "all_canopies"
    assert [d["kept"] for d in both["decisions"]] == [True, True, True, True, True, True, False]
    assert [d["canopy"] for d in both["decisions"]] == [0, 0, 0, 3, 3, 3, None]          # the owner of each object
    assert [d["is_centre"] for d in both["decisions"]] == [True, True, True, False, False, False, False]
    assert both["decisions"][6]["reason"] == centre_plant.FAR_FROM_EVERY_CANOPY
    # the same owner and is_centre in both modes; kept in centre_only = kept in all_canopies and is_centre
    for a, c in zip(both["decisions"], centre["decisions"]):
        assert (a["canopy"], a["is_centre"]) == (c["canopy"], c["is_centre"])
        assert c["kept"] == (a["kept"] and a["is_centre"])
    assert [d["reason"] for d in centre["decisions"]] == [None, None, None, "other_canopy", "in_other_canopy",
                                                          "far_from_centre_canopy", "far_from_centre_canopy"]


def test_the_focus_filter_works_within_each_plant_in_both_modes():
    from test_centre_plant_ported import _focus_scene
    scene, img = _focus_scene(blur_background=True)                      # one canopy; two blurred background leaves
    objects = [{"cls": b["cls"], "box": [b["x1"], b["y1"], b["x2"], b["y2"]]} for b in scene]
    for mode in centre_plant.MODES:
        decisions = centre_plant.select(objects, (1000, 1000), image=img, mode=mode)["decisions"]
        assert [d["reason"] for d in decisions].count("out_of_focus") == 2 and sum(d["kept"] for d in decisions) == 5


def test_a_photo_without_a_canopy_is_one_plant_in_both_modes():
    for mode in centre_plant.MODES:
        out = centre_plant.select([obj(100, 100, 60, 60), obj(900, 900, 60, 60)], (W, H), mode=mode)
        assert out["flag"] == "no_canopy_all_counted" and all(d["kept"] and d["is_centre"] and d["canopy"] is None for d in out["decisions"])


def set_mode(repo: dict, mode: str) -> None:
    config = json.loads(repo["config"].read_text(encoding="utf-8"))
    config["analysis"]["dev_override"] = mode
    common.write_json(repo["config"], config)


def comparable(row: dict) -> dict:
    return {k: v for k, v in row.items() if k not in ("run_id", "analysis_mode")}


def test_feature_rows_of_centre_only_equal_the_is_centre_rows_of_all_canopies(labelled, capsys):
    set_mode(labelled, "all_canopies")
    code, out = run_features(labelled, "human", "all", capsys)
    assert code == 0 and out["analysis_modes"] == {"all_canopies": 1} and out["kept"] == 4 and out["dropped_centre_plant"] == 1
    all_leaves, all_plants = read_csv(labelled, "leaf_features.csv"), read_csv(labelled, "plant_summary.csv")
    neighbour = [r for r in all_leaves if r["canopy_id"] == "o005"]
    assert len(neighbour) == 1 and neighbour[0]["kept"] == "kept" and neighbour[0]["L_med"]        # analysed, with colour
    assert neighbour[0]["plant_id"] == "unknown" and neighbour[0]["is_centre"] == "false"
    far = next(r for r in all_leaves if r["kept"] == "dropped:far_from_every_canopy")
    assert far["canopy_id"] == "" and far["L_med"] == ""
    # the plant table is written only for a plant with a plant_id; the neighbour is in the canopy table
    assert [(p["plant_id"], p["canopy_id"], p["is_centre"], p["leaves_used"]) for p in all_plants] == [("alo_01", "", "true", "3")]
    all_canopies = read_csv(labelled, "canopy_features.csv")
    assert [(c["canopy_id"], c["plant_id"], c["is_centre"], c["kept"], c["leaf_count"], c["change_reason"]) for c in all_canopies] == [
        ("o001", "alo_01", "true", "kept", "3", "in_plant_summary"), ("o005", "", "false", "kept", "1", "plant_unknown")]
    assert all(c["L_med"] and c["dE_prev_uncorrected"] == "" for c in all_canopies)   # an unidentified neighbour is not followed across dates

    set_mode(labelled, "centre_only")
    code, out = run_features(labelled, "human", "centre", capsys)
    assert code == 0 and out["analysis_modes"] == {"centre_only": 1} and out["kept"] == 3
    side = read_csv(labelled, "canopy_features.csv")[1]                  # the neighbour keeps its row and has no value
    assert side["kept"] == "dropped:not_centre" and side["L_med"] == "" and side["area_px"] == "" and side["leaf_count"] == ""
    centre_leaves, centre_plants = read_csv(labelled, "leaf_features.csv"), read_csv(labelled, "plant_summary.csv")
    assert len(centre_leaves) == len(all_leaves) == 5                    # the same leaves; a re-run replaces, never duplicates
    kept_centre = [comparable(r) for r in centre_leaves if r["kept"] == "kept"]
    assert kept_centre == [comparable(r) for r in all_leaves if r["is_centre"] == "true"] and len(kept_centre) == 3
    assert [comparable(p) for p in centre_plants] == [comparable(p) for p in all_plants if p["is_centre"] == "true"]
    assert {r["kept"] for r in centre_leaves if r["is_centre"] == "false"} == {"dropped:in_other_canopy", "dropped:far_from_centre_canopy"}


def test_proposals_overlay_and_export_follow_the_mode(repo, capsys):
    set_mode(repo, "all_canopies")
    propose_demo(repo, "foliage_leaf_mask", repo["export"], capsys)
    doc = proposal(repo, repo["export"], "foliage_leaf_mask", "plant_jpg.rf.abc123")
    assert doc["centre_plant"]["mode"] == "all_canopies" and doc["centre_plant"]["canopy_id"] == "o001"
    assert all(o["centre_plant"]["kept"] for o in doc["objects"])                       # every leaf is offered for labelling
    assert [(o["id"], o["centre_plant"]["canopy_id"], o["centre_plant"]["is_centre"]) for o in doc["objects"]] == [
        ("o001", "o001", True), ("o002", "o001", True), ("o003", "o001", True), ("o004", "o001", True),
        ("o005", "o005", False), ("o006", "o005", False)]
    answer = page_answer(doc, {o["id"]: "accept" for o in doc["objects"] if o["cls"] == "leaf"})
    answer["photo_group"] = "variegated"
    save_answer(repo, answer)
    out = call(export_labels, ["--config", str(repo["config"]), "--task", "foliage_leaf_mask"], capsys)[1]
    assert out["subsets"]["variegated"]["leaf"] == 4 and out["subsets"]["variegated"]["canopy"] == 2      # all leaves + a canopy per plant
    coco = json.loads((repo["root"] / "data" / "labels" / "foliage_leaf_mask" / "export" / "variegated" / "coco.json").read_text(encoding="utf-8"))
    attrs = {a["attributes"]["object_id"]: a["attributes"] for a in coco["annotations"]}
    assert attrs["o006"]["canopy_id"] == "o005" and attrs["o006"]["is_centre"] is False and attrs["o006"]["centre_plant_kept"] is True
    assert attrs["o002"]["canopy_id"] == "o001" and attrs["o002"]["is_centre"] is True
