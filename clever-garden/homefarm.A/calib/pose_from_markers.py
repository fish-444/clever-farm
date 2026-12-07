"""Camera pose in the bed frame from the bed markers seen in one image.

`pose_from_markers(image, cam_id, calib, bed_markers)` detects the markers and solves the pose
(PnP on the marker corners, all in the plane z = 0).
Input: image; `cam_id`; `calib` = any result with `cameras.<cam>.K`, `dist`; `bed_markers` = `calib.bed_markers.settings`
(default: `calib["bed_markers"]`, as stored in a rail result).
Output: `MarkerPose`, or None when fewer than `min_visible_for_pose` markers are visible.
Pose convention: X_cam = rotation @ X_bed + translation, mm; `centre_mm` = camera centre in
the bed frame. `reproj_px` = RMS reprojection error of the marker corners.

Use: python -m calib.pose_from_markers --config config/config.json --image <file> --cam cam01
Exit code 1 when too few markers are visible.
"""

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from calib import bed_markers as markers_mod
from calib import board as board_mod
from calib.common import (
    EXIT_BAD_CONFIG,
    EXIT_GATE_FAILED,
    EXIT_OK,
    ToolError,
    active_stereo,
    load,
    make_parser,
    run_cli,
)

TOOL = "pose_from_markers"


@dataclass
class MarkerPose:
    rotation: np.ndarray  # (3, 3) bed -> camera
    translation: np.ndarray  # (3,) mm
    centre_mm: np.ndarray  # (3,) camera centre in the bed frame
    markers_used: int
    marker_ids: list[int]
    reproj_px: float


def pose_from_markers(image: np.ndarray, cam_id: str, calib: dict,
                      bed_markers: dict | None = None) -> MarkerPose | None:
    markers = bed_markers if bed_markers is not None else calib["bed_markers"]
    return solve_marker_pnp(markers_mod.detect(image, markers), cam_id, calib, markers)


def solve_marker_pnp(found: dict, cam_id: str, calib: dict, markers: dict) -> MarkerPose | None:
    """PnP on already detected markers ({id: (4, 2) corners}); one camera only.

    Each camera sees one strip, markers nearly in a row: tilt about the strip and position
    across it trade off, so a single-camera pose is weak across the strip. `calib.bundle.rig_pose`
    combines both cameras (both strips) for the rig.
    """
    if len(found) < markers["min_visible_for_pose"]:
        return None
    ids = sorted(found)
    object_points = np.concatenate([markers_mod.object_corners(markers, i) for i in ids])
    image_points = np.concatenate([found[i] for i in ids])
    matrix = np.asarray(calib["cameras"][cam_id]["K"], float)
    dist = np.asarray(calib["cameras"][cam_id]["dist"], float)

    def error(rvec: np.ndarray, tvec: np.ndarray) -> float:
        projected = cv2.projectPoints(object_points, rvec, tvec, matrix, dist)[0].reshape(-1, 2)
        return float(np.sqrt(np.mean(np.sum((projected - image_points) ** 2, axis=1))))

    try:
        flat = np.ptp(object_points[:, 2]) < 1e-9  # IPPE needs coplanar points; strips may differ in z
        count, rvecs, tvecs, _ = cv2.solvePnPGeneric(
            object_points, image_points, matrix, dist,
            flags=cv2.SOLVEPNP_IPPE if flat else cv2.SOLVEPNP_SQPNP)
    except cv2.error:
        return None
    best = None
    for rvec, tvec in zip(rvecs[:count], tvecs[:count]):
        rvec, tvec = cv2.solvePnPRefineLM(object_points, image_points, matrix, dist, rvec, tvec)
        rotation = cv2.Rodrigues(rvec)[0]
        centre = (-rotation.T @ tvec).ravel()
        if centre[2] <= 0:  # the camera is above the bed, never below it
            continue
        candidate = MarkerPose(rotation, tvec.ravel(), centre, len(ids), ids, error(rvec, tvec))
        if best is None or candidate.reproj_px < best.reproj_px:
            best = candidate
    return best


def run(args) -> tuple[int, dict]:
    config = load(args.config)
    markers = markers_mod.settings(config, calib_dir=args.calib_dir)
    calib = active_stereo(config, args.calib_dir)
    if args.cam not in calib["cameras"]:
        raise ToolError(EXIT_BAD_CONFIG, f"--cam must be one of {sorted(calib['cameras'])}")
    pose = pose_from_markers(board_mod.read_image(args.image), args.cam, calib, markers)
    if pose is None:
        raise ToolError(EXIT_GATE_FAILED, f"fewer than {markers['min_visible_for_pose']} bed "
                                          f"markers visible", image=Path(args.image).as_posix())
    return EXIT_OK, {
        "image": Path(args.image).as_posix(),
        "cam": args.cam,
        "calib_id": calib["calib_id"],
        "markers_used": pose.markers_used,
        "marker_ids": pose.marker_ids,
        "reproj_px": round(pose.reproj_px, 3),
        "centre_mm": [round(v, 2) for v in pose.centre_mm.tolist()],
        "frame": "bed",
        "validated": config["bed_markers"]["_validated"],
    }


def main(argv: list[str] | None = None) -> int:
    parser = make_parser(TOOL, "Camera pose in the bed frame from the bed markers in one image.")
    parser.add_argument("--image", type=Path, required=True)
    parser.add_argument("--cam", required=True)
    parser.add_argument("--calib-dir", type=Path, help="default: calib/ in the repository")
    return run_cli(TOOL, parser, run, argv)


if __name__ == "__main__":
    raise SystemExit(main())
