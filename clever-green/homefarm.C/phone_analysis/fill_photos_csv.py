"""Append a `photos.csv` row for every file in `raw/` that is not listed yet.

For a batch of photos that share the same values:
- the old Alocasia photos (decision C13): `--crop foliage --plant-id unknown`, cultivar and group
  left empty, the group set later on the label page;
- the tomato tray copies (decision C25): `--crop tomato --plant-id unknown --phone-model unknown
  --source-tag cropped_square_copy --name-regex <pattern>`, where the pattern reads the date, the
  time and the tray position from the file name.

`date_time` and `phone_model` come from each photo's EXIF when present; `--name-regex` and
`--phone-model` take precedence. The regex is matched against the file name without its extension
and may define the groups `date` (YYYYMMDD), `time` (HHMM), `tray_pos` and `series` (kept in `notes`).
The optional columns `source` and `tray_pos` are added to the header when a row needs them.
Existing rows are never changed; rows are only appended, in the file's own encoding.

Use: python -m phone_analysis.fill_photos_csv --config config/config.json --session <id> --crop foliage --plant-id unknown
"""

import argparse
import csv
import io
import re
from pathlib import Path

from phone_analysis import common, ingest
from phone_analysis.common import EXIT_BAD_CONFIG, EXIT_OK, ToolError
from phone_analysis.new_session import PHOTOS_COLUMNS

TOOL = "fill_photos_csv"
FILLED_COLUMNS = ["source", "tray_pos"]  # the optional columns this tool can fill; `catch_up` adds the others


def run(args: argparse.Namespace) -> tuple[int, dict]:
    config = common.load(args.config)
    session_dir = Path(args.session)
    if not session_dir.is_dir():
        session_dir = common.repo_path(config["paths"]["phone_root"]) / args.session
    raw_dir, csv_path = session_dir / "raw", session_dir / "photos.csv"
    if not raw_dir.is_dir() or not csv_path.is_file():
        raise ToolError(EXIT_BAD_CONFIG, f"not a session folder (needs raw/ and photos.csv): {session_dir}")
    try:
        pattern = re.compile(args.name_regex) if args.name_regex else None
    except re.error as exc:
        raise ToolError(EXIT_BAD_CONFIG, f"--name-regex is not a valid pattern: {exc}") from exc
    rows = ingest.read_rows(csv_path)
    listed = set()
    for row in rows:
        path, _ = ingest.find_photo(raw_dir, row["photo_id"])
        listed.add(path.name if path else row["photo_id"])
    data = csv_path.read_bytes()
    bom = data.startswith(b"\xef\xbb\xbf")
    try:
        text, encoding = data.decode("utf-8-sig"), "utf-8"
    except UnicodeDecodeError:
        text, encoding = data.decode("cp949"), "cp949"
    header = next(csv.reader(io.StringIO(text)))

    added, unreadable, unmatched, new_rows = [], [], [], []
    for path in sorted(p for p in raw_dir.iterdir() if p.is_file() and p.name not in listed):
        try:
            exif = ingest.read_meta(path)["exif"]
        except Exception as exc:  # listed anyway; the ingest reports it as unreadable
            exif = {}
            unreadable.append({"file": path.name, "reason": f"{type(exc).__name__}: {exc}"})
        named = {}
        if pattern is not None:
            match = pattern.match(path.stem)
            if match is None:
                unmatched.append(path.name)
                continue
            named = match.groupdict()
        date_time = (exif.get("date_time_original") or "").replace(":", "-", 2)
        if named.get("date"):
            d, t = named["date"], named.get("time") or ""
            date_time = f"{d[:4]}-{d[4:6]}-{d[6:8]}" + (f" {t[:2]}:{t[2:4]}" if t else "")
        values = {"photo_id": path.name, "date_time": date_time, "phone_model": args.phone_model or exif.get("phone_model") or "",
                  "plant_id": args.plant_id, "crop": args.crop, "cultivar": args.cultivar, "group": args.group, "distance_cm": "",
                  "light": args.light, "notes": args.notes or named.get("series") or "",
                  "source": args.source_tag, "tray_pos": named.get("tray_pos") or ""}
        new_rows.append({"row": len(rows) + len(new_rows) + 2, **values})
        added.append(path.name)
    if unmatched:
        raise ToolError(EXIT_BAD_CONFIG, f"{len(unmatched)} file name(s) do not match --name-regex; nothing was written",
                        unmatched=unmatched[:20])
    if added:
        ingest.check_rows(rows + new_rows)  # the ingest's own checks, before anything is written
        if any(r["source"] or r["tray_pos"] for r in new_rows) and not all(c in header for c in FILLED_COLUMNS):
            first, _, rest = text.partition("\n")  # only the header line gains the columns this tool fills
            header = header + [c for c in FILLED_COLUMNS if c not in header]
            text = ",".join(header) + "\n" + rest
        buffer = io.StringIO(newline="")
        writer = csv.writer(buffer, lineterminator="\n")
        for row in new_rows:
            writer.writerow([row.get(c, "") for c in header])
        text = text + ("" if text.endswith("\n") or not text else "\n") + buffer.getvalue()
        csv_path.write_bytes((b"\xef\xbb\xbf" if bom else b"") + text.encode(encoding))
    return EXIT_OK, {"session_id": session_dir.name, "rows_before": len(rows), "added": len(added),
                     "unreadable": unreadable, "columns": header, "photos_csv": csv_path.as_posix()}


def main(argv: list[str] | None = None) -> int:
    parser = common.make_parser(TOOL, "Append photos.csv rows for the files in raw/ that are not listed.")
    parser.add_argument("--session", required=True, help="session folder, or a session id under paths.phone_root")
    parser.add_argument("--crop", required=True, choices=ingest.CROPS)
    parser.add_argument("--plant-id", required=True, help=f"the same for every added row; '{ingest.UNKNOWN_PLANT}' = training only")
    parser.add_argument("--cultivar", default="")
    parser.add_argument("--group", default="", help="variegated | non_variegated | empty (set on the label page)")
    parser.add_argument("--light", default="")
    parser.add_argument("--notes", default="")
    parser.add_argument("--phone-model", default="", help="overrides the EXIF value, for example 'unknown'")
    parser.add_argument("--source-tag", default="", help="value of the optional `source` column, for example cropped_square_copy")
    parser.add_argument("--name-regex", default="", help="pattern for the file name without extension; groups date, time, tray_pos, series")
    return common.run_cli(TOOL, parser, run, argv)


if __name__ == "__main__":
    raise SystemExit(main())
