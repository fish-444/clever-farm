"""Settings lock check (D26): read one camera's current settings on the Pi and compare with `camera_lock`.

Geometry settings (width, height, fourcc, focus) must match; a difference refuses any
calibration or scan step (exit code 4, names the key) and is written to the event log, which
marks the calibrations made with the old settings stale (`calib.status`). Photometric settings
(exposure, white balance, gain) are logged; a value filled in `photometric.<cam>` is enforced:
a difference is refused (exit code 4, names the key) and logged as `photometric_mismatch`
(D40; while the value is null it is only logged).
Read-only on the Pi: runs the capture script from stdin without `--out`, so nothing is written there.
Output: JSON `cam`, `geometry_ok`, `geometry_diffs`, `photometric`, `photometric_enforced`
(the keys with a filled value), `photometric_ok`, `photometric_diffs`, `focus_lock`.

Use: python -m calib.check_lock --config config/config.json --cam cam01 [--host <ip>]
"""

from functools import partial
from pathlib import Path

from calib import lock as lock_mod
from calib import remote as remote_mod
from calib import session as session_mod
from calib.common import (
    EXIT_BAD_CONFIG,
    EXIT_GATE_FAILED,
    EXIT_OK,
    ToolError,
    load,
    make_parser,
    run_cli,
)
from calib.find_cameras import CAPTURE_SCRIPT

TOOL = "check_lock"


def run(args, connect: remote_mod.Connect = remote_mod.ParamikoRemote) -> tuple[int, dict]:
    config = load(args.config)
    if args.cam not in config["camera_lock"]:
        raise ToolError(EXIT_BAD_CONFIG, f"--cam must be one of {sorted(k for k in config['camera_lock'] if not k.startswith('_'))}")
    path = config["calibration"]["cameras"][args.cam]["path"]
    if not path:
        raise ToolError(EXIT_BAD_CONFIG, f"camera path not set for {args.cam}; run calib.find_cameras first",
                        missing_keys=[f"calibration.cameras.{args.cam}.path"])
    remote = remote_mod.open_remote(config, args.host, connect)
    try:
        _, out, err = remote.run(remote_mod.capture_command(config, path, None), stdin=CAPTURE_SCRIPT.read_bytes())
    finally:
        remote.close()
    reply = remote_mod.last_json_line(out)
    if reply is None or "error" in reply:
        raise ToolError(EXIT_GATE_FAILED, f"could not read {args.cam}: "
                                          f"{(reply or {}).get('error') or err.strip()[-300:] or 'no reply'}")
    lock = config["camera_lock"][args.cam]
    diffs, photometric = lock_mod.compare(lock, reply)
    now = session_mod.now()
    previous = [e for e in lock_mod.read_events(args.calib_dir)
                if e["event"] == "photometric_change" and e.get("cam") == args.cam]
    if not previous or previous[-1].get("values") != photometric:
        lock_mod.add_event("photometric_change", now, args.calib_dir, cam=args.cam, values=photometric)
    fixed = (config.get("photometric") or {}).get(args.cam) or {}
    photo_diffs = lock_mod.photometric_diffs(fixed, reply)
    result = {"cam": args.cam, "geometry_ok": not diffs, "geometry_diffs": diffs, "photometric": photometric,
              "photometric_enforced": [k for k in lock_mod.PHOTOMETRIC_KEYS if fixed.get(k) is not None],
              "photometric_ok": not photo_diffs, "photometric_diffs": photo_diffs,
              "focus_lock": lock["focus"],
              "note": "focus \"fixed\" cannot be read from the camera; it is trusted"
                      if lock["focus"] == "fixed" else "autofocus must be off"}
    if diffs:
        lock_mod.add_event("geometry_mismatch", now, args.calib_dir, cam=args.cam, diffs=diffs)
        names = ", ".join(f"{args.cam}.{d['key']} (lock {d['locked']}, now {d['current']})" for d in diffs)
        raise ToolError(EXIT_BAD_CONFIG, f"geometry setting differs from camera_lock: {names}; calibrations "
                                         f"made with the lock are now stale", **result)
    if photo_diffs:
        lock_mod.add_event("photometric_mismatch", now, args.calib_dir, cam=args.cam, diffs=photo_diffs)
        names = ", ".join(f"photometric.{args.cam}.{d['key']} (fixed {d['fixed']}, now {d['current']})"
                          for d in photo_diffs)
        raise ToolError(EXIT_BAD_CONFIG, f"photometric setting differs from the fixed value: {names} (D40)",
                        **result)
    return EXIT_OK, result


def main(argv: list[str] | None = None, connect: remote_mod.Connect = remote_mod.ParamikoRemote) -> int:
    parser = make_parser(TOOL, "Compare one camera's settings with camera_lock.", host=True)
    parser.add_argument("--cam", required=True)
    parser.add_argument("--calib-dir", type=Path, help="where the event log is; default: calib/")
    return run_cli(TOOL, parser, partial(run, connect=connect), argv)


if __name__ == "__main__":
    raise SystemExit(main())
