"""Run a planned scan: move, settle, capture both cameras, park.

A manual command; it is not scheduled. Runs where the bridge is (the Pi). For now it runs only
with a simulated rig passed in from Python (tests): the bridge drive exists ("dc_timed", D34;
positions are timed estimates, per-shot poses come from the markers) but the camera control
calls are not written yet.
Steps: check the camera geometry settings against `camera_lock` (refuse on a difference, D26);
home; lock exposure / white balance at the values the automatic mode has now
(`scan.lock_exposure`, `scan.lock_white_balance`); for each position of `plan.csv`: move,
wait `motion.settle_s`, capture cam01 then cam02, read the carriage sensor once if
`scan.carriage_sensor` is set (`aht_upper`, on the bridge, since 2026-11-21); restore the cameras;
park the bridge (D25), also after an error.
Output: `<scan>/images/<cam>/<pos_idx>.jpg` and `<scan>/manifest.csv` (one row per image;
`pose_source` and `pose_reproj_px` stay empty, `scan.poses` works them out on the PC).
`clock_synced`: 1 or 0 from `pi.clock.clock_synced` (no RTC, on hold; D33).
On failure: null config value or undecided hardware -> exit code 4; geometry setting differs
from the lock -> exit code 4 naming the key; a manifest already exists -> exit code 4 (photos
are never overwritten). A failed sensor read leaves `temp_c`, `rh_pct` empty and the scan goes on.

Use: python3 -m scan.run --config config/config.json --scan <id> [--root <folder>]
"""

import hashlib
from collections.abc import Callable

from calib import board as board_mod
from calib import lock as lock_mod
from calib import session as session_mod
from calib.common import (
    EXIT_BAD_CONFIG,
    EXIT_OK,
    ToolError,
    load,
    require_values,
    run_cli,
)
from pi.clock import clock_synced
from pi.hw.base import Camera, MotionDriver, TempHumSensor
from pi.hw.motion import PARK_KEYS, make_driver, park
from scan import common

TOOL = "run"
NO_HARDWARE = ("no cameras for the bridge: the real ones are not wired to this tool yet, and a "
               "simulated rig is passed in from Python only (see tests/rig_synth.py)")
LOCKS = (("lock_exposure", "auto_exposure"), ("lock_white_balance", "auto_white_balance"))


def check_geometry(config: dict, cameras: dict[str, Camera]) -> None:
    """Refuse when a camera's geometry setting differs from `camera_lock` (names the key)."""
    diffs = {}
    for cam, camera in cameras.items():
        found, _ = lock_mod.compare(config["camera_lock"][cam], camera.get_controls())
        if found:
            diffs[cam] = found
    if diffs:
        names = ", ".join(f"{cam}.{d['key']} (lock {d['locked']}, now {d['current']})"
                          for cam, found in diffs.items() for d in found)
        raise ToolError(EXIT_BAD_CONFIG, f"camera geometry differs from camera_lock: {names}",
                        geometry_diffs=diffs)


def lock_cameras(scan_cfg: dict, cameras: dict[str, Camera]) -> tuple[dict, dict]:
    """Switch the chosen automatic controls off at their current values. Returns (before, used)."""
    before, used = {}, {}
    for cam, camera in cameras.items():
        before[cam] = camera.get_controls()
        manual = {auto: False for lock, auto in LOCKS if scan_cfg[lock]}
        if scan_cfg["lock_exposure"]:
            manual["exposure"] = before[cam]["exposure"]
        if scan_cfg["lock_white_balance"]:
            manual["white_balance"] = before[cam]["white_balance"]
        if manual:
            camera.set_controls(manual)
        used[cam] = camera.get_controls()
    return before, used


def run(args, driver: MotionDriver | None = None, cameras: dict[str, Camera] | None = None,
        sensor: TempHumSensor | None = None, clock: Callable[[], int] = clock_synced) -> tuple[int, dict]:
    config = load(args.config)
    folder = common.scan_dir(config, args)
    if (folder / common.MANIFEST_FILE).exists():
        raise ToolError(EXIT_BAD_CONFIG, f"this scan has already run: {folder / common.MANIFEST_FILE}")
    require_values(config, PARK_KEYS)
    plan = common.read_csv(folder / common.PLAN_FILE)
    driver = driver or make_driver(config)
    if cameras is None:
        raise ToolError(EXIT_BAD_CONFIG, NO_HARDWARE)
    check_geometry(config, cameras)

    scan_cfg = config["scan"]
    read_sensor = scan_cfg["carriage_sensor"] is not None and sensor is not None
    synced = clock()
    rows, sensor_failures = [], 0
    driver.home()
    before, used = {}, {}
    try:
        before, used = lock_cameras(scan_cfg, cameras)
        for position in plan:
            driver.move_to(float(position["cmd_x_mm"]))  # returns after settle_s
            shots = []
            for cam in sorted(cameras):  # one after the other, never both streams at once
                path = folder / "images" / cam / f"{int(position['pos_idx']):03d}.jpg"
                path.parent.mkdir(parents=True, exist_ok=True)
                board_mod.write_image(path, cameras[cam].capture())
                shots.append((cam, path, session_mod.now()))
            temp_c = rh_pct = None
            if read_sensor:
                try:
                    temp_c, rh_pct = sensor.read()
                except (OSError, RuntimeError):
                    sensor_failures += 1
            for cam, path, timestamp in shots:
                rows.append({
                    "scan_id": args.scan, "pos_idx": position["pos_idx"],
                    "cmd_x_mm": position["cmd_x_mm"],
                    "cam_id": cam, "file": path.relative_to(folder).as_posix(),
                    "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                    "timestamp": timestamp, "clock_synced": synced,
                    "exposure": used[cam]["exposure"], "wb": used[cam]["white_balance"],
                    "temp_c": temp_c, "rh_pct": rh_pct,
                })
    finally:
        for cam, values in before.items():
            cameras[cam].set_controls(values)
        if rows:
            common.write_csv(folder / common.MANIFEST_FILE, common.MANIFEST_COLUMNS, rows)
        parked = park(driver, config)
    return EXIT_OK, {
        "scan_id": args.scan,
        "positions": len(plan),
        "images": len(rows),
        "manifest_file": (folder / common.MANIFEST_FILE).as_posix(),
        "clock_synced": synced,
        "locked": {cam: {k: used[cam][k] for k in ("exposure", "white_balance")} for cam in used},
        "lock_exposure": scan_cfg["lock_exposure"],
        "lock_white_balance": scan_cfg["lock_white_balance"],
        "sensor_read": read_sensor,
        "sensor_failures": sensor_failures,
        "settle_s": driver.settle_s,
        "parked_x_mm": parked,
        "next": "on the PC: scan.poses, scan.bundle_adjust, then scan.export_colmap",
    }


def main(argv: list[str] | None = None, **rig) -> int:
    parser = common.parser(TOOL, "Run a planned scan (manual command).")
    return run_cli(TOOL, parser, lambda args: run(args, **rig), argv)


if __name__ == "__main__":
    raise SystemExit(main())
