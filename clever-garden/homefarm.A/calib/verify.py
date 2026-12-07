"""Check a solved stereo session on its held-out pairs and write a picture to look at.

Input: `<session>/result.json` from `calib.solve --mode stereo`.
Output: JSON `epipolar_mean_px`, `epipolar_max_px`, `gate`, `preview_file`.
The preview shows one held-out pair rectified, side by side, with evenly spaced lines: the same
board corner must sit on the same line in both halves (lines run across both halves; for a
vertical camera pair the halves are stacked and the lines are vertical).
Exit code 1 when the mean epipolar error is above `gates.stereo.max_epipolar_px`.
A rail result is checked by leaving each position out of the fit in turn (calib.rail_solve.verify);
that check reports numbers only, it has no gate.
An `intrinsics` session (about 5 board views per camera, taken after mounting the cameras on
the bridge) checks the ACTIVE intrinsics calibration (`calibration.intrinsics_current_id`): each
view's pose by PnP with the stored K and distortion, reprojection RMS per camera; and the focal
length re-estimated from the check views (all else fixed). RMS above
`gates.intrinsics.verify_factor` x the calibration's held-out RMS, or a focal length more than
`gates.intrinsics.verify_focal_rel` off -> the intrinsics are marked stale (event log) and exit
code 1: mounting may have moved the focus; redo the intrinsics.

Use: python -m calib.verify --config config/config.json --session <id>
"""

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
from calib.solve import common_points, detect_views, epipolar_errors, gate, read_result

TOOL = "verify"
PREVIEW_FILE = "rectified_preview.jpg"
LINE_COLOUR = (0, 255, 0)


def rectified_preview(result: dict, images: list[np.ndarray], lines: int) -> np.ndarray:
    size = tuple(result["image_size"])
    rect = result["stereo"]["rectification"]
    halves = []
    for name, image, r_key, p_key in zip(sorted(result["cameras"]), images, ("R1", "R2"), ("P1", "P2")):
        cam = result["cameras"][name]
        map_x, map_y = cv2.initUndistortRectifyMap(
            np.asarray(cam["K"]), np.asarray(cam["dist"]), np.asarray(rect[r_key]),
            np.asarray(rect[p_key]), size, cv2.CV_32FC1)
        halves.append(cv2.remap(image, map_x, map_y, cv2.INTER_LINEAR))
    vertical = rect["axis"] == "vertical"
    preview = np.vstack(halves) if vertical else np.hstack(halves)
    height, width = preview.shape[:2]
    for k in range(1, lines + 1):
        if vertical:
            x = round(k * width / (lines + 1))
            cv2.line(preview, (x, 0), (x, height - 1), LINE_COLOUR, 1)
        else:
            y = round(k * height / (lines + 1))
            cv2.line(preview, (0, y), (width - 1, y), LINE_COLOUR, 1)
    return preview


FOCAL_ONLY = (cv2.CALIB_USE_INTRINSIC_GUESS | cv2.CALIB_FIX_PRINCIPAL_POINT | cv2.CALIB_FIX_ASPECT_RATIO
              | cv2.CALIB_FIX_TANGENT_DIST | cv2.CALIB_FIX_K1 | cv2.CALIB_FIX_K2 | cv2.CALIB_FIX_K3
              | cv2.CALIB_FIX_K4 | cv2.CALIB_FIX_K5 | cv2.CALIB_FIX_K6)


def refit_focal(objects: list, images: list, size: tuple, matrix: np.ndarray, dist: np.ndarray) -> float | None:
    """Focal length (px) re-estimated from the given views; principal point, aspect and distortion fixed."""
    if len(objects) < 2:
        return None
    flags = FOCAL_ONLY | (cv2.CALIB_RATIONAL_MODEL if dist.size > 5 else 0)
    try:
        _, refit, _, _, _ = cv2.calibrateCamera(objects, images, size, matrix.copy(), dist.copy(), flags=flags)
    except cv2.error:
        return None
    return float(refit[0, 0])


def verify_intrinsics(config: dict, session: dict, folder, calib_dir) -> tuple[int, dict]:
    calibration = config["calibration"]
    active = read_calib(calib_dir, calibration.get("intrinsics_current_id"), "intrinsics",
                        "calibration.intrinsics_current_id")
    board = board_mod.build_board(session["board"], active["board"]["square_mm_measured"])
    size = tuple(active["image_size"])
    limits = calibration["gates"]["intrinsics"]
    factor = limits["verify_factor"]
    corners_3d = board.getChessboardCorners()
    cameras, failed = {}, []
    for cam in session_mod.cameras(config):
        views = session_mod.accepted_views(session, cam)
        if not views:
            continue
        entry = active["cameras"][cam]
        matrix, dist = np.asarray(entry["K"], float), np.asarray(entry["dist"], float)
        squared, objects, images = [], [], []
        for found in detect_views(folder, board, views, cam, size).values():
            obj = corners_3d[found.ids]
            objects.append(obj)
            images.append(found.corners.astype(np.float32))
            ok, rvec, tvec = cv2.solvePnP(obj, found.corners.astype(np.float64), matrix, dist)
            if ok:
                projected = cv2.projectPoints(obj, rvec, tvec, matrix, dist)[0].reshape(-1, 2)
                squared += np.sum((projected - found.corners) ** 2, axis=1).tolist()
        rms = float(np.sqrt(np.mean(squared))) if squared else None
        reference = entry.get("rms_heldout_px") or entry["rms_px"]
        check = gate(round(factor * reference, 4), None if rms is None else round(rms, 4), at_least=False)
        # The view poses absorb a small focal change (the RMS check alone missed +2 % in the
        # synthetic test), so the focal length is also re-estimated from these views, all else fixed.
        focal = refit_focal(objects, images, size, matrix, dist)
        focal_rel = None if focal is None else focal / matrix[0, 0] - 1
        focal_check = gate(limits["verify_focal_rel"], None if focal_rel is None else round(abs(focal_rel), 5),
                           at_least=False)
        passed = check["pass"] and focal_check["pass"]
        event = "intrinsics_verified" if passed else "intrinsics_verify_failed"
        lock_mod.add_event(event, session_mod.now(), calib_dir, cam=cam, calib_id=active["calib_id"],
                           rms_px=check["value"], limit_px=check["limit"], focal_rel=focal_check["value"])
        if not passed:
            failed.append(cam)
        cameras[cam] = {"views": len(views), "rms_px": check["value"], "reference_heldout_px": reference,
                        "factor": factor, "gate": check,
                        "focal_px_refit": None if focal is None else round(focal, 2),
                        "focal_px_stored": round(float(matrix[0, 0]), 2), "focal_gate": focal_check}
    if not cameras:
        raise ToolError(EXIT_BAD_CONFIG, "no accepted board views in this session to verify with")
    session_mod.log(folder, TOOL, f"intrinsics {active['calib_id']} checked after mounting: {cameras}")
    return (EXIT_GATE_FAILED if failed else EXIT_OK), {
        "calib_id": active["calib_id"],
        "mode": "intrinsics",
        "cameras": cameras,
        "stale": failed,
        "advice": ("mounting may have moved the focus: redo the intrinsics for " + ", ".join(failed))
                  if failed else "the intrinsics still hold after mounting",
        "gates_validated": calibration["gates"]["_validated"],
    }


def run(args) -> tuple[int, dict]:
    config = load(args.config)
    calibration = config["calibration"]
    folder = session_mod.session_dir(config, args.session)
    session = session_mod.read_session(folder)
    if session["mode"] == "intrinsics":
        return verify_intrinsics(config, session, folder, args.calib_dir)
    result = read_result(folder)
    if result is not None and result["mode"] == "rail":
        from calib import rail_solve

        return rail_solve.verify(folder, result)
    if result is None or result["mode"] != "stereo":
        raise ToolError(EXIT_BAD_CONFIG, "no stereo result in this session; run calib.solve --mode stereo")
    held = result["stereo"]["pairs_held_out"]
    if not held:
        raise ToolError(EXIT_GATE_FAILED, "no held-out pairs to verify with")

    board = board_mod.build_board(session["board"], result["board"]["square_mm_measured"])
    size = tuple(result["image_size"])
    views = [c for c in session["captures"] if c["index"] in held]
    cam_1, cam_2 = sorted(result["cameras"])
    found = {cam: detect_views(folder, board, views, cam, size) for cam in (cam_1, cam_2)}
    errors = np.concatenate([
        epipolar_errors(result["stereo"], result["cameras"],
                        *common_points(board, found[cam_1][i], found[cam_2][i])[1:])
        for i in held
    ])
    mean, worst = round(float(errors.mean()), 4), round(float(errors.max()), 4)

    images = [board_mod.read_image(folder / views[0]["images"][cam]["file"]) for cam in (cam_1, cam_2)]
    preview_path = folder / PREVIEW_FILE
    board_mod.write_image(preview_path, rectified_preview(result, images, calibration["preview_lines"]))

    check = gate(calibration["gates"]["stereo"]["max_epipolar_px"], mean, at_least=False)
    session_mod.log(folder, TOOL, f"held-out pairs {held}: epipolar mean {mean} px, max {worst} px, "
                                  f"gate {check}")
    return (EXIT_OK if check["pass"] else EXIT_GATE_FAILED), {
        "calib_id": result["calib_id"],
        "pairs_checked": held,
        "epipolar_mean_px": mean,
        "epipolar_max_px": worst,
        "gate": check,
        "gates_validated": calibration["gates"]["_validated"],
        "preview_file": preview_path.as_posix(),
        "look_for": "the same board corner sits on the same line in both halves",
    }


def main(argv: list[str] | None = None) -> int:
    parser = make_parser(TOOL, "Verify a stereo or rail result, or the active intrinsics after mounting.",
                         session="required")
    parser.add_argument("--calib-dir", type=Path, help="default: calib/ in the repository")
    return run_cli(TOOL, parser, run, argv)


if __name__ == "__main__":
    raise SystemExit(main())
