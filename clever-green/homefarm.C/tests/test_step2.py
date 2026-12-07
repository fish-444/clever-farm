"""Step 2 tests on synthetic data: proposals, human / proposal separation, group gate, split, exports.

No model runs here: the `demo` provider stands in for SAM and H2. The human answers are written by
`page_answer`, which mirrors what the label page saves (schema `human-1`).
"""

import hashlib
import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from phone_analysis import common, export_labels, label_page, labels, masks, new_session, propose, sources, split

W, H = 400, 300


def last_json(capsys) -> dict:
    return json.loads(capsys.readouterr().out.strip().splitlines()[-1])


def call(tool, args: list[str], capsys) -> tuple[int, dict]:
    capsys.readouterr()
    code = tool.main(args)
    return code, last_json(capsys)


@pytest.fixture
def repo(tmp_path: Path) -> dict:
    """A config whose paths point into tmp_path, one phone session and one Roboflow-style COCO export."""
    config = json.loads((common.REPO_ROOT / "config" / "config.example.json").read_text(encoding="utf-8"))
    config["paths"] = {key: (tmp_path / value).as_posix() for key, value in config["paths"].items()}
    config["analysis"]["dev_override"] = "centre_only"   # these tests describe the centre-only scope; tests/test_analysis_mode.py covers the others
    config_path = tmp_path / "config.json"
    common.write_json(config_path, config)

    assert new_session.main(["--config", str(config_path), "--session", "20261101_s1"]) == 0
    session = tmp_path / "data" / "phone" / "20261101_s1"
    for name in ("t1", "a1"):
        Image.new("RGB", (W, H), (40, 110, 50)).save(session / "raw" / f"{name}.jpg")
    rows = [",".join(new_session.PHOTOS_COLUMNS), "t1,,,tom_01,tomato,,n/a,,,", "a1,,,alo_01,foliage,Frydek,variegated,,,"]
    (session / "photos.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")

    export = tmp_path / "data" / "roboflow" / "alocasia_v3" / "train"
    export.mkdir(parents=True)
    Image.new("RGB", (W, H), (40, 110, 50)).save(export / "plant_jpg.rf.abc123.jpg")
    names = ["canopy", "mature leaf", "old leaf", "shoot", "pot", "weed"]
    boxes = [("canopy", [100, 50, 200, 200]), ("mature leaf", [120, 70, 60, 60]), ("old leaf", [200, 150, 60, 60]),
             ("shoot", [150, 100, 30, 30]), ("pot", [150, 200, 80, 60]), ("weed", [10, 10, 20, 20]),
             ("canopy", [0, 0, 80, 80]), ("mature leaf", [20, 20, 40, 40])]
    coco = {"info": {"version": "3", "description": "Exported from roboflow.com"},
            "categories": [{"id": i, "name": n} for i, n in enumerate(names)],
            "images": [{"id": 7, "file_name": "plant_jpg.rf.abc123.jpg", "width": W, "height": H}],
            "annotations": [{"id": k, "image_id": 7, "category_id": names.index(n), "bbox": b} for k, (n, b) in enumerate(boxes)]}
    common.write_json(export / "_annotations.coco.json", coco)
    return {"config": config_path, "root": tmp_path, "session": session, "export": export.parent}


def page_answer(doc: dict, verdicts: dict | None = None, done: bool = True, **fields) -> dict:
    """The answer the label page would save for a proposal: `newAnswer()` in label_page.html plus verdicts."""
    verdicts = verdicts or {}
    foliage = doc["task"] == "foliage_leaf_mask"
    photo_group = doc["photo"]["group"] if foliage and doc["source"]["kind"] == "phone" and doc["photo"]["group"] in labels.GROUPS else None
    objects = []
    for o in doc["objects"]:
        default = "accept" if o["cls"] == "canopy" or doc["task"] == "tomato_boxes" else None
        obj = {"id": o["id"], "cls": o["cls"], "stage": o["stage"], "box": o["box"], "polygons": o["polygons"],
               "verdict": verdicts.get(o["id"], default), "from_proposal": o["id"], "edited": False}
        if o["cls"] == "canopy" and foliage:   # the group is set per canopy; photos.csv only gives the shortcut's default
            obj.update(canopy_group=photo_group, group_source="owner_photo_shortcut" if photo_group else None, cultivar="")
        objects.append(obj)
    return {"schema": "human-1", "task": doc["task"], "key": doc["key"], "source": doc["source"], "photo": doc["photo"],
            "img_size": doc["img_size"], "saved_at": "2026-11-23T12:00:00Z", "done": done, "no_truss_visible": False,
            "photo_group": photo_group, "objects": objects, **fields}


def save_answer(repo: dict, answer: dict) -> Path:
    """Stands in for the page's save: the only writer of human/."""
    folder = repo["root"] / "data" / "labels" / answer["task"] / "human"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{answer['key']}.json"
    common.write_json(path, answer)
    return path


def proposal(repo: dict, source: Path, task: str, stem: str) -> dict:
    return json.loads((source / "proposals" / task / f"{stem}.json").read_text(encoding="utf-8"))


def human_files(repo: dict) -> dict:
    root = repo["root"] / "data" / "labels"
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob("*") if p.is_file() and "human" in p.relative_to(root).parts}


def propose_demo(repo: dict, task: str, source: Path, capsys) -> dict:
    code, out = call(propose, ["--config", str(repo["config"]), "--task", task, "--source", str(source), "--provider", "demo", "--force"], capsys)
    assert code == 0, out
    return out


# ---------------------------------------------------------------- box -> mask proposals
def test_one_mask_proposal_per_exported_box_and_the_stage_is_carried_over(repo, capsys):
    out = propose_demo(repo, "foliage_leaf_mask", repo["export"], capsys)
    assert out["written"] == 1 and out["source_kind"] == "roboflow"
    doc = proposal(repo, repo["export"], "foliage_leaf_mask", "plant_jpg.rf.abc123")
    leaves = [o for o in doc["objects"] if o["cls"] == "leaf"]
    assert len(leaves) == 4                                   # the four leaf boxes; pot and weed are not objects
    assert [o["stage"] for o in leaves] == ["mature", "old", "shoot", "mature"]
    assert all(o["polygons"] and o["prompt_box"] for o in leaves)
    assert [o["roboflow_class"] for o in leaves] == ["mature leaf", "old leaf", "shoot", "mature leaf"]
    assert sum(o["cls"] == "canopy" for o in doc["objects"]) == 2   # canopy boxes carried over, without a mask
    assert doc["source"]["roboflow"] == {"export_id": "alocasia_v3", "export_version": "3", "split": "train",
                                         "image_id": 7, "file_name": "plant_jpg.rf.abc123.jpg"}
    assert doc["kind"] == "model_proposal" and doc["provider"]["name"] == "demo"
    # centre plant: the canopy holding the image centre is chosen; the corner plant and its leaf are dropped
    kept = {o["id"]: o["centre_plant"] for o in doc["objects"]}
    assert doc["centre_plant"]["canopy_id"] == "o001" and doc["centre_plant"]["flag"] is None
    assert [k for k, v in kept.items() if not v["kept"]] == ["o005", "o006"]
    assert kept["o005"]["reason"] == "other_canopy" and kept["o006"]["reason"] == "in_other_canopy"
    assert (repo["export"] / "proposals" / "foliage_leaf_mask" / "plant_jpg.rf.abc123.png").is_file()


def test_a_photo_without_a_canopy_is_counted_whole_and_flagged(repo, capsys):
    out = propose_demo(repo, "tomato_boxes", repo["session"], capsys)
    doc = proposal(repo, repo["session"], "tomato_boxes", "t1")
    assert out["written"] == 1 and out["no_canopy_all_counted"] == 1     # only the tomato photo of the session
    assert doc["objects"] == [] and doc["centre_plant"]["flag"] == "no_canopy_all_counted"
    assert doc["provider"]["name"] == "none"


def test_the_tomato_leaf_check_uses_the_canopy_saved_on_the_boxes_page(repo, capsys):
    propose_demo(repo, "tomato_boxes", repo["session"], capsys)
    boxes = page_answer(proposal(repo, repo["session"], "tomato_boxes", "t1"))
    boxes["objects"].append({"id": "h001", "cls": "canopy", "stage": None, "box": [80, 60, 320, 240], "polygons": None,
                             "verdict": "drawn", "from_proposal": None, "edited": True})
    save_answer(repo, boxes)
    propose_demo(repo, "tomato_leaf_check", repo["session"], capsys)
    doc = proposal(repo, repo["session"], "tomato_leaf_check", "t1")
    assert doc["objects"][0]["cls"] == "canopy" and doc["objects"][0]["origin"] == "human_tomato_boxes"
    assert doc["centre_plant"]["canopy_id"] == "o001" and doc["centre_plant"]["flag"] is None
    assert any(not o["centre_plant"]["kept"] for o in doc["objects"])   # the demo scene has leaves outside it


# ---------------------------------------------------------------- human / proposal separation
def test_nothing_but_the_page_save_writes_into_human(repo, capsys):
    cfg = ["--config", str(repo["config"])]
    for task, source in (("tomato_boxes", repo["session"]), ("foliage_leaf_mask", repo["session"]),
                         ("foliage_leaf_mask", repo["export"]), ("tomato_leaf_check", repo["session"])):
        propose_demo(repo, task, source, capsys)
    for task in propose.TASKS:
        assert call(label_page, cfg + ["--task", task], capsys)[0] == 0
    assert human_files(repo) == {}                               # the folders exist, empty
    for task in propose.TASKS:
        assert (repo["root"] / "data" / "labels" / task / "human").is_dir()

    # the page saves two answers; every tool then runs again and must leave them byte-identical
    save_answer(repo, page_answer(proposal(repo, repo["session"], "foliage_leaf_mask", "a1"), {"o002": "accept"}))
    save_answer(repo, page_answer(proposal(repo, repo["session"], "tomato_boxes", "t1")))
    before = human_files(repo)
    assert len(before) == 2
    for task, source in (("tomato_boxes", repo["session"]), ("foliage_leaf_mask", repo["session"]),
                         ("foliage_leaf_mask", repo["export"]), ("tomato_leaf_check", repo["session"])):
        propose_demo(repo, task, source, capsys)
    for task in propose.TASKS:
        assert call(label_page, cfg + ["--task", task], capsys)[0] == 0
        assert call(export_labels, cfg + ["--task", task], capsys)[0] == 0
    assert call(split, cfg, capsys)[0] == 0
    assert human_files(repo) == before
    # and no proposal ever lands in a human folder
    assert not [p for p in (repo["root"] / "data").rglob("*proposal*") if "human" in p.parts]


def test_the_label_page_links_to_existing_images(repo, capsys):
    propose_demo(repo, "foliage_leaf_mask", repo["session"], capsys)
    propose_demo(repo, "foliage_leaf_mask", repo["export"], capsys)
    code, out = call(label_page, ["--config", str(repo["config"]), "--task", "foliage_leaf_mask"], capsys)
    assert code == 0 and out["photos"] == 2 and out["sources"] == ["20261101_s1", "alocasia_v3"]
    page_dir = Path(out["page"]).parent
    text = (page_dir / "data.js").read_text(encoding="utf-8")
    data = json.loads(text[len("window.LABEL_DATA = "):].rstrip().rstrip(";"))
    assert data["task"] == "foliage_leaf_mask" and set(data["colours"]) >= {"canopy", "mature", "old", "shoot", "truss", "dropped"}
    for item in data["items"]:
        assert (page_dir / item["image_url"]).resolve().is_file()
    assert (page_dir / "index.html").read_bytes() == label_page.TEMPLATE.read_bytes()


# ---------------------------------------------------------------- group gate and exports
def test_a_mask_without_a_group_is_not_in_the_training_export(repo, capsys):
    propose_demo(repo, "foliage_leaf_mask", repo["export"], capsys)
    doc = proposal(repo, repo["export"], "foliage_leaf_mask", "plant_jpg.rf.abc123")
    leaf_ids = [o["id"] for o in doc["objects"] if o["cls"] == "leaf"]
    answer = page_answer(doc, {i: "accept" for i in leaf_ids})
    centre = next(o for o in answer["objects"] if o["id"] == "o001")
    centre.update(canopy_group="variegated", group_source="owner_canopy")   # the owner set the centre plant only
    save_answer(repo, answer)
    code, out = call(export_labels, ["--config", str(repo["config"]), "--task", "foliage_leaf_mask"], capsys)
    assert code == 0
    assert out["waiting_for_group"] == {"masks": 1, "photos": 1, "canopies": 1}
    assert out["subsets"]["variegated"]["leaf"] == 3 and out["subsets"]["non_variegated"] == {}
    export = Path(out["export_dir"])
    coco = json.loads((export / "variegated" / "coco.json").read_text(encoding="utf-8"))
    exported = {a["attributes"]["object_id"] for a in coco["annotations"]}
    assert exported == {"o001", "o002", "o003", "o004"}          # the centre canopy and its three leaves
    assert "o006" not in exported and "o005" not in exported     # the corner plant has no group
    assert json.loads((export / "non_variegated" / "coco.json").read_text(encoding="utf-8"))["annotations"] == []
    lines = (export / "variegated" / "yolo" / "labels" / f"{answer['key']}.txt").read_text(encoding="utf-8").splitlines()
    assert sorted(line.split()[0] for line in lines) == ["0", "0", "0", "1"]
    assert all(0 <= float(v) <= 1 for line in lines for v in line.split()[1:])

    # "same for the whole photo": every mask gets the group, nothing waits
    answer["photo_group"] = "variegated"
    save_answer(repo, answer)
    code, out = call(export_labels, ["--config", str(repo["config"]), "--task", "foliage_leaf_mask"], capsys)
    assert out["waiting_for_group"]["masks"] == 0 and out["subsets"]["variegated"]["leaf"] == 4


def test_only_done_photos_and_judged_masks_are_exported(repo, capsys):
    propose_demo(repo, "foliage_leaf_mask", repo["session"], capsys)
    doc = proposal(repo, repo["session"], "foliage_leaf_mask", "a1")
    leaf_ids = [o["id"] for o in doc["objects"] if o["cls"] == "leaf"]
    save_answer(repo, page_answer(doc, {leaf_ids[0]: "accept", leaf_ids[1]: "reject"}, done=False))
    cfg = ["--config", str(repo["config"]), "--task", "foliage_leaf_mask"]
    out = call(export_labels, cfg, capsys)[1]
    assert out["photos_done"] == 0 and out["subsets"]["variegated"] == {}
    save_answer(repo, page_answer(doc, {leaf_ids[0]: "accept", leaf_ids[1]: "reject"}))
    out = call(export_labels, cfg, capsys)[1]
    assert out["photos_done"] == 1 and out["subsets"]["variegated"]["leaf"] == 1    # group from photos.csv
    assert out["excluded_by_verdict"] == 1 and out["unjudged"] == len(leaf_ids) - 2
    assert out["waiting_for_group"]["masks"] == 0


def test_tomato_boxes_export_is_boxes_with_two_classes(repo, capsys):
    propose_demo(repo, "tomato_boxes", repo["session"], capsys)
    answer = page_answer(proposal(repo, repo["session"], "tomato_boxes", "t1"))
    for k, (cls, box) in enumerate((("canopy", [100, 50, 300, 250]), ("truss", [150, 100, 190, 130]))):
        answer["objects"].append({"id": f"h00{k + 1}", "cls": cls, "stage": None, "box": box, "polygons": None,
                                  "verdict": "drawn", "from_proposal": None, "edited": True})
    save_answer(repo, answer)
    out = call(export_labels, ["--config", str(repo["config"]), "--task", "tomato_boxes"], capsys)[1]
    assert out["subsets"]["all"]["truss"] == 1 and out["subsets"]["all"]["canopy"] == 1 and out["waiting_for_group"] is None
    lines = (Path(out["export_dir"]) / "all" / "yolo" / "labels" / f"{answer['key']}.txt").read_text(encoding="utf-8").splitlines()
    assert lines == ["1 0.500000 0.500000 0.500000 0.666667", "0 0.425000 0.383333 0.100000 0.100000"]


# ---------------------------------------------------------------- split (cross-validation folds)
CFG = {"tray_pos": {"groups": [[1, 2, 3], [4, 5, 6], [7, 8, 9]], "m1_trained_groups": [[4, 5, 6], [7, 8, 9]]}}


def unit(key, plant, session, objects=5, tray_pos=None):
    return {"key": key, "plant_id": plant, "session": session, "objects": objects, "tray_pos": tray_pos}


def test_identified_plants_give_one_fold_per_plant():
    units = [unit(f"s{d}__{p}_{d}", p, f"2026110{d}", n) for d in (1, 2, 3) for p, n in (("tom_01", 9), ("tom_02", 4), ("tom_03", 6), ("tom_04", 2))]
    out = split.propose(units, CFG)
    assert out["mode"] == "leave_one_plant_out" and [f["fold"] for f in out["folds"]] == ["plant_tom_01", "plant_tom_02", "plant_tom_03", "plant_tom_04"]
    for f in out["folds"]:
        val_plants = {u["plant_id"] for u in units if u["key"] in f["val"]}
        train_plants = {u["plant_id"] for u in units if u["key"] in f["train"]}
        assert val_plants == {f["plant_id"]} and not val_plants & train_plants and len(f["val"]) == 3 and len(f["train"]) == 9
    assert [f["val_objects"] for f in out["folds"]] == [27, 12, 18, 6] and out["train_only"] == []
    assert split.check(out, units) == []                             # no plant_id in more than one fold


def test_two_plants_give_two_folds_by_plant_and_never_date_groups():
    units = [unit(f"2026110{d}__{p}", p, f"2026110{d}") for d in (1, 2, 3, 4) for p in ("tom_01", "tom_02")]
    out = split.propose(units, CFG)
    assert out["mode"] == "leave_one_plant_out" and [f["fold"] for f in out["folds"]] == ["plant_tom_01", "plant_tom_02"]
    for f in out["folds"]:                                           # photos of the same plant always fall in the same fold
        assert f["kind"] == "plant" and f["flags"] == [] and len(f["val"]) == 4 and len(f["train"]) == 4
        assert {u["plant_id"] for u in units if u["key"] in f["val"]}.isdisjoint({u["plant_id"] for u in units if u["key"] in f["train"]})
    assert split.check(out, units) == []


def test_the_check_finds_a_plant_or_a_session_in_more_than_one_fold():
    units = [unit("a", "tom_01", "s1"), unit("b", "tom_01", "s2"), unit("c", "tom_02", "s1"), unit("d", "tom_03", "s2")]
    leak = {"folds": [{"fold": "f1", "kind": "plant", "val": ["b"], "train": ["a", "c", "d"]}]}
    assert split.check(leak, units) == ["fold f1: plant in training although it is validated on: tom_01"]
    twice = {"folds": [{"fold": "f1", "kind": "plant", "val": ["a"], "train": ["c", "d"]},
                       {"fold": "f2", "kind": "plant", "val": ["b"], "train": ["c", "d"]}]}
    assert split.check(twice, units) == ["plant validated in two folds (f1, f2): tom_01"]
    both = {"folds": [{"fold": "f1", "kind": "plant", "val": ["a", "b"], "train": ["a", "c", "d"]}]}
    assert "fold f1: photo in both parts: a" in split.check(both, units)


def test_too_little_data_is_said_plainly_and_unidentified_photos_are_never_validated_on():
    one_plant = [unit("a", "tom_01", "s1"), unit("b", "tom_01", "s2")]         # one plant, two dates: still no fold
    out = split.propose(one_plant, CFG)
    assert out["mode"] == "cannot_split" and out["folds"] == [] and out["train_only"] == ["a", "b"]
    roboflow_only = [unit("r1", None, None), unit("r2", None, None)]
    out = split.propose(roboflow_only, CFG)
    assert out["mode"] == "no_validation_units" and out["folds"] == [] and out["train_only"] == ["r1", "r2"]
    mixed = [unit(f"2026110{d}__{p}", p, f"2026110{d}") for d in (1, 2) for p in ("tom_01", "tom_02", "tom_03")] + roboflow_only
    out = split.propose(mixed, CFG)
    assert out["mode"] == "leave_one_plant_out" and len(out["folds"]) == 3 and out["train_only"] == ["r1", "r2"]
    assert all({"r1", "r2"} <= set(f["train"]) and not {"r1", "r2"} & set(f["val"]) for f in out["folds"])
    assert split.check(out, mixed) == []
    bad = {"folds": [{"fold": "f", "kind": "plant", "val": ["r1"], "train": ["r2"]}]}
    assert split.check(bad, mixed) == ["fold f: validated photo has no plant_id and no tray position: r1"]


def test_the_split_tool_reads_the_human_answers(repo, capsys):
    propose_demo(repo, "foliage_leaf_mask", repo["session"], capsys)
    doc = proposal(repo, repo["session"], "foliage_leaf_mask", "a1")
    save_answer(repo, page_answer(doc, {o["id"]: "accept" for o in doc["objects"] if o["cls"] == "leaf"}))
    code, out = call(split, ["--config", str(repo["config"])], capsys)
    assert code == 0
    assert out["models"]["foliage_variegated"]["mode"] == "cannot_split" and out["models"]["foliage_variegated"]["photos"] == 1
    assert out["models"]["foliage_non_variegated"]["mode"] == "no_validation_units"
    assert out["models"]["tomato_detector"]["mode"] == "no_validation_units"
    written = json.loads(Path(out["split_proposal"]).read_text(encoding="utf-8"))
    assert written["status"] == "proposed" and "held-out" in written["note"]


# ---------------------------------------------------------------- small parts
def test_mask_to_polygons_and_back():
    mask = np.zeros((120, 160), bool)
    mask[20:80, 30:110] = True
    mask[100:103, 5:8] = True                                    # a speck, below 1 % of the largest part
    polygons = masks.mask_to_polygons(mask, 1.0, 0.01)
    assert len(polygons) == 1
    back = masks.polygons_to_mask(polygons, (160, 120))
    big = mask.copy()
    big[100:103, 5:8] = False
    assert (back & big).sum() / (back | big).sum() > 0.97
    assert masks.polygons_box(polygons) == [30.0, 20.0, 109.0, 79.0]
    shifted = masks.mask_to_polygons(mask[20:80, 30:110], 1.0, 0.01, offset=(30, 20))
    assert masks.polygons_box(shifted) == [30.0, 20.0, 109.0, 79.0]


def test_stage_names_and_source_resolution(repo):
    assert [sources.stage_of(n) for n in ("shoot", "mature leaf", "old leaf", "New_Leaf", "leaf")] == ["shoot", "mature", "old", "shoot", "mature"]
    config = common.load(repo["config"])
    assert sources.resolve(config, "20261101_s1")[0] == "phone" and sources.resolve(config, "alocasia_v3")[0] == "roboflow"
    with pytest.raises(common.ToolError):
        sources.resolve(config, "nope")
    assert labels.load(config, "foliage_leaf_mask") == []
