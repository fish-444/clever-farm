"""Solve a calibration session and write `<session>/result.json`.

`--mode intrinsics --cam cam01`: camera matrix, distortion, measured field of view of one camera.
  A second run for the other camera adds it to the same result file. A share of the views
  (`gates.intrinsics.holdout_ratio`, fixed seed) is held out; the 5-coefficient and the rational
  distortion model are both fitted and the one with the lower held-out RMS is kept (D30: accept
  on held-out RMS). Coverage (4 x 4 grid, heat map PNG), board tilt and distance spread and the
  residual against image radius are reported.
`--mode stereo` (cross-lane, cameras mounted): rotation, translation, baseline, rectification;
  intrinsics fixed from the active intrinsics calibration when `intrinsics_current_id` is set.
  A share of the pairs (`gates.stereo.holdout_ratio`) is kept out of the solve and used only
  for the epipolar error. The baseline is compared with `rig.camera_gap_spacing_mm` (no gate).
`--mode rail`: the map from motor x to the rig pose in the bed frame; see calib.rail_solve.
Refused (exit code 4) while the session has no measured square size.
Views whose error is above `gates.drop_error_factor` x the median are dropped once, then the
solve is repeated; the dropped capture indexes are reported.
Output: JSON `calib_id`, `status`, `gates`, per-camera `rms_px` and `fov_deg`, stereo values.
Exit code 1 when any gate fails. Gate limits are starting values, not validated.
`calib_id` = `<session_id>_<first 6 hex of the sha256 of the result body without calib_id>`.

Use: python -m calib.solve --config config/config.json --session <id> --mode intrinsics --cam cam01
"""

import hashlib
import json
import math
from pathlib import Path

import cv2
import numpy as np

from calib import board as board_mod
from calib import lock as lock_mod
from calib import session as session_mod
from calib.common import (
    EXIT_BAD_CONFIG,
    EXIT_GATE_FAILED,
    EXIT_OK,
    ToolError,
    load,
    make_parser,
    read_calib,
    run_cli,
)

TOOL = "solve"
MM_PER_CM = 10


def gate(limit: float, value: float | None, at_least: bool) -> dict:
    """One gate. `at_least`: value must be >= limit; otherwise value must be <= limit."""
    passed = value is not None and (value >= limit if at_least else value <= limit)
    return {"limit": limit, "value": value, "pass": bool(passed)}


def fov_deg(matrix: np.ndarray, size: tuple[int, int]) -> dict:
    width, height = size
    fx, fy = matrix[0, 0], matrix[1, 1]
    return {
        "horizontal": round(math.degrees(2 * math.atan(width / (2 * fx))), 2),
        "vertical": round(math.degrees(2 * math.atan(height / (2 * fy))), 2),
        "diagonal": round(math.degrees(2 * math.atan(math.hypot(width, height) / (fx + fy))), 2),
        "label": "measured",
    }


def detect_views(folder: Path, board, views: list[dict], cam: str, size: tuple[int, int]) -> dict:
    """{capture index: Detection} for the given captures of one camera."""
    found = {}
    for view in views:
        image = board_mod.read_image(folder / view["images"][cam]["file"])
        if (image.shape[1], image.shape[0]) != size:
            raise ToolError(EXIT_BAD_CONFIG, f"image size {image.shape[1]}x{image.shape[0]} differs "
                                             f"from calibration.capture: {view['images'][cam]['file']}")
        found[view["index"]] = board_mod.detect(image, board)
    return found


def _drop_outliers(indexes: list[int], errors: np.ndarray, factor: float) -> tuple[list[int], list[int]]:
    limit = factor * float(np.median(errors))
    kept = [i for i, e in zip(indexes, errors) if e <= limit]
    return kept, [i for i in indexes if i not in kept]


def solve_camera(board, detections: dict, size: tuple[int, int], factor: float, flags: int = 0) -> dict:
    """Intrinsics of one camera from {capture index: Detection}; one outlier-drop pass."""
    corners_3d = board.getChessboardCorners()
    poses = {}

    def calibrate(indexes: list[int]):
        obj = [corners_3d[detections[i].ids] for i in indexes]
        img = [detections[i].corners for i in indexes]
        rms, matrix, dist, rvecs, tvecs, _, _, errors = cv2.calibrateCameraExtended(
            obj, img, size, None, None, flags=flags)
        poses.update(rvecs=list(rvecs), tvecs=list(tvecs))
        return rms, matrix, dist, np.asarray(errors).ravel()

    indexes = sorted(detections)
    if not indexes:
        raise ToolError(EXIT_GATE_FAILED, "no accepted views to solve from")
    try:
        rms, matrix, dist, errors = calibrate(indexes)
        kept, dropped = _drop_outliers(indexes, errors, factor)
        if dropped:
            rms, matrix, dist, errors = calibrate(kept)
    except cv2.error as exc:
        raise ToolError(EXIT_GATE_FAILED, f"calibration failed: {exc.msg if hasattr(exc, 'msg') else exc}") from exc
    return {"K": matrix, "dist": dist, "rms": float(rms), "used": kept, "dropped": dropped,
            "errors": dict(zip(kept, errors.tolist())), **poses}


def camera_entry(config: dict, session: dict, cam: str, solved: dict, size: tuple[int, int]) -> dict:
    grid = config["calibration"]["gates"]["coverage_grid"]
    used = [c for c in session["captures"] if c["index"] in solved["used"]]
    return {
        "device_path": config["calibration"]["cameras"][cam]["path"],
        "K": solved["K"].tolist(),
        "dist": solved["dist"].ravel().tolist(),
        "rms_px": round(solved["rms"], 4),
        "views_used": len(solved["used"]),
        "views_dropped": solved["dropped"],
        "coverage_cells": sum(map(sum, session_mod.coverage(used, cam, grid))),
        "fov_deg": fov_deg(solved["K"], size),
    }


def holdout_indexes(indexes: list[int], ratio: float) -> list[int]:
    """Every k-th capture (k = round(1 / ratio)) is held out; fixed, not random."""
    if ratio <= 0:
        return []
    step = max(2, round(1 / ratio))
    return [index for position, index in enumerate(indexes) if position % step == step - 1]


def common_points(board, first, second) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Object points and the two image point sets for the corners both cameras saw."""
    ids = np.intersect1d(first.ids, second.ids)
    pick_1 = [int(np.where(first.ids == i)[0][0]) for i in ids]
    pick_2 = [int(np.where(second.ids == i)[0][0]) for i in ids]
    return board.getChessboardCorners()[ids], first.corners[pick_1], second.corners[pick_2]


def epipolar_errors(stereo: dict, cams: dict, points_1: np.ndarray, points_2: np.ndarray) -> np.ndarray:
    """Rectified offset (pixels) across the epipolar line for matching points of the two cameras."""
    rect = stereo["rectification"]
    names = sorted(cams)
    rectified = [
        cv2.undistortPoints(
            points.reshape(-1, 1, 2), np.asarray(cams[name]["K"]), np.asarray(cams[name]["dist"]),
            R=np.asarray(rect[r_key]), P=np.asarray(rect[p_key]),
        ).reshape(-1, 2)
        for name, points, r_key, p_key in zip(names, (points_1, points_2), ("R1", "R2"), ("P1", "P2"))
    ]
    across = 0 if rect["axis"] == "vertical" else 1  # horizontal pair: rows must match
    return np.abs(rectified[0][:, across] - rectified[1][:, across])


def solve_stereo(config: dict, session: dict, folder: Path, board, size: tuple[int, int],
                 intrinsics: dict | None = None) -> dict:
    """Cross-lane stereo. With `intrinsics` (the active intrinsics calibration) both cameras'
    K and distortion are taken from it and held fixed; without it they are solved from the pairs
    (older path)."""
    gates_cfg = config["calibration"]["gates"]
    factor = gates_cfg["drop_error_factor"]
    cam_1, cam_2 = session_mod.cameras(config)
    views = session_mod.accepted_views(session, cam_1)
    found = {cam: detect_views(folder, board, views, cam, size) for cam in (cam_1, cam_2)}
    indexes = sorted(found[cam_1])
    held = holdout_indexes(indexes, gates_cfg["stereo"]["holdout_ratio"])
    train = [i for i in indexes if i not in held]

    if intrinsics is not None:
        solved, cams = {}, {}
        for cam in (cam_1, cam_2):
            entry = intrinsics["cameras"][cam]
            solved[cam] = {"K": np.asarray(entry["K"], float), "dist": np.asarray(entry["dist"], float)}
            cams[cam] = {**entry, "intrinsics_calib_id": intrinsics["calib_id"]}
    else:
        solved = {cam: solve_camera(board, {i: found[cam][i] for i in train}, size, factor)
                  for cam in (cam_1, cam_2)}
        cams = {cam: camera_entry(config, session, cam, solved[cam], size) for cam in (cam_1, cam_2)}

    def calibrate(pair_indexes: list[int]):
        points = [common_points(board, found[cam_1][i], found[cam_2][i]) for i in pair_indexes]
        out = cv2.stereoCalibrateExtended(
            [p[0] for p in points], [p[1] for p in points], [p[2] for p in points],
            solved[cam_1]["K"], solved[cam_1]["dist"], solved[cam_2]["K"], solved[cam_2]["dist"],
            size, None, None, flags=cv2.CALIB_FIX_INTRINSIC,
        )
        return out[0], out[5], out[6], np.asarray(out[-1]).max(axis=1)

    if not train:
        raise ToolError(EXIT_GATE_FAILED, "no accepted pairs to solve from")
    try:
        rms, rotation, translation, errors = calibrate(train)
        kept, dropped = _drop_outliers(train, errors, factor)
        if dropped:
            rms, rotation, translation, errors = calibrate(kept)
        r1, r2, p1, p2, q, roi_1, roi_2 = cv2.stereoRectify(
            solved[cam_1]["K"], solved[cam_1]["dist"], solved[cam_2]["K"], solved[cam_2]["dist"],
            size, rotation, translation, flags=cv2.CALIB_ZERO_DISPARITY,
        )
    except cv2.error as exc:
        raise ToolError(EXIT_GATE_FAILED, f"stereo calibration failed: {exc}") from exc

    stereo = {
        "R": rotation.tolist(),
        "T_cm": (translation.ravel() / MM_PER_CM).tolist(),
        "baseline_cm": round(float(np.linalg.norm(translation)) / MM_PER_CM, 3),
        "rms_px": round(float(rms), 4),
        "intrinsics_source": intrinsics["calib_id"] if intrinsics is not None else "solved_from_pairs",
        "pairs_used": len(kept),
        "pairs_dropped": dropped,
        "pairs_held_out": held,
        "rectification": {
            "R1": r1.tolist(), "R2": r2.tolist(), "P1": p1.tolist(), "P2": p2.tolist(),
            "Q": q.tolist(), "roi1": list(map(int, roi_1)), "roi2": list(map(int, roi_2)),
            "axis": "vertical" if abs(p2[1, 3]) > abs(p2[0, 3]) else "horizontal",
        },
    }
    held_errors = [
        epipolar_errors(stereo, cams, *common_points(board, found[cam_1][i], found[cam_2][i])[1:])
        for i in held
    ]
    if held_errors:
        merged = np.concatenate(held_errors)
        stereo["epipolar_mean_px"] = round(float(merged.mean()), 4)
        stereo["epipolar_max_px"] = round(float(merged.max()), 4)
    else:
        stereo["epipolar_mean_px"] = stereo["epipolar_max_px"] = None
    ruler = config["rig"]["camera_gap_spacing_mm"]
    stereo["baseline_vs_ruler_mm"] = (None if ruler is None else
                                      round(float(np.linalg.norm(translation)) - ruler, 2))  # no gate
    limits = gates_cfg["stereo"]
    gates = {
        "stereo.min_pairs": gate(limits["min_pairs"], len(kept) + len(held), at_least=True),
        "stereo.max_rms_px": gate(limits["max_rms_px"], stereo["rms_px"], at_least=False),
        "stereo.max_epipolar_px": gate(limits["max_epipolar_px"], stereo["epipolar_mean_px"],
                                       at_least=False),
    }
    session_mod.log(folder, TOOL, f"stereo pair errors (px): "
                                  f"{dict(zip(kept, np.round(errors, 3).tolist()))}, dropped {dropped}")
    return {"cameras": cams, "stereo": stereo, "gates": gates}


def heldout_rms(board, detections: dict, indexes: list[int], matrix: np.ndarray, dist: np.ndarray) -> float | None:
    """Reprojection RMS of views left out of the solve: each view's pose by PnP, intrinsics fixed."""
    corners_3d = board.getChessboardCorners()
    squared = []
    for index in indexes:
        found = detections[index]
        obj = corners_3d[found.ids]
        ok, rvec, tvec = cv2.solvePnP(obj, found.corners.astype(np.float64), matrix, dist)
        if not ok:
            continue
        projected = cv2.projectPoints(obj, rvec, tvec, matrix, dist)[0].reshape(-1, 2)
        squared += np.sum((projected - found.corners) ** 2, axis=1).tolist()
    return float(np.sqrt(np.mean(squared))) if squared else None


def view_geometry(board, detections: dict, indexes: list[int], matrix, dist) -> dict:
    """Board tilt against the optical axis (deg) and distance to the board centre (mm) per view."""
    corners_3d = board.getChessboardCorners()
    centre = corners_3d.mean(axis=0)
    tilts, distances = [], []
    for index in indexes:
        found = detections[index]
        ok, rvec, tvec = cv2.solvePnP(corners_3d[found.ids], found.corners.astype(np.float64), matrix, dist)
        if not ok:
            continue
        rotation = cv2.Rodrigues(rvec)[0]
        tilts.append(float(np.degrees(np.arccos(min(1.0, abs(rotation[2, 2]))))))
        distances.append(float(np.linalg.norm(rotation @ centre + tvec.ravel())))
    return {"tilts": tilts, "distances": distances}


def spread(values: list[float], digits: int = 1) -> dict | None:
    if not values:
        return None
    return {"min": round(min(values), digits), "median": round(float(np.median(values)), digits),
            "max": round(max(values), digits)}


def coverage_report(detections: dict, size: tuple[int, int], grid: list[int]) -> np.ndarray:
    """Detected corners per image cell, `grid[1]` rows of `grid[0]` counts."""
    counts = np.zeros((grid[1], grid[0]), int)
    width, height = size
    for found in detections.values():
        if len(found.corners) == 0:
            continue
        cols = np.clip((found.corners[:, 0] / width * grid[0]).astype(int), 0, grid[0] - 1)
        rows = np.clip((found.corners[:, 1] / height * grid[1]).astype(int), 0, grid[1] - 1)
        np.add.at(counts, (rows, cols), 1)
    return counts


def write_heatmap(path: Path, counts: np.ndarray, size: tuple[int, int]) -> None:
    """Coverage heat map PNG: image-shaped, one shaded block per cell, count written in it."""
    width, height = size[0] // 4, size[1] // 4
    peak = max(1, int(counts.max()))
    image = np.zeros((height, width, 3), np.uint8)
    rows, cols = counts.shape
    for r in range(rows):
        for c in range(cols):
            x0, x1 = c * width // cols, (c + 1) * width // cols
            y0, y1 = r * height // rows, (r + 1) * height // rows
            level = int(255 * counts[r, c] / peak)
            colour = (0, 0, 200) if counts[r, c] == 0 else (level // 3, level, 60)
            image[y0:y1, x0:x1] = colour
            cv2.rectangle(image, (x0, y0), (x1 - 1, y1 - 1), (255, 255, 255), 1)
            cv2.putText(image, str(int(counts[r, c])), (x0 + 6, y0 + 22), cv2.FONT_HERSHEY_SIMPLEX, 0.6,
                        (255, 255, 255), 1, cv2.LINE_AA)
    board_mod.write_image(path, image)


def residual_by_radius(board, detections: dict, indexes: list[int], solved: dict, size: tuple[int, int],
                       bins: int = 4) -> list[dict]:
    """Mean reprojection error of the solved views in rings of image radius (centre to corner)."""
    corners_3d = board.getChessboardCorners()
    centre = np.array(size, float) / 2
    radius_max = float(np.linalg.norm(centre))
    radii, errors = [], []
    for index, rvec, tvec in zip(indexes, solved["rvecs"], solved["tvecs"]):
        found = detections[index]
        projected = cv2.projectPoints(corners_3d[found.ids], rvec, tvec, solved["K"], solved["dist"])[0].reshape(-1, 2)
        radii += (np.linalg.norm(found.corners - centre, axis=1) / radius_max).tolist()
        errors += np.linalg.norm(projected - found.corners, axis=1).tolist()
    radii, errors = np.asarray(radii), np.asarray(errors)
    rows = []
    for k in range(bins):
        inside = (radii >= k / bins) & (radii < (k + 1) / bins)
        rows.append({"radius_from": round(k / bins, 2), "radius_to": round((k + 1) / bins, 2),
                     "corners": int(inside.sum()),
                     "mean_px": round(float(errors[inside].mean()), 4) if inside.any() else None})
    return rows


def solve_intrinsics(config: dict, session: dict, folder: Path, board, size: tuple[int, int],
                     cam: str) -> dict:
    """One camera: held-out split (fixed seed), 5-coefficient and rational distortion models, the
    one with the lower held-out RMS kept; coverage, tilt and distance spread reported."""
    gates_cfg = config["calibration"]["gates"]
    limits = gates_cfg["intrinsics"]
    views = session_mod.accepted_views(session, cam)
    detections = detect_views(folder, board, views, cam, size)
    indexes = sorted(detections)
    rng = np.random.default_rng(limits["holdout_seed"])
    held_count = round(len(indexes) * limits["holdout_ratio"]) if len(indexes) >= 5 else 0
    held = sorted(rng.choice(indexes, held_count, replace=False).tolist()) if held_count else []
    train = [i for i in indexes if i not in held]

    models = {}
    for name, flags in (("k5", 0), ("rational", cv2.CALIB_RATIONAL_MODEL)):
        try:
            solved = solve_camera(board, {i: detections[i] for i in train}, size,
                                  gates_cfg["drop_error_factor"], flags)
        except ToolError:
            if name == "k5":
                raise
            continue
        solved["heldout"] = heldout_rms(board, detections, held, solved["K"], solved["dist"])
        models[name] = solved
    chosen = min(models, key=lambda n: (models[n]["heldout"] if models[n]["heldout"] is not None else models[n]["rms"],
                                        n != "k5"))
    solved = models[chosen]
    entry = camera_entry(config, session, cam, solved, size)
    counts = coverage_report(detections, size, limits["coverage_report_grid"])
    heatmap = folder / f"coverage_{cam}.png"
    write_heatmap(heatmap, counts, size)
    shape = view_geometry(board, detections, indexes, solved["K"], solved["dist"])
    low, high = limits["tilt_target_deg"]
    entry.update({
        "views_accepted": len(indexes),
        "views_held_out": held,
        "rms_train_px": round(solved["rms"], 4),
        "rms_heldout_px": None if solved["heldout"] is None else round(solved["heldout"], 4),
        "dist_model": chosen,
        "dist_models_heldout_px": {n: None if m["heldout"] is None else round(m["heldout"], 4) for n, m in models.items()},
        "residual_by_radius": residual_by_radius(board, detections, solved["used"], solved, size),
        "coverage_report": {"grid": limits["coverage_report_grid"], "corners_per_cell": counts.tolist(),
                            "empty_cells": [[c, r] for r, line in enumerate(counts.tolist())
                                            for c, n in enumerate(line) if n == 0],
                            "heatmap": heatmap.as_posix()},
        "tilt_deg": {**(spread(shape["tilts"]) or {}),
                     "views_in_target": sum(low <= t <= high for t in shape["tilts"]), "target": [low, high]},
        "distance_mm": spread(shape["distances"], 0),
        "good": solved["heldout"] is not None and solved["heldout"] <= limits["good_heldout_rms_px"],
    })
    gates = {
        f"{cam}.min_views": gate(limits["min_views"], len(indexes), at_least=True),
        f"{cam}.max_heldout_rms_px": gate(limits["max_heldout_rms_px"], entry["rms_heldout_px"], at_least=False),
        f"{cam}.min_coverage_cells": gate(limits["min_coverage_cells"], entry["coverage_cells"], at_least=True),
    }
    session_mod.log(folder, TOOL, f"{cam} model {chosen}, train {entry['rms_train_px']} px, held-out "
                                  f"{entry['rms_heldout_px']} px, dropped {solved['dropped']}, "
                                  f"empty cells {entry['coverage_report']['empty_cells']}")
    return {"cameras": {cam: entry}, "gates": gates}


def with_calib_id(body: dict, session_id: str) -> dict:
    digest = hashlib.sha256(json.dumps(body, sort_keys=True).encode("utf-8")).hexdigest()
    return {"calib_id": f"{session_id}_{digest[:6]}", **body}


def read_result(folder: Path) -> dict | None:
    path = folder / session_mod.RESULT_FILE
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def run(args) -> tuple[int, dict]:
    if args.mode == "rail":
        from calib import rail_solve

        return rail_solve.run(args)
    config = load(args.config)
    calibration = config["calibration"]
    folder = session_mod.session_dir(config, args.session)
    session = session_mod.read_session(folder)
    if args.mode != session["mode"]:
        raise ToolError(EXIT_BAD_CONFIG, f"session mode is {session['mode']}, not {args.mode}")
    square_mm = session["board"]["square_mm_measured"]
    if square_mm is None:
        raise ToolError(EXIT_BAD_CONFIG, "square_mm_measured is not set: measure one printed square "
                                         "with a ruler and start a session with --square-mm")
    size = (calibration["capture"]["width"], calibration["capture"]["height"])
    board = board_mod.build_board(session["board"], square_mm)

    if args.mode == "stereo":
        if session.get("mount_state") != "mounted":
            raise ToolError(EXIT_BAD_CONFIG, "cross-lane stereo needs both cameras mounted on the bridge: "
                                             "start the session with --mount-state mounted")
        intrinsics = None
        if calibration.get("intrinsics_current_id"):
            intrinsics = read_calib(args.calib_dir, calibration["intrinsics_current_id"], "intrinsics",
                                    "calibration.intrinsics_current_id")
        solved = solve_stereo(config, session, folder, board, size, intrinsics)
    else:
        if args.cam not in calibration["cameras"]:
            raise ToolError(EXIT_BAD_CONFIG, "--cam must name a camera in calibration.cameras")
        solved = solve_intrinsics(config, session, folder, board, size, args.cam)
        previous = read_result(folder)
        if previous:  # keep the other camera solved earlier in this session
            solved["cameras"] = {**previous["cameras"], **solved["cameras"]}
            other = {k: v for k, v in previous["gates"].items() if not k.startswith(f"{args.cam}.")}
            solved["gates"] = {**other, **solved["gates"]}

    body = {
        "mode": args.mode,
        "created": session_mod.now(),
        "config_hash": session["config_hash"],
        "board": {k: session["board"][k] for k in
                  ("type", "dictionary", "squares_x", "squares_y", "square_mm_measured")},
        "image_size": list(size),
        "mount_state": session.get("mount_state", "unknown"),
        "geometry": session.get("geometry") or lock_mod.geometry(config, session_mod.cameras(config)),
        "cameras": solved["cameras"],
        **({"stereo": solved["stereo"]} if args.mode == "stereo" else {}),
        "gates": solved["gates"],
        "gates_validated": calibration["gates"]["_validated"],
        "status": "pass" if all(g["pass"] for g in solved["gates"].values()) else "fail",
        "notes": session["notes"],
    }
    result = with_calib_id(body, session["session_id"])
    path = folder / session_mod.RESULT_FILE
    path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    session_mod.log(folder, TOOL, f"{result['calib_id']} status={result['status']} gates={result['gates']}")

    summary = {
        "calib_id": result["calib_id"],
        "status": result["status"],
        "gates": result["gates"],
        "gates_validated": result["gates_validated"],
        "cameras": {cam: {k: entry.get(k) for k in ("rms_px", "rms_train_px", "rms_heldout_px", "good",
                                                    "dist_model", "views_used", "views_dropped",
                                                    "coverage_cells", "fov_deg", "tilt_deg", "distance_mm")}
                    | ({"empty_cells": entry["coverage_report"]["empty_cells"],
                        "heatmap": entry["coverage_report"]["heatmap"]} if "coverage_report" in entry else {})
                    for cam, entry in result["cameras"].items()},
        "mount_state": result["mount_state"],
        "result_file": path.as_posix(),
    }
    if args.mode == "stereo":
        summary["stereo"] = {k: result["stereo"][k] for k in (
            "baseline_cm", "T_cm", "rms_px", "pairs_used", "pairs_dropped", "epipolar_mean_px",
            "epipolar_max_px", "baseline_vs_ruler_mm", "intrinsics_source")}
    return (EXIT_OK if result["status"] == "pass" else EXIT_GATE_FAILED), summary


def main(argv: list[str] | None = None) -> int:
    parser = make_parser(TOOL, "Solve a calibration session.", session="required")
    parser.add_argument("--mode", choices=session_mod.MODES, required=True)
    parser.add_argument("--cam", help="intrinsics mode: which camera")
    parser.add_argument("--calib-dir", type=Path, help="rail mode: where the active stereo "
                                                       "calibration is; default: calib/")
    parser.add_argument("--log-dir", type=Path, help="rail mode: where rail_speed_candidates.csv "
                                                     "goes; default: logs/")
    return run_cli(TOOL, parser, run, argv)


if __name__ == "__main__":
    raise SystemExit(main())
