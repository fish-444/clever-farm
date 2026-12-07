"""Build the label page of one task: a local HTML file, no server.

Collects the task's proposals (`<source>/proposals/<task>/*.json`) from every phone session and
Roboflow export, or only from the `--source` ones, and writes

    data/labels/<task>/page/index.html     (a copy of phone_analysis/label_page.html)
    data/labels/<task>/page/data.js        (the proposals, image links, overlay colours)
    data/labels/<task>/human/              (created empty; only the page's save writes into it)

The owner opens index.html in Chrome or Edge, connects the `human` folder once, and saves answers
there, one JSON per photo. A photo the browser cannot show (HEIC) gets a JPEG preview next to its
proposal.

Use: python -m phone_analysis.label_page --config config/config.json --task <task> [--source <id> ...]
"""

import argparse
import json
import os
import shutil
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

from phone_analysis import common, labels, overlay, propose, sources
from phone_analysis.common import EXIT_BAD_CONFIG, EXIT_OK, ToolError

TOOL = "label_page"
TEMPLATE = Path(__file__).with_name("label_page.html")
BROWSER_FORMATS = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp"}


def source_dirs(config: dict, wanted: list[str] | None) -> list[Path]:
    if wanted:
        return [sources.resolve(config, s)[1] for s in wanted]
    found = []
    for root in (config["paths"]["phone_root"], config["paths"]["roboflow_root"]):
        root = common.repo_path(root)
        found += sorted(p for p in root.iterdir() if p.is_dir()) if root.is_dir() else []
    return found


def link(target: Path, page_dir: Path) -> str:
    """A URL from the page to a file: relative when possible, so the repo folder can be moved."""
    try:
        return quote(Path(os.path.relpath(target, page_dir)).as_posix())
    except ValueError:  # another drive
        return target.resolve().as_uri()


def build(config: dict, task: str, wanted: list[str] | None, page_name: str = "page",
          key_contains: list[str] | None = None) -> dict:
    """`page_name`: the page's folder under data/labels/<task>/ (a subset page gets its own folder, so the
    full page is left as it is). `key_contains`: keep only photos whose key contains one of these strings.
    Every page of a task saves into the same human folder."""
    if Path(page_name).name != page_name or not page_name.startswith("page"):
        raise ToolError(EXIT_BAD_CONFIG, f"--page-name must be a folder name starting with 'page', got {page_name!r}")
    task_dir = common.repo_path(config["paths"]["labels_root"]) / task
    page_dir = task_dir / page_name
    items = []
    for folder in source_dirs(config, wanted):
        for path in sorted((folder / "proposals" / task).glob("*.json")):
            doc = json.loads(path.read_text(encoding="utf-8"))
            if doc.get("schema") != propose.SCHEMA or doc.get("task") != task:
                continue
            if key_contains and not any(part in doc["key"] for part in key_contains):
                continue
            image = folder / doc["source"]["image"]
            if image.suffix.lower() not in BROWSER_FORMATS:
                preview = path.with_suffix(".preview.jpg")
                if not preview.is_file():
                    common.read_image(image).convert("RGB").save(preview, quality=92)
                image = preview
            doc["image_url"] = link(image, page_dir)
            items.append(doc)
    if not items:
        raise ToolError(EXIT_BAD_CONFIG, f"no proposals for task {task}; run phone_analysis.propose first")
    page_dir.mkdir(parents=True, exist_ok=True)
    labels.human_dir(config, task).mkdir(parents=True, exist_ok=True)  # empty; the page saves into it
    shutil.copyfile(TEMPLATE, page_dir / "index.html")
    data = {"task": task, "built_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "colours": overlay.COLOURS, "canopy_colours": overlay.CANOPY_COLOURS, "human_dir": f"{config['paths']['labels_root']}/{task}/human", "items": items}
    (page_dir / "data.js").write_text("window.LABEL_DATA = " + json.dumps(data, ensure_ascii=False) + ";\n",
                                      encoding="utf-8", newline="\n")
    return {"task": task, "page": (page_dir / "index.html").as_posix(), "photos": len(items),
            "sources": sorted({d["source"]["id"] for d in items}), "human_dir": labels.human_dir(config, task).as_posix()}


def run(args: argparse.Namespace) -> tuple[int, dict]:
    return EXIT_OK, build(common.load(args.config), args.task, args.source, args.page_name, args.key_contains)


def main(argv: list[str] | None = None) -> int:
    parser = common.make_parser(TOOL, "Build the local label page of one task.")
    parser.add_argument("--task", required=True, choices=sorted(propose.TASKS))
    parser.add_argument("--source", action="append", help="only this session / export (repeatable); default: all")
    parser.add_argument("--page-name", default="page", help="page folder under data/labels/<task>/ (default: page)")
    parser.add_argument("--key-contains", action="append", help="only photos whose key contains this text (repeatable); default: all")
    return common.run_cli(TOOL, parser, run, argv)


if __name__ == "__main__":
    raise SystemExit(main())
