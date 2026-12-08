"""Label-noise contact sheets for the owner: 20 random iNaturalist photos per labelled shape (genus-derived labels).

One JPEG per shape (5 x 4 grid, numbered 1-20) + one CSV per shape (number, photo_id, taxon, link) + marks_template.csv.
The owner marks the wrong numbers in marks_template.csv; Claude Code only counts them (no relabelling).
Sheets stay in this private kernel output (owner answer S-8). Inputs: both iNaturalist pull kernels, the table dataset.
"""
import csv
import random
import tarfile
from collections import defaultdict
from pathlib import Path

from PIL import Image, ImageDraw

INPUT, OUT = Path("/kaggle/input"), Path("/kaggle/working")
PER_SHAPE, COLS, CELL = 20, 5, 300
rng = random.Random(0)


def read_csv(path):
    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader(f))


table = {r["taxon"]: r["shape_key"] for r in read_csv(next(INPUT.rglob("taxon_to_shape.csv"))) if r["shape_key"]}
pool = defaultdict(list)
for manifest in sorted(INPUT.rglob("manifest_inaturalist.csv")):
    for r in read_csv(manifest):
        if r["query_taxon"] in table:
            pool[table[r["query_taxon"]]].append((manifest.parent, r))
picked = {shape: rng.sample(v, min(PER_SHAPE, len(v))) for shape, v in sorted(pool.items())}
need = {(str(d), r["photo_id"]): (shape, i) for shape, v in picked.items() for i, (d, r) in enumerate(v)}
photos = {}
for d in sorted({d for v in picked.values() for d, _ in v}):
    for tar_path in sorted(d.glob("photos_*.tar")):
        with tarfile.open(tar_path) as tar:
            for m in tar:
                key = (str(d), Path(m.name).stem)
                if key in need:
                    photos[need[key]] = Image.open(tar.extractfile(m)).convert("RGB")

marks = [["shape_key", "number", "photo_id", "wrong (owner: write 1 if the photo does not look like this shape)"]]
for shape, v in picked.items():
    sheet = Image.new("RGB", (COLS * CELL, -(-len(v) // COLS) * CELL), "white")
    draw = ImageDraw.Draw(sheet)
    with open(OUT / f"sheet_{shape}.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["number", "photo_id", "taxon", "captive", "link"])
        for i, (_, r) in enumerate(v):
            x, y = (i % COLS) * CELL, (i // COLS) * CELL
            if (shape, i) in photos:
                im = photos[(shape, i)]
                im.thumbnail((CELL - 6, CELL - 6))
                sheet.paste(im, (x + 3, y + 3))
            draw.rectangle([x + 3, y + 3, x + 40, y + 30], fill="black")
            draw.text((x + 8, y + 8), str(i + 1), fill="white")
            w.writerow([i + 1, r["photo_id"], r["taxon_name"], r["captive"], r["source_url"]])
            marks.append([shape, i + 1, r["photo_id"], ""])
    sheet.save(OUT / f"sheet_{shape}.jpg", quality=85)
    print(shape, "| photos", len(v), "| drawn", sum((shape, i) in photos for i in range(len(v))), flush=True)
with open(OUT / "marks_template.csv", "w", newline="", encoding="utf-8-sig") as f:
    csv.writer(f).writerows(marks)
assert picked, "no labelled photos found"
