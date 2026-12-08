"""PC step: held-out v14 boxes for the Kaggle refinement run (CPU is enough for YOLO; SAM + depth go to Kaggle).

For each of the 175 v14 images, the fold model that did NOT train on it (5-fold, seed 42, models/<det>/v0.1_human_v14/
fold_<k>/last.pt, registry sha256 checked) detects leaf (L) and canopy (C) boxes with the app's own YoloBox call
(conf = CONFIDENCE 25 %, imgsz from the registry, ultralytics defaults otherwise). Leaf boxes then go through the
app's main.dedupe_leaves (with the image), as the app does. Boxes are in the kernel image pixels (the same jpgs as
Kaggle dataset hfc-fd-leafbox-v14-261123). Human boxes stay on the PC (evaluate.py).

Why fold models: the final v14 models trained on all 175 images, so their boxes on these images would be too good.
Writes model2/runs/261207_inbox_refine/kaggle/ds_job/{job.json, refine.py, dataset-metadata.json}.
"""

import csv
import hashlib
import json
import os
import shutil
import sys
from pathlib import Path

from PIL import Image

os.environ["FARM_DB"] = ""
HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
APP = REPO / "alocasiafarm" / "alocasia-farm"
RUN = REPO / "model2/runs/261207_inbox_refine"
DS = REPO / "runs/261123_foliage_leafseg_auto_draft/kaggle"
OUT = RUN / "kaggle/ds_job"
sys.path[:0] = [str(APP), str(REPO)]
# main.py reads farm_env.bat from the working folder on import: import it from an empty folder outside OneDrive so the
# owner's key file is never opened (main then writes an empty template there).
APP_CWD = Path("C:/homefarm_data/homefarm_c_work/inbox_refine/app_cwd")
(APP_CWD / "static").mkdir(parents=True, exist_ok=True)   # main mounts ./static
cwd = os.getcwd()
os.chdir(APP_CWD)
import main  # noqa: E402
from phone_analysis.providers.yolo_box import YoloBox  # noqa: E402
os.chdir(cwd)

DETS = {"L": ("leaf_box_detector_v14", DS / "ds_leafbox"), "C": ("canopy_detector_v14", DS / "ds_canopy")}


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fold_model(name: str, k: int) -> YoloBox:
    m = YoloBox(name, main_conf())
    entry = next(f for f in m.entry["files"] if f["role"].startswith(f"fold {k} "))
    w = REPO / entry["path"]
    if sha256(w) != entry["sha256"]:
        raise SystemExit(f"sha256 differs: {w}")
    m.weights, m.version = w, f"{m.version} fold_{k}"
    return m


def main_conf() -> float:
    from providers import CONFIDENCE
    return CONFIDENCE / 100.0


def run() -> None:
    man = json.load(open(DS / "ds_leafbox/train_manifest.json", encoding="utf-8"))
    fold_of = {n: f["fold"] for f in man["folds"] for n in f["val"]}
    stem_key = {r["roboflow_file"].split("/")[-1].split("_jpg.rf.")[0]: r["key"]
                for r in csv.DictReader(open(REPO / "runs/261203_canopy_v2/r0_photo_list.csv", encoding="utf-8-sig")) if r["roboflow_file"]}
    shelf = {r["key"] for r in csv.DictReader(open(REPO / "runs/261204_shelf_register/s0_photos.csv", encoding="utf-8-sig")) if r["shelf_proxy"] == "1"}
    images = {n: {"name": n, "fold": f} for n, f in fold_of.items()}
    for n, im in images.items():
        stem = n.split("_", 1)[1]
        im["shelf"] = ("rf_" + stem) in shelf or stem_key.get(stem) in shelf
    info = {}
    for t, (det, _) in DETS.items():
        for k in range(1, 6):
            m = fold_model(det, k)
            info[f"{t}_fold_{k}"] = {"weights": str(m.weights.relative_to(REPO)), "imgsz": m.imgsz, "conf": m.confidence}
            for n in sorted(x for x, f in fold_of.items() if f == k):
                img = Image.open(DS / "ds_leafbox" / f"{n}.jpg").convert("RGB")
                boxes = m.detect(img)["boxes"]
                if t == "L":
                    boxes = main.dedupe_leaves([dict(b) for b in boxes], img)
                images[n]["size"] = list(img.size)
                images[n][t] = [[round(b["x1"], 2), round(b["y1"], 2), round(b["x2"], 2), round(b["y2"], 2), round(b["conf"], 4)] for b in boxes]
            print(t, k, flush=True)
    cfg = json.load(open(HERE / "refine_config.json", encoding="utf-8"))
    dc = json.load(open(REPO / "config/organs.json", encoding="utf-8"))["depth"]["model"]
    job = {"schema": "inbox-refine-job-1", "images": [images[n] for n in sorted(images)], "detectors": info,
           "candidates": cfg["candidates"], "band_seed": cfg["band_seed"],
           "sam": {"checkpoint_url": "https://dl.fbaipublicfiles.com/segment_anything_2/092824/sam2.1_hiera_base_plus.pt",
                   "checkpoint_sha256": "a2345aede8715ab1d5d31b4a509fb160c5a4af1970f199d9054ccfb746c004c5",
                   "model_config": "configs/sam2.1/sam2.1_hiera_b+.yaml"},
           "depth": {"id": dc["id"], "revision": dc["revision"]}}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "job.json").write_text(json.dumps(job), encoding="utf-8")
    shutil.copyfile(HERE / "refine.py", OUT / "refine.py")
    (OUT / "dataset-metadata.json").write_text(json.dumps({"title": "hfc-inbox-refine-job-261207", "id": "dolgfish/hfc-inbox-refine-job-261207",
                                                          "licenses": [{"name": "other"}]}, indent=1), encoding="utf-8")
    ims = job["images"]
    print(len(ims), "images;", sum(len(i["L"]) for i in ims), "L boxes;", sum(len(i["C"]) for i in ims), "C boxes;",
          sum(i["shelf"] for i in ims), "shelf")


if __name__ == "__main__":
    run()
