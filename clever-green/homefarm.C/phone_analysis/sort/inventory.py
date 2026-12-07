"""Inventory of every source file -> data/sorted/inventory.csv (+ small JPG previews).

Sources are only read. Previews are written to data/sorted/previews/, never next to originals.
Usage: python -m phone_analysis.sort.inventory --config config/config.json [--sources PATH] [--force]
"""

import hashlib
from collections import defaultdict
from pathlib import Path

from PIL import Image, ImageOps

from phone_analysis.common import (EXIT_BAD_CONFIG, EXIT_OK, ToolError, load, make_parser,
                                   read_image, run_cli)
from phone_analysis.sort.common import (SOURCES_PATH, inventory_path, load_sources, previews_dir,
                                        write_csv)

COLUMNS = ["file_id", "source", "path", "ext", "bytes", "sha256", "kind", "width", "height",
           "exif_datetime", "exif_model", "dup_of", "flags", "error"]

_EXIF_IFD = 0x8769
_TAG_DATETIME_ORIGINAL, _TAG_DATETIME, _TAG_MODEL = 36867, 306, 272


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _kind(ext: str, cfg: dict) -> str:
    if ext in cfg["video_ext"]:
        return "video"
    return "image" if ext in cfg["image_ext"] else "other"


def _image_info(path: Path) -> dict:
    """width, height and EXIF datetime / model; raises on an unreadable image."""
    with Image.open(path) as image:  # HEIC opener is registered by phone_analysis.common
        image.load()
        exif = image.getexif()
        taken = exif.get_ifd(_EXIF_IFD).get(_TAG_DATETIME_ORIGINAL) or exif.get(_TAG_DATETIME)
        return {"width": image.width, "height": image.height,
                "exif_datetime": str(taken) if taken else "",
                "exif_model": str(exif.get(_TAG_MODEL) or "").strip()}


def _walk(source: dict, cfg: dict) -> list[Path]:
    root = Path(source["path"])
    if not root.is_dir():
        raise ToolError(EXIT_BAD_CONFIG, f"source folder not found: {source['name']}: {root}")
    skip = set(source.get("exclude_subdirs", []))
    return sorted((p for p in root.rglob("*")
                   if p.is_file() and not skip & set(p.relative_to(root).parts[:-1])),
                  key=lambda p: str(p).lower())


def scan(cfg: dict) -> list[dict]:
    rows: list[dict] = []
    for source in cfg["sources"]:
        if not source.get("enabled"):
            continue
        for number, path in enumerate(_walk(source, cfg), start=1):
            ext = path.suffix.lower()
            row = {"file_id": f"{source['id_prefix']}{number:04d}", "source": source["name"],
                   "path": str(path), "ext": ext, "bytes": path.stat().st_size,
                   "sha256": sha256_of(path), "kind": _kind(ext, cfg), "width": "", "height": "",
                   "exif_datetime": "", "exif_model": "", "dup_of": "", "flags": "", "error": ""}
            if row["kind"] == "other":
                row["error"] = "not_image_or_video"
            elif row["bytes"] == 0:
                row["error"] = "empty_file"
            elif row["kind"] == "image":
                try:
                    row.update(_image_info(path))
                except Exception as exc:  # unreadable files are listed, never dropped
                    row["error"] = f"unreadable: {type(exc).__name__}: {exc}"[:200]
            rows.append(row)
    return rows


def mark_duplicates(rows: list[dict]) -> None:
    """Same sha256 -> the first row (source order, then path) stays main; the rest get dup_of.
    The same file name with different content in main rows -> both kept, flagged."""
    first: dict[str, str] = {}
    for row in rows:
        if row["bytes"] == 0:
            continue  # empty files all share one hash; they are errors, not duplicates
        if row["sha256"] in first:
            row["dup_of"] = first[row["sha256"]]
        else:
            first[row["sha256"]] = row["file_id"]
    by_name: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        if not row["dup_of"] and row["bytes"] > 0:
            by_name[Path(row["path"]).name.lower()].append(row)
    for group in by_name.values():
        if len({r["sha256"] for r in group}) > 1:
            for row in group:
                row["flags"] = "same_name_diff_content"


def make_previews(rows: list[dict], cfg: dict, force: bool = False) -> int:
    out = previews_dir(cfg)
    out.mkdir(parents=True, exist_ok=True)
    made = 0
    for row in rows:
        if row["kind"] != "image" or row["dup_of"] or row["error"]:
            continue
        target = out / f"{row['file_id']}.jpg"
        if target.exists() and not force:
            continue
        image = ImageOps.exif_transpose(read_image(Path(row["path"]))).convert("RGB")
        image.thumbnail((cfg["preview_px"], cfg["preview_px"]))
        image.save(target, "JPEG", quality=85)
        made += 1
    return made


def run(args) -> tuple[int, dict]:
    load(args.config)  # validates the shared config like every other tool
    cfg = load_sources(args.sources)
    rows = scan(cfg)
    mark_duplicates(rows)
    write_csv(inventory_path(cfg), COLUMNS, rows)
    previews = 0 if args.no_previews else make_previews(rows, cfg, args.force)
    per_source: dict[str, dict] = {}
    for row in rows:
        s = per_source.setdefault(row["source"], {"files": 0, "images": 0, "videos": 0, "other": 0,
                                                   "duplicates": 0, "unreadable": 0})
        s["files"] += 1
        s[{"image": "images", "video": "videos", "other": "other"}[row["kind"]]] += 1
        s["duplicates"] += bool(row["dup_of"])
        s["unreadable"] += bool(row["error"] and row["kind"] != "other")
    return EXIT_OK, {"inventory": str(inventory_path(cfg)), "files": len(rows),
                     "main_files": sum(not r["dup_of"] for r in rows),
                     "same_name_diff_content": sum(r["flags"] == "same_name_diff_content"
                                                   for r in rows),
                     "previews_written": previews, "per_source": per_source}


def main(argv: list[str] | None = None) -> int:
    parser = make_parser("sort.inventory", "Inventory of the photo sources (read only).")
    parser.add_argument("--sources", type=Path, default=SOURCES_PATH)
    parser.add_argument("--force", action="store_true", help="rewrite existing previews")
    parser.add_argument("--no-previews", action="store_true")
    return run_cli("sort.inventory", parser, run, argv)


if __name__ == "__main__":
    raise SystemExit(main())
