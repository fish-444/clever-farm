"""phone_analysis.v4_api on synthetic photos with a fake API: no network, no key."""

import json
from pathlib import Path

import pytest

from phone_analysis import common, v4_api
from phone_analysis.common import EXIT_BAD_CONFIG, EXIT_OK
from test_step2 import call, repo  # noqa: F401  (repo is a fixture)

SESSION = "20261101_s1"            # the fixture's session: t1.jpg and a1.jpg, 400 x 300


@pytest.fixture
def setup(repo, monkeypatch):
    settings = json.loads((common.REPO_ROOT / "config" / "truss_v4_api.json").read_text(encoding="utf-8"))
    settings["tiles"].update(tile_px=200, overlap_px=50)
    settings_path = repo["root"] / "v4.json"
    common.write_json(settings_path, settings)
    run_dir = repo["root"] / "runs" / "r1"
    run_dir.mkdir(parents=True)
    (run_dir / "CONTRACT.md").write_text("contract\n", encoding="utf-8")
    monkeypatch.delenv(settings["key_env"], raising=False)
    base = ["--config", str(repo["config"]), "--settings", str(settings_path), "--session", SESSION, "--run", str(run_dir)]
    return {"repo": repo, "base": base, "run_dir": run_dir, "settings": settings, "out": repo["session"] / "proposals" / "v4_api"}


def fake_sender(predictions_for):
    """A sender that answers like the API; `predictions_for(call_index)` -> list of prediction dicts."""
    calls = []

    def send(image_bytes: bytes) -> bytes:
        calls.append(len(image_bytes))
        return json.dumps({"predictions": predictions_for(len(calls) - 1), "image": {"width": None, "height": None}}).encode()

    send.calls = calls
    return send


def run_tool(setup, extra, send):
    parser = common.make_parser("v4_api", "")
    for name, kw in (("--settings", {"type": Path}), ("--session", {}), ("--run", {}), ("--mode", {}),
                     ("--photo", {"action": "append"}), ("--out", {}), ("--dry-run", {"action": "store_true"})):
        parser.add_argument(name, **kw)
    return v4_api.run(parser.parse_args(setup["base"] + extra), send=send)


def pred(cx, cy, w, h, cls="truss", conf=0.9):
    return {"x": cx, "y": cy, "width": w, "height": h, "class": cls, "confidence": conf, "detection_id": "d"}


def test_tile_starts_cover_the_photo_and_end_flush():
    assert v4_api.tile_starts(3024, 880, 128) == [0, 752, 1504, 2144]
    assert v4_api.tile_starts(880, 880, 128) == [0] and v4_api.tile_starts(500, 880, 128) == [0]
    assert len(v4_api.tiles_of(3024, 3024, 880, 128)) == 16


def test_dry_run_prints_the_call_count_and_needs_no_key(setup, capsys):
    code, out = call(v4_api, setup["base"] + ["--mode", "tiles", "--dry-run"], capsys)
    assert code == EXIT_OK and out["planned_calls"] == 2 * 6 and out["dry_run"] is True     # 400x300 -> 3 x 2 tiles
    code, out = call(v4_api, setup["base"] + ["--mode", "whole", "--dry-run"], capsys)
    assert out["planned_calls"] == 2
    assert not setup["out"].exists()


def test_no_key_means_no_call_and_no_contract_means_no_run(setup, capsys):
    code, out = call(v4_api, setup["base"] + ["--mode", "whole"], capsys)
    assert code == EXIT_BAD_CONFIG and "is not set" in out["error"] and not setup["out"].exists()
    (setup["run_dir"] / "CONTRACT.md").unlink()
    code, out = call(v4_api, setup["base"] + ["--mode", "whole", "--dry-run"], capsys)
    assert code == EXIT_BAD_CONFIG and "CONTRACT.md" in out["error"]


def test_whole_mode_saves_raw_merged_overlay_and_manifest(setup):
    send = fake_sender(lambda i: [pred(100, 80, 40, 20), pred(300, 200, 60, 60, cls="leaf", conf=0.5)])
    code, out = run_tool(setup, ["--mode", "whole", "--photo", "t1"], send)
    assert code == EXIT_OK and out["calls_made"] == 1 and out["class_counts"] == {"leaf": 1, "truss": 1}
    doc = json.loads((setup["out"] / "t1.json").read_text(encoding="utf-8"))
    assert doc["kind"] == "model_proposal" and doc["model"]["version"] == 4 and doc["calls"] == 1
    truss = next(o for o in doc["objects"] if o["cls"] == "truss")
    assert truss["box"] == [80.0, 70.0, 120.0, 90.0] and truss["tile_id"] == "whole"
    raw = json.loads((setup["out"] / "raw" / "t1__whole.json").read_text(encoding="utf-8"))
    assert len(raw["predictions"]) == 2                                   # the response as it came
    assert (setup["out"] / "t1.png").is_file()
    manifest = json.loads((setup["out"] / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["runs"][0]["calls"] == 1 and len(manifest["runs"][0]["photos"][0]["sha256"]) == 64
    assert send.calls == [(setup["repo"]["session"] / "raw" / "t1.jpg").stat().st_size]   # the file itself was sent


def test_tiles_map_back_drop_cut_boxes_and_merge_duplicates(setup):
    # 400x300 with 200 px tiles, overlap 50: columns start at 0, 150, 200; rows at 0, 100.
    tiles = v4_api.tiles_of(400, 300, 200, 50)
    assert [(t["x0"], t["y0"]) for t in tiles] == [(0, 0), (150, 0), (200, 0), (0, 100), (150, 100), (200, 100)]

    def answers(i):
        if i == 0:   # tile r0c0: one whole box at photo (160..190, 20..50); one box cut by the tile's right border
            return [pred(175, 35, 30, 30, conf=0.8), pred(190, 150, 20, 20, conf=0.7)]
        if i == 1:   # tile r0c1 (x0 = 150): the same object, seen again
            return [pred(25, 35, 30, 30, conf=0.6)]
        return []

    send = fake_sender(answers)
    code, out = run_tool(setup, ["--mode", "tiles", "--photo", "t1"], send)
    assert code == EXIT_OK and out["calls_made"] == 6
    doc = json.loads((setup["out"] / "t1.json").read_text(encoding="utf-8"))
    assert doc["dropped_cut_by_tile_border"] == 1 and doc["merged_duplicates"] == 1
    assert [(o["box"], o["confidence"], o["tile_id"]) for o in doc["objects"]] == [([160.0, 20.0, 190.0, 50.0], 0.8, "r0c0")]


def test_a_finished_photo_is_skipped_and_never_overwritten(setup):
    send = fake_sender(lambda i: [pred(100, 80, 40, 20)])
    run_tool(setup, ["--mode", "whole", "--photo", "t1"], send)
    before = (setup["out"] / "t1.json").read_bytes()
    again = fake_sender(lambda i: [])
    code, out = run_tool(setup, ["--mode", "whole"], again)
    assert out["photos_already_done"] == 1 and out["calls_made"] == 1 and len(again.calls) == 1
    assert (setup["out"] / "t1.json").read_bytes() == before


def test_outputs_never_go_into_a_human_folder(setup):
    human = setup["repo"]["root"] / "data" / "labels" / "tomato_boxes" / "human"
    with pytest.raises(common.ToolError):
        run_tool(setup, ["--mode", "whole", "--out", str(human)], fake_sender(lambda i: []))
    assert not human.exists() or not any(human.iterdir())
