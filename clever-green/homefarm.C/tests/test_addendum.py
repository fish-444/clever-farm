"""Tests for the addendum of 2026-11-23 (owner decisions A1-A7): analysis scope by photo class, group per
canopy, SAM automatic masks per canopy box, random k-fold for foliage, snapshots, `canopy_features.csv`,
and the photos.csv catch-up. Synthetic data only; the `demo` provider stands in for every model.
"""

import hashlib
import json
from pathlib import Path

from PIL import Image

from phone_analysis import catch_up, common, export_labels, ingest, kaggle_sam_auto, labels, propose, scope, split
from test_step2 import call, page_answer, proposal, propose_demo, repo, save_answer  # noqa: F401  (repo is a fixture)
from test_step3 import paint_leaf_photo, read_csv, run_features, write_registry
from test_unknown_plant_and_kaggle import fill, old_session

CHANGE = ("area_ratio_first", "leaf_count_diff_first", "dE_first_uncorrected", "dE_prev_uncorrected")


def set_override(repo: dict, value: str | None) -> None:
    config = json.loads(repo["config"].read_text(encoding="utf-8"))
    config["analysis"]["dev_override"] = value
    common.write_json(repo["config"], config)


def set_photo_classes(repo: dict, classes: dict) -> None:
    """Adds the photo_class column to the fixture session's photos.csv (what `catch_up` does from the sort)."""
    path = repo["session"] / "photos.csv"
    lines = path.read_text(encoding="utf-8").splitlines()
    out = [lines[0] + ",photo_class"] + [line + "," + classes.get(line.split(",")[0], "") for line in lines[1:]]
    path.write_text("\n".join(out) + "\n", encoding="utf-8")


def foliage_answer(repo: dict, capsys, groups: dict, photo_group: str | None = None) -> dict:
    """A finished foliage answer for photo a1 (painted scene); `groups`: canopy id -> group set on that canopy."""
    paint_leaf_photo(repo)
    propose_demo(repo, "foliage_leaf_mask", repo["session"], capsys)
    doc = proposal(repo, repo["session"], "foliage_leaf_mask", "a1")
    answer = page_answer(doc, {o["id"]: "accept" for o in doc["objects"] if o["cls"] == "leaf"})
    answer["photo_group"] = photo_group
    for o in answer["objects"]:
        if o["cls"] == "canopy":
            own = groups.get(o["id"])
            o.update(canopy_group=own or photo_group, group_source="owner_canopy" if own else ("owner_photo_shortcut" if photo_group else None))
    save_answer(repo, answer)
    return answer


# ---------------------------------------------------------------- scope by photo class (A4)
def test_the_scope_comes_from_the_cli_then_the_dev_override_then_the_photo_class():
    config = common.load(common.REPO_ROOT / "config" / "config.example.json")
    assert config["analysis"]["dev_override"] == "all_canopies"        # development: every class
    assert all(scope.analysis_mode(config, c) == ("all_canopies", "dev_override") for c in scope.PHOTO_CLASSES + (None,))
    config["analysis"]["dev_override"] = None                          # deployment: by class
    assert [scope.analysis_mode(config, c)[0] for c in scope.PHOTO_CLASSES] == ["centre_only", "all_canopies", "centre_only", "all_canopies"]
    assert scope.analysis_mode(config, "foliage_whole") == ("all_canopies", "mode_by_class")
    assert scope.analysis_mode(config, None) == ("centre_only", "photo_class_unknown")
    assert scope.analysis_mode(config, "foliage_whole", "centre_only") == ("centre_only", "cli")     # --mode wins over both
    config["analysis"]["dev_override"] = "all_canopies"
    assert scope.analysis_mode(config, "tomato_individual", "centre_only") == ("centre_only", "cli")


def test_with_the_override_off_an_individual_photo_gives_the_centre_canopy_and_a_whole_photo_every_canopy(repo, capsys):
    set_photo_classes(repo, {"t1": "tomato_individual", "a1": "foliage_whole"})
    set_override(repo, None)
    foliage_answer(repo, capsys, {}, photo_group="variegated")
    propose_demo(repo, "tomato_leaf_check", repo["session"], capsys)
    doc = proposal(repo, repo["session"], "tomato_leaf_check", "t1")
    assert doc["photo"]["photo_class"] == "tomato_individual" and doc["centre_plant"]["mode"] == "centre_only"
    assert doc["centre_plant"]["mode_source"] == "mode_by_class"
    assert proposal(repo, repo["session"], "foliage_leaf_mask", "a1")["centre_plant"]["mode"] == "all_canopies"
    save_answer(repo, page_answer(doc, {o["id"]: "whole_leaflet" for o in doc["objects"] if o["cls"] != "canopy"}))

    code, out = run_features(repo, "human", "s1", capsys)
    assert code == 0 and out["analysis_modes"] == {"centre_only": 1, "all_canopies": 1}
    leaves = read_csv(repo, "leaf_features.csv")
    tomato, foliage = [r for r in leaves if r["crop"] == "tomato"], [r for r in leaves if r["crop"] == "foliage"]
    assert {r["analysis_mode"] for r in tomato} == {"centre_only"} and {r["analysis_mode"] for r in foliage} == {"all_canopies"}
    assert [(r["canopy_id"], r["kept"], bool(r["L_med"])) for r in tomato] == [
        ("o001", "kept", True), ("o001", "kept", True), ("o001", "kept", True),
        ("o005", "dropped:in_other_canopy", False), ("", "dropped:far_from_centre_canopy", False)]      # values for the centre canopy only
    assert [(r["canopy_id"], r["kept"], bool(r["L_med"])) for r in foliage] == [
        ("o001", "kept", True), ("o001", "kept", True), ("o001", "kept", True),
        ("o005", "kept", True), ("", "dropped:far_from_every_canopy", False)]                          # values for every canopy
    canopies = {(c["crop"], c["canopy_id"]): c for c in read_csv(repo, "canopy_features.csv")}
    assert canopies[("tomato", "o005")]["kept"] == "dropped:not_centre" and canopies[("tomato", "o005")]["area_px"] == ""
    assert canopies[("foliage", "o005")]["kept"] == "kept" and canopies[("foliage", "o005")]["leaf_count"] == "1"

    code, out = call_features_mode(repo, "centre_only", capsys)        # --mode overrides the class
    assert code == 0 and out["analysis_modes"] == {"centre_only": 2}


def call_features_mode(repo: dict, mode: str, capsys) -> tuple[int, dict]:
    from phone_analysis import features
    return call(features, ["--config", str(repo["config"]), "--session", "20261101_s1", "--masks", "human", "--run-id", f"m_{mode}",
                           "--mode", mode], capsys)


# ---------------------------------------------------------------- group per canopy (A3)
def test_two_canopies_of_one_photo_keep_their_own_groups_through_the_export(repo, capsys):
    propose_demo(repo, "foliage_leaf_mask", repo["export"], capsys)
    doc = proposal(repo, repo["export"], "foliage_leaf_mask", "plant_jpg.rf.abc123")
    answer = page_answer(doc, {o["id"]: "accept" for o in doc["objects"] if o["cls"] == "leaf"})
    by_id = {o["id"]: o for o in answer["objects"]}
    by_id["o001"].update(canopy_group="variegated", group_source="owner_canopy")
    by_id["o005"].update(canopy_group="non_variegated", group_source="owner_canopy")
    save_answer(repo, answer)
    code, out = call(export_labels, ["--config", str(repo["config"]), "--task", "foliage_leaf_mask"], capsys)
    assert code == 0 and out["waiting_for_group"] == {"masks": 0, "photos": 0, "canopies": 0}
    assert out["canopy_groups"] == {"set": 2, "waiting": 0, "by_group": {"variegated": 1, "non_variegated": 1},
                                    "by_source": {"owner_canopy": 2, "owner_photo_shortcut": 0}, "photos": 1}
    seen = {}
    for subset in labels.GROUPS:
        coco = json.loads((Path(out["export_dir"]) / subset / "coco.json").read_text(encoding="utf-8"))
        seen[subset] = {a["attributes"]["object_id"]: (a["attributes"]["canopy_group"], a["attributes"]["group_source"], a["attributes"]["canopy_id"])
                        for a in coco["annotations"]}
    assert set(seen["variegated"]) == {"o001", "o002", "o003", "o004"} and set(seen["non_variegated"]) == {"o005", "o006"}
    assert {v[:2] for v in seen["variegated"].values()} == {("variegated", "owner_canopy")}
    assert {v[:2] for v in seen["non_variegated"].values()} == {("non_variegated", "owner_canopy")}
    assert seen["non_variegated"]["o006"][2] == "o005"                 # the leaf has the group of the canopy that owns it

    by_id["o005"].update(canopy_group=None, group_source=None)         # a canopy without a group: saved, not exported, counted as waiting
    save_answer(repo, answer)
    out = call(export_labels, ["--config", str(repo["config"]), "--task", "foliage_leaf_mask"], capsys)[1]
    assert out["waiting_for_group"] == {"masks": 1, "photos": 1, "canopies": 1} and out["subsets"]["non_variegated"] == {}
    assert out["canopy_groups"]["set"] == 1 and out["canopy_groups"]["waiting"] == 1


def test_the_photos_csv_group_is_only_the_default_of_the_whole_photo_shortcut(repo, capsys):
    answer = foliage_answer(repo, capsys, {"o005": "non_variegated"}, photo_group="variegated")     # photos.csv says variegated
    config = common.load(repo["config"])
    params = {k: v for k, v in config["thresholds"]["centre_plant"].items() if not k.startswith("_")}
    resolved = labels.usable(answer, params, "all_canopies")
    assert [(c["id"], c["canopy_group"], c["group_source"]) for c in resolved["canopies"]] == [
        ("o001", "variegated", "owner_photo_shortcut"), ("o005", "non_variegated", "owner_canopy")]
    assert [o["group"] for o in resolved["objects"]] == ["variegated"] * 3 + ["non_variegated", "variegated"]


# ---------------------------------------------------------------- SAM automatic masks inside each canopy box (C2)
def test_a_phone_foliage_photo_is_proposed_inside_each_canopy_box_the_owner_saved(repo, capsys):
    foliage_answer(repo, capsys, {})
    first = proposal(repo, repo["session"], "foliage_leaf_mask", "a1")
    assert first["provider"]["regions"] == "whole_photo_no_human_canopy"       # no human canopy yet: the whole photo
    propose_demo(repo, "foliage_leaf_mask", repo["session"], capsys)            # again, now the answer holds two canopies
    doc = proposal(repo, repo["session"], "foliage_leaf_mask", "a1")
    assert doc["provider"]["regions"] == "per_canopy_box"
    canopies = {o["human_id"]: o for o in doc["objects"] if o["cls"] == "canopy"}
    assert set(canopies) == {"o001", "o005"} and all(o["origin"] == "human_foliage_leaf_mask" for o in canopies.values())
    leaves = [o for o in doc["objects"] if o["cls"] == "leaf"]
    assert len(leaves) == 10 and {o["region"] for o in leaves} == {"o001", "o005"}   # the demo scene once per canopy box
    for leaf in leaves:
        x1, y1, x2, y2 = canopies[leaf["region"]]["box"]
        assert x1 - 1 <= leaf["box"][0] and y1 - 1 <= leaf["box"][1] and leaf["box"][2] <= x2 + 1 and leaf["box"][3] <= y2 + 1


def test_the_kaggle_pack_has_one_crop_per_saved_canopy_box(repo, capsys):
    foliage_answer(repo, capsys, {})
    code, out = call(kaggle_sam_auto, ["--config", str(repo["config"]), "--source", "20261101_s1", "--pack-id", "p2"], capsys)
    assert code == 0 and out["photos_packed"] == 1 and out["regions_packed"] == 2 and out["regions_per_canopy_box"] == 2
    pack = Path(out["pack_dir"])
    manifest = json.loads((pack / "dataset" / "manifest.json").read_text(encoding="utf-8"))
    assert [(p["name"], p["canopy_id"], p["crop_box"], p["offset"]) for p in manifest["photos"]] == [
        ("a1__o001", "o001", [100, 75, 301, 226], [100, 75]), ("a1__o005", "o005", [0, 0, 81, 61], [0, 0])]
    assert Image.open(pack / "dataset" / "images" / "a1__o001.jpg").size == (201, 151)
    out_dir = pack / "output"
    (out_dir / "masks").mkdir(parents=True)
    for p in manifest["photos"]:                                        # what the kernel writes: polygons in photo coordinates
        left, top = p["offset"]
        square = [[left + 10.0, top + 10.0], [left + 40.0, top + 10.0], [left + 40.0, top + 40.0], [left + 10.0, top + 40.0]]
        common.write_json(out_dir / "masks" / f"{p['name']}.json", {
            "schema": "sam-auto-masks-1", "kind": "model_proposal", "pack_id": "p2", "stem": p["stem"], "key": p["key"],
            "raw_sha256": p["raw_sha256"], "img_size": p["img_size"], "scale": p["scale"], "seconds": 1.0,
            "masks": [{"polygons": [square], "predicted_iou": 0.9, "stability_score": 0.9}]})
    code, out = call(propose, ["--config", str(repo["config"]), "--task", "foliage_leaf_mask", "--source", "20261101_s1",
                               "--masks-from", str(out_dir), "--force"], capsys)
    assert code == 0 and out["written"] == 1
    doc = proposal(repo, repo["session"], "foliage_leaf_mask", "a1")
    assert [(o["region"], o["box"]) for o in doc["objects"] if o["cls"] == "leaf"] == [
        ("o001", [110.0, 85.0, 140.0, 115.0]), ("o005", [10.0, 10.0, 40.0, 40.0])]
    assert doc["provider"]["name"] == "sam_auto" and doc["provider"]["regions"] == "per_canopy_box"


# ---------------------------------------------------------------- random k-fold for foliage (A6)
def test_every_foliage_photo_is_in_exactly_one_fold_and_the_folds_come_back_from_the_seed():
    cfg = common.load(common.REPO_ROOT / "config" / "config.example.json")["thresholds"]["split"]
    units = [{"key": f"s__p{n:02d}", "plant_id": None, "tray_pos": None, "session": "s", "objects": n + 1} for n in range(23)]
    out = split.random_folds(units, cfg)
    assert out["mode"] == "random_photo_split" == out["label"] and "near-duplicate" in out["caveat"] and "near-duplicate" in out["reason"]
    assert (out["k"], out["seed"], len(out["folds"])) == (5, cfg["foliage_random"]["seed"], 5)
    validated = [key for fold in out["folds"] for key in fold["val"]]
    assert sorted(validated) == sorted(u["key"] for u in units)                 # each photo once, none left out
    assert sorted(len(f["val"]) for f in out["folds"]) == [4, 4, 5, 5, 5]
    assert all(set(f["val"]).isdisjoint(f["train"]) and len(f["val"]) + len(f["train"]) == 23 for f in out["folds"])
    assert all(f["flags"] == ["random_photo_split"] and f["kind"] == "random_photo" for f in out["folds"])
    assert split.check(out, units) == []
    assert split.random_folds(list(reversed(units)), cfg) == out               # the same folds from the seed, whatever the order
    other = split.random_folds(units, {**cfg, "foliage_random": {"k": 5, "seed": 7}})
    assert [f["val"] for f in other["folds"]] != [f["val"] for f in out["folds"]]
    broken = json.loads(json.dumps(out))
    broken["folds"][1]["val"].append(broken["folds"][0]["val"].pop())           # still once each ...
    broken["folds"][1]["val"].append(broken["folds"][2]["val"][0])              # ... but this one twice
    assert any("validated in two folds" in p for p in split.check(broken, units))
    assert split.random_folds(units[:1], cfg)["mode"] == "cannot_split"


def test_the_split_proposal_gives_random_folds_to_the_foliage_models_and_no_plant_groups(repo, capsys):
    old_session(repo)
    assert fill(repo, capsys)[0] == 0
    assert call(propose, ["--config", str(repo["config"]), "--task", "foliage_leaf_mask", "--source", "alocasia_old",
                          "--provider", "demo"], capsys)[0] == 0
    for stem in ("IMG_7101", "IMG_7102", "IMG_7200"):
        doc = proposal(repo, repo["root"] / "data" / "phone" / "alocasia_old", "foliage_leaf_mask", stem)
        answer = page_answer(doc, {o["id"]: "accept" for o in doc["objects"] if o["cls"] == "leaf"})
        answer["photo_group"] = "variegated"
        for o in answer["objects"]:
            if o["cls"] == "canopy":
                o.update(canopy_group="variegated", group_source="owner_photo_shortcut")
        save_answer(repo, answer)
    code, out = call(split, ["--config", str(repo["config"])], capsys)
    assert code == 0
    model = out["models"]["foliage_variegated"]
    assert model["mode"] == "random_photo_split" and model["photos"] == 3 and model["problems"] == [] and model["train_only_photos"] == 0
    assert [f["val_photos"] for f in model["folds"]] == [1, 1, 1]              # fewer photos than k: one fold per photo
    assert out["models"]["foliage_non_variegated"]["mode"] == "no_validation_units"
    doc = json.loads(Path(out["split_proposal"]).read_text(encoding="utf-8"))
    saved = doc["models"]["foliage_variegated"]
    assert saved["k"] == 5 and saved["seed"] == doc["parameters"]["foliage_random"]["seed"] and saved["label"] == "random_photo_split"
    assert {f["kind"] for f in saved["folds"]} == {"random_photo"}             # no leave-one-plant-out, no date groups


# ---------------------------------------------------------------- features per canopy (D)
def test_each_canopy_goes_to_the_model_of_its_own_group_and_only_the_variegated_one_is_split(repo, capsys):
    set_override(repo, "all_canopies")
    foliage_answer(repo, capsys, {"o001": "non_variegated", "o005": "variegated"})      # the two-tone leaf sits in the non-variegated canopy
    code, out = run_features(repo, "human", "g1", capsys)
    assert code == 0 and out["kept"] == 4 and out["leaves_of_canopies_without_group"] == 1     # the far leaf has no canopy and no shortcut
    rows = read_csv(repo, "leaf_features.csv")
    centre, side = [r for r in rows if r["canopy_id"] == "o001"], [r for r in rows if r["canopy_id"] == "o005"]
    assert {(r["canopy_group"], r["group_source"], r["leaf_model"]) for r in centre} == {("non_variegated", "owner_canopy", "foliage_non_variegated")}
    assert {(r["canopy_group"], r["group_source"], r["leaf_model"]) for r in side} == {("variegated", "owner_canopy", "foliage_variegated")}
    assert all(r["pattern_fraction"] == "" and "variegation_split_assumed" not in r["flags"] and "single_tone" not in r["flags"] for r in centre)
    assert len(side) == 1 and "single_tone" in side[0]["flags"]                 # the split was tried on the variegated canopy only
    canopies = {c["canopy_id"]: c for c in read_csv(repo, "canopy_features.csv")}
    assert [(c["canopy_group"], c["group_source"], c["leaf_model"], c["leaf_count"]) for c in canopies.values()] == [
        ("non_variegated", "owner_canopy", "foliage_non_variegated", "3"), ("variegated", "owner_canopy", "foliage_variegated", "1")]
    assert all(c["L_med"] and float(c["baseline_area_px"]) > 0 and float(c["area_frac"]) > 0 for c in canopies.values())

    # model masks: a foliage model only gets the canopies of its own group (the group is the owner's, never the model's)
    path = repo["session"] / "proposals" / "foliage_leaf_mask" / "a1.json"
    doc = json.loads(path.read_text(encoding="utf-8"))
    doc["provider"]["name"] = "foliage_variegated"
    common.write_json(path, doc)
    write_registry(repo, [{"name": "foliage_variegated", "version": "v0", "status": "unscored"}])
    code, out = run_features(repo, "foliage_variegated", "g2", capsys)
    assert code == 0 and out["leaf_rows"] == 1 and out["leaves_routed_to_another_model"] == 3
    model_rows = [r for r in read_csv(repo, "leaf_features.csv") if r["mask_source"] == "model"]
    assert [(r["canopy_id"], r["leaf_model"]) for r in model_rows] == [("o005", "foliage_variegated")]


def test_a_canopy_without_a_group_has_canopy_features_and_no_leaf_rows(repo, capsys):
    set_override(repo, "all_canopies")
    foliage_answer(repo, capsys, {"o001": "variegated"})                       # the neighbour canopy is still waiting
    code, out = run_features(repo, "human", "u1", capsys)
    assert code == 0 and out["canopies_group_unknown"] == 1 and out["leaves_of_canopies_without_group"] == 2
    assert {r["canopy_id"] for r in read_csv(repo, "leaf_features.csv")} == {"o001"}
    side = read_csv(repo, "canopy_features.csv")[1]
    assert side["canopy_id"] == "o005" and side["flags"] == "group_unknown" and side["canopy_group"] == "" and side["leaf_model"] == ""
    assert side["kept"] == "kept" and float(side["area_px"]) > 0 and side["baseline_area_px"] != "" and side["leaf_count"] == "0"


def test_a_foliage_whole_photo_is_a_snapshot_without_plant_or_change_values(repo, capsys):
    set_photo_classes(repo, {"a1": "foliage_whole"})
    set_override(repo, "all_canopies")
    foliage_answer(repo, capsys, {}, photo_group="variegated")
    code, out = run_features(repo, "human", "n1", capsys)
    assert code == 0 and out["plant_rows"] == 0 and out["kept"] == 4
    canopies = read_csv(repo, "canopy_features.csv")
    assert len(canopies) == 2 and all(c["photo_class"] == "foliage_whole" and c["plant_id"] == "" for c in canopies)
    assert all(c["change_reason"] == "snapshot_no_plant_id" and all(c[k] == "" for k in CHANGE) for c in canopies)
    assert all(r["plant_id"] == "" and r["photo_class"] == "foliage_whole" for r in read_csv(repo, "leaf_features.csv"))
    assert read_csv(repo, "plant_summary.csv") == []                           # only for a plant with a plant_id
    assert "foliage_whole" in (repo["root"] / "runs" / "n1" / "CONTRACT.md").read_text(encoding="utf-8")


# ---------------------------------------------------------------- photos.csv catch-up
def test_catch_up_fills_empty_cells_from_the_sort_and_never_overwrites(repo, capsys):
    session = old_session(repo)
    assert fill(repo, capsys, "--name-regex", r"IMG_(?P<tray_pos>\d)\d+")[0] == 0     # tray_pos 7 for every row
    sha = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (session / "raw").iterdir()}
    sorted_dir = repo["root"] / "data" / "sorted"
    sorted_dir.mkdir(parents=True)
    (sorted_dir / "inventory.csv").write_text(
        "file_id,sha256,dup_of\n" + f"ph1,{sha['IMG_7101.jpg']},\nph2,{sha['IMG_7102.jpg']},\n", encoding="utf-8")
    (sorted_dir / "manifest.csv").write_text(
        "file_id,class,label_source,view\nph1,foliage_whole,human,top\nph2,unlabelled,none,\n", encoding="utf-8")
    code, out = call(catch_up, ["--config", str(repo["config"]), "--session", "alocasia_old", "--dry-run"], capsys)
    assert code == 0 and out["written"] is False and "photo_class" not in (session / "photos.csv").read_text(encoding="utf-8-sig")
    code, out = call(catch_up, ["--config", str(repo["config"]), "--session", "alocasia_old"], capsys)
    assert code == 0 and out["columns_added"] == ["photo_class", "view", "phone_make", "tray_id", "tray_group"]
    assert out["cells_filled"] == {"photo_class": 1, "view": 1, "tray_id": 3, "tray_group": 3}
    assert out["sort_join"] == {"label_source_human": 1, "sort_class_unlabelled": 1, "not_in_sort": 1}
    rows = ingest.read_rows(session / "photos.csv")
    assert [(r["photo_id"], r["photo_class"], r["view"], r["tray_id"], r["tray_group"], r["plant_id"]) for r in rows] == [
        ("IMG_7101.jpg", "foliage_whole", "top", "7", "3", "unknown"), ("IMG_7102.jpg", "", "", "7", "3", "unknown"),
        ("IMG_7200.jpg", "", "", "7", "3", "unknown")]
    before = (session / "photos.csv").read_bytes()
    code, out = call(catch_up, ["--config", str(repo["config"]), "--session", "alocasia_old"], capsys)
    assert out["cells_filled"] == {} and out["written"] is False and (session / "photos.csv").read_bytes() == before

    text = before.decode("utf-8-sig").replace("foliage_whole,top", "foliage_individual,side")     # the owner changed two cells by hand
    (session / "photos.csv").write_text(text, encoding="utf-8")
    code, out = call(catch_up, ["--config", str(repo["config"]), "--session", "alocasia_old"], capsys)
    assert out["cells_filled"] == {} and ingest.read_rows(session / "photos.csv")[0]["photo_class"] == "foliage_individual"
    assert call(ingest, ["--config", str(repo["config"]), "--session", "alocasia_old"], capsys)[0] == 0


# ---------------------------------------------------------------- COMMON rev 6: level IDs, overlay, devices
def test_every_table_carries_the_ids_of_its_level(repo, capsys):
    from phone_analysis import features
    assert set(features.PHOTO_IDS) <= set(features.QUALITY_COLUMNS) & set(features.CANOPY_COLUMNS) & set(features.LEAF_COLUMNS)
    assert set(features.TRAY_IDS) <= set(features.CANOPY_COLUMNS) & set(features.LEAF_COLUMNS) & set(features.PLANT_COLUMNS)
    set_photo_classes(repo, {"a1": "foliage_individual"})
    set_override(repo, "all_canopies")
    foliage_answer(repo, capsys, {}, photo_group="variegated")
    assert run_features(repo, "human", "i1", capsys)[0] == 0
    for name in ("photo_quality.csv", "canopy_features.csv", "leaf_features.csv"):
        rows = [r for r in read_csv(repo, name) if r["photo_id"] == "a1"]
        assert rows and all(r["photo_class"] == "foliage_individual" and r["phone_make"] == "" and r["session_id"] and r["date_time"] == "" for r in rows)
    assert all(r["tray_id"] == "" and r["tray_group"] == "" for r in read_csv(repo, "leaf_features.csv"))      # not a tray photo
    plant = read_csv(repo, "plant_summary.csv")
    assert [(p["plant_id"], p["photo_class"], p["tray_id"]) for p in plant] == [("alo_01", "foliage_individual", "")]


def test_the_overlay_gives_each_analysed_canopy_its_own_colour():
    from phone_analysis import overlay

    def canopy(name, box, is_centre):
        return {"id": name, "cls": "canopy", "stage": None, "box": box, "polygons": None,
                "centre_plant": {"kept": True, "reason": None, "is_centre": is_centre}}

    image = Image.new("RGB", (400, 300), (0, 0, 0))
    two = overlay.draw(image, [canopy("o001", [100, 75, 300, 225], True), canopy("o005", [0, 0, 80, 60], False)], 400)
    assert two.getpixel((200, 225)) == overlay.CANOPY_COLOURS[0] and two.getpixel((40, 60)) == overlay.CANOPY_COLOURS[1]
    label = [two.getpixel((x, y)) for x in range(4, 40) for y in range(4, 16)]
    assert any(p[2] > 120 and p[2] > p[0] for p in label)                      # its id is written in its colour (anti-aliased text)
    one = overlay.draw(image, [canopy("o005", [0, 0, 80, 60], True)], 400)
    assert one.getpixel((40, 60)) == overlay.COLOURS["canopy"]                 # a single canopy stays orange, without a label
    assert all(one.getpixel((x, y)) == (0, 0, 0) for x in range(4, 40) for y in range(4, 16))


def test_the_ingest_counts_photos_per_device(repo, capsys):
    code, out = call(ingest, ["--config", str(repo["config"]), "--session", "20261101_s1"], capsys)
    assert code == 0 and out["photos_per_device"] == {"unknown": 2}             # the fixture photos carry no EXIF
