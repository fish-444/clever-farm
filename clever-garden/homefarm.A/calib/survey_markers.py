"""One-time survey of the bed marker strips (D27): every marker's 3-D position from a dedicated scan.

Purpose: the owner does not have to measure each marker by ruler. A scan with many overlapping
shots along the rail, with the ChArUco board lying on the bed in view for scale, is adjusted as
a whole (`calib.bundle`): rig pose per position, marker centres, one marker side, board pose.
Frame (gauge): the result is moved rigidly (no scale) onto the printed layout
(`strips.<s>.y_mm`, `x_start_mm + k * spacing_mm_nominal`), so it stays in the bed frame of
`docs/frames.md`; the scale comes from the board's measured square size only.
Ruler values (`bed_markers.positions_x_mm`), if given, are compared with the survey and flagged
when they differ by more than `bed_markers.survey_ruler_flag_mm`; they are not trusted blindly.
Input: `<scan>/manifest.csv` (`pos_idx, cam_id, file`) and its images, the active stereo
calibration, `--square-mm` (or `calibration.board.square_mm_measured`).
Output: `calib/marker_survey_<survey_id>.json` (`markers.<id>`: `xyz_mm`, `sigma_mm`, `sigma_xyz_mm`,
`views`, `ruler_diff_mm`, `ruler_flag`), JSON summary. With `--confirm` (owner approved) it also
sets `bed_markers.survey_id` in config.
On failure: null config value -> exit code 4; too few positions or a marker never seen -> exit code 1.

Use: python -m calib.survey_markers --config config/config.json --scan <id> [--square-mm 35.1] [--confirm]
"""

import hashlib
import json
from pathlib import Path

import cv2
import numpy as np

from calib import bed_markers as markers_mod
from calib import board as board_mod
from calib import bundle
from calib import session as session_mod
from calib.common import (
    EXIT_BAD_CONFIG,
    EXIT_GATE_FAILED,
    EXIT_OK,
    REPO_ROOT,
    ToolError,
    active_stereo,
    load,
    require_values,
    run_cli,
    save_config,
)
from calib.rail_model import mean_rotation
from scan import common

TOOL = "survey_markers"
DATUM_SIGMA_MM = 1e-3  # holds the gauge while solving; removed by the rigid move afterwards


def kabsch(source: np.ndarray, target: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Rotation and translation (no scale) that move `source` points onto `target` best."""
    mean_s, mean_t = source.mean(axis=0), target.mean(axis=0)
    u, _, vt = np.linalg.svd((source - mean_s).T @ (target - mean_t))
    rotation = vt.T @ np.diag([1.0, 1.0, np.linalg.det(vt.T @ u.T)]) @ u.T
    return rotation, mean_t - rotation @ mean_s


def survey(config: dict, folder: Path, stereo: dict, square_mm: float) -> dict:
    block = config["bed_markers"]
    require_values(config, [k for k in markers_mod.needed_keys(block) if k != "bed_markers.marker_mm_measured"])
    markers = markers_mod.settings(config, measured=False)
    nominal, _ = markers_mod.ruler_positions({**block, "positions_x_mm": None})
    markers.update(positions_mm=nominal, marker_mm=block["marker_mm_measured"] or block["marker_mm_nominal"])
    board_cfg = config["calibration"]["board"]
    board = board_mod.build_board(board_cfg, square_mm)
    min_corners = config["calibration"]["gates"]["min_corners_per_view"]

    rows = common.read_csv(folder / common.MANIFEST_FILE)
    by_position: dict[int, dict] = {}
    for row in rows:
        image = board_mod.read_image(folder / row["file"])
        entry = by_position.setdefault(int(row["pos_idx"]), {"markers": {}, "board": {}})
        entry["markers"][row["cam_id"]] = markers_mod.detect(image, markers)
        found = board_mod.detect(image, board)
        if len(found.ids) >= min_corners:
            entry["board"][row["cam_id"]] = found

    observations, rig_init, board_guesses = [], {}, []
    for pos, entry in sorted(by_position.items()):
        pose = bundle.rig_pose(stereo, entry["markers"], markers)
        if pose is None:
            continue
        rig_init[pos] = (pose["rotation"], pose["translation"])
        for cam, found in entry["markers"].items():
            observations += [bundle.Observation(pos, cam, "marker", m, c) for m, c in found.items()]
        for cam, found in entry["board"].items():
            observations.append(bundle.Observation(pos, cam, "board", -1, found.corners.astype(np.float64),
                                                   board_ids=found.ids))
            rotation, translation = bundle.camera_pose(stereo, cam, pose["rotation"], pose["translation"])
            entry_cam = stereo["cameras"][cam]
            ok, rvec, tvec = cv2.solvePnP(board.getChessboardCorners()[found.ids], found.corners.astype(np.float64),
                                          np.asarray(entry_cam["K"], float), np.asarray(entry_cam["dist"], float))
            if ok:
                board_rot = cv2.Rodrigues(rvec)[0]
                board_guesses.append((rotation.T @ board_rot, rotation.T @ (tvec.ravel() - translation)))
    if len(rig_init) < 2:
        raise ToolError(EXIT_GATE_FAILED, f"only {len(rig_init)} positions see enough markers; the survey "
                                          "needs many overlapping shots")
    if not board_guesses:
        raise ToolError(EXIT_GATE_FAILED, "the ChArUco board is not seen in any shot; it gives the scale")
    seen = {o.key for o in observations if o.kind == "marker"}
    unseen = [m for m in markers["ids"] if m not in seen]
    if unseen:
        raise ToolError(EXIT_GATE_FAILED, f"markers never seen: {unseen}; add shots that see them")

    front, back = markers["strips"]["front"], markers["strips"]["back"]
    datum = {front[0]: (nominal[str(front[0])], DATUM_SIGMA_MM),
             front[-1]: (nominal[str(front[-1])], [1e6, DATUM_SIGMA_MM, DATUM_SIGMA_MM]),
             back[0]: (nominal[str(back[0])], [1e6, 1e6, DATUM_SIGMA_MM])}
    problem = bundle.Problem(
        stereo, observations, rig_init, {m: np.asarray(nominal[str(m)], float) for m in markers["ids"]},
        float(markers["marker_mm"]), marker_prior=datum, free_side=True,
        board_corners=board.getChessboardCorners(),
        board_init=(mean_rotation([g[0] for g in board_guesses]), np.mean([g[1] for g in board_guesses], axis=0)),
        huber_px=config["scan"]["bundle_adjust"]["huber_px"])
    result = bundle.solve(problem, config["scan"]["bundle_adjust"]["max_iterations"])

    ids = markers["ids"]
    solved = np.array([result["markers"][m] for m in ids])
    target = np.array([nominal[str(m)] for m in ids])
    rotation, shift = kabsch(solved, target)
    moved = solved @ rotation.T + shift
    rulers = block["positions_x_mm"] or {}
    views = {m: sum(1 for o in observations if o.kind == "marker" and o.key == m) for m in ids}
    out = {}
    for m, xyz in zip(ids, moved):
        sigma = bundle.marker_sigma(result, m)
        ruler = rulers.get(str(m))
        diff = None if ruler is None else round(float(xyz[0] - ruler), 2)
        out[str(m)] = {"xyz_mm": [round(float(v), 3) for v in xyz],
                       "sigma_xyz_mm": None if sigma is None else [round(v, 3) for v in sigma],
                       "sigma_mm": None if sigma is None else round(float(np.linalg.norm(sigma)), 3),
                       "views": views[m],
                       "nominal_diff_mm": [round(float(v), 2) for v in xyz - np.asarray(nominal[str(m)])],
                       "ruler_diff_mm": diff,
                       "ruler_flag": diff is not None and abs(diff) > block["survey_ruler_flag_mm"]}
    return {"markers": out, "marker_mm": round(result["side"], 3), "positions": len(rig_init),
            "observations": len(observations), "reproj_rms_px": round(result["reproj_rms_px"], 4),
            "square_mm": square_mm, "datum": [front[0], front[-1], back[0]]}


def run(args) -> tuple[int, dict]:
    config = load(args.config)
    square_mm = args.square_mm or config["calibration"]["board"]["square_mm_measured"]
    if square_mm is None:
        raise ToolError(EXIT_BAD_CONFIG, "the board's measured square size gives the survey its scale: "
                                         "pass --square-mm or set calibration.board.square_mm_measured",
                        missing_keys=["calibration.board.square_mm_measured"])
    folder = common.scan_dir(config, args, needs=common.MANIFEST_FILE)
    stereo = active_stereo(config, args.calib_dir)
    body = {"created": session_mod.now(), "scan_id": args.scan, "stereo_calib_id": stereo["calib_id"],
            "frame": "bed, mm", **survey(config, folder, stereo, square_mm), "validated": False}
    digest = hashlib.sha256(json.dumps(body, sort_keys=True).encode("utf-8")).hexdigest()
    survey_id = f"{args.scan}_{digest[:6]}"
    path = (args.calib_dir or REPO_ROOT / "calib") / f"marker_survey_{survey_id}.json"
    path.write_text(json.dumps({"survey_id": survey_id, **body}, indent=2) + "\n", encoding="utf-8", newline="\n")
    if args.confirm:
        config["bed_markers"]["survey_id"] = survey_id
        save_config(args.config, config)
    flagged = [m for m, v in body["markers"].items() if v["ruler_flag"]]
    return EXIT_OK, {
        "survey_id": survey_id, "file": path.as_posix(), "activated": bool(args.confirm),
        "marker_mm": body["marker_mm"], "reproj_rms_px": body["reproj_rms_px"], "positions": body["positions"],
        "max_sigma_mm": max(v["sigma_mm"] or 0 for v in body["markers"].values()),
        "ruler_flags": flagged,
        "next": "check the flags; with the owner's yes run again with --confirm (sets bed_markers.survey_id)",
    }


def main(argv: list[str] | None = None) -> int:
    parser = common.parser(TOOL, "Survey the bed marker strips from a dedicated scan.")
    parser.prog = "python -m calib.survey_markers"
    parser.add_argument("--square-mm", type=float, help="measured ChArUco square size (scale)")
    parser.add_argument("--confirm", action="store_true", help="the owner approved: set bed_markers.survey_id")
    return run_cli(TOOL, parser, run, argv)


if __name__ == "__main__":
    raise SystemExit(main())
