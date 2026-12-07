"""Colour calibration (prompt 05 H, D40): flat-field, colour reference, ambient light check.

All three run under LED-only light (relay on through `make_lamp`, servos at home through the
Interlock) with the fixed `photometric` values; a null photometric value refuses and is named.
The colour reference is found by the ArUco marker of its print slot (`color_ref.position`, the
snippet printed by `calib.make_marker_strips`): the patch rectangle is mapped from the marker
plane into the image by the marker's homography (no camera calibration needed).

flat-field  the owner lays a white or grey sheet over the bed; the rail sweeps (`rail_grid`) and
            every stop is captured into a `flatfield` session. Solve: per camera the mean of all
            frames, smoothed (`flat_field.smooth_sigma_px`), gives a per-channel gain map
            (median / smoothed) -> `<session>/flatfield_<cam>.npz`. `calib.activate --mode`
            copies it to `calib/flatfield_<cam>_<calib_id>.npz` and sets `flat_field.calib_id`.
reference   one frame per camera into a `color` session; the active flat-field is applied, the
            patch(es) measured; with `color_ref.patch_values` a per-camera correction is fitted,
            both per-channel gains and a 3 x 3 matrix, and the one with the lower residual kept.
            Activation sets `color_calib.calib_id` (`calib/<calib_id>.json`).
ambient     one frame with the relay on and one with it off; ratio = off / on on the patch. Above
            `ambient.max_ambient_ratio` the todo says "외부 빛 차단 필요". Nothing is stored but
            the log line.
Results carry the photometric values and the lamp state they were made with; `calib.stages`
marks `color` stale when those change.
"""

from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np

from calib import bed_markers as markers_mod
from calib import board as board_mod
from calib import session as session_mod
from calib.common import (
    EXIT_BAD_CONFIG,
    EXIT_GATE_FAILED,
    REPO_ROOT,
    ToolError,
    require_values,
)

PHOTOMETRIC = ("exposure", "white_balance", "gain")
TODO_AMBIENT = "외부 빛 차단 필요"


# -- colour-reference patch in an image ----------------------------------------------------


def slot_position(config: dict) -> dict:
    position = config["color_ref"]["position"]
    if not isinstance(position, dict):
        raise ToolError(EXIT_BAD_CONFIG, "config value not set (null), fill: color_ref.position (paste the "
                                         "snippet printed by calib.make_marker_strips)",
                        missing_keys=["color_ref.position"])
    return position


def patch_polygons(image: np.ndarray, config: dict) -> list[np.ndarray] | None:
    """Image polygons (4 x 2 px) of the reference patches, left to right; None when the slot
    marker is not seen."""
    position = slot_position(config)
    block = config["bed_markers"]
    found = markers_mod.detect(image, {"dictionary": block["dictionary"], "ids": [position["marker_id"]]})
    if position["marker_id"] not in found:
        return None
    side = float(position.get("marker_mm") or block["marker_mm_measured"] or block["marker_mm_nominal"])
    half = side / 2
    plane = np.array([[-half, -half], [half, -half], [half, half], [-half, half]], np.float32)
    homography = cv2.getPerspectiveTransform(plane, found[position["marker_id"]].astype(np.float32))
    (cx, cy), (w, h) = position["patch_offset_mm"], position["patch_size_mm"]
    count = int(position.get("patches", 1))
    polygons = []
    for k in range(count):
        x0 = cx - w / 2 + k * w / count
        x1 = x0 + w / count
        inset_x, inset_y = 0.15 * (x1 - x0), 0.15 * h  # stay off the patch edges
        rect = np.array([[x0 + inset_x, cy - h / 2 + inset_y], [x1 - inset_x, cy - h / 2 + inset_y],
                         [x1 - inset_x, cy + h / 2 - inset_y], [x0 + inset_x, cy + h / 2 - inset_y]], np.float32)
        polygons.append(cv2.perspectiveTransform(rect[None], homography)[0])
    return polygons


def patch_stats(image: np.ndarray, polygons: list[np.ndarray], clip_level: float = 250) -> list[dict]:
    """Per patch: mean RGB (0-255), the 99.5 % level of the brightest channel, clipped flag."""
    out = []
    for polygon in polygons:
        mask = np.zeros(image.shape[:2], np.uint8)
        cv2.fillPoly(mask, [np.round(polygon).astype(np.int32)], 1)
        pixels = image[mask.astype(bool)].astype(float)
        if image.ndim == 2:
            pixels = pixels[:, None].repeat(3, axis=1)
        if len(pixels) == 0:
            raise ToolError(EXIT_GATE_FAILED, "colour reference patch is outside the image")
        rgb = pixels[:, ::-1].mean(axis=0)  # BGR -> RGB
        high = float(np.percentile(pixels, 99.5))
        out.append({"rgb": [round(float(v), 2) for v in rgb], "p995": round(high, 1),
                    "clipped": bool((pixels >= clip_level).any())})
    return out


# -- lamp, bars, cameras on the Pi ---------------------------------------------------------


def led_only(config: dict, interlock=None, lamp=None):
    """Relay on, bars at home. Returns the lamp (to switch it off for the ambient frame)."""
    from pi.hw.motion import make_lamp

    lamp = lamp or make_lamp(config)
    lamp.set(True)
    if interlock is not None and getattr(interlock, "tilt_driver", None) is not None:
        interlock.home_tilt()
    return lamp


def fixed_photometric(config: dict, cams: list[str]) -> dict:
    keys = [f"photometric.{cam}.{k}" for cam in cams for k in PHOTOMETRIC]
    require_values(config, keys)
    return {cam: {k: config["photometric"][cam][k] for k in PHOTOMETRIC} for cam in cams}


def apply_photometric(cameras: dict, values: dict) -> dict:
    refused = {}
    for cam, camera in cameras.items():
        reply = camera.set_controls({"auto_exposure": False, "auto_white_balance": False, **values[cam]})
        if isinstance(reply, dict) and reply.get("refused"):
            refused[cam] = reply["refused"]
    return refused


# -- flat-field ----------------------------------------------------------------------------


def capture_flatfield(config: dict, folder: Path, cameras: dict, interlock, positions: list[float],
                      frames_per_stop: int = 1) -> dict:
    """Sweep the rail over the sheet; every stop's frames go to `<session>/images/<cam>/`."""
    session = session_mod.read_session(folder)
    count = 0
    try:
        for x in positions:
            interlock.move_bridge(float(x))
            for _ in range(frames_per_stop):
                count += 1
                entry = {"index": len(session["captures"]) + 1, "cmd_x_mm": float(x), "images": {}}
                for cam, camera in cameras.items():
                    path = folder / "images" / cam / f"{entry['index']:03d}.jpg"
                    path.parent.mkdir(parents=True, exist_ok=True)
                    board_mod.write_image(path, camera.capture())
                    entry["images"][cam] = {"file": path.relative_to(folder).as_posix()}
                entry["accepted"] = True
                session["captures"].append(entry)
        session_mod.write_session(folder, session)
    finally:
        interlock.park()
    return {"stops": len(positions), "frames": count}


def gain_map(images: list[np.ndarray], sigma_px: float) -> np.ndarray:
    """Per-channel flat-field gain (float32, image shape): median / smoothed mean of the sheet."""
    mean = np.mean([img.astype(np.float32) for img in images], axis=0)
    if mean.ndim == 2:
        mean = mean[..., None]
    smooth = np.stack([cv2.GaussianBlur(mean[..., c], (0, 0), sigma_px) for c in range(mean.shape[2])], axis=-1)
    smooth = np.maximum(smooth, 1.0)
    gain = np.median(smooth, axis=(0, 1), keepdims=True) / smooth
    return gain.astype(np.float32)


def apply_flatfield(image: np.ndarray, gain: np.ndarray) -> np.ndarray:
    if image.ndim == 2:
        gain = gain[..., 0]
    return np.clip(image.astype(np.float32) * gain, 0, 255).astype(np.uint8)


def solve_flatfield(config: dict, folder: Path) -> dict:
    session = session_mod.read_session(folder)
    sigma = float(config["flat_field"]["smooth_sigma_px"])
    cameras = {}
    for cam in session_mod.cameras(config):
        images = [board_mod.read_image(folder / c["images"][cam]["file"])
                  for c in session["captures"] if cam in c["images"]]
        if not images:
            continue
        gain = gain_map(images, sigma)
        path = folder / f"flatfield_{cam}.npz"
        np.savez_compressed(path, gain=gain.astype(np.float16))
        cameras[cam] = {"file": path.name, "frames": len(images),
                        "gain_min": round(float(gain.min()), 4), "gain_max": round(float(gain.max()), 4)}
    if not cameras:
        raise ToolError(EXIT_GATE_FAILED, "no flat-field frames in this session")
    return {"cameras": cameras, "smooth_sigma_px": sigma}


def load_gain(config: dict, cam: str, calib_dir: Path | None = None) -> np.ndarray | None:
    """The active flat-field gain of `cam` (calib/ first, else its session folder); None if none."""
    calib_id = config["flat_field"]["calib_id"]
    if not calib_id:
        return None
    path = (calib_dir or REPO_ROOT / "calib") / f"flatfield_{cam}_{calib_id}.npz"
    if not path.is_file():
        session_id = calib_id.rsplit("_", 1)[0]
        path = session_mod.session_root(config) / session_id / f"flatfield_{cam}.npz"
    if not path.is_file():
        raise ToolError(EXIT_BAD_CONFIG, f"flat-field file not found for {cam} (flat_field.calib_id = {calib_id})")
    with np.load(path) as data:
        return data["gain"].astype(np.float32)


# -- colour reference ----------------------------------------------------------------------


def fit_correction(measured: np.ndarray, target: np.ndarray) -> dict:
    """Per-channel gains and (with >= 3 patches) a 3 x 3 matrix; the lower residual is chosen."""
    measured, target = np.asarray(measured, float), np.asarray(target, float)
    gains = (measured * target).sum(axis=0) / np.maximum((measured ** 2).sum(axis=0), 1e-9)
    candidates = {"gains": {"gains": gains.round(6).tolist(),
                            "residual_rms": float(np.sqrt(np.mean((measured * gains - target) ** 2)))}}
    if len(measured) >= 3:
        matrix, *_ = np.linalg.lstsq(measured, target, rcond=None)
        candidates["matrix"] = {"matrix": matrix.T.round(6).tolist(),
                                "residual_rms": float(np.sqrt(np.mean((measured @ matrix - target) ** 2)))}
    chosen = min(candidates, key=lambda k: (round(candidates[k]["residual_rms"], 6), k != "gains"))
    for c in candidates.values():
        c["residual_rms"] = round(c["residual_rms"], 4)
    return {"chosen": chosen, **candidates}


def apply_correction(rgb: np.ndarray, correction: dict) -> np.ndarray:
    rgb = np.asarray(rgb, float)
    if correction["chosen"] == "matrix":
        return rgb @ np.asarray(correction["matrix"]["matrix"]).T
    return rgb * np.asarray(correction["gains"]["gains"])


def solve_reference(config: dict, folder: Path, calib_dir: Path | None = None) -> dict:
    session = session_mod.read_session(folder)
    clip = config["photometric"]["search"]["clip_level"]
    targets = config["color_ref"]["patch_values"]
    if not session["captures"]:
        raise ToolError(EXIT_BAD_CONFIG, "no reference frames in this session")
    capture = session["captures"][-1]
    cameras = {}
    for cam, image_entry in capture["images"].items():
        image = board_mod.read_image(folder / image_entry["file"])
        gain = load_gain(config, cam, calib_dir)
        if gain is not None:
            image = apply_flatfield(image, gain)
        polygons = patch_polygons(image, config)
        if polygons is None:
            raise ToolError(EXIT_GATE_FAILED, f"{cam}: colour reference slot marker not found",
                            todo_ko=f"{cam}: 색 기준판(슬롯 마커)이 화면에 보이게 놓기")
        stats = patch_stats(image, polygons, clip)
        entry = {"patches": stats, "flat_field_applied": gain is not None}
        if targets:
            if len(targets) != len(stats):
                raise ToolError(EXIT_BAD_CONFIG, f"color_ref.patch_values has {len(targets)} patches, "
                                                 f"the slot has {len(stats)} (color_ref.position.patches)")
            entry["correction"] = fit_correction([s["rgb"] for s in stats], targets)
        cameras[cam] = entry
    return {"cameras": cameras, "flat_field_calib_id": config["flat_field"]["calib_id"],
            "patch_values": targets}


# -- ambient -------------------------------------------------------------------------------


def ambient_ratio(config: dict, camera, lamp) -> dict:
    """One frame lamp on, one lamp off; ratio of the patch brightness (off / on)."""
    require_values(config, ["ambient.max_ambient_ratio"])
    lamp.set(True)
    on = camera.capture()
    lamp.set(False)
    try:
        off = camera.capture()
    finally:
        lamp.set(True)
    polygons = patch_polygons(on, config)
    if polygons is None:
        raise ToolError(EXIT_GATE_FAILED, "colour reference slot marker not found with the lamp on",
                        todo_ko="색 기준판(슬롯 마커)이 화면에 보이게 놓기")
    level_on = float(np.mean([np.mean(s["rgb"]) for s in patch_stats(on, polygons)]))
    level_off = float(np.mean([np.mean(s["rgb"]) for s in patch_stats(off, polygons)]))
    ratio = level_off / max(level_on, 1e-6)
    limit = float(config["ambient"]["max_ambient_ratio"])
    return {"level_on": round(level_on, 2), "level_off": round(level_off, 2), "ratio": round(ratio, 4),
            "max_ambient_ratio": limit, "ok": ratio <= limit,
            "todo_ko": "" if ratio <= limit else TODO_AMBIENT}


def result_body(config: dict, session: dict, mode: str, solved: dict) -> dict:
    return {
        "mode": mode, "created": session_mod.now(), "config_hash": session["config_hash"],
        "photometric": {cam: (config["photometric"].get(cam) or {}) for cam in session_mod.cameras(config)},
        "lamp_state_for_capture": config["photometric"]["lamp_state_for_capture"],
        **solved, "gates": {}, "gates_validated": False, "status": "reported", "notes": session["notes"],
    }


def write_result(folder: Path, body: dict) -> dict:
    from calib.solve import with_calib_id

    session = session_mod.read_session(folder)
    result = with_calib_id(body, session["session_id"])
    (folder / session_mod.RESULT_FILE).write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8",
                                                 newline="\n")
    return result
