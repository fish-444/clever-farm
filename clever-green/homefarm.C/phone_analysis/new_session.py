"""Create an empty phone session: `<paths.phone_root>/<session_id>/raw/` and `photos.csv`.

Output: the folder, and a `photos.csv` holding only the header row (UTF-8 with BOM, so Excel
shows Korean notes correctly).
On failure: the session folder already exists, or the id is not a plain folder name -> exit 4.
Nothing existing is overwritten.

Use: python -m phone_analysis.new_session --config config/config.json [--session <id>]
"""

import argparse
import re
from datetime import datetime

from phone_analysis.common import EXIT_BAD_CONFIG, EXIT_OK, ToolError, load, make_parser, repo_path, run_cli

TOOL = "new_session"
PHOTOS_COLUMNS = ["photo_id", "date_time", "phone_model", "plant_id", "crop", "cultivar", "group",
                  "distance_cm", "light", "notes"]
# Optional columns, present only in sessions that need them (decision C25):
# `source`: what kind of file this is when it is not the phone's original (for example cropped_square_copy);
# `tray_pos`: the position number of a tray photo (1-9), used to split by tray instead of by plant.
# COMMON section 3 (rev 6): `photo_class`: tomato_individual | tomato_whole | foliage_individual | foliage_whole, from the
#   photo sort (it selects the analysis scope); `view`: from the photo sort; `phone_make`: EXIF make; `tray_id`: the file-name
#   end number of a tray photo (the same number as `tray_pos`); `tray_group`: the tray (1-3) that number is in.
#   These five are filled by `phone_analysis.catch_up`, which never overwrites a value.
OPTIONAL_COLUMNS = ["source", "tray_pos", "photo_class", "view", "phone_make", "tray_id", "tray_group"]


def run(args: argparse.Namespace) -> tuple[int, dict]:
    config = load(args.config)
    session_id = args.session or f"{datetime.now():%Y%m%d_%H%M%S}"
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", session_id):
        raise ToolError(EXIT_BAD_CONFIG, f"session id must be a plain folder name, got {session_id!r}")
    folder = repo_path(config["paths"]["phone_root"]) / session_id
    if folder.exists():
        raise ToolError(EXIT_BAD_CONFIG, f"session already exists: {folder}")
    (folder / "raw").mkdir(parents=True)
    csv_path = folder / "photos.csv"
    csv_path.write_text(",".join(PHOTOS_COLUMNS) + "\n", encoding="utf-8-sig", newline="\n")
    return EXIT_OK, {"session_id": session_id, "session_dir": folder.as_posix(),
                     "raw_dir": (folder / "raw").as_posix(), "photos_csv": csv_path.as_posix()}


def main(argv: list[str] | None = None) -> int:
    parser = make_parser(TOOL, "Create an empty phone session folder.")
    parser.add_argument("--session", help="session id; default: now as YYYYMMDD_HHMMSS")
    return run_cli(TOOL, parser, run, argv)


if __name__ == "__main__":
    raise SystemExit(main())
