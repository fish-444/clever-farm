"""calib.step_block_check on synthetic depth maps (no hardware).

Bed grid 1000 x 600 mm at 2 mm spacing. The block is 120 x 40 mm with four 30 mm wide steps whose
ruler heights are 2.1, 5.0, 9.9, 15.2 cm (nominal 2, 5, 10, 15). Noise 0.5 mm std (seed 3).
Tolerances: pass criterion |error| <= 0.5 cm (config `max_abs_error_cm`); a clean run must find
every step within 0.05 cm; the 4 % scale case must give errors of 0.4 cm (10 cm step, passes) and
0.6 cm (15 cm step, fails) within 0.02 cm. The tilted bed rises 0.01 mm/mm in x and 0.005 mm/mm
in y (about 13 mm over the bed), corrected by `--plane`.
"""

import json
import math

import numpy as np

from calib import step_block_check as tool
from tests.calib_synth import call, write_config

TRUE_CM = [2.1, 5.0, 9.9, 15.2]
PX_MM = 2.0
PLACEMENTS = {"front_lane": (100, 40), "back_lane": (100, 520), "middle": (440, 280),
              "rail_end_low": (10, 280), "rail_end_high": (860, 280)}
TILT = (0.01, 0.005, 3.0)  # z = a x + b y + c of the tilted bed


def config(tmp_path, **changes):
    path = write_config(tmp_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["step_block"] = {"_status": "to_measure", "heights_cm_nominal": [2, 5, 10, 15],
                          "heights_cm_measured": TRUE_CM,
                          "required_placements": list(PLACEMENTS),
                          "max_abs_error_cm": 0.5, "_validated": False, "min_points_per_step": 30}
    data["step_block"].update(changes)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return path


def scene(tmp_path, names=tuple(PLACEMENTS), scale=1.0, tilt=False):
    """Depth .npz and placements JSON for the block at the named positions."""
    x, y = np.meshgrid(np.arange(0, 1000.1, PX_MM), np.arange(0, 600.1, PX_MM))
    z = np.zeros_like(x)
    boxes = []
    for name in names:
        x0, y0 = PLACEMENTS[name]
        box = [x0, y0, x0 + 120, y0 + 40]
        inside = (x >= box[0]) & (x <= box[2]) & (y >= box[1]) & (y <= box[3])
        step = np.clip(((x - x0) // 30).astype(int), 0, 3)
        z[inside] = (np.array(TRUE_CM) * 10 * scale)[step[inside]]
        boxes.append({"name": name, "box_mm": box})
    if tilt:
        z += TILT[0] * x + TILT[1] * y + TILT[2]
    z += np.random.default_rng(3).normal(0, 0.5, z.shape)
    z[::17, ::13] = np.nan  # a few holes
    depth = tmp_path / "depth.npz"
    np.savez(depth, z_mm=z, x0_mm=0.0, y0_mm=0.0, px_mm=PX_MM)
    placements = tmp_path / "placements.json"
    placements.write_text(json.dumps(boxes), encoding="utf-8")
    return depth, placements


def args(tmp_path, cfg, depth, placements, *extra):
    return ["--config", cfg, "--depth", depth, "--placements", placements,
            "--ledger", tmp_path / "ledger.json", *extra]


def test_all_pass(tmp_path):
    cfg = config(tmp_path)
    depth, placements = scene(tmp_path)
    out = tmp_path / "report" / "step.json"
    code, result = call(tool, args(tmp_path, cfg, depth, placements, "--out", out))
    assert code == 0 and result["all_pass"] and result["failed_steps"] == []
    assert result["validated"] is False and result["criterion_cm"] == 0.5
    assert result["missing_placements"] == []
    assert len(result["placements"]) == 5
    for placement in result["placements"]:
        for step, true in zip(placement["steps"], TRUE_CM, strict=True):
            assert step["true_cm"] == true and step["status"] == "ok" and step["points"] >= 30
            assert abs(step["error_cm"]) < 0.05
    saved = json.loads(out.read_text(encoding="utf-8"))
    assert saved["placements"] == result["placements"] and result["report"] == out.as_posix()
    assert json.loads((tmp_path / "ledger.json").read_text())["max_abs_error_cm"] == 0.5


def test_scale_error_fails_only_15cm_step(tmp_path):
    cfg = config(tmp_path)
    depth, placements = scene(tmp_path, scale=1.04)
    code, result = call(tool, args(tmp_path, cfg, depth, placements))
    assert code == 1 and not result["all_pass"]
    assert sorted(result["failed_steps"]) == sorted(f"{n}:15" for n in PLACEMENTS)
    for placement in result["placements"]:
        ten, fifteen = placement["steps"][2], placement["steps"][3]
        assert math.isclose(ten["error_cm"], 9.9 * 0.04, abs_tol=0.02) and ten["pass"]
        assert math.isclose(fifteen["error_cm"], 15.2 * 0.04, abs_tol=0.02) and not fifteen["pass"]


def test_tilted_bed_corrected_by_plane(tmp_path):
    cfg = config(tmp_path)
    depth, placements = scene(tmp_path, tilt=True)
    a, b, c = TILT
    norm = math.sqrt(a * a + b * b + 1)
    plane = tmp_path / "poses.json"
    plane.write_text(json.dumps({"marker_plane": {"normal": [-a / norm, -b / norm, 1 / norm],
                                                  "d": -c / norm}}), encoding="utf-8")
    code, result = call(tool, args(tmp_path, cfg, depth, placements, "--plane", plane))
    assert code == 0 and result["all_pass"] and result["plane_used"]
    code, result = call(tool, args(tmp_path, cfg, depth, placements))
    assert code == 1  # without the plane the tilt shows up as error


def test_refuses_without_ruler_heights(tmp_path):
    cfg = config(tmp_path, heights_cm_measured=None)
    depth, placements = scene(tmp_path)
    code, result = call(tool, args(tmp_path, cfg, depth, placements))
    assert code == 4 and result["missing_keys"] == ["step_block.heights_cm_measured"]
    assert not (tmp_path / "ledger.json").exists()


def test_criterion_change_after_run_refused(tmp_path):
    cfg = config(tmp_path)
    depth, placements = scene(tmp_path)
    assert call(tool, args(tmp_path, cfg, depth, placements))[0] == 0
    config(tmp_path, max_abs_error_cm=0.7)
    code, result = call(tool, args(tmp_path, cfg, depth, placements))
    assert code == 4 and "criterion changed after a run" in result["error"]
    assert "ledger" in result["error"] and result["declared_cm"] == 0.5


def test_missing_placement_listed(tmp_path):
    cfg = config(tmp_path)
    names = [n for n in PLACEMENTS if n != "rail_end_high"]
    depth, placements = scene(tmp_path, names=names)
    code, result = call(tool, args(tmp_path, cfg, depth, placements))
    assert code == 0 and result["missing_placements"] == ["rail_end_high"]
