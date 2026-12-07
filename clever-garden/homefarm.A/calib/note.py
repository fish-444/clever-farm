"""Add a free-text note to a session (focus state, plate height, what the owner said).

Output: JSON `notes` (all notes of the session). The notes are copied into the result file.

Use: python -m calib.note --config config/config.json --session <id> --text "focus set and taped"
"""

from calib import session as session_mod
from calib.common import EXIT_OK, load, make_parser, run_cli

TOOL = "note"


def run(args) -> tuple[int, dict]:
    config = load(args.config)
    folder = session_mod.session_dir(config, args.session)
    session = session_mod.read_session(folder)
    session["notes"].append({"time": session_mod.now(), "text": args.text})
    session_mod.write_session(folder, session)
    session_mod.log(folder, TOOL, args.text)
    return EXIT_OK, {"session_id": args.session, "notes": session["notes"]}


def main(argv: list[str] | None = None) -> int:
    parser = make_parser(TOOL, "Add a note to a calibration session.", session="required")
    parser.add_argument("--text", required=True)
    return run_cli(TOOL, parser, run, argv)


if __name__ == "__main__":
    raise SystemExit(main())
