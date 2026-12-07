"""Work out a starting camera pose for every image of a scan. Runs on the PC.

For each image (D28, per-shot pose): the start is the rail model at the
commanded x combined with the camera's place on the bridge (stereo calibration); it is then
replaced by the marker pose (`pose_source` = `pnp`): one rig pose per position fitted to the
markers both cameras see, started from the rail model (each camera sees one strip; one strip
alone is weak across the strip). When neither camera sees `bed_markers.min_visible_for_pose`
markers the rail-model pose is kept (`rail_model`); without a rail calibration it is `none`.
An image whose own camera sees too few markers is flagged `few_markers`.
`scan.bundle_adjust` refines these poses together afterwards.
Occlusion by plants: every image records how many strip markers it saw; the summary gives the
share of images below `min_visible_for_pose` and the x range where that happened.
Input: `<scan>/manifest.csv` and the images; the active stereo calibration; the active rail
calibration (optional); the bed marker positions.
Output: `<scan>/poses.json` and `<scan>/manifest_poses.csv` (the manifest with `pose_source`
and `pose_reproj_px` filled). `manifest.csv` itself is left as the Pi wrote it.
Pose convention: X_cam = R @ X_bed + t, mm, bed frame (`docs/frames.md`).

Use: python -m scan.poses --config config/config.json --scan <id>
"""

import json

import numpy as np

from calib import bed_markers as markers_mod
from calib import board as board_mod
from calib import rail_model
from calib.bundle import camera_pose, rig_pose
from calib.common import EXIT_OK, ToolError, active_rail, active_stereo, load, run_cli
from scan import common

TOOL = "poses"


def occlusion_summary(images: list[dict], minimum: int) -> dict:
    """Share of images with fewer than `minimum` markers, and the commanded x where it happened."""
    low = [img for img in images if img["markers_seen"] < minimum]
    xs = sorted(img["cmd_x_mm"] for img in low)
    return {
        "min_visible_for_pose": minimum,
        "images": len(images),
        "below_min": len(low),
        "share_below_min": round(len(low) / len(images), 3) if images else None,
        "x_range_below_min_mm": [xs[0], xs[-1]] if xs else None,
        "markers_seen_per_image": {f"{img['cam_id']}:{img['pos_idx']}": img["markers_seen"] for img in images},
    }


def run(args) -> tuple[int, dict]:
    config = load(args.config)
    folder = common.scan_dir(config, args, needs=common.MANIFEST_FILE)
    manifest = common.read_csv(folder / common.MANIFEST_FILE)
    stereo = active_stereo(config, args.calib_dir)
    rail, rail_missing = None, None
    try:
        rail = active_rail(config, args.calib_dir, stereo)
    except ToolError as exc:
        rail_missing = str(exc)
    markers = markers_mod.settings(config, calib_dir=args.calib_dir)

    by_position: dict[int, list[dict]] = {}
    for row in manifest:
        by_position.setdefault(int(row["pos_idx"]), []).append(row)
    images, counts = [], {"pnp": 0, "rail_model": 0, "none": 0}
    for pos_idx, rows in by_position.items():
        x_mm = float(rows[0]["cmd_x_mm"])
        detections = {row["cam_id"]: markers_mod.detect(board_mod.read_image(folder / row["file"]), markers)
                      for row in rows}
        start = None
        if rail is not None:
            centre, rig_rotation = rail_model.predict(rail, x_mm)
            start = (rig_rotation, -rig_rotation @ centre)
        joint = rig_pose(stereo, detections, markers, init=start)
        for row in rows:
            cam = row["cam_id"]
            seen = len(detections[cam])
            reproj = None
            if joint is not None:
                source, reproj = "pnp", joint["reproj_px"]
                rotation, translation = camera_pose(stereo, cam, joint["rotation"], joint["translation"])
            elif start is not None:
                source = "rail_model"
                rotation, translation = camera_pose(stereo, cam, *start)
            else:
                source, rotation, translation = "none", None, None
            counts[source] += 1
            row["pose_source"] = source
            row["pose_reproj_px"] = None if reproj is None else round(reproj, 3)
            rail_cam = None if start is None else camera_pose(stereo, cam, *start)
            images.append({
                "file": row["file"], "cam_id": cam, "pos_idx": pos_idx, "cmd_x_mm": x_mm,
                "pose_source": source, "pose_reproj_px": row["pose_reproj_px"],
                "R": None if rotation is None else np.asarray(rotation).tolist(),
                "t_mm": None if translation is None else np.asarray(translation).tolist(),
                "centre_mm": None if rotation is None else (-rotation.T @ translation).tolist(),
                "markers_seen": seen,
                "few_markers": seen < markers["min_visible_for_pose"],
                "rail_start": None if rail_cam is None else {"R": rail_cam[0].tolist(), "t_mm": rail_cam[1].tolist()},
            })
    occlusion = occlusion_summary(images, markers["min_visible_for_pose"])
    poses = {
        "scan_id": args.scan,
        "frame": "bed",
        "units": "mm",
        "convention": "X_cam = R @ X_bed + t; camera x right, y down, z forward (OpenCV)",
        "stereo_calib_id": stereo["calib_id"],
        "rail_calib_id": rail["calib_id"] if rail else None,
        "marker_source": markers["source"],
        "image_size": stereo["image_size"],
        "cameras": {cam: {"K": entry["K"], "dist": entry["dist"]} for cam, entry in stereo["cameras"].items()},
        "occlusion": occlusion,
        "images": images,
    }
    path = folder / common.POSES_FILE
    path.write_text(json.dumps(poses, indent=2) + "\n", encoding="utf-8", newline="\n")
    common.write_csv(folder / common.MANIFEST_POSES_FILE, common.MANIFEST_COLUMNS, manifest)
    return EXIT_OK, {
        "scan_id": args.scan,
        "images": len(images),
        "pose_source": counts,
        "few_markers": [f"{i['cam_id']}:{i['pos_idx']}" for i in images if i["few_markers"]],
        "occlusion": {k: v for k, v in occlusion.items() if k != "markers_seen_per_image"},
        "stereo_calib_id": stereo["calib_id"],
        "rail_calib_id": poses["rail_calib_id"],
        **({"rail_model_not_used": rail_missing} if rail_missing else {}),
        "poses_file": path.as_posix(),
        "manifest_poses_file": (folder / common.MANIFEST_POSES_FILE).as_posix(),
        "next": "scan.bundle_adjust",
    }


def main(argv: list[str] | None = None) -> int:
    return run_cli(TOOL, common.parser(TOOL, "Starting camera pose of every image of a scan."), run, argv)


if __name__ == "__main__":
    raise SystemExit(main())
