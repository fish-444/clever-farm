"""Create a calibration session folder.

Input: `--mode intrinsics|stereo|rail|flatfield|color`, optional `--square-mm` (the square size the owner measured
on the print). The measured size is stored in the session only; config is not changed.
Output: `<session_root>/<session_id>/session.json`; JSON `session_id` (`YYYYMMDD_HHMM_<mode>`).
On failure: session already exists or bad value -> exit code 4.

Use: python -m calib.new_session --config config/config.json --mode intrinsics --square-mm 35.1
"""

from datetime import datetime

from calib import lock as lock_mod
from calib import session as session_mod
from calib.common import (
    EXIT_BAD_CONFIG,
    EXIT_OK,
    ToolError,
    config_hash,
    load,
    make_parser,
    run_cli,
)

TOOL = "new_session"


def run(args) -> tuple[int, dict]:
    config = load(args.config)
    board = {k: v for k, v in config["calibration"]["board"].items() if not k.startswith("_")}
    if args.square_mm is not None:
        if args.square_mm <= 0:
            raise ToolError(EXIT_BAD_CONFIG, "--square-mm must be greater than 0")
        board["square_mm_measured"] = args.square_mm
    on_bridge = args.mode in ("rail", "flatfield", "color")  # taken with the cameras on the bridge
    mount_state = args.mount_state or ("mounted" if on_bridge else "unmounted")
    if args.mode == "stereo" and mount_state != "mounted":
        raise ToolError(EXIT_BAD_CONFIG, "cross-lane stereo needs the cameras mounted on the bridge: "
                                         "use --mount-state mounted")
    session_id = f"{datetime.now():%Y%m%d_%H%M}_{args.mode}"
    folder = session_mod.session_root(config) / session_id
    if folder.exists():
        raise ToolError(EXIT_BAD_CONFIG, f"session already exists: {folder}", session_id=session_id)
    folder.mkdir(parents=True)
    session_mod.write_session(folder, {
        "session_id": session_id,
        "mode": args.mode,
        "created": session_mod.now(),
        "config_hash": config_hash(args.config),
        "board": board,
        "mount_state": mount_state,
        "geometry": lock_mod.geometry(config, session_mod.cameras(config)),
        "notes": [],
        "captures": [],
    })
    session_mod.log(folder, TOOL, f"created, mode={args.mode}, "
                                  f"square_mm_measured={board['square_mm_measured']}")
    return EXIT_OK, {
        "session_id": session_id,
        "mode": args.mode,
        "folder": folder.as_posix(),
        "square_mm_measured": board["square_mm_measured"],
        "mount_state": mount_state,
    }


def main(argv: list[str] | None = None) -> int:
    parser = make_parser(TOOL, "Create a calibration session.")
    parser.add_argument("--mode", choices=session_mod.MODES, required=True)
    parser.add_argument("--square-mm", type=float, help="measured square size of the print, mm")
    parser.add_argument("--mount-state", choices=("unmounted", "mounted"),
                        help="cameras loose or mounted on the bridge; default: unmounted for "
                             "intrinsics, mounted for rail; stereo needs mounted")
    return run_cli(TOOL, parser, run, argv)


if __name__ == "__main__":
    raise SystemExit(main())
