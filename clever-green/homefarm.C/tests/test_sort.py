"""Tests of the photo-sort tools (phone_analysis.sort). Synthetic photos only; no model."""

import hashlib
import json
from pathlib import Path

import pytest
from PIL import Image

from phone_analysis.sort import export, inventory, manifest, review
from phone_analysis.sort.common import load_sources, manifest_path, read_csv

CONFIG = str(Path(__file__).resolve().parent.parent / "config" / "config.json")


def _jpg(path: Path, colour: int, size=(64, 48)) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, (colour, 90, 40)).save(path, "JPEG")


@pytest.fixture
def world(tmp_path):
    """Three sources: a phone export (with a screenshot, a video, a duplicate), a copy of part of
    it, and a tray. Returns (sources_file, out_dir, source_root)."""
    root = tmp_path / "src"
    _jpg(root / "phone" / "IMG_1.jpg", 10)
    _jpg(root / "phone" / "IMG_2.jpg", 20)
    Image.new("RGB", (1179, 2556), (255, 255, 255)).save(root / "phone" / "shot.PNG")
    (root / "phone" / "clip.MOV").write_bytes(b"not really a video")
    (root / "copy" / "IMG_1.jpg").parent.mkdir(parents=True)
    (root / "copy" / "IMG_1.jpg").write_bytes((root / "phone" / "IMG_1.jpg").read_bytes())  # same
    _jpg(root / "copy" / "IMG_2.jpg", 99)  # same name, different content
    _jpg(root / "tray" / "S01_1.jpg", 30)
    (root / "tray" / "note.txt").write_text("not a photo", encoding="utf-8")
    sources = {
        "output_root": str(tmp_path / "sorted"), "preview_px": 32,
        "image_ext": [".jpg", ".png"], "video_ext": [".mov", ".mp4"],
        "screenshot": {"ext": [".png"], "widths_px": [1179]},
        "sources": [
            {"name": "phone", "id_prefix": "ph", "path": str(root / "phone"), "rule": None,
             "screenshot_rule": True, "enabled": True},
            {"name": "copy", "id_prefix": "cp", "path": str(root / "copy"), "rule": None,
             "screenshot_rule": False, "enabled": True},
            {"name": "tray", "id_prefix": "tr", "path": str(root / "tray"), "rule": "tomato_whole",
             "screenshot_rule": False, "enabled": True},
            {"name": "board", "id_prefix": "cb", "path": None, "rule": "tomato_individual",
             "screenshot_rule": False, "enabled": False},
        ]}
    sources_file = tmp_path / "sort_sources.json"
    sources_file.write_text(json.dumps(sources), encoding="utf-8")
    return sources_file, tmp_path / "sorted", root


def _cli(module, sources_file, *extra):
    return module.main(["--config", CONFIG, "--sources", str(sources_file), *extra])


def _tree_hash(root: Path) -> dict[str, str]:
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file()}


def _inventory(world):
    sources_file, out, _ = world
    assert _cli(inventory, sources_file) == 0
    return {r["path"].split("src")[-1].replace("\\", "/"): r for r in read_csv(out / "inventory.csv")}


def test_duplicates_one_main_one_dup_of(world):
    rows = _inventory(world)
    main, dup = rows["/phone/IMG_1.jpg"], rows["/copy/IMG_1.jpg"]
    assert main["dup_of"] == "" and dup["dup_of"] == main["file_id"]


def test_same_name_different_content_kept_and_flagged(world):
    rows = _inventory(world)
    a, b = rows["/phone/IMG_2.jpg"], rows["/copy/IMG_2.jpg"]
    assert a["dup_of"] == "" and b["dup_of"] == ""
    assert a["flags"] == b["flags"] == "same_name_diff_content"


def test_non_image_listed_with_reason_not_dropped(world):
    rows = _inventory(world)
    assert rows["/tray/note.txt"]["error"] == "not_image_or_video"


def test_rules_tray_screenshot_video_and_manifest_class(world):
    sources_file, out, _ = world
    _inventory(world)
    assert _cli(manifest, sources_file) == 1  # photos without a rule are still unlabelled
    all_rows = read_csv(manifest_path(load_sources(sources_file)))
    by_name = {Path(r["path"]).name: r for r in all_rows}
    assert by_name["S01_1.jpg"]["class"] == "tomato_whole"
    assert by_name["S01_1.jpg"]["label_source"] == "rule_source"
    assert by_name["shot.PNG"]["class"] == "other"
    assert by_name["shot.PNG"]["label_source"] == "rule_screenshot"
    assert by_name["clip.MOV"]["class"] == "excluded_video"
    assert by_name["IMG_1.jpg"]["class"] == "unlabelled"
    # 8 files - 1 duplicate - 1 txt = 6 rows (two IMG_2.jpg stay, flagged)
    assert "note.txt" not in by_name and len(all_rows) == 6


def test_manifest_one_class_each_and_unsure_kept_when_saved(world):
    sources_file, out, _ = world
    _inventory(world)
    rows = {Path(r["path"]).name + r["source"]: r["file_id"] for r in read_csv(out / "inventory.csv")}
    human = {rows["IMG_1.jpgphone"]: "foliage_individual", rows["IMG_2.jpgphone"]: "unsure",
             rows["IMG_2.jpgcopy"]: "foliage_whole",
             rows["S01_1.jpgtray"]: "tomato_individual"}  # the owner fixes a wrong rule
    (out / "human").mkdir()
    (out / "human" / "labels.json").write_text(json.dumps({"labels": human}), encoding="utf-8")
    assert _cli(manifest, sources_file) == 0  # unsure saved by the owner is not an open item
    result = read_csv(out / "manifest.csv")
    assert all(r["class"] for r in result)
    by_id = {r["file_id"]: r for r in result}
    tray = by_id[rows["S01_1.jpgtray"]]
    assert tray["class"] == "tomato_individual" and tray["label_source"] == "human"
    assert "rule_overridden:tomato_whole" in tray["notes"]
    assert by_id[rows["IMG_2.jpgphone"]]["class"] == "unsure"


def test_proposal_never_becomes_the_class(world):
    sources_file, out, _ = world
    _inventory(world)
    ids = {Path(r["path"]).name + r["source"]: r["file_id"] for r in read_csv(out / "inventory.csv")}
    (out / "proposals.csv").write_text(
        "file_id,top_class,top_score,second_class,second_score,margin,model,seconds\n"
        f"{ids['IMG_1.jpgphone']},foliage_whole,0.9,other,0.1,0.8,m,0.1\n", encoding="utf-8")
    _cli(manifest, sources_file)
    row = {r["file_id"]: r for r in read_csv(out / "manifest.csv")}[ids["IMG_1.jpgphone"]]
    assert row["class"] == "unlabelled" and row["proposal_class"] == "foliage_whole"
    assert row["proposal_agrees"] == ""


def test_python_never_writes_human_folder(world):
    sources_file, out, _ = world
    _inventory(world)
    _cli(review, sources_file)
    _cli(manifest, sources_file)
    _cli(export, sources_file, "--class", "tomato_whole")
    assert not (out / "human").exists()
    assert (out / "review.html").exists()
    # only common.read_human_labels may touch the path, and only to read it
    code = "".join(p.read_text(encoding="utf-8") for p in
                   Path(review.__file__).parent.glob("*.py") if p.name != "common.py")
    assert "human_labels_path" not in code.replace("import", "")


def test_originals_unchanged_by_every_tool(world):
    sources_file, out, root = world
    before = _tree_hash(root)
    _inventory(world)
    _cli(review, sources_file)
    _cli(manifest, sources_file)
    _cli(export, sources_file, "--class", "tomato_whole")
    assert _tree_hash(root) == before


def test_export_copies_class_keeping_names(world):
    sources_file, out, _ = world
    _inventory(world)
    _cli(manifest, sources_file)
    assert _cli(export, sources_file, "--class", "tomato_whole") == 0
    assert [p.name for p in (out / "tomato_whole").iterdir()] == ["S01_1.jpg"]


def test_disabled_source_is_skipped(world):
    rows = _inventory(world)
    assert not any("board" in r["source"] for r in rows.values())


def test_rule_proposal_is_not_a_label_and_exclude_subdirs(world):
    sources_file, out, root = world
    cfg = json.loads(sources_file.read_text(encoding="utf-8"))
    _jpg(root / "board" / "B1.jpg", 40)
    _jpg(root / "board" / "cm" / "C1.jpg", 50)
    cfg["sources"].append({"name": "board_p", "id_prefix": "bp", "path": str(root / "board"),
                           "exclude_subdirs": ["cm"], "rule": None,
                           "rule_proposal": "tomato_individual", "screenshot_rule": False,
                           "enabled": True})
    cfg["sources"].append({"name": "board_cm", "id_prefix": "bm", "path": str(root / "board" / "cm"),
                           "rule": None, "screenshot_rule": False, "enabled": True})
    sources_file.write_text(json.dumps(cfg), encoding="utf-8")
    _inventory(world)
    ids = {Path(r["path"]).name: r["file_id"] for r in read_csv(out / "inventory.csv")}
    assert ids["B1.jpg"].startswith("bp") and ids["C1.jpg"].startswith("bm")  # cm only once
    (out / "human").mkdir()
    (out / "human" / "labels.json").write_text(json.dumps({
        "labels": {ids["B1.jpg"]: "tomato_individual"},
        "views": {ids["B1.jpg"]: "top", ids["IMG_1.jpg"]: "side"}}), encoding="utf-8")
    _cli(manifest, sources_file)
    rows = {Path(r["path"]).name: r for r in read_csv(out / "manifest.csv")}
    assert rows["B1.jpg"]["class"] == "tomato_individual" and rows["B1.jpg"]["view"] == "top"
    assert rows["B1.jpg"]["label_source"] == "human" and rows["B1.jpg"]["rule_proposal"] == "tomato_individual"
    assert rows["C1.jpg"]["rule_proposal"] == "" and rows["C1.jpg"]["class"] == "unlabelled"
    assert rows["IMG_1.jpg"]["view"] == ""  # view only on tomato_individual rows


def test_unconfirmed_rule_proposal_stays_unlabelled(world):
    sources_file, out, root = world
    cfg = json.loads(sources_file.read_text(encoding="utf-8"))
    _jpg(root / "board" / "B1.jpg", 40)
    cfg["sources"].append({"name": "board_p", "id_prefix": "bp", "path": str(root / "board"),
                           "rule": None, "rule_proposal": "tomato_individual",
                           "screenshot_rule": False, "enabled": True})
    sources_file.write_text(json.dumps(cfg), encoding="utf-8")
    _inventory(world)
    _cli(manifest, sources_file)
    row = next(r for r in read_csv(out / "manifest.csv") if r["path"].endswith("B1.jpg"))
    assert row["class"] == "unlabelled" and row["rule_proposal"] == "tomato_individual"
