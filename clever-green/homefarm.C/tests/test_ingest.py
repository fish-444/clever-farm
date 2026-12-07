"""Step 1 tests: new_session and ingest on synthetic photos (no real photos, no models)."""

import hashlib
import json
from pathlib import Path

import pytest
from PIL import Image

from phone_analysis import common, ingest, new_session

HEADER = ",".join(new_session.PHOTOS_COLUMNS)
TOMATO = "t1,2026-11-23 10:00,,tom_01,tomato,,n/a,40,lamp,"
FOLIAGE = "a1,2026-11-23 10:05,,alo_01,foliage,Frydek,variegated,30,window,"


def last_json(capsys) -> dict:
    return json.loads(capsys.readouterr().out.strip().splitlines()[-1])


def save_photo(path: Path, size=(40, 30), orientation: int | None = None) -> None:
    exif = Image.Exif()
    exif[0x0110] = "TestPhone 1"
    if orientation:
        exif[0x0112] = orientation
    Image.new("RGB", size, (30, 120, 40)).save(path, exif=exif)


@pytest.fixture
def repo(tmp_path: Path) -> dict:
    """A config in tmp_path whose paths point into tmp_path, and one session made by new_session."""
    config = json.loads((common.REPO_ROOT / "config" / "config.example.json").read_text(encoding="utf-8"))
    config["paths"] = {key: (tmp_path / value).as_posix() for key, value in config["paths"].items()}
    config_path = tmp_path / "config.json"
    common.write_json(config_path, config)
    assert new_session.main(["--config", str(config_path), "--session", "s1"]) == 0
    session = tmp_path / "data" / "phone" / "s1"
    save_photo(session / "raw" / "t1.jpg", orientation=6)  # stored 40 x 30, shown 30 x 40
    save_photo(session / "raw" / "a1.jpg")
    return {"config": config_path, "session": session}


def run_ingest(repo: dict, rows: list[str], capsys) -> tuple[int, dict]:
    (repo["session"] / "photos.csv").write_text("\n".join([HEADER, *rows]) + "\n", encoding="utf-8")
    capsys.readouterr()
    code = ingest.main(["--config", str(repo["config"]), "--session", str(repo["session"])])
    return code, last_json(capsys)


def cultivars(repo: dict) -> dict:
    return json.loads(repo["config"].read_text(encoding="utf-8"))["cultivars"]


def test_new_session_makes_raw_and_a_header_only_csv(repo, capsys):
    assert (repo["session"] / "raw").is_dir()
    assert (repo["session"] / "photos.csv").read_text(encoding="utf-8-sig").strip() == HEADER
    capsys.readouterr()
    assert new_session.main(["--config", str(repo["config"]), "--session", "s1"]) == common.EXIT_BAD_CONFIG
    assert "already exists" in last_json(capsys)["error"]


def test_happy_path_writes_photos_meta(repo, capsys):
    code, out = run_ingest(repo, [TOMATO, FOLIAGE], capsys)
    assert code == 0 and out["ok"] and out["photos"] == 2 and out["problems"] == []
    meta = json.loads((repo["session"] / "photos_meta.json").read_text(encoding="utf-8"))
    by_id = {p["photo_id"]: p for p in meta["photos"]}
    assert by_id["t1"]["file"] == "raw/t1.jpg" and by_id["t1"]["status"] == "ok"
    assert (by_id["t1"]["width"], by_id["t1"]["height"]) == (30, 40)  # EXIF orientation applied
    assert by_id["t1"]["exif_orientation"] == 6
    assert (by_id["a1"]["width"], by_id["a1"]["height"]) == (40, 30)
    assert by_id["a1"]["exif"]["phone_model"] == "TestPhone 1"
    assert by_id["a1"]["exif"]["iso"] is None  # absent EXIF stays null


def test_missing_and_unreadable_photos_are_listed_not_dropped(repo, capsys):
    (repo["session"] / "raw" / "bad.jpg").write_bytes(b"not an image")
    code, out = run_ingest(repo, [TOMATO, FOLIAGE,
                                  "gone,,,tom_01,tomato,,n/a,,,",
                                  "bad,,,tom_01,tomato,,n/a,,,"], capsys)
    assert code == common.EXIT_GATE_FAILED and not out["ok"]
    assert {(p["photo_id"], p["status"]) for p in out["problems"]} == {("gone", "missing"), ("bad", "unreadable")}
    assert all(p["reason"] for p in out["problems"])
    meta = json.loads((repo["session"] / "photos_meta.json").read_text(encoding="utf-8"))
    assert [p["photo_id"] for p in meta["photos"]] == ["t1", "a1", "gone", "bad"]
    assert {p["photo_id"]: p["status"] for p in meta["photos"]}["gone"] == "missing"


def test_group_conflict_stops_with_the_row_named(repo, capsys):
    code, out = run_ingest(repo, [FOLIAGE], capsys)
    assert code == 0
    before = repo["config"].read_bytes()
    code, out = run_ingest(repo, [FOLIAGE, "a1b,,,alo_02,foliage,Frydek,non_variegated,,,"], capsys)
    assert code == common.EXIT_BAD_CONFIG
    assert out["row"] == 3 and out["cultivar"] == "Frydek" and "row 3" in out["error"]
    assert repo["config"].read_bytes() == before
    # the same conflict inside one new csv
    code, out = run_ingest(repo, ["a1,,,alo_03,foliage,Zebrina,variegated,,,",
                                  "t1,,,alo_04,foliage,Zebrina,non_variegated,,,"], capsys)
    assert code == common.EXIT_BAD_CONFIG and out["row"] == 3
    assert "Zebrina" not in cultivars(repo)


def test_new_cultivar_is_added_with_its_group(repo, capsys):
    assert cultivars(repo) == {}
    code, out = run_ingest(repo, [TOMATO, FOLIAGE], capsys)
    assert code == 0
    assert cultivars(repo) == {"Frydek": {"group": "variegated", "crop": "foliage", "first_seen": "s1"}}
    assert out["new_cultivars"] == cultivars(repo)
    code, out = run_ingest(repo, [TOMATO, FOLIAGE], capsys)  # a second run adds nothing
    assert code == 0 and out["new_cultivars"] == {}


def test_raw_is_untouched(repo, capsys):
    def hashes() -> dict:
        return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (repo["session"] / "raw").iterdir()}

    before = hashes()
    code, _ = run_ingest(repo, [TOMATO, FOLIAGE], capsys)
    assert code == 0 and hashes() == before
    assert common.read_image(repo["session"] / "raw" / "t1.jpg").size == (30, 40)
    assert hashes() == before


def test_missing_required_fields_are_exit_4_and_name_the_rows(repo, capsys):
    code, out = run_ingest(repo, ["t1,,,,tomato,,,,,", "a1,,,alo_01,foliage,,,,,"], capsys)
    assert code == common.EXIT_BAD_CONFIG
    assert [b["row"] for b in out["bad_rows"]] == [2, 3]
    assert not (repo["session"] / "photos_meta.json").exists()
