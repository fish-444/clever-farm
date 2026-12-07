"""Ingest one phone session: check `photos.csv`, learn new cultivars, write `photos_meta.json`.

Input: a session folder holding `raw/` (the original photos) and `photos.csv` (one row per photo,
written by the owner; UTF-8 or the Excel default cp949).
What it does, and nothing else:
- every row: `photo_id`, `plant_id` and `crop` are required; foliage rows also need `cultivar` and
  `group`. `photo_id` is the file name in `raw/`; the extension may be left out.
  Exception: a foliage row with `plant_id` = `unknown` (an old photo of an unidentified plant) may
  leave `cultivar` and `group` empty; the group is then set on the label page.
- a cultivar seen for the first time is stored in the config `cultivars` with its group. The same
  cultivar with another group stops the tool; nothing is written.
- every listed photo is read with its EXIF orientation applied; size and EXIF go to
  `photos_meta.json`. `raw/` is never written.
There is no quality gate. A photo that is missing or cannot be read stays in `photos_meta.json`
with a `status` and a `reason`.
Output: `<session>/photos_meta.json`, the config `cultivars` block, one JSON line.
Exit codes: 0 ok; 1 at least one listed photo is missing or unreadable (files are still written);
4 bad config, session or `photos.csv` (nothing is written).

Use: python -m phone_analysis.ingest --config config/config.json --session <dir or session id>
"""

import argparse
import csv
import hashlib
import io
from collections import Counter
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageOps

from phone_analysis import common
from phone_analysis.common import EXIT_BAD_CONFIG, EXIT_GATE_FAILED, EXIT_OK, ToolError
from phone_analysis.new_session import OPTIONAL_COLUMNS, PHOTOS_COLUMNS

TOOL = "ingest"
CROPS = ("tomato", "foliage")
PHOTO_CLASSES = ("tomato_individual", "tomato_whole", "foliage_individual", "foliage_whole")  # as phone_analysis.scope
GROUPS = ("variegated", "non_variegated")
NO_GROUP = "n/a"  # the group of a tomato row
UNKNOWN_PLANT = "unknown"  # plant_id of a photo whose plant is not identified (decision C13): training only

EXIF_IFD = 0x8769
ORIENTATION = 0x0112
# EXIF tags kept in photos_meta.json: name -> (tag, in the Exif sub-IFD)
EXIF_TAGS = {
    "make": (0x010F, False),
    "phone_model": (0x0110, False),
    "date_time_original": (0x9003, True),
    "lens_model": (0xA434, True),
    "focal_length_mm": (0x920A, True),
    "focal_length_35mm": (0xA405, True),
    "exposure_time_s": (0x829A, True),
    "f_number": (0x829D, True),
    "iso": (0x8827, True),
    "white_balance_mode": (0xA403, True),
}
WHITE_BALANCE = {0: "auto", 1: "manual"}


def read_rows(csv_path: Path) -> list[dict]:
    """The rows of photos.csv, each with `row` = its line number in the file (header = 1)."""
    data = csv_path.read_bytes()
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:  # "CSV (comma delimited)" saved by Excel on Korean Windows
        try:
            text = data.decode("cp949")
        except UnicodeDecodeError as exc:
            raise ToolError(EXIT_BAD_CONFIG, f"{csv_path} is neither UTF-8 nor cp949") from exc
    reader = csv.DictReader(io.StringIO(text, newline=""))
    missing = [c for c in PHOTOS_COLUMNS if c not in (reader.fieldnames or [])]
    if missing:
        raise ToolError(EXIT_BAD_CONFIG, f"{csv_path} lacks column(s): {', '.join(missing)}",
                        missing_columns=missing)
    rows = []
    for row in reader:
        values = {c: (row.get(c) or "").strip() for c in PHOTOS_COLUMNS + OPTIONAL_COLUMNS}  # an absent optional column reads as ""
        if any(values.values()):  # skip fully empty lines
            rows.append({"row": reader.line_num, **values})
    return rows


def check_rows(rows: list[dict]) -> None:
    """Required fields and allowed values; lists every bad row. Tomato `group` becomes `n/a`."""
    bad = []
    seen = Counter(r["photo_id"] for r in rows)
    for r in rows:
        problems = [f"{field} is empty" for field in ("photo_id", "plant_id", "crop") if not r[field]]
        if r["photo_id"] and seen[r["photo_id"]] > 1:
            problems.append("photo_id is listed more than once")
        for column in ("tray_pos", "tray_id", "tray_group"):
            if r.get(column) and not r[column].isdigit():
                problems.append(f"{column} must be a whole number, got {r[column]!r}")
        if r.get("photo_class") and r["photo_class"] not in PHOTO_CLASSES:
            problems.append(f"photo_class must be empty or one of {', '.join(PHOTO_CLASSES)}, got {r['photo_class']!r}")
        elif r.get("photo_class") and r["crop"] and not r["photo_class"].startswith(r["crop"]):
            problems.append(f"photo_class {r['photo_class']!r} does not fit crop {r['crop']!r}")
        if r["crop"] and r["crop"] not in CROPS:
            problems.append(f"crop must be one of {', '.join(CROPS)}, got {r['crop']!r}")
        if r["crop"] == "foliage" and r["plant_id"] == UNKNOWN_PLANT:
            # an old photo of an unidentified plant: training only; the owner sets the group on the label page
            if r["group"] and r["group"] not in GROUPS:
                problems.append(f"group must be empty or one of {', '.join(GROUPS)}, got {r['group']!r}")
        elif r["crop"] == "foliage":
            if not r["cultivar"]:
                problems.append("cultivar is empty (required for foliage)")
            if r["group"] not in GROUPS:
                problems.append(f"group must be one of {', '.join(GROUPS)} for foliage, got {r['group']!r}")
        elif r["crop"] == "tomato":
            if r["group"] not in ("", NO_GROUP):
                problems.append(f"group must be {NO_GROUP} or empty for tomato, got {r['group']!r}")
            r["group"] = NO_GROUP
        if problems:
            bad.append({"row": r["row"], "photo_id": r["photo_id"], "problems": problems})
    if bad:
        raise ToolError(EXIT_BAD_CONFIG, f"photos.csv: {len(bad)} bad row(s), first is row {bad[0]['row']}: "
                                         f"{bad[0]['problems'][0]}", bad_rows=bad)


def new_cultivars(rows: list[dict], known: dict, session_id: str) -> dict:
    """Cultivars not yet in the config. The same cultivar with two groups is an error."""
    added: dict = {}
    for r in rows:
        name = r["cultivar"]
        if not name or not r["group"]:  # no name, or an unknown-plant row whose group the page will set
            continue
        entry = known.get(name) or added.get(name)
        if entry is None:
            added[name] = {"group": r["group"], "crop": r["crop"], "first_seen": session_id}
        elif entry["group"] != r["group"]:
            raise ToolError(
                EXIT_BAD_CONFIG,
                f"group conflict in photos.csv row {r['row']}: cultivar {name!r} is {r['group']!r} here "
                f"but {entry['group']!r} since session {entry['first_seen']}",
                row=r["row"], photo_id=r["photo_id"], cultivar=name, group=r["group"],
                known_group=entry["group"], known_since=entry["first_seen"])
    return added


def find_photo(raw_dir: Path, photo_id: str) -> tuple[Path | None, str | None]:
    """The file in `raw/` for a photo_id (file name, extension optional), or the reason it is not found."""
    if "/" in photo_id or "\\" in photo_id:
        return None, "photo_id must be a file name in raw/, not a path"
    exact = raw_dir / photo_id
    if exact.is_file():
        return exact, None
    matches = sorted(p for p in raw_dir.iterdir() if p.is_file() and p.stem == photo_id)
    if len(matches) == 1:
        return matches[0], None
    if matches:
        return None, "more than one file in raw/ has this name: " + ", ".join(p.name for p in matches)
    return None, "file not found in raw/"


def _number(value: object) -> float | int | None:
    if isinstance(value, tuple):
        value = value[0] if value else None
    try:
        number = float(value)
    except (TypeError, ValueError, ZeroDivisionError):
        return None
    return int(number) if number.is_integer() else round(number, 6)


def read_meta(path: Path) -> dict:
    """Size (after the EXIF orientation), EXIF values and sha256 of one photo. Read only."""
    with Image.open(path) as image:
        image.load()  # decode fully, so a truncated file is reported here
        exif = image.getexif()
        sub = exif.get_ifd(EXIF_IFD)
        width, height = ImageOps.exif_transpose(image).size
        image_format = image.format
    values = {}
    for name, (tag, in_sub) in EXIF_TAGS.items():
        value = (sub if in_sub else exif).get(tag)
        if isinstance(value, bytes):
            value = value.decode("ascii", "replace")
        values[name] = value.strip("\x00 ") or None if isinstance(value, str) else _number(value)
    values["white_balance_mode"] = WHITE_BALANCE.get(values["white_balance_mode"])
    return {"format": image_format, "width": width, "height": height,
            "exif_orientation": _number(exif.get(ORIENTATION)),
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "exif": values}


def ingest(config: dict, config_path: Path, session_dir: Path) -> tuple[int, dict]:
    raw_dir, csv_path = session_dir / "raw", session_dir / "photos.csv"
    if not raw_dir.is_dir() or not csv_path.is_file():
        raise ToolError(EXIT_BAD_CONFIG, f"not a session folder (needs raw/ and photos.csv): {session_dir}")
    session_id = session_dir.name
    rows = read_rows(csv_path)
    if not rows:
        raise ToolError(EXIT_BAD_CONFIG, f"{csv_path} has no rows")
    check_rows(rows)
    added = new_cultivars(rows, config["cultivars"], session_id)

    photos, problems, used = [], [], set()
    for r in rows:
        entry = {"photo_id": r["photo_id"], "row": r["row"], "plant_id": r["plant_id"], "file": None,
                 "status": "ok", "reason": None}
        path, reason = find_photo(raw_dir, r["photo_id"])
        if path is None:
            entry.update(status="missing", reason=reason)
        else:
            entry["file"] = f"raw/{path.name}"
            used.add(path.name)
            try:
                entry.update(read_meta(path))
            except Exception as exc:  # Pillow raises many types; the reason is kept, the row is not dropped
                entry.update(status="unreadable", reason=f"{type(exc).__name__}: {exc}")
        if entry["status"] != "ok":
            problems.append({k: entry[k] for k in ("row", "photo_id", "status", "reason")})
        photos.append(entry)

    limit = config["capture"]["max_photos_per_plant"]
    per_plant = Counter(r["plant_id"] for r in rows)
    over_limit = {plant: n for plant, n in sorted(per_plant.items()) if n > limit and plant != UNKNOWN_PLANT}
    unlisted = sorted(p.name for p in raw_dir.iterdir() if p.is_file() and p.name not in used)

    meta_path = session_dir / "photos_meta.json"
    common.write_json(meta_path, {
        "session_id": session_id,
        "ingested_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "note": "width/height are after the EXIF orientation; raw/ is never modified; "
                "no scale and no colour correction in this flow",
        "photos": photos,
        "unlisted_files": unlisted,
    })
    if added:
        config["cultivars"].update(added)
        common.save_config(config_path, config)

    # COMMON section 1: photos are counted per device, so that the owner can decide on external validation later
    devices = Counter(" ".join(v for v in (e.get("exif", {}).get("make"), e.get("exif", {}).get("phone_model")) if v) or "unknown"
                      for e in photos if e["status"] == "ok")
    result = {"session_id": session_id, "photos": len(photos), "ok_photos": len(photos) - len(problems),
              "photos_per_device": dict(sorted(devices.items())),
              "problems": problems, "plants": len(per_plant), "new_cultivars": added,
              "over_photo_limit": over_limit, "unlisted_files": unlisted,
              "photos_meta": meta_path.as_posix()}
    if problems:
        return EXIT_GATE_FAILED, {"error": f"{len(problems)} listed photo(s) missing or unreadable", **result}
    return EXIT_OK, result


def run(args: argparse.Namespace) -> tuple[int, dict]:
    config = common.load(args.config)
    session_dir = Path(args.session)
    if not session_dir.is_dir():  # a bare session id
        session_dir = common.repo_path(config["paths"]["phone_root"]) / args.session
    return ingest(config, args.config, session_dir)


def main(argv: list[str] | None = None) -> int:
    parser = common.make_parser(TOOL, "Check a phone session and write photos_meta.json.")
    parser.add_argument("--session", required=True, help="session folder, or a session id under paths.phone_root")
    return common.run_cli(TOOL, parser, run, argv)


if __name__ == "__main__":
    raise SystemExit(main())
