"""Rule-based capture loop (D24): beta positions first, alpha positions only if needed. No LLM (D1).

beta   home, visit `capture_loop.beta_positions_x_mm`, capture both cameras at each, park.
check  pot positions in the bed frame from all views so far (`scan.pots`); a pot is located when
       `pot_seen_min_views` views see it at consistent places (`consistent_mm`).
alpha  only with `alpha_enabled`: while a pot seen so far is not located and fewer than
       `alpha_max_extra_positions` extra positions were visited, go to the candidate x (one of
       `alpha_candidates` evenly over the travel, not yet visited) that is expected to see the most
       unlocated pots, capture, check again.
The bridge always ends at the park position (D25), also after an error.
A pot never seen at all cannot be missed by this rule; only pots seen too few times count.
Output: `<scan>/images/<cam>/loop_<step>.jpg`, `<scan>/loop_log.csv` (one row per step:
`step, phase, cmd_x_mm, sightings, pots_seen, pots_located, pots_missing, stop_reason`) and
`<scan>/pots.json` (pot positions, `estimate`).
Runs where the bridge is; for now only with a simulated rig passed in from Python (tests).
With the timed DC drive (D34) `cmd_x_mm` is an estimate; pots are located from marker poses.
On failure: null config value -> exit code 4 naming the key.

Use: python3 -m scan.loop --config config/config.json --scan <id> [--root <folder>]
"""

import json
from collections.abc import Callable
from pathlib import Path

import numpy as np

from calib import bed_markers as markers_mod
from calib import board as board_mod
from calib import rail_model
from calib.bundle import camera_pose, rig_pose
from calib.common import (
    EXIT_BAD_CONFIG,
    EXIT_OK,
    ToolError,
    active_stereo,
    load,
    require_values,
    run_cli,
)
from pi.hw.base import Camera, MotionDriver
from pi.hw.motion import PARK_KEYS, TRAVEL_KEYS, park
from scan import common
from scan import pots as pots_mod

TOOL = "loop"
LOG_FILE, POTS_FILE = "loop_log.csv", "pots.json"
LOG_COLUMNS = ["step", "phase", "cmd_x_mm", "sightings", "pots_seen", "pots_located", "pots_missing",
               "stop_reason"]
NO_HARDWARE = ("no cameras for the bridge: the real ones are not wired to this tool yet, and a "
               "simulated rig is passed in from Python only (see tests/rig_synth.py)")


def marker_poses(stereo: dict, markers: dict, rail: dict | None):
    """Default pose source: the joint rig pose from the markers, started from the rail model."""

    def pose_of(x_mm: float, images: dict) -> dict | None:
        detections = {cam: markers_mod.detect(image, markers) for cam, image in images.items()}
        start = None
        if rail is not None:
            centre, rotation = rail_model.predict(rail, x_mm)
            start = (rotation, -rotation @ centre)
        joint = rig_pose(stereo, detections, markers, init=start)
        if joint is None:
            return None
        return {cam: camera_pose(stereo, cam, joint["rotation"], joint["translation"]) for cam in images}

    return pose_of


def shifted_prediction(stereo: dict, measured: dict[float, dict]):
    """Expected camera poses at a candidate x: the nearest measured rig pose moved along bed x."""

    def predict(x_mm: float) -> dict:
        nearest = min(measured, key=lambda x: abs(x - x_mm))
        poses = measured[nearest]
        shifted = {}
        for cam, (rotation, translation) in poses.items():
            centre = -rotation.T @ translation + np.array([x_mm - nearest, 0.0, 0.0])
            shifted[cam] = (rotation, -rotation @ centre)
        return shifted

    return predict


def expected_in_view(stereo: dict, poses: dict, xy: list[float], plane_z: float) -> bool:
    """Whether a bed point would fall inside any camera's image."""
    import cv2

    width, height = stereo["image_size"]
    for cam, (rotation, translation) in poses.items():
        entry = stereo["cameras"][cam]
        point = np.array([[xy[0], xy[1], plane_z]], float)
        if (rotation @ point[0] + translation)[2] <= 0:
            continue
        uv = cv2.projectPoints(point, cv2.Rodrigues(rotation)[0], translation,
                               np.asarray(entry["K"], float), np.asarray(entry["dist"], float))[0].ravel()
        if 0 <= uv[0] < width and 0 <= uv[1] < height:
            return True
    return False


def run_loop(config: dict, folder: Path, driver: MotionDriver, cameras: dict[str, Camera],
             detector: pots_mod.PotDetector, stereo: dict, pose_of: Callable, move: Callable | None = None,
             park_fn: Callable | None = None) -> dict:
    """The loop itself. `move(x)` / `park_fn()` default to the driver (pass the interlock's when
    LED tilt motors exist)."""
    loop_cfg = config["capture_loop"]
    require_values(config, ["capture_loop.beta_positions_x_mm", *TRAVEL_KEYS, *PARK_KEYS])
    move = move or driver.move_to
    park_fn = park_fn or (lambda: park(driver, config))
    travel = config["motion"]["x_travel_mm"]
    sightings, rows, measured, visited = [], [], {}, []
    state = {"pots": [], "stop": "error"}

    def capture(step: int, phase: str, x_mm: float) -> None:
        move(x_mm)  # returns after settle_s
        visited.append(x_mm)
        images = {}
        for cam in sorted(cameras):
            images[cam] = cameras[cam].capture()
            path = folder / "images" / cam / f"loop_{step:02d}.jpg"
            path.parent.mkdir(parents=True, exist_ok=True)
            board_mod.write_image(path, images[cam])
        poses = pose_of(x_mm, images)
        found = 0
        if poses:
            measured[x_mm] = poses
            for cam, image in images.items():
                if cam not in poses:
                    continue
                entry = stereo["cameras"][cam]
                xy = pots_mod.to_plane(detector.detect(image), entry["K"], entry["dist"], *poses[cam],
                                       loop_cfg["pot_plane_z_mm"])
                for point in xy:
                    sightings.append({"view": f"{step}:{cam}", "xy": point})
                    found += 1
        state["pots"] = pots_mod.cluster(sightings, loop_cfg["consistent_mm"])
        missing = [p for p in state["pots"]
                   if not pots_mod.located(p, loop_cfg["pot_seen_min_views"], loop_cfg["consistent_mm"])]
        rows.append({"step": step, "phase": phase, "cmd_x_mm": x_mm, "sightings": found,
                     "pots_seen": len(state["pots"]), "pots_located": len(state["pots"]) - len(missing),
                     "pots_missing": " ".join(str(p["pot_id"]) for p in missing), "stop_reason": ""})
        state["missing"] = missing

    driver.home()
    try:
        step = 0
        for x_mm in loop_cfg["beta_positions_x_mm"]:
            capture(step, "beta", float(x_mm))
            step += 1
        extra = 0
        candidates = [travel * k / (loop_cfg["alpha_candidates"] - 1) for k in range(loop_cfg["alpha_candidates"])]
        while True:
            if not state["missing"]:
                state["stop"] = "all_located"
                break
            if not loop_cfg["alpha_enabled"]:
                state["stop"] = "alpha_disabled"
                break
            if extra >= loop_cfg["alpha_max_extra_positions"]:
                state["stop"] = "alpha_limit"
                break
            open_xs = [x for x in candidates if all(abs(x - v) > 1e-6 for v in visited)]
            if not open_xs or not measured:
                state["stop"] = "no_candidate"
                break
            predict = shifted_prediction(stereo, measured)
            targets = [p["xy_mm"] for p in state["missing"]]

            def score(x_mm: float, predict=predict, targets=targets) -> tuple:
                poses = predict(x_mm)
                count = sum(expected_in_view(stereo, poses, xy, loop_cfg["pot_plane_z_mm"]) for xy in targets)
                centre_x = np.mean([-r.T @ t for r, t in poses.values()], axis=0)[0]
                return (count, -min(abs(centre_x - xy[0]) for xy in targets))

            capture(step, "alpha", max(open_xs, key=score))
            step += 1
            extra += 1
    finally:
        parked = park_fn()
        if rows:
            rows[-1]["stop_reason"] = state["stop"]
        common.write_csv(folder / LOG_FILE, LOG_COLUMNS, rows)
        pots = [{"pot_id": p["pot_id"], "xy_mm": [round(v, 2) for v in p["xy_mm"]],
                 "views": p["views"], "spread_mm": round(p["spread_mm"], 2),
                 "located": pots_mod.located(p, loop_cfg["pot_seen_min_views"], loop_cfg["consistent_mm"]),
                 "estimate": True} for p in state["pots"]]
        (folder / POTS_FILE).write_text(json.dumps({"frame": "bed", "units": "mm",
                                                    "plane_z_mm": loop_cfg["pot_plane_z_mm"], "pots": pots},
                                                   indent=2) + "\n", encoding="utf-8", newline="\n")
    return {"steps": len(rows), "stop_reason": state["stop"], "visited_x_mm": visited,
            "pots": pots, "parked_x_mm": parked}


def run(args, driver: MotionDriver | None = None, cameras: dict[str, Camera] | None = None,
        detector: pots_mod.PotDetector | None = None) -> tuple[int, dict]:
    from pi.hw.motion import make_driver

    config = load(args.config)
    require_values(config, ["capture_loop.beta_positions_x_mm", *TRAVEL_KEYS, *PARK_KEYS])
    stereo = active_stereo(config, args.calib_dir)
    markers = markers_mod.settings(config, calib_dir=args.calib_dir)
    rail = None
    if config["calibration"].get("rail_current_id"):
        from calib.common import active_rail

        rail = active_rail(config, args.calib_dir, stereo)
    if cameras is None:
        raise ToolError(EXIT_BAD_CONFIG, NO_HARDWARE)
    driver = driver or make_driver(config)
    detector = detector or pots_mod.DarkDiscDetector(config["pot_detector"], markers)
    folder = common.scan_root(config, args) / args.scan
    if (folder / LOG_FILE).exists():
        raise ToolError(EXIT_BAD_CONFIG, f"this loop has already run: {folder / LOG_FILE}")
    folder.mkdir(parents=True, exist_ok=True)
    result = run_loop(config, folder, driver, cameras, detector, stereo, marker_poses(stereo, markers, rail))
    return EXIT_OK, {"scan_id": args.scan, **result, "log_file": (folder / LOG_FILE).as_posix(),
                     "pots_file": (folder / POTS_FILE).as_posix(), "validated": config["capture_loop"]["_validated"]}


def main(argv: list[str] | None = None, **rig) -> int:
    parser = common.parser(TOOL, "Rule-based capture loop: beta positions, then alpha if needed.")
    return run_cli(TOOL, parser, lambda args: run(args, **rig), argv)


if __name__ == "__main__":
    raise SystemExit(main())
