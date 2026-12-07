"""Fixed photometric values per camera (prompt 05 G, D40): exposure, white balance, gain.

Purpose: under LED-only light (relay on, servos at home) with the colour reference in view,
  find manual values so that the reference patch sits mid-range with no clipped channel:
  1. gain at its lowest, white balance at the middle of its range;
  2. exposure by bisection: brightest channel mean = `photometric.search.target_level` x 255
     within `tolerance`, no patch pixel at or above `clip_level`; when the longest exposure is
     still too dark, gain by bisection;
  3. white balance by bisection: the patch's R/B ratio matches the reference (`color_ref.
     patch_values` of the most neutral patch, or 1.0 = grey) (assumes R/B grows with the white
     balance temperature, as V4L2 cameras do);
  4. exposure once more (the white balance moves the levels).
  Ranges come from the camera (`control_range`, i.e. `v4l2-ctl --list-ctrls`), never from code.
Output: a paste-ready `photometric` snippet and the patch statistics. **Config is never written**:
  the owner pastes the snippet; afterwards `calib.check_lock` enforces the values (D40).
On failure: no slot marker in view, a camera without control ranges -> exit code 1 / 4 with a
  Korean `todo_ko`.
"""

from __future__ import annotations

import numpy as np

from calib import color as color_mod
from calib.common import EXIT_BAD_CONFIG, EXIT_GATE_FAILED, ToolError

KEYS = ("exposure", "white_balance", "gain")


def _ranges(camera, cam: str) -> dict:
    out = {}
    for key in KEYS:
        rng = camera.control_range(key) if hasattr(camera, "control_range") else None
        if rng is None:
            raise ToolError(EXIT_BAD_CONFIG, f"{cam}: the camera reports no range for {key} "
                                             "(v4l2-ctl --list-ctrls on the Pi; apt v4l-utils)")
        out[key] = (float(rng[0]), float(rng[1]))
    return out


def locate(camera, config: dict) -> list:
    """Patch polygons from one frame (camera and reference stay put during the search)."""
    polygons = color_mod.patch_polygons(camera.capture(), config)
    if polygons is None:
        raise ToolError(EXIT_GATE_FAILED, "colour reference slot marker not in view",
                        todo_ko="색 기준판(슬롯 마커)이 화면 가운데 보이게 놓기")
    return polygons


def measure(camera, config: dict, polygons: list) -> dict:
    image = camera.capture()
    stats = color_mod.patch_stats(image, polygons, config["photometric"]["search"]["clip_level"])
    rgb = np.mean([s["rgb"] for s in stats], axis=0)
    return {"stats": stats, "level": float(rgb.max()) / 255, "clipped": any(s["clipped"] for s in stats),
            "rb": float(rgb[0] / max(rgb[2], 1e-6))}


def _target_rb(config: dict) -> float:
    values = config["color_ref"]["patch_values"]
    if not values:
        return 1.0
    neutral = min(values, key=lambda v: np.ptp(v) / max(np.mean(v), 1e-6))
    return float(neutral[0]) / max(float(neutral[2]), 1e-6)


def _bisect(camera, values: dict, key: str, lo: float, hi: float, config: dict, steps: int,
            too_high, polygons: list) -> tuple[float, dict]:
    """Move `key` until `too_high(m)` flips; returns the best value seen and its measurement."""
    best = None
    for _ in range(steps):
        mid = (lo + hi) / 2
        values[key] = mid
        camera.set_controls({"auto_exposure": False, "auto_white_balance": False, **values})
        m = measure(camera, config, polygons)
        score = abs(m["level"] - config["photometric"]["search"]["target_level"]) + (1 if m["clipped"] else 0)
        if key == "white_balance":
            score = abs(np.log(m["rb"] / _target_rb(config)))
        if best is None or score < best[0]:
            best = (score, mid, m)
        if too_high(m):
            hi = mid
        else:
            lo = mid
    values[key] = best[1]
    return best[1], best[2]


def search(camera, config: dict, cam: str) -> dict:
    s = config["photometric"]["search"]
    target, tol, steps = s["target_level"], s["tolerance"], s["max_iterations"]
    ranges = _ranges(camera, cam)
    values = {"gain": ranges["gain"][0], "white_balance": sum(ranges["white_balance"]) / 2,
              "exposure": sum(ranges["exposure"]) / 2}
    camera.set_controls({"auto_exposure": False, "auto_white_balance": False, **values})
    polygons = locate(camera, config)

    def bright(m):  # too bright for the target, or clipped
        return m["clipped"] or m["level"] > target

    def exposure_then_gain() -> dict:
        _, m = _bisect(camera, values, "exposure", *ranges["exposure"], config, steps, bright, polygons)
        if m["level"] < target - tol and not m["clipped"]:
            values["exposure"] = ranges["exposure"][1]
            _, m = _bisect(camera, values, "gain", *ranges["gain"], config, steps, bright, polygons)
        return m

    exposure_then_gain()
    rb_target = _target_rb(config)
    _bisect(camera, values, "white_balance", *ranges["white_balance"], config, steps,
            lambda m: m["rb"] > rb_target, polygons)
    m = exposure_then_gain()
    rounded = {k: round(float(v), 1) for k, v in values.items()}
    camera.set_controls({"auto_exposure": False, "auto_white_balance": False, **rounded})
    final = measure(camera, config, polygons)
    ok = (not final["clipped"]) and abs(final["level"] - target) <= tol
    return {"values": rounded, "level": round(final["level"], 4), "rb": round(final["rb"], 4),
            "rb_target": round(rb_target, 4), "clipped": final["clipped"], "ok": ok,
            "patches": final["stats"], "ranges": ranges, "last_search": {"level": round(m["level"], 4)}}


def run(config: dict, cameras: dict, interlock=None, lamp=None) -> dict:
    """Search every camera; return the snippet and a todo. Never writes config."""
    color_mod.slot_position(config)  # refuses while color_ref.position is null
    lamp = color_mod.led_only(config, interlock, lamp)
    results = {cam: search(camera, config, cam) for cam, camera in cameras.items()}
    snippet = {"photometric": {cam: r["values"] for cam, r in results.items()}}
    todo = [f"{cam}: 목표 밝기에 못 맞춤 (레벨 {r['level']}, 포화 {r['clipped']}) → 기준판 위치·조명 확인 후 다시"
            for cam, r in results.items() if not r["ok"]]
    return {"cameras": results, "snippet": snippet, "lamp_on": lamp.is_on(),
            "todo_ko": "; ".join(todo) or "아래 snippet을 config.json의 photometric에 붙여 넣기 (도구는 config를 쓰지 않음)",
            "config_written": False}
