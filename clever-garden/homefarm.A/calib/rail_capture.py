"""Rail calibration, steps 1 and 2: home the bridge, visit the rail positions, take the shots.

Purpose: positions every `rail_calibration.step_mm` over the full travel (one axis, x). Each
position is reached from -x (ascending pass) and, with `both_directions`, again from +x
(descending pass), each time starting `approach_mm` away, so backlash shows. At every visit
`shots_per_position` shots of both cameras, after the settle time. Ends at the park position.
Input: a `rail` session; config `motion`, `rail_calibration`; the active stereo calibration.
Output: `<session>/images/<cam>/<NNN>.jpg`, captures in `session.json`; JSON `positions`, `shots`.
`--home-only` homes the bridge, parks it and stops (to check homing first).
The first shot of each visit records the drives since the last shot (`drives`: direction,
seconds, duty) when the driver reports them (`DcRailDriver.last_drive`); `calib.solve --mode
rail` turns them into speed candidates (prompt 05 E).
Runs where the motion driver is. With `motion.driver` = "sim" a simulated rig must be passed
in from Python (tests). With "dc_timed" (D34) the bridge is homed by a timed drive (no limit
switch) and every `cmd_x_mm` is a timed estimate; the poses fitted from the markers are what
the rail model learns from. The real cameras are not wired to this tool yet.
On failure: a null config value -> exit code 4 naming the key; the session already has
captures -> exit code 4 (start a new session). The bridge is parked at the end, also after an
error (D25).

Use: python -m calib.rail_capture --config config/config.json --session <id>
"""

from pathlib import Path

from calib import bed_markers as markers_mod
from calib import board as board_mod
from calib import session as session_mod
from calib.common import (
    EXIT_BAD_CONFIG,
    EXIT_OK,
    ToolError,
    active_stereo,
    load,
    make_parser,
    require_values,
    run_cli,
)
from pi.hw.base import Camera, MotionDriver
from pi.hw.motion import PARK_KEYS, make_driver, park, rail_visits

TOOL = "rail_capture"
NO_CAMERAS = ("no camera source for the carriage: the real cameras are not wired to this tool "
              "yet, and a simulated rig is passed in from Python only (see tests/rig_synth.py)")


def run(args, driver: MotionDriver | None = None,
        cameras: dict[str, Camera] | None = None) -> tuple[int, dict]:
    config = load(args.config)
    folder = session_mod.session_dir(config, args.session)
    session = session_mod.read_session(folder)
    if session["mode"] != "rail":
        raise ToolError(EXIT_BAD_CONFIG, f"session mode is {session['mode']}, not rail")
    if session["captures"]:
        raise ToolError(EXIT_BAD_CONFIG, "this session already has captures; start a new rail session")
    markers_mod.settings(config, calib_dir=args.calib_dir)  # useless shots without measured markers
    require_values(config, PARK_KEYS)
    stereo = active_stereo(config, args.calib_dir)
    rail = config["rail_calibration"]
    visits = rail_visits(config)
    driver = driver or make_driver(config)

    driver.home()
    session_mod.log(folder, TOOL, f"homed, settle {driver.settle_s} s")
    try:
        if args.home_only:
            return EXIT_OK, {"session_id": session["session_id"], "homed": True, "positions": 0, "shots": 0,
                             "parked_x_mm": config["motion"]["park_x_mm"]}
        if cameras is None:
            raise ToolError(EXIT_BAD_CONFIG, NO_CAMERAS)
        cams = sorted(stereo["cameras"])
        for visit in visits:
            drives = []
            for target in (visit["approach_x_mm"], visit["cmd_x_mm"]):  # the second returns after settle_s
                if hasattr(driver, "last_drive"):
                    driver.last_drive = None
                driver.move_to(target)
                if getattr(driver, "last_drive", None):
                    drives.append(dict(driver.last_drive))
            for shot in range(rail["shots_per_position"]):
                index = len(session["captures"]) + 1
                entry = {"index": index, "pos_idx": visit["pos_idx"], "cmd_x_mm": visit["cmd_x_mm"],
                         "direction": visit["direction"], "shot": shot, "images": {}}
                if shot == 0 and drives:
                    entry["drives"] = drives
                for cam in cams:
                    path = folder / "images" / cam / f"{index:03d}.jpg"
                    path.parent.mkdir(parents=True, exist_ok=True)
                    board_mod.write_image(path, cameras[cam].capture())
                    entry["images"][cam] = {"file": path.relative_to(folder).as_posix()}
                session["captures"].append(entry)
            session_mod.write_session(folder, session)
    finally:
        parked = park(driver, config)
        session_mod.log(folder, TOOL, f"parked at x = {parked} mm")
    positions = len({v["pos_idx"] for v in visits})
    session_mod.log(folder, TOOL, f"{positions} positions, {len(visits)} visits, "
                                  f"{len(session['captures'])} shots")
    return EXIT_OK, {
        "session_id": session["session_id"],
        "homed": True,
        "positions": positions,
        "visits": len(visits),
        "both_directions": rail["both_directions"],
        "shots": len(session["captures"]),
        "settle_s": driver.settle_s,
        "parked_x_mm": parked,
        "stereo_calib_id": stereo["calib_id"],
        "next": "run calib.solve --mode rail",
    }


def main(argv: list[str] | None = None, driver: MotionDriver | None = None,
         cameras: dict[str, Camera] | None = None) -> int:
    parser = make_parser(TOOL, "Rail calibration: home, visit the rail positions, capture, park.",
                         session="required")
    parser.add_argument("--home-only", action="store_true", help="home the bridge, park it and stop")
    parser.add_argument("--calib-dir", type=Path, help="default: calib/ in the repository")
    return run_cli(TOOL, parser, lambda args: run(args, driver, cameras), argv)


if __name__ == "__main__":
    raise SystemExit(main())
