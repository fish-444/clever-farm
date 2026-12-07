"""Run the real scan engine on photos from disk and draw its boxes (for the owner to look at; not a score).

    python api/try_real_photos.py OUT_DIR GRID_ROWSxSLOTS PHOTO [PHOTO ...]

Needs CG_MODELS_DIR. Each photo is first shrunk like the browser does before upload (longest side 2048,
web/lib/scan/prepare-photo.ts), then scanned once. Prints start-up time, memory and one line per photo, and
writes <name>_boxes.jpg plus results.json into OUT_DIR (keep OUT_DIR outside git and OneDrive).
"""

from __future__ import annotations

import json
import os
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import psutil  # noqa: E402
from PIL import Image, ImageDraw, ImageFont, ImageOps  # noqa: E402

from api.scan_engine import Grid, build_scan, load_engine, summary_of  # noqa: E402

BROWSER_MAX_SIDE = 2048


def main() -> None:
    out, grid_text, photos = Path(sys.argv[1]), sys.argv[2], sys.argv[3:]
    rows, slots = (int(v) for v in grid_text.lower().split("x"))
    out.mkdir(parents=True, exist_ok=True)
    proc = psutil.Process()
    rss0 = proc.memory_info().rss
    engine, error, seconds = load_engine(os.environ.get("CG_MODELS_DIR"))
    if engine is None:
        raise SystemExit(f"models not ready: {error}")
    print(f"start-up {seconds:.1f} s, memory after loading {proc.memory_info().rss / 2**20:.0f} MB "
          f"(+{(proc.memory_info().rss - rss0) / 2**20:.0f} MB), device {engine.describe()['device']}")
    results = []
    for p in photos:
        try:
            from pillow_heif import register_heif_opener
            register_heif_opener()
        except ImportError:
            pass
        with Image.open(p) as im:
            image = ImageOps.exif_transpose(im).convert("RGB")
        image.thumbnail((BROWSER_MAX_SIDE, BROWSER_MAX_SIDE))
        started = time.perf_counter()
        canopies, leaves = engine.detect(image)
        items, _, trusted = build_scan(canopies, leaves, image.size, Grid(rows=rows, slots=slots), [])
        took = time.perf_counter() - started
        s = summary_of(items)["by_status"]
        line = {"photo": Path(p).name, "size": image.size, "grid_trusted": trusted, "plants": len(items),
                "auto": s.get("auto", 0),
                "needs_check": s.get("needs_check", 0), "seconds": round(took, 2), "leaves": len(leaves),
                "why": dict(Counter(r for i in items for r in (i["slot_reason"] or "").split(" · ") if r)),
                "low_confidence": sum(1 for i in items if i["confidence_parts"]["detector"] < 0.5)}
        results.append(line)
        print(json.dumps(line, ensure_ascii=False))
        draw = ImageDraw.Draw(image)
        for i in items:
            colour = (40, 170, 70) if i["registration_status"] == "auto" else (230, 140, 0)
            draw.rectangle(i["canopy_box"], outline=colour, width=6)
            draw.text((i["canopy_box"][0] + 8, i["canopy_box"][1] + 8),
                      f"{i['row']}-{i['slot']} {i['confidence_parts']['detector']:.2f} leaves {i['leaf_count']}", fill=colour,
                      font=ImageFont.load_default(size=40))
        image.save(out / f"{Path(p).stem}_boxes.jpg", quality=85)
    peak = proc.memory_info().peak_wset if hasattr(proc.memory_info(), "peak_wset") else proc.memory_info().rss
    print(f"memory now {proc.memory_info().rss / 2**20:.0f} MB, peak {peak / 2**20:.0f} MB")
    (out / "results.json").write_text(json.dumps({"grid": [rows, slots], "engine": engine.describe(),
                                                  "results": results}, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
