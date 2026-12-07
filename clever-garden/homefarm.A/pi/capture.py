"""Take one photo from each camera (daily capture).

Purpose: cam01, then cam02 (never both streams at once); AF/AWB/AE off; by-path device; the
filled `photometric.<cam>` values are applied (D40). Prompt 06 makes the daily run a beta scan.
Input: config; optional cameras (tests pass fakes; default `pi.hw.real.UsbCamera`).
Output: `<out_dir>/camXX_YYYYMMDD_HHMM.jpg` and a dict
  {"timestamp", "images": [{cam, file, sha256}], "flags": [...], "missing": [...],
   "errors": {cam: reason}, "controls_refused": {cam: [...]}}.
  `write_capture_json` writes it as `<captures_dir>/capture_YYYYMMDD_HHMM.json`
  (docs/data_formats.md section 2; the PC pulls it).
On failure: one camera missing (null path, cannot open, bad frame) -> the other image is saved,
  flag `cam_missing`, the camera in `missing` with its reason. An existing file is never
  overwritten (reason `file_exists`).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from pi.clock import clock_synced
from pi.config_loader import ConfigError
from pi.hw.base import Camera

CAMS = ("cam01", "cam02")
PHOTOMETRIC = ("exposure", "white_balance", "gain")


def default_cameras(config: dict) -> dict[str, Camera | Exception]:
    from pi.hw.real import UsbCamera

    cams: dict[str, Camera | Exception] = {}
    for cam in CAMS:
        try:
            cams[cam] = UsbCamera(cam, config)
        except ConfigError as exc:
            cams[cam] = exc
    return cams


def _encode_jpg(image) -> bytes:
    import cv2

    ok, data = cv2.imencode(".jpg", image)
    if not ok:
        raise RuntimeError("JPEG encoding failed")
    return data.tobytes()


def capture_all(config: dict, out_dir: Path,
                cameras: dict[str, Camera | Exception] | None = None,
                now: Callable[[], datetime] = lambda: datetime.now().astimezone()) -> dict:
    """Return {"images": [{cam, file, sha256}], "flags": [...], ...} (module docstring)."""
    stamp = now()
    cameras = default_cameras(config) if cameras is None else cameras
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    result = {"timestamp": stamp.isoformat(timespec="seconds"), "images": [], "flags": [],
              "missing": [], "errors": {}, "controls_refused": {}}
    for cam in CAMS:
        camera = cameras.get(cam)
        path = out_dir / f"{cam}_{stamp:%Y%m%d_%H%M}.jpg"
        try:
            if camera is None:
                raise RuntimeError("no camera object")
            if isinstance(camera, Exception):
                raise camera
            if path.exists():
                raise FileExistsError("file_exists")
            fixed = {k: v for k, v in ((config.get("photometric") or {}).get(cam) or {}).items()
                     if k in PHOTOMETRIC and v is not None}
            if fixed:
                reply = camera.set_controls({"auto_exposure": False, "auto_white_balance": False, **fixed})
                refused = (reply or {}).get("refused") if isinstance(reply, dict) else None
                if refused:
                    result["controls_refused"][cam] = refused
            data = _encode_jpg(camera.capture())
            path.write_bytes(data)
            result["images"].append({"cam": cam, "file": path.name,
                                     "sha256": hashlib.sha256(data).hexdigest()})
        except (RuntimeError, OSError, ConfigError, ValueError) as exc:
            result["missing"].append(cam)
            result["errors"][cam] = str(exc) or type(exc).__name__
    if result["missing"]:
        result["flags"].append("cam_missing")
    return result


def write_capture_json(config: dict, result: dict, captures_dir: Path,
                       synced: Callable[[], int] = clock_synced) -> Path:
    """Write the capture JSON next to the photos' day stamp; never overwrite one."""
    stamp = datetime.fromisoformat(result["timestamp"])
    path = Path(captures_dir) / f"capture_{stamp:%Y%m%d_%H%M}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        raise FileExistsError(f"capture JSON exists: {path}")
    body = {"device_id": config["device_id"], "timestamp": result["timestamp"], "clock_synced": synced(),
            "images": result["images"], "flags": result["flags"], "missing": result["missing"],
            "errors": result["errors"], "controls_refused": result["controls_refused"],
            "led_control": config["led"]["control"], "calib_id": config["calibration"]["current_id"]}
    path.write_text(json.dumps(body, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    return path
