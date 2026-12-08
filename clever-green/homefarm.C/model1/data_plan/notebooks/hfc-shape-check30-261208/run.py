"""30 check images for the shape-suggestion report (Phase 1). CPU, no model: reads the eval kernel's suggestions.csv.
Picks, with a fixed seed, from method probe_logreg_bioclip2: owner crops 8 correct + 8 wrong (true = broad_leaf),
iNaturalist test photos 7 correct + 7 wrong. Writes check_NN.jpg (long side 448) and check_30.csv. Proposals only.
"""
import csv
import io
import random
import tarfile
from pathlib import Path

from PIL import Image

INPUT, OUT = Path("/kaggle/input"), Path("/kaggle/working")
METHOD = "probe_logreg_bioclip2"
rng = random.Random(0)
sug = next(INPUT.rglob(f"{METHOD}/suggestions.csv"))
with open(sug, encoding="utf-8") as f:
    rows = list(csv.DictReader(f))


def pick(pred, n):
    pool = [r for r in rows if pred(r)]
    return rng.sample(pool, min(n, len(pool)))


owner = lambda r: r["source"] == "owner_canopy_crop"
inat = lambda r: r["source"] in ("inaturalist_captive", "inaturalist_wild")
ok = lambda r: r["top1"] == r["true_shape"]
chosen = (pick(lambda r: owner(r) and ok(r), 8) + pick(lambda r: owner(r) and not ok(r), 8)
          + pick(lambda r: inat(r) and ok(r), 7) + pick(lambda r: inat(r) and not ok(r), 7))
need = {r["image_id"]: r for r in chosen}
found = {}
for d in INPUT.rglob("crops_448"):
    for p in d.rglob("*.jpg"):
        if p.stem in need:
            found[p.stem] = p.read_bytes()
for tar_path in INPUT.rglob("photos_*.tar"):
    with tarfile.open(tar_path) as tar:
        for m in tar:
            if Path(m.name).stem in need and Path(m.name).stem not in found:
                found[Path(m.name).stem] = tar.extractfile(m).read()
with open(OUT / "check_30.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["file", "source", "image_id", "true_shape", "top1", "score1", "top2", "score2", "correct"])
    for i, r in enumerate(chosen, 1):
        name = f"check_{i:02d}.jpg"
        if r["image_id"] in found:
            img = Image.open(io.BytesIO(found[r["image_id"]])).convert("RGB")
            img.thumbnail((448, 448))
            img.save(OUT / name, quality=85)
        else:
            name = "missing"
        w.writerow([name, r["source"], r["image_id"], r["true_shape"], r["top1"], r["score1"], r["top2"], r["score2"], ok(r)])
print("chosen", len(chosen), "found", len(found))
