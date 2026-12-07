"""Tests for the owner's instructions of 2026-11-23 (decisions C13-C17): old photos with plant_id = unknown,
`fill_photos_csv`, the Kaggle pack for SAM automatic masks and `propose --masks-from`. Synthetic data only.
"""

import json
from pathlib import Path

from PIL import Image

from phone_analysis import common, export_labels, fill_photos_csv, ingest, kaggle_sam_auto, new_session, propose, split
from test_step2 import call, page_answer, proposal, repo, save_answer  # noqa: F401  (repo is a fixture)

W, H = 400, 300


def old_session(repo: dict, names=("IMG_7101.jpg", "IMG_7102.jpg", "IMG_7200.jpg")) -> Path:
    """A session of old Alocasia photos: files in raw/, photos.csv still header-only."""
    assert new_session.main(["--config", str(repo["config"]), "--session", "alocasia_old"]) == 0
    session = repo["root"] / "data" / "phone" / "alocasia_old"
    for k, name in enumerate(names):
        Image.new("RGB", (W, H), (40 + k, 110, 50)).save(session / "raw" / name)
    return session


def fill(repo: dict, capsys, *extra: str) -> tuple[int, dict]:
    return call(fill_photos_csv, ["--config", str(repo["config"]), "--session", "alocasia_old", "--crop", "foliage",
                                  "--plant-id", "unknown", *extra], capsys)


def test_fill_photos_csv_appends_unknown_rows_and_the_ingest_accepts_them(repo, capsys):
    session = old_session(repo)
    code, out = fill(repo, capsys)
    assert code == 0 and out["rows_before"] == 0 and out["added"] == 3
    rows = ingest.read_rows(session / "photos.csv")
    assert [(r["photo_id"], r["plant_id"], r["crop"], r["cultivar"], r["group"]) for r in rows] == [
        ("IMG_7101.jpg", "unknown", "foliage", "", ""), ("IMG_7102.jpg", "unknown", "foliage", "", ""),
        ("IMG_7200.jpg", "unknown", "foliage", "", "")]
    before = (session / "photos.csv").read_bytes()
    code, out = fill(repo, capsys)                                   # a second run adds nothing and changes nothing
    assert out["added"] == 0 and (session / "photos.csv").read_bytes() == before

    code, out = call(ingest, ["--config", str(repo["config"]), "--session", "alocasia_old"], capsys)
    assert code == 0 and out["photos"] == 3 and out["new_cultivars"] == {}       # no cultivar is learned from an unknown row
    # an identified foliage plant still needs its cultivar and group
    (session / "photos.csv").write_text((session / "photos.csv").read_text(encoding="utf-8-sig")
                                        + "IMG_7200,,,alo_01,foliage,,,,,\n", encoding="utf-8")
    code, out = call(ingest, ["--config", str(repo["config"]), "--session", "alocasia_old"], capsys)
    assert code == common.EXIT_BAD_CONFIG and out["bad_rows"][0]["row"] == 5


def test_fill_photos_csv_refuses_rows_the_ingest_would_refuse(repo, capsys):
    session = old_session(repo)
    before = (session / "photos.csv").read_bytes()
    code, out = call(fill_photos_csv, ["--config", str(repo["config"]), "--session", "alocasia_old", "--crop", "foliage",
                                       "--plant-id", "alo_09"], capsys)      # identified plant, but no cultivar or group
    assert code == common.EXIT_BAD_CONFIG and len(out["bad_rows"]) == 3
    assert (session / "photos.csv").read_bytes() == before            # nothing was written


def labelled_unknown(repo: dict, capsys, **answer_fields) -> dict:
    old_session(repo, names=("IMG_7101.jpg",))
    assert fill(repo, capsys)[0] == 0
    args = ["--config", str(repo["config"]), "--task", "foliage_leaf_mask", "--source", "alocasia_old", "--provider", "demo"]
    assert call(propose, args, capsys)[0] == 0
    doc = proposal(repo, repo["root"] / "data" / "phone" / "alocasia_old", "foliage_leaf_mask", "IMG_7101")
    assert doc["photo"]["plant_id"] == "unknown" and doc["photo"]["group"] == ""
    answer = page_answer(doc, {o["id"]: "accept" for o in doc["objects"] if o["cls"] == "leaf"})
    answer["photo_group"] = None          # the page: a phone photo without a csv group starts unassigned
    answer.update(answer_fields)
    save_answer(repo, answer)
    return answer


def test_an_unknown_photo_gets_its_group_on_the_page_and_waits_until_then(repo, capsys):
    answer = labelled_unknown(repo, capsys)
    cfg = ["--config", str(repo["config"]), "--task", "foliage_leaf_mask"]
    out = call(export_labels, cfg, capsys)[1]
    assert out["waiting_for_group"]["masks"] == 5 and out["subsets"]["variegated"] == {} and out["subsets"]["non_variegated"] == {}
    answer["photo_group"] = "non_variegated"                       # "same for the whole photo" on the page
    save_answer(repo, answer)
    out = call(export_labels, cfg, capsys)[1]
    assert out["waiting_for_group"]["masks"] == 0 and out["subsets"]["non_variegated"]["leaf"] == 5
    centre = next(o for o in answer["objects"] if o["cls"] == "canopy")
    centre.update(canopy_group="variegated", group_source="owner_canopy")   # one plant set differently from the rest of the photo
    save_answer(repo, answer)
    out = call(export_labels, cfg, capsys)[1]
    assert out["subsets"]["variegated"]["leaf"] == 3 and out["subsets"]["non_variegated"]["leaf"] == 2


def test_unknown_plants_are_training_only(repo, capsys):
    labelled_unknown(repo, capsys, photo_group="variegated")
    config = common.load(repo["config"])
    units = split.units_of(config, "foliage_leaf_mask", "variegated")
    assert len(units) == 1 and units[0]["plant_id"] is None       # no plant identity
    out = split.propose(units, config["thresholds"]["split"])
    assert out["mode"] == "no_validation_units" and out["folds"] == [] and out["train_only"] == [units[0]["key"]]
    # the tomato rule (folds by plant): a photo without plant identity is training data in every fold
    mixed = units + [{"key": f"20261101__x{d}", "plant_id": f"tom_0{d}", "session": "20261101", "objects": 4, "tray_pos": None} for d in (1, 2, 3)]
    out = split.propose(mixed, config["thresholds"]["split"])
    assert len(out["folds"]) == 3 and out["train_only"] == [units[0]["key"]] and split.check(out, mixed) == []
    assert all(units[0]["key"] in f["train"] and units[0]["key"] not in f["val"] for f in out["folds"])    # in training, never validated on


# ---------------------------------------------------------------- Kaggle pack and --masks-from
def test_the_kaggle_pack_holds_the_foliage_photos_minus_the_excluded_names(repo, capsys):
    session = old_session(repo)
    Image.new("RGB", (3000, 2000), (40, 110, 50)).save(session / "raw" / "IMG_7300.jpg")      # larger than SAM's working size
    assert fill(repo, capsys)[0] == 0
    names = repo["root"] / "covered.txt"
    names.write_text("# photos covered by another label set\nIMG_7102.jpg\nimg_7200.JPG\n", encoding="utf-8")
    raw_before = {p.name: p.read_bytes() for p in (session / "raw").iterdir()}
    code, out = call(kaggle_sam_auto, ["--config", str(repo["config"]), "--source", "alocasia_old", "--exclude-names", str(names),
                                       "--pack-id", "p1"], capsys)
    assert code == 0 and out["photos_packed"] == 2 and out["left_out"] == 2 and out["left_out_reasons"] == {"listed in covered.txt": 2}
    pack = Path(out["pack_dir"])
    manifest = json.loads((pack / "dataset" / "manifest.json").read_text(encoding="utf-8"))
    assert [p["stem"] for p in manifest["photos"]] == ["IMG_7101", "IMG_7300"]
    big = manifest["photos"][1]
    assert big["img_size"] == [3000, 2000] and big["scale"] == 1536 / 3000 and big["key"] == "alocasia_old__IMG_7300"
    assert Image.open(pack / "dataset" / big["file"]).size == (1536, 1024)               # shrunk copy; the original is untouched
    assert {p.name: p.read_bytes() for p in (session / "raw").iterdir()} == raw_before
    assert manifest["sam"]["checkpoint_sha256"] == common.load(repo["config"])["providers"]["sam"]["checkpoint_sha256"]
    assert (pack / "dataset" / "code" / "masks.py").read_bytes() == (common.REPO_ROOT / "phone_analysis" / "masks.py").read_bytes()
    kernel = json.loads((pack / "kernel" / "kernel-metadata.json").read_text(encoding="utf-8"))
    dataset = json.loads((pack / "dataset" / "dataset-metadata.json").read_text(encoding="utf-8"))
    assert kernel["enable_gpu"] and kernel["machine_shape"] == "NvidiaTeslaT4" and kernel["dataset_sources"] == [dataset["id"]]
    assert all(len(doc["id"].split("/")[1]) <= 50 for doc in (kernel, dataset)) and (pack / "kernel" / kernel["code_file"]).is_file()
    assert (pack / "README_KO.md").is_file() and json.loads((pack / "pack.json").read_text(encoding="utf-8"))["left_out_photos"]
    code, out = call(kaggle_sam_auto, ["--config", str(repo["config"]), "--source", "alocasia_old", "--pack-id", "p1"], capsys)
    assert code == common.EXIT_BAD_CONFIG and "already exists" in out["error"]            # a pack is never overwritten


def kaggle_output(pack: Path, manifest: dict, stems: list[str]) -> Path:
    """What the kernel writes, made by hand: one square mask per photo, in original-photo coordinates."""
    out = pack / "output"
    (out / "masks").mkdir(parents=True)
    for photo in manifest["photos"]:
        if photo["stem"] in stems:
            common.write_json(out / "masks" / f"{photo['stem']}.json", {
                "schema": "sam-auto-masks-1", "kind": "model_proposal", "pack_id": manifest["pack_id"], "stem": photo["stem"],
                "key": photo["key"], "raw_sha256": photo["raw_sha256"], "img_size": photo["img_size"], "scale": photo["scale"], "seconds": 3.2,
                "masks": [{"polygons": [[[150.0, 100.0], [250.0, 100.0], [250.0, 200.0], [150.0, 200.0]]], "predicted_iou": 0.93, "stability_score": 0.97}]})
    common.write_json(out / "run_info.json", {"pack_id": manifest["pack_id"], "model_name": "SAM 2.1 hiera base+ (public, untuned)",
                                              "checkpoint_sha256": manifest["sam"]["checkpoint_sha256"], "gpu": "Tesla T4", "device": "cuda"})
    return out


def test_masks_from_a_kaggle_run_become_proposals_without_a_local_model(repo, capsys):
    session = old_session(repo, names=("IMG_7101.jpg", "IMG_7102.jpg"))
    assert fill(repo, capsys)[0] == 0
    code, out = call(kaggle_sam_auto, ["--config", str(repo["config"]), "--source", "alocasia_old", "--pack-id", "p1"], capsys)
    pack = Path(out["pack_dir"])
    manifest = json.loads((pack / "dataset" / "manifest.json").read_text(encoding="utf-8"))
    output = kaggle_output(pack, manifest, ["IMG_7101"])               # the run produced a file for one of the two photos

    args = ["--config", str(repo["config"]), "--task", "foliage_leaf_mask", "--source", "alocasia_old", "--masks-from", str(output)]
    code, out = call(propose, args, capsys)                             # no --provider: sam_auto would be needed, but is never loaded
    assert code == common.EXIT_GATE_FAILED and out["written"] == 1
    assert out["failed"] == [{"photo_id": "IMG_7102.jpg", "reason": f"ValueError: no mask file IMG_7102.json under {output}"}]
    doc = proposal(repo, session, "foliage_leaf_mask", "IMG_7101")
    assert doc["provider"]["name"] == "sam_auto" and doc["provider"]["ran_on"] == "kaggle" and doc["provider"]["pack_id"] == "p1"
    assert doc["provider"]["public_untuned"] is True and doc["provider"]["device"] == "Tesla T4"
    assert len(doc["objects"]) == 1 and doc["objects"][0]["box"] == [150.0, 100.0, 250.0, 200.0] and doc["objects"][0]["origin"] == "sam_auto"
    assert doc["kind"] == "model_proposal" and doc["centre_plant"]["flag"] == "no_canopy_all_counted"

    # a mask file made from another file than the one now in raw/ is refused
    Image.new("RGB", (W, H), (200, 10, 10)).save(session / "raw" / "IMG_7101.jpg")
    code, out = call(propose, args + ["--force"], capsys)
    assert code == common.EXIT_GATE_FAILED and "was made from another file" in out["failed"][0]["reason"]
