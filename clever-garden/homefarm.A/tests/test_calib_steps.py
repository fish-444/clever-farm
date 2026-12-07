"""Prompt 05 A, C, E: calib.next, calib.run, the simulated rail sweep, the DC rail timing report.

Synthetic only. The verify-at-+2-%-focal case is test_calib_v2::
test_verify_after_mounting_marks_a_changed_focus_stale (unchanged). Speed error 5 % and the
nominal speed 20 mm/s are made-up test inputs; tolerance on the speed candidates 2 %.
"""

import json
from pathlib import Path

import calib_synth as synth
import numpy as np
import pytest
import rig_synth
import test_calib_remote as remote_test

from calib import lock as lock_mod
from calib import new_session, rail_capture, solve
from calib import next as next_mod
from calib import run as run_mod
from calib import session as session_mod
from pi.hw.fake import FakeLampSwitch, SimDriver
from pi.hw.interlock import Interlock


def _edit(path: Path, **changes) -> dict:
    config = json.loads(Path(path).read_text(encoding="utf-8"))
    for dotted, value in changes.items():
        node = config
        *head, last = dotted.split(".")
        for key in head:
            node = node[key]
        node[last] = value
    Path(path).write_text(json.dumps(config), encoding="utf-8")
    return config


def _one_line(capsys) -> dict:
    lines = capsys.readouterr().out.strip().splitlines()
    assert len(lines) == 1
    return json.loads(lines[0])


def test_next_walks_the_stages_and_prints_one_line(tmp_path, capsys):
    config_path = synth.write_config(tmp_path)
    calib_dir = tmp_path / "calib"
    calib_dir.mkdir()
    argv = ["--config", str(config_path), "--calib-dir", str(calib_dir)]
    next_mod.main(argv)
    assert _one_line(capsys)["stage"] == "cameras"
    _edit(config_path, **{"calibration.cameras.cam01.path": "/dev/v4l/by-path/a",
                          "calibration.cameras.cam02.path": "/dev/v4l/by-path/b"})
    next_mod.main(argv)
    assert _one_line(capsys)["stage"] == "board"
    _edit(config_path, **{"calibration.board.square_mm_measured": 35.0})
    next_mod.main(argv)
    out = _one_line(capsys)
    assert out["stage"] == "lock" and out["next_cmd"].startswith("python -m calib.run lock")
    for cam in ("cam01", "cam02"):
        lock_mod.add_event("photometric_change", "2026-11-22T10:00:00+09:00", calib_dir, cam=cam, values={})
    next_mod.main(argv)
    out = _one_line(capsys)
    assert out["stage"] == "intrinsics" and "--cam cam01 --manual" in out["next_cmd"] and out["todo_ko"]


class SeqSource:
    def __init__(self, views):
        self.views = list(views)

    def frames(self, cam, count, interval_s):
        return self.views.pop(0) if self.views else self.last

    @property
    def last(self):
        raise RuntimeError("no more frames")


def test_run_intrinsics_manual_re_solves_once_then_stops(tmp_path, pairs, capsys, monkeypatch):
    config_path = remote_test._config_with_paths(tmp_path)
    _edit(config_path, **{"calibration.board.square_mm_measured": 35.0})
    views = [[p[0], p[0].copy()] for p in pairs[:6]]
    source = SeqSource(views + views)  # the second round sees nothing new
    monkeypatch.setattr(run_mod, "remote_source", lambda config, remote, folder: source)
    pi = remote_test.FakePi()
    code = run_mod.main(["intrinsics", "--config", str(config_path), "--cam", "cam01", "--manual",
                         "--no-preview", "--max-frames", "6"], connect=remote_test._connect(pi))
    out = _one_line(capsys)
    assert code == 1 and out["solve_rounds"] == 2  # one automatic re-solve, then it stops
    assert out["capture"][0]["kept"] >= 1 and out["capture"][1]["kept"] == 0
    assert "기준 미달" in out["todo_ko"] and out["activated"] is False
    assert pi.written == []  # the fake source captured nothing on the Pi


def test_run_step_block_refuses_until_prompt_07(tmp_path, capsys):
    config_path = synth.write_config(tmp_path)
    assert run_mod.main(["step-block", "--config", str(config_path)]) == 4
    out = _one_line(capsys)
    assert "prompt 07" in out["error"] and out["todo_ko"]


@pytest.fixture(scope="module")
def sweep(tmp_path_factory, board_cfg):
    """A simulated rail sweep, board flat on the bed, rail grid with one gap in the middle."""
    folder = tmp_path_factory.mktemp("sweep")
    config_path, calib_dir = rig_synth.write_setup(folder)
    config = _edit(config_path, **{"calibration.board.square_mm_measured": 35.0,
                                   "rail_calibration.step_mm": 300,  # stops 0 and 300 only
                                   "camera_lock.cam01.orientation": "long_side_along_x",  # sim cameras
                                   "camera_lock.cam02.orientation": "long_side_along_x",
                                   "calibration.auto_capture.frames_per_view": 2,
                                   # a smaller board (made-up) so the two stops leave a column empty
                                   "calibration.board.squares_x": 5, "calibration.board.squares_y": 4,
                                   "calibration.gates.min_corners_per_view": 6,
                                   "calibration.gates.coverage_grid": [8, 3]})
    small = dict(board_cfg, squares_x=5, squares_y=4)
    rig = rig_synth.Rig(config_path, board_sheet=synth.texture(small), backlash_mm=0, play_mm=0)

    def hardware(cfg):
        return {"cameras": rig.cameras, "driver": rig.driver, "lamp": FakeLampSwitch(),
                "interlock": Interlock(rig.driver, None, cfg, folder / "tilt.csv")}

    _, out = run_mod.run(run_mod.ns(config=config_path, step="intrinsics", action=None, cam=None,
                                       rail_sweep=True, manual=False, placement="flat_center", scan=None,
                                       max_frames=None, no_preview=True, calib_dir=calib_dir, host=None,
                                       log_dir=folder / "logs"), hardware=hardware)
    return {"config": config, "out": out, "rig": rig, "folder": folder}


def test_rail_sweep_fills_rail_axis_gaps_itself(sweep):
    out, config = sweep["out"], sweep["config"]
    filled = out["sweep"]["filled_x_mm"]
    assert filled and all(0 < x < 300 for x in filled)  # the tool added stops between 0 and 300
    grid = config["calibration"]["gates"]["coverage_grid"]
    session = session_mod.read_session(session_mod.session_root(config) / out["session_id"])
    for cam in ("cam01", "cam02"):
        views = session_mod.accepted_views(session, cam)
        hit_rows = {c[1] for v in views for c in v["images"][cam]["cells_hit"]}
        cover = session_mod.coverage(views, cam, grid)
        beyond = {(c, r) for k, c, r, kind in out["sweep"]["unreachable_cells"] if k == cam and kind == "beyond_travel"}
        for row in hit_rows:  # along the rail axis (image x here): every reachable cell is filled
            assert all(cover[row][col] or (col, row) in beyond for col in range(grid[0])), (cam, row, cover)
    for cam, col, row, kind in out["sweep"]["unreachable_cells"]:  # only cells the rail cannot reach
        seen_rows = {c[1] for v in session_mod.accepted_views(session, cam) for c in v["images"][cam]["cells_hit"]}
        assert (kind == "long_axis") == (row not in seen_rows)
    assert sweep["rig"].driver.position() == rig_synth.PARK_X  # parked at the end
    assert session["mount_state"] == "mounted"


def test_flat_only_sweep_is_degenerate_with_a_tilt_todo(sweep):
    out = sweep["out"]
    assert out["sweep"]["degenerate_focal"] is True and out["sweep"]["placements_used"] == ["flat_center"]
    assert "40° 받침" in out["todo_ko"]


def test_empty_long_axis_cell_gives_the_front_back_todo(sweep):
    out = sweep["out"]
    if not out["sweep"]["unreachable_cells"]:
        pytest.skip("the simulated board covered every long-axis cell")
    assert "앞/뒤" in out["todo_ko"]


class TimedSim(SimDriver):
    """Sim rail whose real travel is 5 % longer than the timed estimate; reports its drives."""

    NOMINAL, ERROR = 20.0, 0.05

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.last_drive = None

    def _move(self, x_mm):
        before = self._position
        super()._move(x_mm)
        if before is not None and x_mm != before:
            self.last_drive = {"direction": "+" if x_mm > before else "-",
                               "seconds": abs(x_mm - before) / self.NOMINAL, "duty": 0.5}

    def true_offset(self):
        offset = super().true_offset()
        offset[0] += self.ERROR * self.position()
        return offset


def test_dc_rail_timing_reports_repeatability_and_speed_candidates(tmp_path, board_cfg):
    config_path, calib_dir = rig_synth.write_setup(tmp_path)
    config = _edit(config_path, **{"rail_calibration.step_mm": 100, "rail_calibration.shots_per_position": 2})
    rig = rig_synth.Rig(config_path, board_sheet=synth.texture(board_cfg), backlash_mm=0, play_mm=0)
    rig.driver = TimedSim(config["motion"]["x_travel_mm"], config["motion"]["settle_s"], sleep=rig.waits.append)
    rig.sim.driver = rig.driver
    _, created = synth.call(new_session, ["--config", config_path, "--mode", "rail"])
    sid = created["session_id"]
    code, _ = synth.call(rail_capture, ["--config", config_path, "--session", sid, "--calib-dir", calib_dir],
                         driver=rig.driver, cameras=rig.cameras)
    assert code == 0
    logs = tmp_path / "logs"
    code, out = synth.call(solve, ["--config", config_path, "--session", sid, "--mode", "rail",
                                   "--calib-dir", calib_dir, "--log-dir", logs])
    assert code == 0 and out["config_written"] is False
    assert out["timed_stops"]["repeat_mm"] is not None and out["timed_stops"]["error_max_mm"] is not None
    rows = (logs / "rail_speed_candidates.csv").read_text(encoding="utf-8").splitlines()
    assert rows[0].startswith("timestamp,clock_synced,direction")
    speeds = {"+": [], "-": []}
    for line in rows[1:]:
        cells = line.split(",")
        speeds[cells[2]].append(float(cells[7]))
    want = TimedSim.NOMINAL * (1 + TimedSim.ERROR)
    for direction in ("+", "-"):
        assert speeds[direction] and np.allclose(speeds[direction], want, rtol=0.02), (direction, speeds)
    after = json.loads(Path(config_path).read_text(encoding="utf-8"))
    assert after["motion"] == config["motion"]  # never written into config
