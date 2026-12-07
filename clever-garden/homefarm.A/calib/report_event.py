"""Write an owner-reported event to the calibration event log (`calib/calib_events.jsonl`).

Events the owner reports: `refocus`, `knock` (a camera or the bridge was knocked), `mounted`
(cameras mounted on the bridge), `frame_height_changed`, `strip_moved` (a marker strip moved or
was reprinted). `calib.status` then shows which calibration stage is stale and what to redo.
Output: JSON `event`, `time`, and the stage report after the event.

Use: python -m calib.report_event --config config/config.json --event refocus [--cam cam01] [--text "..."]
"""

from pathlib import Path

from calib import lock as lock_mod
from calib import session as session_mod
from calib.common import EXIT_OK, load, make_parser, run_cli
from calib.stages import stage_report

TOOL = "report_event"
OWNER_EVENTS = ("refocus", "knock", "mounted", "frame_height_changed", "strip_moved")


def run(args) -> tuple[int, dict]:
    config = load(args.config)
    detail = {k: v for k, v in (("cam", args.cam), ("text", args.text)) if v}
    entry = lock_mod.add_event(args.event, session_mod.now(), args.calib_dir, **detail)
    return EXIT_OK, {**entry, **stage_report(config, args.calib_dir)}


def main(argv: list[str] | None = None) -> int:
    parser = make_parser(TOOL, "Record an owner-reported event for the calibration status.")
    parser.add_argument("--event", choices=OWNER_EVENTS, required=True)
    parser.add_argument("--cam", help="the camera concerned, if one")
    parser.add_argument("--text", help="free text")
    parser.add_argument("--calib-dir", type=Path, help="default: calib/ in the repository")
    return run_cli(TOOL, parser, run, argv)


if __name__ == "__main__":
    raise SystemExit(main())
