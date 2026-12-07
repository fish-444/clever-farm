"""Shared parts of the scan tools: scan folder, CSV files, manifest columns.

Layout of `<scan root>/<scan_id>/` (`scan.root` in config, or `--root`):
  plan.csv            scan.plan        positions to visit
  images/<cam>/<pos_idx>.jpg, manifest.csv   scan.run (never overwritten afterwards)
  poses.json, manifest_poses.csv             scan.poses (scan.bundle_adjust rewrites poses.json)
  loop_log.csv                               scan.loop
  colmap/cameras.txt, images.txt, points3D.txt   scan.export_colmap
"""

import argparse
import csv
from pathlib import Path

from calib.common import EXIT_BAD_CONFIG, ToolError, make_parser

PLAN_FILE, MANIFEST_FILE = "plan.csv", "manifest.csv"
POSES_FILE, MANIFEST_POSES_FILE = "poses.json", "manifest_poses.csv"
PLAN_COLUMNS = ["scan_id", "pos_idx", "cmd_x_mm", "bed_x_mm", "bed_y_mm"]
MANIFEST_COLUMNS = [
    "scan_id", "pos_idx", "cmd_x_mm", "cam_id", "file", "sha256", "timestamp",
    "clock_synced", "exposure", "wb", "temp_c", "rh_pct", "pose_source", "pose_reproj_px",
]


def parser(tool: str, description: str, scan: bool = True) -> argparse.ArgumentParser:
    result = make_parser(tool, description)
    result.prog = f"python -m scan.{tool}"
    result.add_argument("--scan", required=scan, help="scan id")
    result.add_argument("--root", type=Path, help="scan root folder; default: scan.root in config")
    result.add_argument("--calib-dir", type=Path, help="default: calib/ in the repository")
    return result


def scan_root(config: dict, args) -> Path:
    return args.root or Path(config["scan"]["root"])


def scan_dir(config: dict, args, needs: str | None = PLAN_FILE) -> Path:
    folder = scan_root(config, args) / args.scan
    if needs and not (folder / needs).is_file():
        raise ToolError(EXIT_BAD_CONFIG, f"{needs} not found in {folder}")
    return folder


def read_csv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: Path, columns: list[str], rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows({k: "" if row.get(k) is None else row[k] for k in columns} for row in rows)
