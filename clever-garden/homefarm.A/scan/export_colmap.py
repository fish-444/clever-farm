"""Write a scan with known poses as COLMAP text files. Runs on the PC.

Input: `<scan>/poses.json` from `scan.poses`.
Output: `<scan>/colmap/cameras.txt`, `images.txt` and an empty `points3D.txt`.
  cameras.txt: one camera per `cam_id`; model `OPENCV` (fx fy cx cy k1 k2 p1 p2), or
    `FULL_OPENCV` when the calibration has a k3 term, so nothing is dropped.
  images.txt: `IMAGE_ID QW QX QY QZ TX TY TZ CAMERA_ID NAME` and an empty second line per
    image; NAME is the path below `<scan>/images/`.
The poses are in **mm in the bed frame** (COLMAP's world-to-camera convention is the same as
ours). Images without a pose are left out and counted in `skipped_no_pose`.
No reconstruction is done here.

Use: python -m scan.export_colmap --config config/config.json --scan <id>
"""

import json

import numpy as np

from calib.common import EXIT_OK, load, run_cli
from scan import common

TOOL = "export_colmap"
IMAGES_PREFIX = "images/"


def quaternion(rotation: np.ndarray) -> list[float]:
    """Rotation matrix -> unit quaternion (w, x, y, z), w >= 0."""
    m = np.asarray(rotation, float)
    candidates = np.array([
        [1 + m[0, 0] + m[1, 1] + m[2, 2], m[2, 1] - m[1, 2], m[0, 2] - m[2, 0], m[1, 0] - m[0, 1]],
        [m[2, 1] - m[1, 2], 1 + m[0, 0] - m[1, 1] - m[2, 2], m[0, 1] + m[1, 0], m[0, 2] + m[2, 0]],
        [m[0, 2] - m[2, 0], m[0, 1] + m[1, 0], 1 - m[0, 0] + m[1, 1] - m[2, 2], m[1, 2] + m[2, 1]],
        [m[1, 0] - m[0, 1], m[0, 2] + m[2, 0], m[1, 2] + m[2, 1], 1 - m[0, 0] - m[1, 1] + m[2, 2]],
    ])
    q = candidates[int(np.argmax(np.diag(candidates)))]
    q = q / np.linalg.norm(q)
    return (q if q[0] >= 0 else -q).tolist()


def camera_line(camera_id: int, entry: dict, size: list[int]) -> str:
    matrix, dist = np.asarray(entry["K"], float), list(entry["dist"]) + [0.0] * 8
    values = [matrix[0, 0], matrix[1, 1], matrix[0, 2], matrix[1, 2], *dist[:4]]
    model = "OPENCV"
    if any(dist[4:8]):
        model = "FULL_OPENCV"  # k1 k2 p1 p2 k3 k4 k5 k6
        values += dist[4:8]
    return f"{camera_id} {model} {size[0]} {size[1]} " + " ".join(f"{v:.10g}" for v in values)


def run(args) -> tuple[int, dict]:
    config = load(args.config)
    folder = common.scan_dir(config, args, needs=common.POSES_FILE)
    poses = json.loads((folder / common.POSES_FILE).read_text(encoding="utf-8"))
    camera_ids = {cam: number for number, cam in enumerate(sorted(poses["cameras"]), start=1)}
    camera_lines = ["# Camera list with one line of data per camera:",
                    "#   CAMERA_ID, MODEL, WIDTH, HEIGHT, PARAMS[]",
                    f"# Number of cameras: {len(camera_ids)}"]
    camera_lines += [camera_line(camera_ids[cam], poses["cameras"][cam], poses["image_size"])
                     for cam in sorted(camera_ids)]
    posed = [image for image in poses["images"] if image["R"] is not None]
    image_lines = ["# Image list with two lines of data per image:",
                   "#   IMAGE_ID, QW, QX, QY, QZ, TX, TY, TZ, CAMERA_ID, NAME",
                   "#   POINTS2D[] as (X, Y, POINT3D_ID)",
                   f"# Number of images: {len(posed)}, poses in mm in the bed frame"]
    for number, image in enumerate(posed, start=1):
        values = [*quaternion(image["R"]), *image["t_mm"]]
        name = image["file"].removeprefix(IMAGES_PREFIX)
        image_lines += [f"{number} " + " ".join(f"{v:.10g}" for v in values)
                        + f" {camera_ids[image['cam_id']]} {name}", ""]
    out = folder / "colmap"
    out.mkdir(exist_ok=True)
    files = {"cameras.txt": camera_lines, "images.txt": image_lines,
             "points3D.txt": ["# 3D point list: empty (poses are known, no reconstruction yet)"]}
    for name, lines in files.items():
        (out / name).write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return EXIT_OK, {
        "scan_id": args.scan,
        "images": len(posed),
        "skipped_no_pose": len(poses["images"]) - len(posed),
        "cameras": len(camera_ids),
        "units": "mm, bed frame",
        "image_root": (folder / IMAGES_PREFIX).as_posix(),
        "files": [(out / name).as_posix() for name in files],
    }


def main(argv: list[str] | None = None) -> int:
    return run_cli(TOOL, common.parser(TOOL, "Export a scan as COLMAP text files."), run, argv)


if __name__ == "__main__":
    raise SystemExit(main())
