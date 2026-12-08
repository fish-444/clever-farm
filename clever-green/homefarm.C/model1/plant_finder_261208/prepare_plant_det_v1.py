"""Plant finder data prep (C52): Roboflow "Plant detection model" v1 COCO export -> one class `canopy`.

Reads the zip already extracted to WORK/raw (images stay outside OneDrive). Writes, under WORK:
  inventory.json, class_map.csv, leaks.csv, coco/<split>/_annotations.coco.json, kaggle_ds/ (flat YOLO
  <name>.jpg/.txt + split_manifest.json + dataset-metadata.json), sheet/sheet_30.jpg + sheet_30.csv.
Notes (inventory.json, class_map.csv, leaks.csv, sheet_30.csv) are also copied next to this script.
Leak rule: a file identical (sha256) or with the same Roboflow base name (part before `.rf.`) in an earlier split
is dropped from the later split (order train > valid > test); a file identical to a v14 image is dropped everywhere.
Usage: python -I prepare_plant_det_v1.py <WORK> <v14 coco dir>
"""
import csv
import hashlib
import json
import random
import shutil
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

from PIL import Image, ImageDraw

WORK, V14 = Path(sys.argv[1]), Path(sys.argv[2])
HERE = Path(__file__).parent
RAW = WORK / "raw"
SPLITS = ["train", "valid", "test"]


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def base(name):
    return name.split(".rf.")[0]


v14_sha = {sha(p) for p in V14.rglob("*.jpg")}
coco = {s: json.load(open(RAW / s / "_annotations.coco.json", encoding="utf-8")) for s in SPLITS}
cats = {c["id"]: c["name"] for c in coco["train"]["categories"]}
assert all({c["id"]: c["name"] for c in coco[s]["categories"]} == cats for s in SPLITS)

# ---- inventory before any change
inv = {"source": "https://universe.roboflow.com/ahmads-workspace-wguvn/plant-detection-model-0crgt",
       "workspace": "ahmads-workspace-wguvn", "project": "plant-detection-model-0crgt", "version": "v1 model1",
       "licence": coco["train"]["licenses"][0]["name"], "export_date": coco["train"]["info"]["date_created"],
       "commercial_ok": "unknown",  # CC BY 4.0 allows commercial use, but the uploader's rights to the photos are not verified
       "preprocessing": "auto-orient, resize 640x640 stretch, no augmentation (README)", "splits": {}}
box_counts = Counter()
for s in SPLITS:
    per_img = Counter(a["image_id"] for a in coco[s]["annotations"])
    n_boxes = [per_img.get(i["id"], 0) for i in coco[s]["images"]]
    size = {i["id"]: (i["width"], i["height"]) for i in coco[s]["images"]}
    rel = [a["bbox"][2] * a["bbox"][3] / (size[a["image_id"]][0] * size[a["image_id"]][1]) for a in coco[s]["annotations"]]
    q = statistics.quantiles(rel, n=10) if len(rel) > 1 else rel
    box_counts.update(a["category_id"] for a in coco[s]["annotations"])
    inv["splits"][s] = {"images": len(coco[s]["images"]), "annotations": len(coco[s]["annotations"]),
                        "boxes_per_image": {"min": min(n_boxes), "median": statistics.median(n_boxes), "max": max(n_boxes)},
                        "images_without_box": n_boxes.count(0),
                        "box_area_share": {"p10": round(q[0], 4), "median": round(statistics.median(rel), 4), "p90": round(q[-1], 4),
                                           "under_1pct": sum(r < 0.01 for r in rel), "over_50pct": sum(r > 0.5 for r in rel)},
                        "image_sizes": dict(Counter(f"{w}x{h}" for w, h in size.values()))}

# ---- duplicates / leaks
keep, leaks, seen_sha, seen_base = {}, [], {}, {}
for s in SPLITS:
    keep[s] = []
    for im in coco[s]["images"]:
        h, b = sha(RAW / s / im["file_name"]), base(im["file_name"])
        reason = ("same_as_v14" if h in v14_sha else f"identical_in_{seen_sha[h]}" if h in seen_sha
                  else f"same_base_in_{seen_base[b]}" if b in seen_base else None)
        if reason:
            leaks.append({"split": s, "file_name": im["file_name"], "reason": reason})
        else:
            keep[s].append(im)
        seen_sha.setdefault(h, s)
        seen_base.setdefault(b, s)
inv["leaks"] = dict(Counter(f"{x['split']}:{x['reason']}" for x in leaks))
inv["v14_images_hashed"] = len(v14_sha)

# ---- remap to one class
with open(WORK / "class_map.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["original_id", "original_name", "boxes", "new_name"])
    for cid, name in sorted(cats.items()):
        w.writerow([cid, name, box_counts.get(cid, 0), "canopy" if box_counts.get(cid, 0) else "(dropped: empty parent)"])

ds = WORK / "kaggle_ds"
shutil.rmtree(ds, ignore_errors=True)
ds.mkdir(parents=True)
split_manifest, invalid, rng = {"classes": ["canopy"], "splits": {}}, Counter(), random.Random(0)
all_boxes = []
for s in SPLITS:
    ids = {im["id"] for im in keep[s]}
    anns_in = [a for a in coco[s]["annotations"] if a["image_id"] in ids]
    good = [a for a in anns_in if a["bbox"][2] > 0 and a["bbox"][3] > 0]
    invalid[s] = len(anns_in) - len(good)
    out = {"info": coco[s]["info"], "licenses": coco[s]["licenses"], "categories": [{"id": 0, "name": "canopy", "supercategory": "none"}],
           "images": keep[s], "annotations": [{**a, "category_id": 0} for a in good]}
    (WORK / "coco" / s).mkdir(parents=True, exist_ok=True)
    json.dump(out, open(WORK / "coco" / s / "_annotations.coco.json", "w", encoding="utf-8"))
    by_img = defaultdict(list)
    for a in good:
        by_img[a["image_id"]].append(a)
    names = []
    for im in keep[s]:
        name = f"pd_{s}_{im['id']:04d}"
        shutil.copyfile(RAW / s / im["file_name"], ds / f"{name}.jpg")
        W, H = im["width"], im["height"]
        lines = [f"0 {(x + bw / 2) / W:.6f} {(y + bh / 2) / H:.6f} {bw / W:.6f} {bh / H:.6f}" for x, y, bw, bh in (a["bbox"] for a in by_img[im["id"]])]
        (ds / f"{name}.txt").write_text("\n".join(lines) + ("\n" if lines else ""))
        names.append({"name": name, "file_name": im["file_name"], "boxes": len(lines)})
        all_boxes.append((s, im, by_img[im["id"]]))
    split_manifest["splits"][s] = names
    # self-checks
    assert len(out["annotations"]) == len(anns_in) - invalid[s]
    assert len(names) == len(keep[s]) and all((ds / f"{n['name']}.jpg").exists() for n in names)
    assert {a["category_id"] for a in out["annotations"]} <= {0} and len(out["categories"]) == 1
    assert sum(n["boxes"] for n in names) == len(good)
inv["invalid_boxes_dropped"] = dict(invalid)
inv["after"] = {s: {"images": len(v), "boxes": sum(n["boxes"] for n in v)} for s, v in split_manifest["splits"].items()}
json.dump(split_manifest, open(ds / "split_manifest.json", "w"), indent=1)
json.dump({"title": "hfc-plant-det-v1-canopy-261208", "id": "dolgfish/hfc-plant-det-v1-canopy-261208",
           "licenses": [{"name": "CC-BY-4.0"}]}, open(ds / "dataset-metadata.json", "w"), indent=1)

# ---- 30-image sheet (description only)
pick = rng.sample(all_boxes, 30)
sheet_dir = WORK / "sheet"
sheet_dir.mkdir(exist_ok=True)
CELL, COLS = 320, 6
sheet = Image.new("RGB", (COLS * CELL, 5 * CELL), "white")
draw = ImageDraw.Draw(sheet)
with open(sheet_dir / "sheet_30.csv", "w", newline="", encoding="utf-8") as f:
    wr = csv.writer(f)
    wr.writerow(["number", "split", "file_name", "boxes", "what_boxes_cover (fill by eye)"])
    for i, (s, im, anns) in enumerate(pick):
        img = Image.open(RAW / s / im["file_name"]).convert("RGB")
        d = ImageDraw.Draw(img)
        for x, y, bw, bh in (a["bbox"] for a in anns):
            d.rectangle([x, y, x + bw, y + bh], outline=(255, 0, 0), width=4)
        img.thumbnail((CELL - 6, CELL - 6))
        x0, y0 = (i % COLS) * CELL, (i // COLS) * CELL
        sheet.paste(img, (x0 + 3, y0 + 3))
        draw.rectangle([x0 + 3, y0 + 3, x0 + 40, y0 + 28], fill="black")
        draw.text((x0 + 8, y0 + 8), str(i + 1), fill="white")
        wr.writerow([i + 1, s, im["file_name"], len(anns), ""])
sheet.save(sheet_dir / "sheet_30.jpg", quality=88)

json.dump(inv, open(WORK / "inventory.json", "w"), indent=1)
with open(WORK / "leaks.csv", "w", newline="", encoding="utf-8") as f:
    wr = csv.DictWriter(f, ["split", "file_name", "reason"])
    wr.writeheader()
    wr.writerows(leaks)
for p in (WORK / "inventory.json", WORK / "class_map.csv", WORK / "leaks.csv", sheet_dir / "sheet_30.csv"):
    shutil.copyfile(p, HERE / p.name)
print(json.dumps(inv, indent=1))
