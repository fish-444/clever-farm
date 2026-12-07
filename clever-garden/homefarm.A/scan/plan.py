"""Plan a scan: bridge positions along the rail (x) that cover the bed.

Input: the active stereo calibration (intrinsics, where cam02 sits on the bridge), the active
rail calibration (where the rig is for a commanded x, and its height), config `scan`
(`overlap_target`, `bed_mm`, `plane_z_mm`) and `motion` (travel).
Method: the footprint of one image on the plane z = `plane_z_mm` is taken at the lowest rig
height the rail calibration measured, for the smaller of the two cameras, through the middle
of each image edge (the inscribed rectangle under lens distortion). Positions along x are
spaced so that each camera's neighbouring footprints overlap by at least `overlap_target`
and every camera covers 0..bed x where the travel allows. There is no y axis (D18): the y
coverage comes from the two cameras together and is only reported (`y_coverage`,
`y_uncovered_mm`). No hard-coded baseline direction: the camera offsets come from the stereo
calibration.
Output: `<scan root>/<scan_id>/plan.csv` (`scan_id, pos_idx, cmd_x_mm, bed_x_mm, bed_y_mm`;
bed = planned cam01 centre); JSON `footprint_mm`, `step_max_mm`, `overlap`, `uncovered_mm`.
On failure: travel null, or no active stereo / rail calibration -> exit code 4 naming the
key. `overlap_target` is a starting value, not validated.

Use: python -m scan.plan --config config/config.json [--scan <id>]
"""

import math
from datetime import datetime

import cv2
import numpy as np

from calib import rail_model
from calib.common import (
    EXIT_BAD_CONFIG,
    EXIT_OK,
    ToolError,
    active_rail,
    active_stereo,
    load,
    require_values,
    run_cli,
)
from pi.hw.motion import TRAVEL_KEYS
from scan import common

TOOL = "plan"


def footprint_mm(camera: dict, size: list[int], height_mm: float) -> tuple[float, float]:
    """Width and height (image x and y) of the ground seen through the image edge middles."""
    width, height = size
    edges = np.array([[0, height / 2], [width - 1, height / 2], [width / 2, 0], [width / 2, height - 1]],
                     np.float64).reshape(-1, 1, 2)
    rays = cv2.undistortPoints(edges, np.asarray(camera["K"], float),
                               np.asarray(camera["dist"], float)).reshape(-1, 2)
    return (float(rays[1, 0] - rays[0, 0]) * height_mm, float(rays[3, 1] - rays[2, 1]) * height_mm)


def bed_footprint(stereo: dict, rail: dict, height: float) -> tuple[float, float]:
    """Footprint (bed x, bed y) of the smaller camera; image axes mapped through the rig rotation."""
    rotation = np.asarray(rail["model"]["rig_rotation"], float)  # rows: image axes in the bed frame
    prints = [footprint_mm(stereo["cameras"][cam], stereo["image_size"], height) for cam in stereo["cameras"]]
    along_image = (min(p[0] for p in prints), min(p[1] for p in prints))
    swapped = abs(rotation[0, 0]) < abs(rotation[0, 1])  # image x runs along bed y
    return along_image[::-1] if swapped else along_image


def camera_offsets(stereo: dict, rail: dict) -> dict[str, np.ndarray]:
    """Camera centres relative to the rig centre (cam01), in the bed frame."""
    rotation = np.asarray(rail["model"]["rig_rotation"], float)
    offsets = {}
    for cam in sorted(stereo["cameras"]):
        cam_rotation, cam_translation = rail_model.camera_from_rig(cam, rotation, np.zeros(3), stereo)
        offsets[cam] = -cam_rotation.T @ cam_translation
    return offsets


def x_targets(bed_x: float, footprint: float, offsets: list[float], step_max: float) -> list[float]:
    """Rig-centre x targets so that every camera's footprint covers 0..bed_x."""
    low = min(footprint / 2 - o for o in offsets)
    high = max(bed_x - footprint / 2 - o for o in offsets)
    if high <= low:  # one footprint is wider than the bed
        return [(low + high) / 2]
    count = math.ceil((high - low) / step_max) + 1
    return [low + (high - low) * k / (count - 1) for k in range(count)]


def y_coverage(bed_y: float, footprint_y: float, centres_y: list[float]) -> tuple[list[list[float]], list[list[float]]]:
    """Covered and uncovered y intervals of 0..bed_y from camera footprints centred at `centres_y`."""
    spans = sorted([max(0.0, c - footprint_y / 2), min(bed_y, c + footprint_y / 2)] for c in centres_y)
    covered = []
    for low, high in spans:
        if high <= low:
            continue
        if covered and low <= covered[-1][1]:
            covered[-1][1] = max(covered[-1][1], high)
        else:
            covered.append([low, high])
    gaps, edge = [], 0.0
    for low, high in covered:
        if low > edge:
            gaps.append([edge, low])
        edge = high
    if edge < bed_y:
        gaps.append([edge, bed_y])
    rounded = [[[round(a, 2), round(b, 2)] for a, b in part] for part in (covered, gaps)]
    return rounded[0], rounded[1]


def make_plan(config: dict, stereo: dict, rail: dict) -> tuple[list[dict], dict]:
    scan_cfg = config["scan"]
    height = rail["summary"]["min_z_mm"] - scan_cfg["plane_z_mm"]
    if height <= 0:
        raise ToolError(EXIT_BAD_CONFIG, "scan.plane_z_mm is at or above the rig height "
                                         f"{rail['summary']['min_z_mm']} mm")
    footprint = bed_footprint(stereo, rail, height)
    offsets = camera_offsets(stereo, rail)
    step_max = footprint[0] * (1 - scan_cfg["overlap_target"])
    targets = x_targets(scan_cfg["bed_mm"][0], footprint[0], [o[0] for o in offsets.values()], step_max)

    rows, clipped = [], False
    travel = config["motion"]["x_travel_mm"]
    for bed_x in targets:
        wanted = rail_model.to_motor(rail, bed_x)
        command = float(np.clip(wanted, 0, travel))
        clipped = clipped or abs(command - wanted) > 1e-6
        if any(abs(command - r["cmd_x_mm"]) < 1e-3 for r in rows):
            continue
        centre, _ = rail_model.predict(rail, command)
        rows.append({"pos_idx": len(rows), "cmd_x_mm": round(command, 3),
                     "bed_x_mm": round(float(centre[0]), 3), "bed_y_mm": round(float(centre[1]), 3)})

    xs = sorted(r["bed_x_mm"] for r in rows)
    gaps = np.diff(xs)
    overlap = round(1 - float(gaps.max()) / footprint[0], 4) if len(gaps) else None
    low = max(xs[0] + o[0] - footprint[0] / 2 for o in offsets.values())
    high = min(xs[-1] + o[0] + footprint[0] / 2 for o in offsets.values())
    centre_y = float(np.mean([r["bed_y_mm"] for r in rows]))
    covered, uncovered = y_coverage(scan_cfg["bed_mm"][1], footprint[1],
                                    [centre_y + o[1] for o in offsets.values()])
    info = {
        "positions": len(rows),
        "height_mm": round(height, 2),
        "footprint_mm": [round(f, 2) for f in footprint],
        "step_max_mm": round(step_max, 2),
        "overlap_target": scan_cfg["overlap_target"],
        "overlap_x": overlap,
        "travel_clipped": clipped,
        "uncovered_mm": {"x_low": round(max(0.0, low), 2),
                         "x_high": round(max(0.0, scan_cfg["bed_mm"][0] - high), 2)},
        "camera_y_mm": {cam: round(centre_y + o[1], 2) for cam, o in offsets.items()},
        "y_coverage": covered,
        "y_uncovered_mm": uncovered,
        "validated": scan_cfg["_validated"],
    }
    return rows, info


def run(args) -> tuple[int, dict]:
    config = load(args.config)
    require_values(config, TRAVEL_KEYS)
    stereo = active_stereo(config, args.calib_dir)
    rail = active_rail(config, args.calib_dir, stereo)
    rows, info = make_plan(config, stereo, rail)
    scan_id = args.scan or f"{datetime.now():%Y%m%d_%H%M}_scan"
    folder = common.scan_root(config, args) / scan_id
    if (folder / common.PLAN_FILE).exists():
        raise ToolError(EXIT_BAD_CONFIG, f"scan already planned: {folder}", scan_id=scan_id)
    folder.mkdir(parents=True, exist_ok=True)
    common.write_csv(folder / common.PLAN_FILE, common.PLAN_COLUMNS,
                     [{"scan_id": scan_id, **row} for row in rows])
    return EXIT_OK, {
        "scan_id": scan_id,
        "plan_file": (folder / common.PLAN_FILE).as_posix(),
        "stereo_calib_id": stereo["calib_id"],
        "rail_calib_id": rail["calib_id"],
        **info,
    }


def main(argv: list[str] | None = None) -> int:
    return run_cli(TOOL, common.parser(TOOL, "Plan a scan along the rail.", scan=False), run, argv)


if __name__ == "__main__":
    raise SystemExit(main())
