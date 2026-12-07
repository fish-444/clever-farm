"""Capture one frame from one USB camera for calibration. Runs on the Pi.

Purpose: open one camera, switch auto focus / white balance / exposure off where the driver
allows, grab the warm-up frames, write one JPG, close the camera.
Input: command-line options only (all values come from the PC's config).
Output: the JPG at `--out` (no file without `--out`), and one JSON line on stdout:
`file, bytes, width, height, brightness, controls_set, controls_failed` and the settings the
driver reports (`fourcc, auto_focus, exposure, white_balance, gain`; null when not reported).
Burst mode (`--burst N --interval-s S`, prompt 05): the camera is opened once and N frames are
written to `--out` with `{n}` replaced by 0..N-1, one JSON line per frame. One SSH round trip
gives the two (or more) frames of the auto-capture still check, instead of one round trip per frame.
On failure: one JSON line with `error`, exit code 1.
Needs: Python standard library and `cv2` (apt: python3-opencv). Nothing else: `calib.deploy_capture`
copies this one file to the Pi. The functions below are also the camera code of
`pi.hw.real.UsbCamera` (one implementation, 2026-11-22).

Use: python3 calib_capture.py --device /dev/v4l/by-path/... --width 1280 --height 720
     --fourcc MJPG --warmup 20 --out /home/gusdn/homefarm/data/calib/<session>/cam01_001.jpg
"""

import argparse
import json
import os
import subprocess
import sys

import cv2

# V4L2 through OpenCV: value 1 of CAP_PROP_AUTO_EXPOSURE selects manual exposure, 3 automatic.
AE_MANUAL, AE_AUTO = 1, 3
MANUAL_CONTROLS = (
    ("auto_focus", cv2.CAP_PROP_AUTOFOCUS, 0),
    ("auto_white_balance", cv2.CAP_PROP_AUTO_WB, 0),
    ("auto_exposure", cv2.CAP_PROP_AUTO_EXPOSURE, AE_MANUAL),
)
# control name -> OpenCV property (the names of pi.hw.base.Camera.get_controls)
CONTROL_PROPS = {
    "auto_exposure": "CAP_PROP_AUTO_EXPOSURE",
    "exposure": "CAP_PROP_EXPOSURE",
    "auto_white_balance": "CAP_PROP_AUTO_WB",
    "white_balance": "CAP_PROP_WB_TEMPERATURE",
    "gain": "CAP_PROP_GAIN",
}
# fallback through `v4l2-ctl --set-ctrl` (new kernel names first, then the older ones)
V4L2_NAMES = {
    "auto_exposure": ("auto_exposure", "exposure_auto"),
    "exposure": ("exposure_time_absolute", "exposure_absolute"),
    "auto_white_balance": ("white_balance_automatic", "white_balance_temperature_auto"),
    "white_balance": ("white_balance_temperature",),
    "gain": ("gain",),
}


def fourcc_text(code: float) -> str | None:
    code = int(code)
    return "".join(chr((code >> 8 * k) & 0xFF) for k in range(4)) if code > 0 else None


def read_settings(cap) -> dict:
    """What the driver reports now: fourcc, autofocus (geometry, D26) and the photometric values."""
    autofocus = cap.get(cv2.CAP_PROP_AUTOFOCUS)
    values = {"fourcc": fourcc_text(cap.get(cv2.CAP_PROP_FOURCC)),
              "auto_focus": None if autofocus < 0 else bool(autofocus)}
    for name, prop in (("exposure", cv2.CAP_PROP_EXPOSURE), ("white_balance", cv2.CAP_PROP_WB_TEMPERATURE),
                       ("gain", cv2.CAP_PROP_GAIN)):
        value = cap.get(prop)
        values[name] = None if value < 0 else value
    return values


def read_controls(cap) -> dict:
    """Geometry and photometric controls as `Camera.get_controls` names them (None = not reported)."""
    out = read_settings(cap)
    out["width"] = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)) or None
    out["height"] = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) or None
    ae = cap.get(cv2.CAP_PROP_AUTO_EXPOSURE)
    out["auto_exposure"] = None if ae < 0 else ae not in (AE_MANUAL, 0.25)  # 0.25: DSHOW-style manual
    awb = cap.get(cv2.CAP_PROP_AUTO_WB)
    out["auto_white_balance"] = None if awb < 0 else bool(awb)
    return out


def open_camera(device: str, width: int, height: int, fourcc: str):
    """Open by device path and force the geometry (fourcc first, then the size)."""
    cap = cv2.VideoCapture(device, cv2.CAP_V4L2)
    if not cap.isOpened():
        raise RuntimeError(f"cannot open camera: {device}")
    cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*fourcc))
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
    return cap


def set_manual(cap) -> tuple[list[str], list[str]]:
    controls_set, controls_failed = [], []
    for name, prop, value in MANUAL_CONTROLS:
        accepted = cap.set(prop, value) and cap.get(prop) == value
        (controls_set if accepted else controls_failed).append(name)
    return controls_set, controls_failed


def _driver_value(name: str, value):
    if name == "auto_exposure":
        return AE_AUTO if value else AE_MANUAL
    if name == "auto_white_balance":
        return 1 if value else 0
    return float(value)


def v4l2_set(device: str, name: str, value, run=subprocess.run) -> bool:
    """Set one control with `v4l2-ctl` (fallback when OpenCV refuses it). True when accepted."""
    raw = _driver_value(name, value)
    raw = int(raw) if float(raw).is_integer() else raw
    for ctrl in V4L2_NAMES[name]:
        try:
            done = run(["v4l2-ctl", "-d", device, f"--set-ctrl={ctrl}={raw}"],
                       capture_output=True, text=True, timeout=5, check=False)
        except (OSError, subprocess.SubprocessError):
            return False
        if done.returncode == 0:
            return True
    return False


def set_controls(cap, values: dict, device: str | None = None, run=subprocess.run) -> tuple[list[str], list[str]]:
    """Set the named controls; read each back. Refused ones are retried with `v4l2-ctl` when a
    device path is given. Returns (accepted, refused)."""
    accepted, refused = [], []
    for name, value in values.items():
        if name not in CONTROL_PROPS or value is None:
            continue
        prop = getattr(cv2, CONTROL_PROPS[name])
        raw = _driver_value(name, value)
        ok = bool(cap.set(prop, raw)) and abs(cap.get(prop) - raw) <= 1e-6
        if not ok and device:
            ok = v4l2_set(device, name, value, run)
        (accepted if ok else refused).append(name)
    return accepted, refused


def grab(cap, warmup: int, device: str = "camera"):
    frame = None
    for _ in range(warmup + 1):
        ok, frame = cap.read()
        if not ok:
            raise RuntimeError(f"cannot read a frame from: {device}")
    return frame


def capture(device: str, width: int, height: int, fourcc: str, warmup: int, out: str | None) -> dict:
    cap = open_camera(device, width, height, fourcc)
    try:
        controls_set, controls_failed = set_manual(cap)
        frame = grab(cap, warmup, device)
        settings = read_settings(cap)
    finally:
        cap.release()
    if (frame.shape[1], frame.shape[0]) != (width, height):
        raise RuntimeError(f"camera gave {frame.shape[1]}x{frame.shape[0]}, wanted {width}x{height}")
    size = None
    if out:
        if not cv2.imwrite(out, frame):
            raise RuntimeError(f"cannot write: {out}")
        size = os.path.getsize(out)
    return {
        "file": out,
        "bytes": size,
        "width": frame.shape[1],
        "height": frame.shape[0],
        "brightness": round(float(frame.mean()), 1),
        "controls_set": controls_set,
        "controls_failed": controls_failed,
        **settings,
    }


def capture_burst(device: str, width: int, height: int, fourcc: str, warmup: int, out: str,
                  count: int, interval_s: float, sleep=None) -> list[dict]:
    """N frames from one open camera; `out` holds `{n}`. One dict per frame."""
    import time

    sleep = sleep or time.sleep
    if "{n}" not in out:
        raise RuntimeError("--out needs {n} in burst mode")
    cap = open_camera(device, width, height, fourcc)
    rows = []
    try:
        controls_set, controls_failed = set_manual(cap)
        grab(cap, warmup, device)
        settings = read_settings(cap)
        for n in range(count):
            if n:
                sleep(interval_s)
            ok, frame = cap.read()
            if not ok:
                raise RuntimeError(f"cannot read a frame from: {device}")
            if (frame.shape[1], frame.shape[0]) != (width, height):
                raise RuntimeError(f"camera gave {frame.shape[1]}x{frame.shape[0]}, wanted {width}x{height}")
            path = out.format(n=n)
            if not cv2.imwrite(path, frame):
                raise RuntimeError(f"cannot write: {path}")
            rows.append({"n": n, "file": path, "bytes": os.path.getsize(path), "width": frame.shape[1],
                         "height": frame.shape[0], "brightness": round(float(frame.mean()), 1),
                         "controls_set": controls_set, "controls_failed": controls_failed, **settings})
    finally:
        cap.release()
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Capture one calibration frame.")
    parser.add_argument("--device", required=True)
    parser.add_argument("--width", type=int, required=True)
    parser.add_argument("--height", type=int, required=True)
    parser.add_argument("--fourcc", required=True)
    parser.add_argument("--warmup", type=int, required=True)
    parser.add_argument("--out")
    parser.add_argument("--burst", type=int, default=0, help="N frames from one open camera")
    parser.add_argument("--interval-s", type=float, default=0.0)
    args = parser.parse_args(argv)
    try:
        if args.burst:
            for row in capture_burst(args.device, args.width, args.height, args.fourcc, args.warmup,
                                     args.out or "", args.burst, args.interval_s):
                print(json.dumps(row))
            return 0
        result = capture(args.device, args.width, args.height, args.fourcc, args.warmup, args.out)
    except (RuntimeError, OSError, cv2.error) as exc:
        print(json.dumps({"error": str(exc)}))
        return 1
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
