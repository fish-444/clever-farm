import json
import re
from pathlib import Path

import calib_synth as synth

from calib import new_session, note, status


def _new(config_path, mode="intrinsics", square_mm=35.0) -> tuple[str, Path]:
    argv = ["--config", config_path, "--mode", mode, "--mount-state", "mounted" if mode == "stereo" else "unmounted"]
    if square_mm is not None:
        argv += ["--square-mm", square_mm]
    code, result = synth.call(new_session, argv)
    assert code == 0
    return result["session_id"], Path(result["folder"])


def test_new_session_writes_session_json(config_path):
    session_id, folder = _new(config_path, square_mm=35.2)
    assert re.fullmatch(r"\d{8}_\d{4}_intrinsics", session_id)
    session = json.loads((folder / "session.json").read_text(encoding="utf-8"))
    assert session["mode"] == "intrinsics" and session["created"] and len(session["config_hash"]) == 64
    assert session["board"]["square_mm_measured"] == 35.2 and session["board"]["squares_x"] == 7
    # the measured size goes to the session, not to config
    config = json.loads(config_path.read_text(encoding="utf-8"))
    assert config["calibration"]["board"]["square_mm_measured"] is None


def test_new_session_twice_in_one_minute_is_exit_4(config_path, monkeypatch):
    import calib.new_session as module

    class FixedClock(module.datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 11, 17, 10, 30)

    monkeypatch.setattr(module, "datetime", FixedClock)
    assert synth.call(new_session, ["--config", config_path, "--mode", "stereo", "--mount-state", "mounted"])[0] == 0
    code, result = synth.call(new_session, ["--config", config_path, "--mode", "stereo", "--mount-state", "mounted"])
    assert code == 4 and result["session_id"] == "20261117_1030_stereo"


def test_status_without_session_checks_config(config_path):
    code, result = synth.call(status, ["--config", config_path])
    assert code == 0 and result["config_ok"] and result["sessions"] == []
    assert result["camera_paths"] == {"cam01": None, "cam02": None}
    assert result["square_mm_measured"] is None and result["gates_validated"] is False


def test_status_with_broken_config_is_exit_4(tmp_path):
    config_path = synth.write_config(tmp_path, gates={})
    code, result = synth.call(status, ["--config", config_path])
    assert code == 4 and "config error" in result["error"]


def test_status_unknown_session_is_exit_4(config_path):
    code, _ = synth.call(status, ["--config", config_path, "--session", "20260101_0000_stereo"])
    assert code == 4


def test_status_coverage_map_marks_the_right_cells(config_path, board_cfg, sheet):
    session_id, folder = _new(config_path)
    # upright board in the top-left part of the image: columns 1-2, rows 1-2 of the 4 x 3 grid
    rotation, translation = synth.pose(board_cfg, (-200, -85, 520), (0, 0, 0))
    image = synth.render(sheet, synth.K1, synth.D1, rotation, translation)
    synth.fill_session(config_path, folder, [{"cam01": image}])

    code, result = synth.call(status, ["--config", config_path, "--session", session_id, "--cam", "cam01"])
    assert code == 0
    assert result["coverage"] == [[1, 1, 0, 0], [1, 1, 0, 0], [0, 0, 0, 0]]
    assert result["missing_cells"][0] == [2, 0] and len(result["missing_cells"]) == 8
    assert result["accepted"] == 1 and result["needed"] == 15 and result["done"] is False
    assert result["next_advice"].startswith("move the board to the top edge (column 3 of 4, row 1 of 3)")
    assert result["cameras"]["cam02"]["accepted"] == 0


def test_rejected_image_is_not_counted(config_path, sheet, board_cfg):
    import numpy as np

    session_id, folder = _new(config_path)
    blank = np.full((synth.SIZE[1], synth.SIZE[0]), synth.BACKGROUND, np.uint8)
    synth.fill_session(config_path, folder, [{"cam01": blank}])
    _, result = synth.call(status, ["--config", config_path, "--session", session_id, "--cam", "cam01"])
    assert result["captures"] == 1 and result["accepted"] == 0 and result["covered_cells"] == 0


def test_stereo_pair_needs_shared_corners(config_path, pairs):
    import numpy as np

    session_id, folder = _new(config_path, mode="stereo")
    blank = np.full_like(pairs[0][1], synth.BACKGROUND)
    synth.fill_session(config_path, folder, [
        {"cam01": pairs[0][0], "cam02": pairs[0][1]},
        {"cam01": pairs[1][0], "cam02": blank},
    ])
    _, result = synth.call(status, ["--config", config_path, "--session", session_id])
    assert result["captures"] == 2 and result["accepted"] == 1 and result["needed"] == 20


def test_note_is_stored(config_path):
    session_id, folder = _new(config_path)
    code, result = synth.call(note, ["--config", config_path, "--session", session_id,
                                     "--text", "focus set and taped"])
    assert code == 0 and [n["text"] for n in result["notes"]] == ["focus set and taped"]
    assert "focus set and taped" in (folder / "log.txt").read_text(encoding="utf-8")
