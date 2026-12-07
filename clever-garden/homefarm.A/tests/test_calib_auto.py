"""Prompt 05 B, C: auto-capture (still, sharp, new), the capture loop and the rail sweep.

Synthetic images only (calib_synth, rig_synth). Shift sizes and counts are made-up test inputs;
the still limit is the config starting value (`calibration.gates.still_px`, 0.5 px).
"""

import json
from pathlib import Path

import calib_synth as synth
import numpy as np

from calib import auto_capture as auto
from calib import new_session
from calib import session as session_mod


def _session(tmp_path, mode="intrinsics", **changes) -> tuple[dict, Path]:
    config_path = synth.write_config(tmp_path)
    config = json.loads(config_path.read_text(encoding="utf-8"))
    for dotted, value in changes.items():
        node = config
        *head, last = dotted.split(".")
        for key in head:
            node = node[key]
        node[last] = value
    config_path.write_text(json.dumps(config), encoding="utf-8")
    argv = ["--config", config_path, "--mode", mode, "--square-mm", "35"]
    if mode == "stereo":
        argv += ["--mount-state", "mounted"]
    _, created = synth.call(new_session, argv)
    return config, Path(created["folder"])


class SeqSource:
    """Returns prepared frame lists in order: {cam: [[frame, frame], ...]}."""

    def __init__(self, views: dict[str, list[list[np.ndarray]]]) -> None:
        self.views = {cam: list(v) for cam, v in views.items()}

    def frames(self, cam, count, interval_s):
        return self.views[cam].pop(0)


def _shifted(image: np.ndarray, dx: int) -> np.ndarray:
    return np.roll(image, dx, axis=1)


def test_a_moved_board_is_rejected_and_a_still_one_kept(tmp_path, pairs):
    config, folder = _session(tmp_path)
    board = auto.board_mod.build_board(session_mod.read_session(folder)["board"], 35)
    matrix = auto.nominal_matrix(config, synth.SIZE)
    image = pairs[0][0]
    moved = auto.consider(config, folder, board, {"cam01": [image, _shifted(image, 3)]}, False, matrix)
    assert not moved["kept"] and moved["cams"]["cam01"]["reasons"] == ["moving"]
    assert moved["cams"]["cam01"]["shift_px"] > config["calibration"]["gates"]["still_px"]
    still = auto.consider(config, folder, board, {"cam01": [image, image.copy()]}, False, matrix)
    assert still["kept"] and still["cams"]["cam01"]["shift_px"] == 0.0
    again = auto.consider(config, folder, board, {"cam01": [image, image.copy()]}, False, matrix)
    assert not again["kept"] and again["cams"]["cam01"]["reasons"] == ["nothing_new"]
    captures = session_mod.read_session(folder)["captures"]
    assert len(captures) == 1 and captures[0]["auto"]["shift_px"]["cam01"] == 0.0


def test_capture_loop_stops_at_the_target(tmp_path, pairs):
    config, folder = _session(tmp_path, **{"calibration.gates.intrinsics.target_views": [8, 10],
                                           "calibration.gates.intrinsics.min_coverage_cells": 4})
    views = [[p[0], p[0].copy()] for p in pairs]
    source = SeqSource({"cam01": views})
    out = auto.capture_loop(config, folder, source, ["cam01"], max_frames=len(views))
    session = session_mod.read_session(folder)
    assert out["done"] and out["kept"] == len(session["captures"]) >= 8
    assert out["attempts"] < len(views)  # stopped at the target, frames left over
