"""Catch-up of a session's `photos.csv`: add the optional columns that later steps need and fill them.

    python -m phone_analysis.catch_up --config config/config.json --session <id> [--dry-run]

Columns (Step 3 rev 2, section 0; `new_session.OPTIONAL_COLUMNS`):

- `photo_class`, `view`: from the photo sort (`paths.sort_manifest_csv`, joined to the photo by the
  sha256 of the file through `paths.sort_inventory_csv`; a duplicate takes the row of its original).
  Only one of the four photo classes is taken over; `unlabelled`, `other`, ... leave the cell empty.
- `phone_make`: the EXIF make of the file.
- `tray_id`: the file-name end number of a tray photo, taken from the row's `tray_pos`.
- `tray_group`: the tray (1, 2, 3, ...) of that number, from `thresholds.split.tray_pos.groups`.

A cell that already holds a value is never changed, and no other column is touched. The sort tables
are read only. `photo_class` selects the analysis scope of the photo (`phone_analysis.scope`).
"""

import argparse
import csv
import io
from collections import Counter
from pathlib import Path

from phone_analysis import common, ingest, sources
from phone_analysis.common import EXIT_BAD_CONFIG, EXIT_OK, ToolError
from phone_analysis.new_session import OPTIONAL_COLUMNS

TOOL = "catch_up"
FILLED = ("photo_class", "view", "phone_make", "tray_id", "tray_group")


def _table(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    with open(path, encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def sorted_classes(config: dict) -> dict:
    """sha256 of a sorted file -> its row of the sort manifest (`class`, `view`, `label_source`)."""
    manifest = {r["file_id"]: r for r in _table(common.repo_path(config["paths"]["sort_manifest_csv"]))}
    by_sha = {}
    for row in _table(common.repo_path(config["paths"]["sort_inventory_csv"])):
        hit = manifest.get(row.get("dup_of") or row["file_id"]) or manifest.get(row["file_id"])
        if hit and row.get("sha256"):
            by_sha.setdefault(row["sha256"], hit)
    return by_sha


def tray_group_of(tray_pos: str, groups: list[list[int]]) -> str:
    for index, members in enumerate(groups):
        if tray_pos.isdigit() and int(tray_pos) in members:
            return str(index + 1)
    return ""


def run(args: argparse.Namespace) -> tuple[int, dict]:
    config = common.load(args.config)
    kind, session_dir = sources.resolve(config, args.session)
    if kind != "phone":
        raise ToolError(EXIT_BAD_CONFIG, f"--session must be a phone session, got a {kind} source")
    csv_path = session_dir / "photos.csv"
    data = csv_path.read_bytes()
    bom = data.startswith(b"\xef\xbb\xbf")
    try:
        text, encoding = data.decode("utf-8-sig"), "utf-8"
    except UnicodeDecodeError:
        text, encoding = data.decode("cp949"), "cp949"
    table = list(csv.reader(io.StringIO(text, newline="")))
    if not table:
        raise ToolError(EXIT_BAD_CONFIG, f"{csv_path} is empty")
    header = [c.strip() for c in table[0]]
    new_header = header + [c for c in OPTIONAL_COLUMNS if c in FILLED and c not in header]
    classes = sorted_classes(config)
    groups = config["thresholds"]["split"]["tray_pos"]["groups"]

    filled, sort_result, by_class, out_rows = Counter(), Counter(), Counter(), []
    for cells in table[1:]:
        row = dict(zip(header, cells))
        if not any(v.strip() for v in row.values()):
            out_rows.append(cells)
            continue
        new = {}
        path, _ = ingest.find_photo(session_dir / "raw", (row.get("photo_id") or "").strip())
        if path is None:
            sort_result["file_not_found"] += 1
        else:
            try:
                meta = ingest.read_meta(path)
            except Exception:  # the ingest reports an unreadable file; nothing is filled for it here
                meta = None
                sort_result["unreadable"] += 1
            if meta is not None:
                new["phone_make"] = meta["exif"].get("make") or ""
                hit = classes.get(meta["sha256"])
                if hit is None:
                    sort_result["not_in_sort"] += 1
                elif hit["class"] not in ingest.PHOTO_CLASSES:
                    sort_result[f"sort_class_{hit['class']}"] += 1
                elif row.get("crop") and not hit["class"].startswith(row["crop"].strip()):
                    sort_result["sort_class_does_not_fit_crop"] += 1
                else:
                    sort_result[f"label_source_{hit['label_source']}"] += 1
                    new["photo_class"], new["view"] = hit["class"], hit.get("view") or ""
        tray_pos = (row.get("tray_pos") or "").strip()
        new["tray_id"] = tray_pos if tray_pos.isdigit() else ""
        new["tray_group"] = tray_group_of(tray_pos, groups)
        for column, value in new.items():
            if value and not (row.get(column) or "").strip():  # never overwrite a value that is already there
                row[column] = value
                filled[column] += 1
        by_class[(row.get("photo_class") or "").strip() or "(empty)"] += 1
        out_rows.append([row.get(c, "") for c in new_header])

    changed = bool(filled) or new_header != header
    if changed and not args.dry_run:
        buffer = io.StringIO(newline="")
        writer = csv.writer(buffer, lineterminator="\n")
        writer.writerow(new_header)
        writer.writerows(out_rows)
        ingest.check_rows(ingest_rows(buffer.getvalue()))  # the ingest's own checks, before anything is written
        csv_path.write_bytes((b"\xef\xbb\xbf" if bom else b"") + buffer.getvalue().encode(encoding))
    return EXIT_OK, {"session_id": session_dir.name, "rows": len(out_rows), "columns_added": [c for c in new_header if c not in header],
                     "cells_filled": dict(filled), "photo_class": dict(by_class), "sort_join": dict(sort_result),
                     "written": changed and not args.dry_run, "photos_csv": csv_path.as_posix()}


def ingest_rows(text: str) -> list[dict]:
    reader = csv.DictReader(io.StringIO(text, newline=""))
    rows = []
    for row in reader:
        values = {c: (row.get(c) or "").strip() for c in reader.fieldnames}
        if any(values.values()):
            rows.append({"row": reader.line_num, **{c: values.get(c, "") for c in ingest.PHOTOS_COLUMNS + OPTIONAL_COLUMNS}})
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = common.make_parser(TOOL, "Add and fill the photo_class / view / phone_make / tray_id / tray_group columns of photos.csv.")
    parser.add_argument("--session", required=True, help="session folder, or a session id under paths.phone_root")
    parser.add_argument("--dry-run", action="store_true", help="report what would be filled, write nothing")
    return common.run_cli(TOOL, parser, run, argv)


if __name__ == "__main__":
    raise SystemExit(main())
