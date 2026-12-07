"""One extraction per photo (no repeats, no variants): records, overlays, coverage and a one-row-per-photo summary.

python -I batch.py --out RUN_DIR [--tier core|extended] PHOTO_OR_DIR [...]
"""
import argparse
import csv
import sys
import time
from pathlib import Path

import psutil

sys.path.append(str(Path(__file__).resolve().parents[1]))
from raw_extract import dryrun as D, extract as X  # noqa: E402

EXT = {".jpg", ".jpeg", ".png", ".heic"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--tier", choices=("core", "extended"), default="core")
    ap.add_argument("photos", nargs="+")
    a = ap.parse_args()
    out = Path(a.out)
    (out / "validation" / "overlays").mkdir(parents=True, exist_ok=True)
    photos = [p for s in a.photos for p in (sorted(Path(s).iterdir()) if Path(s).is_dir() else [Path(s)]) if p.suffix.lower() in EXT]
    models, proc = X.Models(dino=a.tier == "extended"), psutil.Process()
    summary, cov = [], []
    for p in photos:
        t0 = time.perf_counter()
        try:
            record, store, ctx = X.extract(p, models, a.tier)
            passed = X.check(record)  # raises on a failed check -> the photo gets an error row
            sizes = X.write(record, store, ctx, out / "photos" / p.stem / a.tier)
        except Exception as e:  # one unreadable photo must not lose the rest
            summary.append({"photo": p.name, "error": f"{type(e).__name__}: {e}"[:200]})
            print(p.name, "ERROR", e, flush=True)
            continue
        (out / "validation" / "overlays" / f"{p.stem}.jpg").write_bytes(D.overlay(ctx, record, []))
        c = D.coverage(record)
        cov += [[p.name, g, s, n] for (g, s), n in sorted(c.items())]
        pets = record.get("petioles", [])
        row = {"photo": p.name, "width": ctx["wh"][0], "height": ctx["wh"][1],
               "canopy_boxes": record["plant_geometry"]["counts"].get("canopy_boxes_detected") if "counts" in record.get("plant_geometry", {}) else None,
               "canopy_score": record["plant"]["canopy_box"].get("score"),
               "leaves": len(record["leaves"]), "leaf_masks": c.get(("leaf.mask", "value"), 0),
               "petiole_candidates": len(pets), "petiole_box_scores": " ".join(f"{q['box']['score']:.2f}" for q in pets),
               "leaf_offset": next((s for (g, s) in c if g == "plant_geometry.leaf_offset"), None),
               "wall_s": round(time.perf_counter() - t0, 2), "rss_mb": proc.memory_info().rss >> 20,
               "peak_mb": proc.memory_info().peak_wset >> 20 if hasattr(proc.memory_info(), "peak_wset") else None,
               "bytes_total": sum(sizes.values()) if isinstance(sizes, dict) else None, "checks_passed": len(passed), "error": ""}
        summary.append(row)
        print({k: row[k] for k in ("photo", "canopy_boxes", "leaves", "petiole_candidates", "wall_s", "peak_mb", "checks_passed")}, flush=True)
    # appended, so one run folder can be filled in several small batches (PC memory / 10-minute rule)
    keys = ["photo", "width", "height", "canopy_boxes", "canopy_score", "leaves", "leaf_masks", "petiole_candidates",
            "petiole_box_scores", "leaf_offset", "wall_s", "rss_mb", "peak_mb", "bytes_total", "checks_passed", "error"]
    for path, head, rows in ((out / "summary.csv", keys, [[r.get(k, "") for k in keys] for r in summary]),
                             (out / "validation" / "coverage.csv", ["photo", "field", "state", "n"], cov)):
        new = not path.exists()
        with open(path, "a", newline="", encoding="utf-8") as f:
            csv.writer(f).writerows(([head] if new else []) + rows)


if __name__ == "__main__":
    main()
