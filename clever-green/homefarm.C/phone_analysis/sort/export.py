"""Copy the files of one class to data/sorted/<class>/ (original names and formats kept).

Only run when the owner asks; manifest.csv is the source of truth. Originals are only read.
Usage: python -m phone_analysis.sort.export --config config/config.json --class tomato_whole
"""

import shutil
from pathlib import Path

from phone_analysis.common import EXIT_BAD_CONFIG, EXIT_OK, ToolError, load, make_parser, run_cli
from phone_analysis.sort.common import (CLASSES, EXCLUDED_VIDEO, SOURCES_PATH, load_sources,
                                        manifest_path, read_csv, sorted_dir)


def run(args) -> tuple[int, dict]:
    load(args.config)
    cfg = load_sources(args.sources)
    if args.klass not in (*CLASSES, EXCLUDED_VIDEO):
        raise ToolError(EXIT_BAD_CONFIG, f"unknown class {args.klass}")
    rows = [r for r in read_csv(manifest_path(cfg)) if r["class"] == args.klass]
    target = sorted_dir(cfg) / args.klass
    target.mkdir(parents=True, exist_ok=True)
    copied, renamed = 0, 0
    for row in rows:
        source = Path(row["path"])
        dest = target / source.name
        if dest.exists():  # same name from another folder: keep both, add the file_id
            dest = target / f"{source.stem}__{row['file_id']}{source.suffix}"
            renamed += 1
        shutil.copy2(source, dest)
        copied += 1
    return EXIT_OK, {"class": args.klass, "folder": str(target), "copied": copied,
                     "renamed_on_name_clash": renamed}


def main(argv: list[str] | None = None) -> int:
    parser = make_parser("sort.export", "Copy one class of the manifest to its own folder.")
    parser.add_argument("--sources", type=Path, default=SOURCES_PATH)
    parser.add_argument("--class", dest="klass", required=True)
    return run_cli("sort.export", parser, run, argv)


if __name__ == "__main__":
    raise SystemExit(main())
