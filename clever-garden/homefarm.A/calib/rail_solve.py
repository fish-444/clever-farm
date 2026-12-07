"""Rail calibration, steps 3 to 6: rig pose per shot, 1-D fit, report. Called by `calib.solve --mode rail`.

Input: a `rail` session filled by `calib.rail_capture`; the active stereo calibration; the bed
marker positions (`calib.bed_markers.settings`).
Pose source per shot (11-20 addendum section 4): the ChArUco board lying on the bed when cam01
sees it, otherwise the marker strips. The board's place in the bed frame is the average over
the shots that see both the board and enough markers (the board must not move during the
session). From markers, one rig pose is fitted to the markers of both cameras together (each
camera sees one strip; one strip alone is weak across the strip).
Per position: commanded x, measured x, y, z, height deviation (sag), sideways drift, bridge
roll / pitch / yaw against the mean, repeatability (std over shots), the difference between
the two approach directions (backlash), the 1-D model residual.
Output: `<session>/result.json` (`"mode": "rail"`: line + scale model, residual table, rotation
table, predicted along-rail pair error) and `<session>/rail_report.csv` (one row per position).
There is no pass/fail gate: `status` is `"reported"`. The owner sets a gate after the first
real run.
On failure: null config value or no active stereo calibration -> exit code 4; fewer than
2 usable positions -> exit code 1.
"""

import csv
import json
from pathlib import Path

import cv2
import numpy as np

from calib import bed_markers as markers_mod
from calib import board as board_mod
from calib import bundle, rail_model
from calib import session as session_mod
from calib.common import (
    EXIT_BAD_CONFIG,
    EXIT_GATE_FAILED,
    EXIT_OK,
    REPO_ROOT,
    ToolError,
    active_stereo,
    load,
)

TOOL = "solve"
RAIL_REPORT_FILE = "rail_report.csv"
REPORT_COLUMNS = [
    "pos_idx", "cmd_x_mm", "meas_x_mm", "meas_y_mm", "meas_z_mm", "z_dev_mm", "y_drift_mm",
    "roll_deg", "pitch_deg", "yaw_deg", "repeat_std_mm", "dir_diff_x_mm", "dir_diff_mm",
    "resid_x_mm", "resid_y_mm", "resid_z_mm", "resid_mm", "shots_used", "pose_source",
    "markers_min", "reproj_px_max", "marker_vs_board_mm",
]


def _round(value: float | None, digits: int = 3) -> float | None:
    return None if value is None or not np.isfinite(value) else round(float(value), digits)


def marker_pose(folder: Path, capture: dict, stereo: dict, markers: dict) -> dict | None:
    """Rig pose of one shot from the markers both cameras see (joint fit, `calib.bundle.rig_pose`),
    or None when no camera sees enough of them."""
    detections = {cam: markers_mod.detect(board_mod.read_image(folder / image["file"]), markers)
                  for cam, image in capture["images"].items()}
    pose = bundle.rig_pose(stereo, detections, markers)
    if pose is None:
        return None
    return {"centre": pose["centre"], "rotation": pose["rotation"],
            "markers": min(pose["markers"].values()), "reproj_px": pose["reproj_px"]}


def board_poses(folder: Path, config: dict, session: dict, stereo: dict) -> dict[int, dict]:
    """{capture index: cam01 pose relative to the board} for shots where cam01 sees the board."""
    cam = min(stereo["cameras"])
    board = board_mod.build_board(session["board"], stereo["board"]["square_mm_measured"])
    matrix = np.asarray(stereo["cameras"][cam]["K"], float)
    dist = np.asarray(stereo["cameras"][cam]["dist"], float)
    found_poses = {}
    for capture in session["captures"]:
        found = board_mod.detect(board_mod.read_image(folder / capture["images"][cam]["file"]), board)
        if len(found.ids) < config["calibration"]["gates"]["min_corners_per_view"]:
            continue
        ok, rvec, tvec = cv2.solvePnP(board.getChessboardCorners()[found.ids],
                                      found.corners.astype(np.float64), matrix, dist)
        if ok:
            found_poses[capture["index"]] = {"rotation": cv2.Rodrigues(rvec)[0], "translation": tvec.ravel()}
    return found_poses


def shot_poses(folder: Path, config: dict, session: dict, stereo: dict, markers: dict) -> dict[int, dict]:
    """Final rig pose per shot: board when available, markers otherwise."""
    from_markers = {}
    for capture in session["captures"]:
        pose = marker_pose(folder, capture, stereo, markers)
        if pose is not None:
            from_markers[capture["index"]] = pose
    from_board = board_poses(folder, config, session, stereo)
    both = [i for i in from_board if i in from_markers]
    shots = {i: {**pose, "source": "markers"} for i, pose in from_markers.items()}
    if not both:
        return shots
    # board -> bed: rotation and origin averaged over the shots that see both
    board_to_bed = rail_model.mean_rotation(
        [from_markers[i]["rotation"].T @ from_board[i]["rotation"] for i in both])
    origin = np.mean([from_markers[i]["centre"] + from_markers[i]["rotation"].T @ from_board[i]["translation"]
                      for i in both], axis=0)
    for index, pose in from_board.items():
        rotation = pose["rotation"] @ board_to_bed.T  # bed -> cam01
        centre = board_to_bed @ (-pose["rotation"].T @ pose["translation"]) + origin
        marker = from_markers.get(index)
        shots[index] = {
            "centre": centre, "rotation": rotation, "source": "board",
            "markers": marker["markers"] if marker else 0,
            "reproj_px": marker["reproj_px"] if marker else None,
            "marker_vs_board_mm": float(np.linalg.norm(marker["centre"] - centre)) if marker else None,
        }
    return shots


def pair_error_table(spacings: list[float], focal_px: float, height_mm: float,
                     sigma_x_mm: float, sigma_rot_deg: float) -> list[dict]:
    """Predicted error of an along-rail pair (same camera, two bridge positions `b` apart).

    Each shot's x has std `sigma_x_mm` and its rotation about the axis that shifts the disparity
    std `sigma_rot_deg` (both from repeatability). For two shots both add up by sqrt(2).
    Disparity error (px) = sqrt((f * dtheta)^2 + (f * db / Z)^2); depth error = Z^2 / (f b) x that.
    """
    d_theta = np.sqrt(2) * np.radians(sigma_rot_deg)
    d_base = np.sqrt(2) * sigma_x_mm
    rows = []
    for spacing in spacings:
        disparity_px = float(np.hypot(focal_px * d_theta, focal_px * d_base / height_mm))
        depth_cm = height_mm ** 2 / (focal_px * spacing) * disparity_px / 10
        rows.append({"spacing_mm": spacing, "disparity_err_px": _round(disparity_px, 3),
                     "depth_err_cm": _round(depth_cm, 3),
                     "disparity_px": _round(focal_px * spacing / height_mm, 1)})
    return rows


def timed_stops(session: dict, shots: dict, model: dict) -> dict:
    """DC rail (D34): where the timed stops really were, against where they were commanded.

    Each shot's marker-measured position along the fitted rail axis, in motor mm (line + scale
    part), minus its commanded x: the error of the timed estimate. `repeat_mm`: spread of that
    error over the stops at the same commanded position (both directions). Speed candidates: for
    each shot with recorded `drives` all in one direction, the measured distance from the
    previous shot divided by the drive time.
    """
    axis, scale = np.asarray(model["axis"], float), float(model["scale"])
    origin = np.asarray(model["origin_mm"], float)
    along = {i: float((np.asarray(s["centre"]) - origin) @ axis / scale) for i, s in shots.items()}
    by_cmd: dict[float, list[float]] = {}
    for capture in session["captures"]:
        if capture["index"] in along:
            by_cmd.setdefault(float(capture["cmd_x_mm"]), []).append(along[capture["index"]] - capture["cmd_x_mm"])
    errors = [e for v in by_cmd.values() for e in v]
    spread = [float(np.std(v)) for v in by_cmd.values() if len(v) > 1]
    candidates, previous = [], None
    for capture in sorted(session["captures"], key=lambda c: c["index"]):
        drives = capture.get("drives") or []
        if previous is not None and drives and capture["index"] in along and previous in along:
            directions = {d["direction"] for d in drives}
            seconds = sum(d["seconds"] for d in drives)
            if len(directions) == 1 and seconds > 0:
                distance = abs(along[capture["index"]] - along[previous]) * scale
                candidates.append({"direction": directions.pop(), "seconds": round(seconds, 4),
                                   "duty": drives[-1].get("duty"), "distance_mm": _round(distance),
                                   "speed_mm_s": _round(distance / seconds, 4)})
        if capture["index"] in along:
            previous = capture["index"]
    return {"repeat_mm": _round(float(np.sqrt(np.mean(np.square(spread))))) if spread else None,
            "error_mean_mm": _round(float(np.mean(errors))) if errors else None,
            "error_max_mm": _round(float(np.max(np.abs(errors)))) if errors else None,
            "speed_candidates": candidates,
            "note": "marker-measured stop minus commanded x (timed estimate, D34); no gate"}


def write_speed_candidates(log_dir: Path, session_id: str, candidates: list[dict]) -> Path | None:
    """Append the candidates to `<log_dir>/rail_speed_candidates.csv` (the hw_check file). Never config."""
    if not candidates:
        return None
    from pi.clock import clock_synced, iso_now
    from pi.hw_check import SPEED_COLUMNS, SPEED_FILE

    path = Path(log_dir) / SPEED_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    is_new = not path.exists() or path.stat().st_size == 0
    with path.open("a", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        if is_new:
            writer.writerow(SPEED_COLUMNS)
        for c in candidates:
            writer.writerow([iso_now(), clock_synced(), c["direction"], f"rail_solve:{session_id}", c["duty"],
                             c["seconds"], c["distance_mm"], c["speed_mm_s"]])
    return path


def solve_rail(config: dict, session: dict, folder: Path, stereo: dict,
               calib_dir: Path | None = None) -> tuple[dict, list[dict]]:
    """Result body (without calib_id) and the report rows."""
    markers = markers_mod.settings(config, calib_dir=calib_dir)
    rail_cfg = config["rail_calibration"]
    shots = shot_poses(folder, config, session, stereo, markers)

    positions = {}
    for capture in session["captures"]:
        entry = positions.setdefault(capture["pos_idx"], {"pos_idx": capture["pos_idx"],
                                                          "cmd": capture["cmd_x_mm"], "shots": []})
        if capture["index"] in shots:
            entry["shots"].append((capture["index"], capture.get("direction", "+")))
    usable = sorted((p for p in positions.values() if p["shots"]), key=lambda p: p["cmd"])
    without_pose = sorted(p["pos_idx"] for p in positions.values() if not p["shots"])
    if len(usable) < 2:
        raise ToolError(EXIT_GATE_FAILED, f"only {len(usable)} positions have a pose; the fit needs at "
                                          f"least 2", positions_without_pose=without_pose)
    for entry in usable:
        centres = np.array([shots[i]["centre"] for i, _ in entry["shots"]])
        entry["centre"] = centres.mean(axis=0)
        entry["std"] = centres.std(axis=0)
        entry["rotation"] = rail_model.mean_rotation([shots[i]["rotation"] for i, _ in entry["shots"]])
        by_dir = {d: np.mean([shots[i]["centre"] for i, dd in entry["shots"] if dd == d], axis=0)
                  for d in ("+", "-") if any(dd == d for _, dd in entry["shots"])}
        entry["dir_diff"] = by_dir["+"] - by_dir["-"] if len(by_dir) == 2 else None
        # repeatability within one approach direction (backlash left out)
        within = [np.array([shots[i]["centre"] for i, dd in entry["shots"] if dd == d]) for d in by_dir]
        entry["std_within"] = np.sqrt(np.mean(np.concatenate([(w - w.mean(axis=0)) ** 2 for w in within]),
                                              axis=0))
        turns = [rail_model.bridge_turn_deg(entry["rotation"], shots[i]["rotation"]) for i, _ in entry["shots"]]
        entry["turn_std"] = np.std(turns, axis=0)

    commanded = np.array([p["cmd"] for p in usable])
    measured = np.array([p["centre"] for p in usable])
    model = rail_model.fit_line(commanded, measured)
    timed = timed_stops(session, shots, model)
    rig_rotation = rail_model.mean_rotation([p["rotation"] for p in usable])
    model["rig_rotation"] = rig_rotation.tolist()
    residuals = measured - rail_model.line_predict(model, commanded)
    turns = np.array([rail_model.bridge_turn_deg(rig_rotation, p["rotation"]) for p in usable])
    mean_y, mean_z = float(measured[:, 1].mean()), float(measured[:, 2].mean())

    rows = []
    for entry, residual, turn in zip(usable, residuals, turns):
        used = [i for i, _ in entry["shots"]]
        versus = [shots[i]["marker_vs_board_mm"] for i in used if shots[i].get("marker_vs_board_mm") is not None]
        reproj = [shots[i]["reproj_px"] for i in used if shots[i].get("reproj_px") is not None]
        sources = sorted({shots[i]["source"] for i in used})
        rows.append({
            "pos_idx": entry["pos_idx"], "cmd_x_mm": _round(entry["cmd"]),
            "meas_x_mm": _round(entry["centre"][0]), "meas_y_mm": _round(entry["centre"][1]),
            "meas_z_mm": _round(entry["centre"][2]),
            "z_dev_mm": _round(entry["centre"][2] - mean_z), "y_drift_mm": _round(entry["centre"][1] - mean_y),
            "roll_deg": _round(turn[0], 4), "pitch_deg": _round(turn[1], 4), "yaw_deg": _round(turn[2], 4),
            "repeat_std_mm": _round(np.linalg.norm(entry["std"])),
            "dir_diff_x_mm": _round(entry["dir_diff"][0]) if entry["dir_diff"] is not None else None,
            "dir_diff_mm": _round(np.linalg.norm(entry["dir_diff"])) if entry["dir_diff"] is not None else None,
            "resid_x_mm": _round(residual[0]), "resid_y_mm": _round(residual[1]),
            "resid_z_mm": _round(residual[2]), "resid_mm": _round(np.linalg.norm(residual)),
            "shots_used": len(used), "pose_source": "+".join(sources),
            "markers_min": min(shots[i]["markers"] for i in used),
            "reproj_px_max": _round(max(reproj)) if reproj else None,
            "marker_vs_board_mm": _round(max(versus)) if versus else None,
        })
    worst = max(rows, key=lambda row: row["resid_mm"])
    highest = max(rows, key=lambda row: abs(row["z_dev_mm"]))
    backlash = [r["dir_diff_x_mm"] for r in rows if r["dir_diff_x_mm"] is not None]
    sigma_x = float(np.sqrt(np.mean([p["std_within"][0] ** 2 for p in usable])))
    # the rotation that shifts an along-x disparity: about the bed axis across the rail (pitch)
    sigma_rot = float(np.sqrt(np.mean([p["turn_std"][1] ** 2 for p in usable])))
    focal = float(np.asarray(stereo["cameras"][min(stereo["cameras"])]["K"])[0][0])
    height = mean_z - float(np.mean([v[2] for v in markers["positions_mm"].values()]))
    pair = pair_error_table(rail_cfg["pair_spacing_mm"], focal, height, sigma_x, sigma_rot)
    body = {
        "mode": "rail",
        "created": session_mod.now(),
        "config_hash": session["config_hash"],
        "stereo_calib_id": stereo["calib_id"],
        "frame": "bed, mm; rig = " + min(stereo["cameras"]),
        "bed_markers": markers,
        "frame_height_cm": config["rig"]["frame_height_cm"],
        "motion": {k: config["motion"][k] for k in ("driver", "x_travel_mm", "settle_s", "park_x_mm")},
        "grid": {k: rail_cfg[k] for k in ("step_mm", "shots_per_position", "both_directions", "approach_mm")},
        "model": model,
        "residual_table": {**rail_model.table_1d(commanded, residuals), "complete": not without_pose},
        "rotation_table": rail_model.table_1d(commanded, turns),
        "positions": rows,
        "positions_without_pose": without_pose,
        "timed_stops": timed,
        "pair_error": {
            "note": "predicted from repeatability; tells whether the rail model alone would do; no gate",
            "focal_px": _round(focal, 1), "height_mm": _round(height, 1),
            "sigma_x_mm": _round(sigma_x, 4), "sigma_pitch_deg": _round(sigma_rot, 5),
            "rows": pair,
        },
        "summary": {
            "positions_used": len(rows),
            "mean_z_mm": _round(mean_z),
            "min_z_mm": _round(measured[:, 2].min()),
            "max_height_dev_mm": abs(highest["z_dev_mm"]),
            "max_height_dev_pos_idx": highest["pos_idx"],
            "height_range_mm": _round(np.ptp(measured[:, 2])),
            "y_drift_range_mm": _round(np.ptp(measured[:, 1])),
            "yaw_range_deg": _round(np.ptp(turns[:, 2]), 4),
            "roll_range_deg": _round(np.ptp(turns[:, 0]), 4),
            "pitch_range_deg": _round(np.ptp(turns[:, 1]), 4),
            "worst_pos_idx": worst["pos_idx"],
            "worst_cmd_x_mm": worst["cmd_x_mm"],
            "worst_resid_mm": worst["resid_mm"],
            "resid_rms_mm": _round(np.sqrt(np.mean(np.sum(residuals ** 2, axis=1)))),
            "max_repeat_std_mm": max(row["repeat_std_mm"] for row in rows),
            "timed_stop_repeat_mm": timed["repeat_mm"],
            "timed_stop_error_max_mm": timed["error_max_mm"],
            "speed_candidates": len(timed["speed_candidates"]),
            # positive = the bridge stops short of the target in the direction it moved
            "backlash_x_mm": _round(-np.mean(backlash)) if backlash else None,
            "scale": _round(model["scale"], 5),
            "board_shots": sum(1 for s in shots.values() if s["source"] == "board"),
        },
        "gates": {},
        "gates_validated": False,
        "status": "reported",
        "notes": session["notes"],
    }
    return body, rows


def write_report(path: Path, rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, REPORT_COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows({k: "" if v is None else v for k, v in row.items()} for row in rows)


def run(args) -> tuple[int, dict]:
    from calib.solve import with_calib_id

    config = load(args.config)
    folder = session_mod.session_dir(config, args.session)
    session = session_mod.read_session(folder)
    if session["mode"] != "rail":
        raise ToolError(EXIT_BAD_CONFIG, f"session mode is {session['mode']}, not rail")
    if not session["captures"]:
        raise ToolError(EXIT_BAD_CONFIG, "no captures in this session; run calib.rail_capture first")
    stereo = active_stereo(config, args.calib_dir)
    body, rows = solve_rail(config, session, folder, stereo, args.calib_dir)
    result = with_calib_id(body, session["session_id"])
    path = folder / session_mod.RESULT_FILE
    path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    write_report(folder / RAIL_REPORT_FILE, rows)
    speed_file = write_speed_candidates(getattr(args, "log_dir", None) or REPO_ROOT / "logs",
                                        session["session_id"], result["timed_stops"]["speed_candidates"])
    session_mod.log(folder, TOOL, f"{result['calib_id']} rail summary={result['summary']}")
    return EXIT_OK, {
        "calib_id": result["calib_id"],
        "mode": "rail",
        "status": result["status"],
        "gate": "none: residuals are reported only; the owner sets a gate after the first real run",
        "stereo_calib_id": result["stereo_calib_id"],
        **result["summary"],
        "pair_error": result["pair_error"]["rows"],
        "positions_without_pose": result["positions_without_pose"],
        "timed_stops": {k: v for k, v in result["timed_stops"].items() if k != "speed_candidates"},
        "speed_candidates_file": speed_file.as_posix() if speed_file else None,
        "config_written": False,
        "result_file": path.as_posix(),
        "report_file": (folder / RAIL_REPORT_FILE).as_posix(),
    }


def verify(folder: Path, result: dict) -> tuple[int, dict]:
    """Leave each position out of the line + scale fit in turn and predict it. No gate."""
    rows = result["positions"]
    commanded = np.array([r["cmd_x_mm"] for r in rows])
    measured = np.array([[r["meas_x_mm"], r["meas_y_mm"], r["meas_z_mm"]] for r in rows])
    errors = {}
    for k, row in enumerate(rows):
        keep = np.arange(len(rows)) != k
        try:
            model = rail_model.fit_line(commanded[keep], measured[keep])
        except ValueError:
            continue
        errors[row["pos_idx"]] = float(np.linalg.norm(
            rail_model.line_predict(model, [commanded[k]])[0] - measured[k]))
    if not errors:
        raise ToolError(EXIT_GATE_FAILED, "too few positions to leave one out")
    worst = max(errors, key=errors.get)
    session_mod.log(folder, "verify", f"rail leave-one-out errors (mm): "
                                      f"{ {k: round(v, 3) for k, v in errors.items()} }")
    return EXIT_OK, {
        "calib_id": result["calib_id"],
        "mode": "rail",
        "check": "each position left out of the line + scale fit and predicted from the others",
        "gate": "none",
        "leave_one_out_mean_mm": _round(np.mean(list(errors.values()))),
        "leave_one_out_max_mm": _round(errors[worst]),
        "leave_one_out_worst_pos_idx": worst,
        "resid_rms_mm": result["summary"]["resid_rms_mm"],
        "max_height_dev_mm": result["summary"]["max_height_dev_mm"],
    }
