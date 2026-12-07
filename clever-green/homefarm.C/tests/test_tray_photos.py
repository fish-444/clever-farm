"""Tomato tray photos (owner decisions C25-C30): rows filled from the file names, the optional
`source` and `tray_pos` columns, and the split by tray position. Synthetic data only.
"""

import json

from PIL import Image

from phone_analysis import common, fill_photos_csv, ingest, new_session, propose, split
from test_step2 import call, page_answer, proposal, repo, save_answer  # noqa: F401  (repo is a fixture)

REGEX = r"^(?P<series>S\d+)_(?P<date>\d{8})_(?P<time>\d{4})_(?P<tray_pos>\d)_IMG_\d+$"
NAMES = ["S01_20261019_0242_1_IMG_8829.jpg", "S01_20261019_0243_4_IMG_8832.jpg", "S02_20261019_1029_1_IMG_8840.jpg"]


def tray_session(repo: dict, names=NAMES):
    assert new_session.main(["--config", str(repo["config"]), "--session", "tray"]) == 0
    session = repo["root"] / "data" / "phone" / "tray"
    for name in names:
        Image.new("RGB", (300, 300), (150, 160, 150)).save(session / "raw" / name)
    return session


def fill(repo: dict, capsys, *extra: str):
    return call(fill_photos_csv, ["--config", str(repo["config"]), "--session", "tray", "--crop", "tomato", "--plant-id", "unknown",
                                  "--phone-model", "unknown", "--source-tag", "cropped_square_copy", "--name-regex", REGEX, *extra], capsys)


def test_rows_are_filled_from_the_file_names(repo, capsys):
    session = tray_session(repo)
    code, out = fill(repo, capsys)
    assert code == 0 and out["added"] == 3 and out["columns"][-2:] == ["source", "tray_pos"]
    rows = ingest.read_rows(session / "photos.csv")
    assert [(r["photo_id"], r["date_time"], r["tray_pos"], r["notes"]) for r in rows] == [
        (NAMES[0], "2026-10-19 02:42", "1", "S01"), (NAMES[1], "2026-10-19 02:43", "4", "S01"), (NAMES[2], "2026-10-19 10:29", "1", "S02")]
    assert {(r["phone_model"], r["plant_id"], r["crop"], r["group"], r["source"]) for r in rows} == {
        ("unknown", "unknown", "tomato", "n/a", "cropped_square_copy")}      # a tomato row's group is written as n/a
    code, out = call(ingest, ["--config", str(repo["config"]), "--session", "tray"], capsys)
    assert code == 0 and out["photos"] == 3 and out["over_photo_limit"] == {}
    code, out = fill(repo, capsys)                                    # nothing new: nothing added, header not duplicated
    assert out["added"] == 0 and (session / "photos.csv").read_text(encoding="utf-8-sig").count("tray_pos") == 1

    assert call(propose, ["--config", str(repo["config"]), "--task", "tomato_boxes", "--source", "tray"], capsys)[0] == 0
    doc = proposal(repo, session, "tomato_boxes", NAMES[1][:-4])
    assert doc["photo"]["tray_pos"] == 4 and doc["photo"]["source_tag"] == "cropped_square_copy" and doc["photo"]["plant_id"] == "unknown"


def test_a_name_that_does_not_match_stops_the_fill(repo, capsys):
    session = tray_session(repo, names=NAMES + ["IMG_0001.jpg"])
    before = (session / "photos.csv").read_bytes()
    code, out = fill(repo, capsys)
    assert code == common.EXIT_BAD_CONFIG and out["unmatched"] == ["IMG_0001.jpg"]
    assert (session / "photos.csv").read_bytes() == before


def test_a_session_without_the_optional_columns_still_reads(repo):
    rows = ingest.read_rows(repo["session"] / "photos.csv")           # the fixture session has only the ten base columns
    assert all(r["tray_pos"] == "" and r["source"] == "" for r in rows)


# ---------------------------------------------------------------- folds by tray group
CFG = {"tray_pos": {"groups": [[1, 2, 3], [4, 5, 6], [7, 8, 9]], "m1_trained_groups": [[4, 5, 6], [7, 8, 9]]}}
GROUPS = CFG["tray_pos"]["groups"]


def tray_units(rounds=("S01", "S02", "S03")):
    return [{"key": f"tray__{s}_{pos}", "plant_id": None, "session": "tray", "tray_pos": pos, "objects": 2} for s in rounds for pos in range(1, 10)]


def test_tray_photos_give_three_folds_by_tray_group_the_same_fold_in_every_round():
    units = tray_units()
    out = split.propose(units, CFG)
    assert out["mode"] == "tray_group_folds" and [f["fold"] for f in out["folds"]] == ["tray_1", "tray_2", "tray_3"]
    for f, group in zip(out["folds"], GROUPS):
        assert f["tray_positions"] == group and len(f["val"]) == 9 and len(f["train"]) == 18 and f["val_objects"] == 18
        assert {u["tray_pos"] for u in units if u["key"] in f["val"]} == set(group)                 # every round of the tray
        assert not {u["tray_pos"] for u in units if u["key"] in f["train"]} & set(group)
    # trays 2 and 3 are the ones M1 (inside H2) was trained on
    assert [f["flags"] for f in out["folds"]] == [[], ["m1_trained_on_this_tray"], ["m1_trained_on_this_tray"]]
    assert out["train_only"] == [] and out["tray_positions"] == {pos: 6 for pos in range(1, 10)}
    assert split.check(out, units, GROUPS) == []


def test_the_check_finds_a_tray_group_in_more_than_one_fold():
    units = tray_units()
    by_pos = lambda *positions: [u["key"] for u in units if u["tray_pos"] in positions]          # noqa: E731
    # tray 1 cut in two: positions 1 and 2 validated in different folds, and position 2 in training while 1 is validated
    cut = {"folds": [{"fold": "a", "kind": "tray_group", "val": by_pos(1), "train": by_pos(2, 3, 4, 5, 6, 7, 8, 9)},
                     {"fold": "b", "kind": "tray_group", "val": by_pos(2, 3), "train": by_pos(4, 5, 6, 7, 8, 9)}]}
    problems = split.check(cut, units, GROUPS)
    assert "fold a: tray positions [2, 3] are in training although their tray is validated on" in problems
    assert "tray positions [1, 2, 3] validated in two folds (a, b)" in problems
    # one round of a position validated, the other rounds in training
    round_leak = {"folds": [{"fold": "a", "kind": "tray_group", "val": ["tray__S01_1"],
                             "train": [u["key"] for u in units if u["key"] != "tray__S01_1" and u["tray_pos"] not in (2, 3)]}]}
    assert split.check(round_leak, units, GROUPS) == ["fold a: tray positions [1] are in training although their tray is validated on"]


def test_tray_photos_and_identified_plants_are_folded_side_by_side():
    plants = [{"key": f"2026110{d}__{p}", "plant_id": p, "session": f"2026110{d}", "tray_pos": None, "objects": 3}
              for d in (1, 2, 3) for p in ("tom_01", "tom_02", "tom_03")]
    units = tray_units() + plants
    out = split.propose(units, CFG)
    assert out["mode"] == "tray_group_folds+leave_one_plant_out" and len(out["folds"]) == 6
    assert [f["kind"] for f in out["folds"]] == ["tray_group"] * 3 + ["plant"] * 3
    assert all(len(f["val"]) + len(f["train"]) == len(units) for f in out["folds"])
    assert split.check(out, units, GROUPS) == []


def test_the_split_tool_gives_the_detector_and_the_h2_fine_tune_the_same_folds(repo, capsys):
    session = tray_session(repo)
    assert fill(repo, capsys)[0] == 0
    for task in ("tomato_boxes", "tomato_leaf_check"):
        assert call(propose, ["--config", str(repo["config"]), "--task", task, "--source", "tray", "--provider", "demo"], capsys)[0] == 0
        for name in NAMES:
            doc = proposal(repo, session, task, name[:-4])
            answer = page_answer(doc, {o["id"]: "whole_leaflet" for o in doc["objects"] if o["cls"] != "canopy"})
            answer["no_truss_visible"] = True
            save_answer(repo, answer)
    code, out = call(split, ["--config", str(repo["config"])], capsys)
    assert code == 0
    for model in ("tomato_detector", "h2_tomato_finetune"):
        m = out["models"][model]
        assert m["mode"] == "tray_group_folds" and m["photos"] == 3 and m["problems"] == []
        assert [(f["fold"], f["val_photos"], f["flags"]) for f in m["folds"]] == [("tray_1", 2, []), ("tray_2", 1, ["m1_trained_on_this_tray"])]
    doc = json.loads((repo["root"] / "data" / "labels" / "split_proposal.json").read_text(encoding="utf-8"))
    folds = lambda model: [(f["fold"], f["val"]) for f in doc["models"][model]["folds"]]          # noqa: E731
    assert folds("tomato_detector") == folds("h2_tomato_finetune")
    assert folds("tomato_detector")[0][1] == sorted(f"tray__{n[:-4]}" for n in NAMES if "_1_IMG" in n)
