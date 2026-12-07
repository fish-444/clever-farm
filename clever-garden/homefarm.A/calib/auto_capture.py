"""Auto-capture for the calibration sessions (prompt 05 B, C).

Purpose: loop over the existing capture path and keep a board view only when
  - the board is still: two frames of the same camera, corners moved at most
    `calibration.gates.still_px` (the same rule as `session.board_shift_px`);
  - it is sharp and has enough corners (`board.check`: `min_sharpness`, `min_corners_per_view`);
  - it is new: it hits a coverage cell the session has not seen, or a new (tilt, distance) bin
    (tilt bins `calibration.auto_capture.tilt_bin_deg`, distance bins
    `gates.intrinsics.distance_band_mm`; the pose comes from the nominal 70 deg lens, so the bins
    are a guide only).
  It stops at the target view count (`gates.intrinsics.target_views[0]` and `min_coverage_cells`;
  stereo: `gates.stereo.min_pairs`) or after `calibration.auto_capture.max_frames` attempts.
Frame sources: `LocalSource` (cameras on this machine, e.g. `pi.hw.real.UsbCamera` on the Pi) and
  `RemoteSource` (the Pi over SSH: `pi/calib_capture.py --burst`, one round trip per view; chosen
  over one round trip per frame because opening the camera and the warm-up cost more than the
  frames, and the still check needs two frames anyway).
Rail sweep (`rail_sweep`, intrinsics --rail-sweep): for one hand-placed board placement the
  bridge visits the rail grid through `Interlock` (bars at home), both cameras auto-capture at
  each stop. The rail moves the board along one image axis (the short axis when
  `camera_lock.<cam>.orientation` is `long_side_along_y`): coverage gaps along that axis are
  filled by the tool (extra stops, from a line fit of board position against rail x). Only the
  gaps it cannot fix become Korean `todo_ko` lines. A sweep with flat placements only is flagged
  `degenerate_focal`. The bridge parks at the end, also after an error (D25).
State: only the session files (each kept capture records `auto`: shift, reasons, pose hint, and
  for a sweep `placement` and `cmd_x_mm`). No second state store.
Output: dicts for calib.run (which prints the one JSON line); frames go to the session folder.
"""

from __future__ import annotations

import math
import time
from collections.abc import Callable
from pathlib import Path
from typing import Protocol

import cv2
import numpy as np

from calib import board as board_mod
from calib import session as session_mod
from calib.common import EXIT_BAD_CONFIG, ToolError

LONG_AXIS = {"long_side_along_y": 0, "long_side_along_x": 1}  # image axis (0 = x/columns) along bed y
GAP_FILL_ROUNDS = 2
MAX_FILL_STOPS = 6


class FrameSource(Protocol):
    def frames(self, cam: str, count: int, interval_s: float) -> list[np.ndarray]:
        """`count` frames of `cam`, `interval_s` apart."""


class LocalSource:
    """Cameras on this machine (`Camera` objects, e.g. UsbCamera or the simulated rig's)."""

    def __init__(self, cameras: dict, sleep: Callable[[float], None] = time.sleep) -> None:
        self.cameras, self._sleep = cameras, sleep

    def frames(self, cam: str, count: int, interval_s: float) -> list[np.ndarray]:
        out = []
        for n in range(count):
            if n:
                self._sleep(interval_s)
            out.append(self.cameras[cam].capture())
        return out


class RemoteSource:
    """The Pi over SSH: one `calib_capture.py --burst` per view; writes only under pi_calib_dir."""

    def __init__(self, config: dict, remote, session_id: str, folder: Path) -> None:
        from calib import remote as remote_mod

        self.config, self.remote, self.folder = config, remote, folder
        self.rm = remote_mod
        self.pi_session = f"{config['calibration']['pi_calib_dir'].rstrip('/')}/{session_id}"
        self.count = 0
        for path in (config["calibration"]["pi_calib_dir"].rstrip("/"), self.pi_session):
            if not remote.exists(path):
                remote_mod.check_writable(config, path)
                remote.mkdir(path)

    def frames(self, cam: str, count: int, interval_s: float) -> list[np.ndarray]:
        calibration = self.config["calibration"]
        self.count += 1
        pattern = f"{self.pi_session}/auto_{cam}_{self.count:04d}_{{n}}.jpg"
        self.rm.check_writable(self.config, pattern.replace("{n}", "0"))
        command = self.rm.capture_command(self.config, calibration["cameras"][cam]["path"], pattern,
                                          calibration["pi_script_path"])
        command += f" --burst {int(count)} --interval-s {float(interval_s)}"
        status, out, err = self.remote.run(command)
        rows = [r for r in (_json(line) for line in out.splitlines()) if r and "file" in r]
        if status != 0 or len(rows) != count:
            raise ToolError(1, f"burst capture failed on {cam}: {err.strip()[-300:] or out.strip()[-300:]}")
        images = []
        for row in rows:
            local = self.folder / "frames" / cam / Path(row["file"]).name
            local.parent.mkdir(parents=True, exist_ok=True)
            self.remote.download(row["file"], local)
            images.append(board_mod.read_image(local))
        return images


def _json(line: str) -> dict | None:
    import json

    try:
        value = json.loads(line)
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


# -- one view ------------------------------------------------------------------------------


def shift_px(a, b) -> float | None:
    """Largest corner movement between two detections of the same board (None: nothing in common)."""
    common = sorted(set(a.ids.tolist()) & set(b.ids.tolist()))
    if not common:
        return None
    pick_a = [int(np.where(a.ids == i)[0][0]) for i in common]
    pick_b = [int(np.where(b.ids == i)[0][0]) for i in common]
    return float(np.linalg.norm(a.corners[pick_a] - b.corners[pick_b], axis=1).max())


def nominal_matrix(config: dict, size: tuple[int, int]) -> np.ndarray:
    """Pinhole matrix of the nominal lens (`camera_plate.fov_deg.diagonal`): only for the bins."""
    diag = math.radians(float(config["camera_plate"]["fov_deg"]["diagonal"]))
    focal = math.hypot(*size) / 2 / math.tan(diag / 2)
    return np.array([[focal, 0, size[0] / 2], [0, focal, size[1] / 2], [0, 0, 1]], float)


def pose_hint(board, found, matrix: np.ndarray) -> dict | None:
    """Board tilt (deg) and distance (mm) from the nominal lens; None with too few corners."""
    if len(found.ids) < 6:
        return None
    objects = board.getChessboardCorners()[found.ids.ravel()].astype(np.float64)
    ok, rvec, tvec = cv2.solvePnP(objects, found.corners.astype(np.float64), matrix, None)
    if not ok:
        return None
    rotation = cv2.Rodrigues(rvec)[0]
    centre = objects.mean(axis=0)
    return {"tilt_deg": round(float(np.degrees(np.arccos(min(1.0, abs(rotation[2, 2]))))), 1),
            "distance_mm": round(float(np.linalg.norm(rotation @ centre + tvec.ravel())), 0)}


def _bin(config: dict, hint: dict | None) -> tuple[int, int] | None:
    if hint is None:
        return None
    tilt_bin = int(hint["tilt_deg"] // config["calibration"]["auto_capture"]["tilt_bin_deg"])
    distance_bin = int(hint["distance_mm"] // config["calibration"]["gates"]["intrinsics"]["distance_band_mm"])
    return tilt_bin, distance_bin


def _seen(config: dict, session: dict, cam: str) -> tuple[set, set]:
    views = session_mod.accepted_views(session, cam)
    cells = {tuple(c) for v in views for c in v["images"][cam]["cells_hit"]}
    bins = {tuple(b) for v in views if (b := (v.get("auto") or {}).get("bins", {}).get(cam))}
    return cells, bins


def judge(config: dict, session: dict, board, cam: str, frames: list[np.ndarray],
          matrix: np.ndarray) -> dict:
    """still / sharp / new verdict for one camera's frames (the first frame is the one kept)."""
    gates = config["calibration"]["gates"]
    report, found = board_mod.check(frames[0], board, gates)
    out = {"report": report, "found": found, "reasons": [], "keep": False, "shift_px": None}
    if report["verdict"] != "ok":
        out["reasons"].append(report["verdict"])
        return out
    shifts = [shift_px(found, board_mod.detect(other, board)) for other in frames[1:]]
    shift = None if any(s is None for s in shifts) else max(shifts, default=0.0)
    out["shift_px"] = None if shift is None else round(shift, 3)
    if shift is None or shift > gates["still_px"]:
        out["reasons"].append("moving")
        return out
    hint = pose_hint(board, found, matrix)
    out["hint"], out["bin"] = hint, _bin(config, hint)
    cells, bins = _seen(config, session, cam)
    new_cells = {tuple(c) for c in report["cells_hit"]} - cells
    new = []
    if new_cells:
        new.append(f"new_cells:{len(new_cells)}")
    if out["bin"] is not None and out["bin"] not in bins:
        new.append("new_tilt_distance")
    if not new:
        out["reasons"].append("nothing_new")
        return out
    out["reasons"], out["keep"] = new, True
    return out


def consider(config: dict, folder: Path, board, frames: dict[str, list[np.ndarray]], pair: bool,
             matrix: np.ndarray, extra: dict | None = None) -> dict:
    """Judge the frames of one view; keep it in the session when allowed. Returns the decision.

    `pair`: every camera must be still and sharp (stereo, rail sweep); the view is new when any
    camera's part is new. Otherwise each camera's part is kept on its own merits (one entry).
    """
    session = session_mod.read_session(folder)
    verdicts = {cam: judge(config, session, board, cam, imgs, matrix) for cam, imgs in frames.items()}
    usable = {cam: v for cam, v in verdicts.items() if v["report"]["verdict"] == "ok" and "moving" not in v["reasons"]}
    if pair:
        keep_cams = list(frames) if len(usable) == len(frames) and any(v["keep"] for v in verdicts.values()) else []
    else:
        keep_cams = [cam for cam, v in verdicts.items() if v["keep"]]
    decision = {"kept": bool(keep_cams), "cams": {cam: {"reasons": v["reasons"], "shift_px": v["shift_px"],
                                                        "cells_hit": v["report"]["cells_hit"]}
                                                  for cam, v in verdicts.items()}}
    if not keep_cams:
        return decision
    index = len(session["captures"]) + 1
    files = {}
    for cam in keep_cams:
        path = folder / "images" / cam / f"{index:03d}.jpg"
        path.parent.mkdir(parents=True, exist_ok=True)
        board_mod.write_image(path, frames[cam][0])
        files[cam] = path
    entry = session_mod.add_capture(config, folder, files)
    session = session_mod.read_session(folder)
    for capture in session["captures"]:
        if capture["index"] == entry["index"]:
            capture["auto"] = {"shift_px": {c: verdicts[c]["shift_px"] for c in keep_cams},
                               "reasons": {c: verdicts[c]["reasons"] for c in keep_cams},
                               "hints": {c: verdicts[c].get("hint") for c in keep_cams},
                               "bins": {c: verdicts[c].get("bin") for c in keep_cams}}
            capture.update(extra or {})
    session_mod.write_session(folder, session)
    decision["index"] = entry["index"]
    decision["accepted"] = entry["accepted"]
    return decision


def done(config: dict, folder: Path, cams: list[str]) -> bool:
    gates = config["calibration"]["gates"]
    session = session_mod.read_session(folder)
    if session["mode"] == "stereo":
        return len(session_mod.accepted_views(session, cams[0])) >= gates["stereo"]["min_pairs"]
    target = gates["intrinsics"]["target_views"][0]
    for cam in cams:
        views = session_mod.accepted_views(session, cam)
        cover = sum(map(sum, session_mod.coverage(views, cam, gates["coverage_grid"])))
        if len(views) < target or cover < gates["intrinsics"]["min_coverage_cells"]:
            return False
    return True


def capture_loop(config: dict, folder: Path, source: FrameSource, cams: list[str], pair: bool = False,
                 max_frames: int | None = None, preview: Callable[[dict, dict], None] | None = None) -> dict:
    """Capture views until `done` or `max_frames` attempts (the owner moves the board meanwhile)."""
    auto = config["calibration"]["auto_capture"]
    session = session_mod.read_session(folder)
    size = (config["calibration"]["capture"]["width"], config["calibration"]["capture"]["height"])
    board = board_mod.build_board(session["board"], session["board"]["square_mm_measured"])
    matrix = nominal_matrix(config, size)
    limit = max_frames or auto["max_frames"]
    kept, skipped, attempts = 0, {}, 0
    while attempts < limit and not done(config, folder, cams):
        attempts += 1
        frames = {cam: source.frames(cam, auto["frames_per_view"], auto["frame_interval_s"]) for cam in cams}
        decision = consider(config, folder, board, frames, pair, matrix)
        if decision["kept"]:
            kept += 1
        for cam_part in decision["cams"].values():
            for reason in cam_part["reasons"]:
                if not decision["kept"]:
                    skipped[reason.split(":")[0]] = skipped.get(reason.split(":")[0], 0) + 1
        if preview:
            preview(frames, decision)
    return {"attempts": attempts, "kept": kept, "skipped": skipped, "done": done(config, folder, cams)}


# -- preview (PC only, optional) -----------------------------------------------------------


def cv2_preview(config: dict, folder: Path, cam: str) -> Callable[[dict, dict], None]:
    """Green frame = saved, red = skipped; empty coverage cells shaded. `--no-preview` skips it."""
    grid = config["calibration"]["gates"]["coverage_grid"]

    def show(frames: dict, decision: dict) -> None:
        image = frames[cam][0].copy()
        height, width = image.shape[:2]
        session = session_mod.read_session(folder)
        cover = session_mod.coverage(session_mod.accepted_views(session, cam), cam, grid)
        for col, row in session_mod.missing_cells(cover):
            x0, y0 = col * width // grid[0], row * height // grid[1]
            cv2.rectangle(image, (x0, y0), (x0 + width // grid[0], y0 + height // grid[1]), (0, 0, 160), 2)
        colour = (0, 200, 0) if decision["kept"] else (0, 0, 255)
        cv2.rectangle(image, (0, 0), (width - 1, height - 1), colour, 12)
        try:
            cv2.imshow(f"calib {cam}", cv2.resize(image, (width // 2, height // 2)))
            cv2.waitKey(1)
        except cv2.error:
            pass  # no display: the JSON line still says everything

    return show


# -- rail sweep (intrinsics --rail-sweep) --------------------------------------------------


def rail_axis(config: dict, cam: str) -> int:
    """Image axis the rail moves the board along: 1 (rows) when the long side runs along bed y."""
    orientation = config["camera_lock"][cam].get("orientation", "long_side_along_y")
    return 1 - LONG_AXIS[orientation]


def _centre(session: dict, cam: str, folder: Path, board) -> list[tuple[float, np.ndarray]]:
    """(cmd_x_mm, board centre in the image) of every accepted sweep view of `cam`."""
    out = []
    for view in session_mod.accepted_views(session, cam):
        if "cmd_x_mm" not in view:
            continue
        found = board_mod.detect(board_mod.read_image(folder / view["images"][cam]["file"]), board)
        if len(found.corners):
            out.append((float(view["cmd_x_mm"]), found.corners.mean(axis=0)))
    return out


def fill_positions(config: dict, folder: Path, board, cams: list[str]) -> tuple[list[float], list[list[int]]]:
    """Rail x that should put the board into the empty cells along the rail axis, and the empty
    cells the rail cannot reach, as [cam, col, row, kind] (they become todos): kind `long_axis`
    (that line of cells across the rail was never seen: move the board front/back) or
    `beyond_travel` (the rail would have to go past its ends: move the board along the rail)."""
    grid = config["calibration"]["gates"]["coverage_grid"]
    size = (config["calibration"]["capture"]["width"], config["calibration"]["capture"]["height"])
    travel = float(config["motion"]["x_travel_mm"])
    session = session_mod.read_session(folder)
    wanted, unreachable = [], []
    for cam in cams:
        axis = rail_axis(config, cam)
        points = _centre(session, cam, folder, board)
        cover = session_mod.coverage(session_mod.accepted_views(session, cam), cam, grid)
        hit_other = {c[1 - axis] for c in (cell for v in session_mod.accepted_views(session, cam)
                                            for cell in v["images"][cam]["cells_hit"])}
        for cell in session_mod.missing_cells(cover):
            if cell[1 - axis] not in hit_other:
                unreachable.append([cam, *cell, "long_axis"])
                continue
            if len(points) < 2:
                unreachable.append([cam, *cell, "beyond_travel"])
                continue
            xs = np.array([p[0] for p in points])
            ys = np.array([p[1][axis] for p in points])
            if np.ptp(xs) == 0:
                unreachable.append([cam, *cell, "beyond_travel"])
                continue
            slope, offset = np.polyfit(xs, ys, 1)
            target = (cell[axis] + 0.5) * size[axis] / grid[axis]
            x = (target - offset) / slope if slope else math.nan
            if math.isfinite(x) and 0 <= x <= travel:
                wanted.append(round(float(x), 1))
            else:
                unreachable.append([cam, *cell, "beyond_travel"])
    return sorted(set(wanted))[:MAX_FILL_STOPS], unreachable


def rail_sweep(config: dict, folder: Path, source: FrameSource, interlock, placement: str,
               positions: list[float]) -> dict:
    """Sweep the rail for one board placement; fill rail-axis gaps; park. Returns the summary."""
    placements = config["calibration"]["rail_sweep"]["placements"]
    if placement not in placements:
        raise ToolError(EXIT_BAD_CONFIG, f"--placement must be one of calibration.rail_sweep.placements "
                                         f"{placements}")
    session = session_mod.read_session(folder)
    cams = session_mod.cameras(config)
    size = (config["calibration"]["capture"]["width"], config["calibration"]["capture"]["height"])
    board = board_mod.build_board(session["board"], session["board"]["square_mm_measured"])
    matrix = nominal_matrix(config, size)
    auto = config["calibration"]["auto_capture"]
    stops, kept, filled = [], 0, []

    def visit(x: float) -> None:
        nonlocal kept
        interlock.move_bridge(x)
        frames = {cam: source.frames(cam, auto["frames_per_view"], auto["frame_interval_s"]) for cam in cams}
        decision = consider(config, folder, board, frames, pair=False, matrix=matrix,
                            extra={"placement": placement, "cmd_x_mm": x})
        stops.append({"cmd_x_mm": x, "kept": decision["kept"]})
        kept += int(decision["kept"])

    if getattr(interlock, "tilt_driver", None) is not None:
        interlock.home_tilt()  # bars at home before the bridge moves (D25)
    unreachable = []
    try:
        for x in positions:
            visit(float(x))
        for _ in range(GAP_FILL_ROUNDS):
            extra, unreachable = fill_positions(config, folder, board, cams)
            extra = [x for x in extra if x not in {s["cmd_x_mm"] for s in stops}]
            if not extra:
                break
            for x in extra:
                visit(x)
                filled.append(x)
    finally:
        interlock.park()
    session = session_mod.read_session(folder)
    used = {c.get("placement") for c in session["captures"] if c.get("placement")}
    return {"placement": placement, "stops": len(stops), "kept": kept, "filled_x_mm": filled,
            "unreachable_cells": unreachable, "placements_used": sorted(used),
            "degenerate_focal": bool(used) and all(p.startswith("flat") for p in used)}
