"""Refine all camera poses of one scan together (D28). Runs on the PC.

Input: `<scan>/poses.json` from `scan.poses` (starting poses: marker PnP or rail model), the scan
images, the active stereo calibration, the marker positions (`calib.bed_markers.settings`).
Method (`calib.bundle`): one rig pose per bridge position (cam02 follows from the stereo
calibration), the marker centres held near their surveyed positions with their uncertainty
as weights (ruler or printed positions: `scan.bundle_adjust.ruler_sigma_mm`), Huber loss on the
marker corner reprojection, intrinsics fixed. Natural features between overlapping shots are
not used (`use_features` must stay false: matching and the plant mask are not built yet).
A position where neither camera sees `bed_markers.min_visible_for_pose` markers is flagged and
left out (its pose stays as `scan.poses` gave it); it is never used silently.
Height zero (D29): the plane z = 0 is fitted to the refined marker
centres of this scan (`marker_plane`); heights are measured from it.
Output: `<scan>/poses.json` rewritten (the input kept as `poses_initial.json`), `pose_source` =
`ba` for refined images, per image `reproj_px`, `markers_seen`; summary with the median and max
marker reprojection error and how far each pose moved from its rail-model start. A median above
`scan.alert_px` writes a `scan_alert` event (calib.status shows it; suggests a rail check).

Use: python -m scan.bundle_adjust --config config/config.json --scan <id>
"""

import json
import shutil

import numpy as np

from calib import bed_markers as markers_mod
from calib import board as board_mod
from calib import bundle
from calib import lock as lock_mod
from calib import session as session_mod
from calib.common import (
    EXIT_BAD_CONFIG,
    EXIT_OK,
    ToolError,
    active_stereo,
    load,
    run_cli,
)
from calib.rail_model import angle_deg
from scan import common

TOOL = "bundle_adjust"
INITIAL_FILE = "poses_initial.json"


def fit_plane(points: np.ndarray) -> dict:
    """Least-squares plane through points; normal pointing up (+z). height = normal . p + d."""
    centre = points.mean(axis=0)
    normal = np.linalg.svd(points - centre)[2][-1]
    if normal[2] < 0:
        normal = -normal
    return {"normal": normal.tolist(), "d": float(-normal @ centre),
            "rms_mm": float(np.sqrt(np.mean(((points - centre) @ normal) ** 2)))}


def height_above(plane: dict, points: np.ndarray) -> np.ndarray:
    return np.asarray(points, float) @ np.asarray(plane["normal"], float) + plane["d"]


def adjust(config: dict, poses: dict, folder, stereo: dict, markers: dict) -> dict:
    ba_cfg = config["scan"]["bundle_adjust"]
    if ba_cfg["use_features"]:
        raise ToolError(EXIT_BAD_CONFIG, "scan.bundle_adjust.use_features: natural features are not built "
                                         "yet (needs matching and the plant mask); set it to false")
    first = min(stereo["cameras"])
    by_position: dict[int, list[dict]] = {}
    for image in poses["images"]:
        by_position.setdefault(image["pos_idx"], []).append(image)

    observations, rig_init, flagged, seen = [], {}, [], {}
    for pos, images in sorted(by_position.items()):
        detections = {}
        for image in images:
            detections[image["cam_id"]] = markers_mod.detect(board_mod.read_image(folder / image["file"]), markers)
            seen[(pos, image["cam_id"])] = len(detections[image["cam_id"]])
        enough = any(len(f) >= markers["min_visible_for_pose"] for f in detections.values())
        start = next((i for i in images if i["R"] is not None), None)
        if not enough or start is None:
            flagged.append(pos)
            continue
        rotation, translation = np.asarray(start["R"], float), np.asarray(start["t_mm"], float)
        if start["cam_id"] != first:  # back to the rig (cam01)
            stereo_r = np.asarray(stereo["stereo"]["R"], float)
            stereo_t = np.asarray(stereo["stereo"]["T_cm"], float) * 10
            rotation, translation = stereo_r.T @ rotation, stereo_r.T @ (translation - stereo_t)
        rig_init[pos] = (rotation, translation)
        for cam, found in detections.items():
            observations += [bundle.Observation(pos, cam, "marker", m, c) for m, c in found.items()]
    if not rig_init:
        raise ToolError(EXIT_BAD_CONFIG, "no position sees enough markers for the bundle adjustment",
                        flagged_positions=flagged)

    sigma = markers["sigma_mm"] or {}
    prior = {int(m): (xyz, sigma.get(m) or ba_cfg["ruler_sigma_mm"]) for m, xyz in markers["positions_mm"].items()}
    problem = bundle.Problem(stereo, observations, rig_init,
                             {int(m): np.asarray(v, float) for m, v in markers["positions_mm"].items()},
                             float(markers["marker_mm"]), marker_prior=prior, huber_px=ba_cfg["huber_px"])
    result = bundle.solve(problem, ba_cfg["max_iterations"])
    per_obs = bundle.per_observation_rms(problem, result)
    per_image: dict[tuple, list[float]] = {}
    for obs, rms in zip(problem.observations, per_obs):
        per_image.setdefault((obs.pos, obs.cam), []).append(rms)

    moved = {}
    for image in poses["images"]:
        pos, cam = image["pos_idx"], image["cam_id"]
        image["markers_seen"] = seen.get((pos, cam), image.get("markers_seen", 0))
        if pos not in result["rigs"]:
            image["ba_excluded"] = True
            continue
        rotation, translation = bundle.camera_pose(stereo, cam, *result["rigs"][pos])
        errors = per_image.get((pos, cam))
        image.update(pose_source="ba", R=rotation.tolist(), t_mm=translation.tolist(),
                     centre_mm=(-rotation.T @ translation).tolist(), ba_excluded=False,
                     reproj_px=None if not errors else round(float(np.sqrt(np.mean(np.square(errors)))), 3))
        if image.get("rail_start") and cam == first:
            start_r = np.asarray(image["rail_start"]["R"], float)
            start_centre = -start_r.T @ np.asarray(image["rail_start"]["t_mm"], float)
            moved[pos] = {"cmd_x_mm": image["cmd_x_mm"],
                          "shift_mm": round(float(np.linalg.norm(-rotation.T @ translation - start_centre)), 3),
                          "turn_deg": round(angle_deg(start_r, rotation), 4)}
    centres = np.array([result["markers"][int(m)] for m in markers["positions_mm"]])
    plane = fit_plane(centres)
    corner_errors = result["reproj_corner_px"]
    return {"marker_plane": plane, "flagged_positions": flagged, "moved_from_rail": moved,
            "marker_reproj_median_px": round(float(np.median(corner_errors)), 4),
            "marker_reproj_max_px": round(float(np.max(corner_errors)), 4),
            "markers_refined_mm": {str(m): [round(float(v), 3) for v in result["markers"][int(m)]]
                                   for m in markers["positions_mm"]}}


def run(args) -> tuple[int, dict]:
    config = load(args.config)
    folder = common.scan_dir(config, args, needs=common.POSES_FILE)
    stereo = active_stereo(config, args.calib_dir)
    markers = markers_mod.settings(config, calib_dir=args.calib_dir)
    initial = folder / INITIAL_FILE
    if not initial.exists():
        shutil.copyfile(folder / common.POSES_FILE, initial)
    poses = json.loads(initial.read_text(encoding="utf-8"))
    summary = adjust(config, poses, folder, stereo, markers)
    poses["bundle_adjust"] = {**summary, "marker_source": markers["source"],
                              "settings": config["scan"]["bundle_adjust"], "validated": False}
    path = folder / common.POSES_FILE
    path.write_text(json.dumps(poses, indent=2) + "\n", encoding="utf-8", newline="\n")
    alert = summary["marker_reproj_median_px"] > config["scan"]["alert_px"]
    if alert:
        lock_mod.add_event("scan_alert", session_mod.now(), args.calib_dir, scan_id=args.scan,
                           median_px=summary["marker_reproj_median_px"], limit_px=config["scan"]["alert_px"])
    return EXIT_OK, {
        "scan_id": args.scan,
        "stereo_calib_id": stereo["calib_id"],
        "rail_calib_id": poses.get("rail_calib_id"),
        "marker_source": markers["source"],
        **{k: v for k, v in summary.items() if k != "markers_refined_mm"},
        "alert": alert,
        **({"advice": "median marker error above scan.alert_px: run a short rail check"} if alert else {}),
        "poses_file": path.as_posix(),
    }


def main(argv: list[str] | None = None) -> int:
    return run_cli(TOOL, common.parser(TOOL, "Refine the camera poses of one scan together."), run, argv)


if __name__ == "__main__":
    raise SystemExit(main())
