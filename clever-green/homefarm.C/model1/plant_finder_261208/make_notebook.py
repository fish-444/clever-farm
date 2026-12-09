"""Writes train_plant_finder_v1.ipynb + kernel-metadata.json next to this file (C52). The owner runs the notebook.

Inputs on Kaggle: dataset dolgfish/hfc-plant-det-v1-canopy-261208 (this prep, after owner approval),
dataset dolgfish/hfc-fd-canopy-v14-261123 (v14 canopy YOLO + train_manifest.json with folds),
kernel outputs dolgfish/hfc-fd-canopy-cv-261123 (fold_1/last.pt) and dolgfish/hfc-fd-canopy-final-261123 (final/last.pt).
"""
import json
from pathlib import Path

HERE = Path(__file__).parent

SETTINGS = '''APPROVED = True           # owner 2026-12-08: "coco_yolo11s ... 진행"
INIT = "coco_yolo11s"     # owner choice 2026-12-08; other: "canopy_v14" (v14 fold-1 weights) or "coco_yolo11s"
MIX_ALOCASIA = True       # True: add v14 fold-1 train photos (140); False: new dataset only
IMGSZ = 1024              # v14 setting; the new images are 640x640 (Roboflow stretch), so they are upscaled
TRAIN_HOURS = 10          # placeholder (not an owner number): stop training after this many hours so eval fits in the Kaggle 12 h limit
'''

CODE = r'''assert APPROVED, "owner approval needed: set APPROVED = True"
import glob, hashlib, json, os, shutil, subprocess, sys, time
subprocess.run([sys.executable, "-m", "pip", "install", "-q", "ultralytics==8.4.216"], check=True)
from ultralytics import YOLO

IN, WORK = "/kaggle/input", "/kaggle/working"
SHA = {"fold_1": "8f206a520b500953540abca24ee258e1c39f1890cfacce39119269ed58529ef6",   # models/registry.json
       "final": "c63633c84f39259ec3317d07c35145417a05a490334a2136ab4eac3e4ede3596"}


def sha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


def find_weight(kind):
    for p in glob.glob(f"{IN}/**/{kind}/last.pt", recursive=True):
        if sha(p) == SHA[kind]:
            return p
    raise SystemExit(f"v14 {kind}/last.pt with the registry sha256 not found under {IN}")


new_dir = os.path.dirname(glob.glob(f"{IN}/**/split_manifest.json", recursive=True)[0])
new = json.load(open(f"{new_dir}/split_manifest.json"))
v14_path = next(p for p in glob.glob(f"{IN}/**/train_manifest.json", recursive=True)
                if json.load(open(p))["model_name"] == "canopy_detector_v14")
v14_dir, v14 = os.path.dirname(v14_path), json.load(open(v14_path))
fold1 = next(f for f in v14["folds"] if f["fold"] == 1)
W_FOLD1, W_FINAL = find_weight("fold_1"), find_weight("final")
for item in v14["images"]:  # v14 files must match the manifest
    assert sha(f"{v14_dir}/{item['name']}.jpg") == item["sha256"], item["name"]

# Ultralytics finds labels by replacing /images/ with /labels/
DATA = "/tmp/hfc/data"  # outside /kaggle/working so the output holds only results + weights
for src, names in ((new_dir, [n["name"] for s in new["splits"].values() for n in s]), (v14_dir, [i["name"] for i in v14["images"]])):
    for n in names:
        for kind, ext in (("images", ".jpg"), ("labels", ".txt")):
            os.makedirs(f"{DATA}/{kind}", exist_ok=True)
            shutil.copyfile(f"{src}/{n}{ext}", f"{DATA}/{kind}/{n}{ext}")


def yaml(name, names, val=None):
    d = f"/tmp/hfc/lists/{name}"
    os.makedirs(d, exist_ok=True)
    for part, items in (("train", names), ("val", names if val is None else val)):
        open(f"{d}/{part}.txt", "w").write("\n".join(f"{DATA}/images/{n}.jpg" for n in items) + "\n")
    open(f"{d}/data.yaml", "w").write(f"path: {d}\ntrain: {d}/train.txt\nval: {d}/val.txt\nnames:\n  0: canopy\n")
    return f"{d}/data.yaml"


split = {s: [n["name"] for n in v] for s, v in new["splits"].items()}
train = split["train"] + (fold1["train"] if MIX_ALOCASIA else [])
d_train = yaml("train", train, val=split["valid"])  # val = new valid only; (b) stays unseen
sets = {"a_new_test": yaml("a_new_test", split["test"]), "b_v14_fold1_val": yaml("b_v14_fold1_val", fold1["val"])}

args = dict(v14["train_args"])
args.update(imgsz=IMGSZ, batch=8)
model = YOLO(W_FOLD1 if INIT == "canopy_v14" else "yolo11s.pt")
T0 = time.time()


def save(stage, **extra):  # partial result after every step, so a stopped run still leaves something
    json.dump({"stage": stage, "INIT": INIT, "MIX_ALOCASIA": MIX_ALOCASIA, "IMGSZ": IMGSZ, "train_images": len(train),
               "train_args": args, "hours": round((time.time() - T0) / 3600, 2), "status": "unregistered", **extra},
              open(f"{WORK}/result_plant_finder_v1.json", "w"), indent=1)


def on_epoch(trainer):  # last.pt + results.csv are already written each epoch under /kaggle/working/run/train
    save(f"train epoch {trainer.epoch + 1}/{trainer.epochs}")
    if time.time() - T0 > TRAIN_HOURS * 3600:
        trainer.stop = True


model.add_callback("on_fit_epoch_end", on_epoch)
model.train(data=d_train, project=f"{WORK}/run", name="train", exist_ok=True, plots=False, **args)
W_NEW = f"{WORK}/run/train/weights/last.pt"  # v14 used last.pt too

# ---- (a), (b): mAP on the same sets
models = {"new": W_NEW, "v14_fold1": W_FOLD1, "v14_final": W_FINAL}
scores = {}
for m, w in models.items():
    for s, y in sets.items():
        r = YOLO(w).val(data=y, imgsz=IMGSZ, batch=8, plots=False, verbose=False, project="/tmp/hfc/val")
        scores[f"{m}|{s}"] = {"mAP50": round(float(r.box.map50), 4), "mAP50_95": round(float(r.box.map), 4)}
        save("eval a/b", map=scores)


# ---- (c): shelf photos (>= 2 human canopy boxes in v14): found / merged / split vs the human count
def boxes_txt(n):
    out = []
    for line in open(f"{DATA}/labels/{n}.txt").read().split("\n"):
        if line.strip():
            _, cx, cy, w, h = map(float, line.split())
            out.append((cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2))
    return out


def inter(a, b):
    return max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))


def area(a):
    return (a[2] - a[0]) * (a[3] - a[1])


assert inter((0, 0, 1, 1), (0.5, 0.5, 1.5, 1.5)) == 0.25 and area((0, 0, 1, 0.5)) == 0.5


def count(w, names):
    tot = dict(photos=len(names), human=0, predicted=0, found=0, merged=0, split=0, abs_count_error=0)
    yolo = YOLO(w)
    for n in names:
        gt = boxes_txt(n)
        pr = [tuple(b) for b in yolo.predict(f"{DATA}/images/{n}.jpg", imgsz=IMGSZ, conf=0.25, iou=0.5, max_det=50, verbose=False)[0].boxes.xyxyn.tolist()]
        used, found = set(), 0
        for g in gt:  # greedy 1:1 match at IoU >= 0.5
            best = max(((inter(g, p) / (area(g) + area(p) - inter(g, p)), j) for j, p in enumerate(pr) if j not in used), default=(0, None))
            if best[0] >= 0.5:
                used.add(best[1]); found += 1
        merged = sum(sum(inter(g, p) >= 0.5 * area(g) for g in gt) >= 2 for p in pr)   # one box holds >= 2 plants
        split_ = sum(sum(inter(g, p) >= 0.5 * area(p) for p in pr) >= 2 for g in gt)   # one plant cut into >= 2 boxes
        for k, v in (("human", len(gt)), ("predicted", len(pr)), ("found", found), ("merged", merged), ("split", split_), ("abs_count_error", abs(len(pr) - len(gt)))):
            tot[k] += v
    return tot


shelf = [i["name"] for i in v14["images"] if len(boxes_txt(i["name"])) >= 2]
shelf_val = [n for n in shelf if n in fold1["val"]]
shelf_counts = {"note": f"shelf = v14 photos with >= 2 human canopy boxes: {len(shelf)} (docs say 123 by another count); "
                        f"c_fold1_val ({len(shelf_val)}) is unseen by new and v14_fold1; c_all_shelf includes photos the models trained on"}
for m in ("new", "v14_fold1"):
    shelf_counts[f"{m}|c_fold1_val"] = count(models[m], shelf_val)
    shelf_counts[f"{m}|c_all_shelf"] = count(models[m], shelf)
    save("eval c", map=scores, shelf=shelf_counts)
shelf_counts["v14_final|c_all_shelf (trained on all)"] = count(W_FINAL, shelf)

save("done", map=scores, shelf=shelf_counts, weights=W_NEW)
print(open(f"{WORK}/result_plant_finder_v1.json").read())
'''

nb = {"nbformat": 4, "nbformat_minor": 5, "metadata": {"kernelspec": {"name": "python3", "display_name": "Python 3", "language": "python"}},
      "cells": [{"cell_type": "markdown", "metadata": {}, "id": "intro",
                 "source": ["# plant finder v1 (C52): Roboflow Plant detection v1, all classes -> canopy\n",
                            "Owner runs this. Set APPROVED = True. Outputs stay in the notebook output (weights unregistered)."]},
                {"cell_type": "code", "metadata": {}, "id": "settings", "execution_count": None, "outputs": [], "source": SETTINGS.splitlines(True)},
                {"cell_type": "code", "metadata": {}, "id": "run", "execution_count": None, "outputs": [], "source": CODE.splitlines(True)}]}
json.dump(nb, open(HERE / "train_plant_finder_v1.ipynb", "w", encoding="utf-8"), indent=1)
json.dump({"id": "dolgfish/hfc-plant-finder-v1-261208", "title": "hfc-plant-finder-v1-261208", "code_file": "train_plant_finder_v1.ipynb",
           "language": "python", "kernel_type": "notebook", "is_private": True, "enable_gpu": True, "enable_internet": True,
           "machine_shape": "NvidiaTeslaT4",
           "dataset_sources": ["dolgfish/hfc-plant-det-v1-canopy-261208", "dolgfish/hfc-fd-canopy-v14-261123"],
           "kernel_sources": ["dolgfish/hfc-fd-canopy-cv-261123", "dolgfish/hfc-fd-canopy-final-261123"], "competition_sources": []},
          open(HERE / "kernel-metadata.json", "w"), indent=1)
compile(SETTINGS + CODE, "notebook", "exec")  # syntax self-check
print("written")
