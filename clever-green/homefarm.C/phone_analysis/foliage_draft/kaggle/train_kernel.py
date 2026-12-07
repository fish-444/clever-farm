# (the lines above this comment are written by phone_analysis.foliage_draft.kernels: MODEL, FOLDS, FINAL, BATCH, EXTRA_VAL)
"""Kaggle kernel: YOLO11 training per fold (and an optional final model) for one homefarm.C model.

Generic for `detect` (the canopy detector, human v14 labels) and `segment` (the foliage leaf DRAFT models,
automatic labels: label_source auto_draft). Reads train_manifest.json + flat <name>.jpg / <name>.txt from the
attached dataset whose manifest has model_name == MODEL, checks every file's sha256, copies the files into
/kaggle/working/data/<model>/images|labels, and writes per fold under /kaggle/working/fold_<k>/: best.pt,
last.pt, results.csv (the training log), args.yaml, val_metrics.json, predictions_val.json.
FINAL: one model on all images (no val), final/last.pt, and predictions on the attached work photos.
EXTRA_VAL: other models' fold val sets (same classes) scored with this model's fold weights.
T4 (fp16 = Ultralytics AMP; no bf16). Pinned ultralytics. No secrets.
"""

import glob
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time

INPUT = os.environ.get("HOMEFARM_INPUT", "/kaggle/input")
WORK = os.environ.get("HOMEFARM_WORK", "/kaggle/working")
STAGE = os.environ.get("HOMEFARM_STAGE", "/tmp/hfc_stage")  # staged copies and lists stay out of the kernel output


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


manifests = {}
for path in glob.glob(os.path.join(INPUT, "**", "train_manifest.json"), recursive=True):
    doc = json.load(open(path, encoding="utf-8"))
    manifests[doc["model_name"]] = (doc, os.path.dirname(path))
if MODEL not in manifests:  # noqa: F821  (MODEL is written above)
    raise SystemExit(f"no train_manifest.json for {MODEL} under {INPUT}; found {sorted(manifests)}")  # noqa: F821
manifest, _ = manifests[MODEL]  # noqa: F821
if os.environ.get("HOMEFARM_SKIP_PIP") != "1":
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", manifest["ultralytics_pip"]], check=True)

import torch  # noqa: E402
import ultralytics  # noqa: E402
from ultralytics import YOLO  # noqa: E402


def stage(model_name):
    """Copy one model's files into WORK/data/<model>/ after the hash check. -> (manifest, images dir)."""
    doc, root = manifests[model_name]
    target = os.path.join(STAGE, "data", model_name)
    os.makedirs(os.path.join(target, "images"), exist_ok=True)
    os.makedirs(os.path.join(target, "labels"), exist_ok=True)
    bad = []
    for item in doc["images"]:
        for kind, ext, key in (("images", ".jpg", "sha256"), ("labels", ".txt", "label_sha256")):
            src = os.path.join(root, item["name"] + ext)
            if sha256(src) != item[key]:
                bad.append(item["name"] + ext)
            shutil.copyfile(src, os.path.join(target, kind, item["name"] + ext))
    if bad:
        raise SystemExit(f"hash check failed for {len(bad)} files of {model_name}: {bad[:5]}")
    return doc, os.path.join(target, "images")


def data_yaml(name, images_dir, train, val, classes):
    folder = os.path.join(STAGE, "lists", name)
    os.makedirs(folder, exist_ok=True)
    for split, names in (("train", train), ("val", val)):
        with open(os.path.join(folder, f"{split}.txt"), "w") as handle:
            handle.write("\n".join(os.path.join(images_dir, n + ".jpg") for n in names) + "\n")
    path = os.path.join(folder, "data.yaml")
    with open(path, "w") as handle:
        handle.write(f"path: {folder}\ntrain: {folder}/train.txt\nval: {folder}/val.txt\nnames:\n")
        for index, cls in enumerate(classes):
            handle.write(f"  {index}: {cls}\n")
    return path


def class_metrics(metrics, task, classes):
    part = metrics.seg if task == "segment" else metrics.box
    out = {"all": {"ap50": float(part.map50), "ap50_95": float(part.map)}}
    for i, cls_index in enumerate(metrics.ap_class_index):
        out[classes[int(cls_index)]] = {"ap50": float(part.ap50[i]), "ap50_95": float(part.ap[i])}
    if task == "segment":
        out["box_all"] = {"ap50": float(metrics.box.map50), "ap50_95": float(metrics.box.map)}
    return out


def predictions(model, images, task, args):
    out = {}
    for start in range(0, len(images), 16):
        chunk = images[start:start + 16]
        for path, res in zip(chunk, model.predict(chunk, imgsz=args["imgsz"], conf=args.get("conf", 0.25), iou=args.get("iou", 0.7),
                                                  max_det=args.get("max_det", 300), verbose=False, half=True)):
            items = []
            boxes = res.boxes
            polys = res.masks.xyn if (task == "segment" and res.masks is not None) else [None] * len(boxes)
            for box, cls, conf, poly in zip(boxes.xyxyn.tolist(), boxes.cls.tolist(), boxes.conf.tolist(), polys):
                item = {"cls": int(cls), "conf": round(float(conf), 4), "box_n": [round(v, 5) for v in box]}
                if poly is not None:
                    item["poly_n"] = [[round(float(x), 5), round(float(y), 5)] for x, y in poly]
                items.append(item)
            out[os.path.splitext(os.path.basename(path))[0]] = items
    return out


doc, images_dir = stage(MODEL)  # noqa: F821
extra = {name: stage(name) for name in EXTRA_VAL if name in manifests}  # noqa: F821
task, classes, args = doc["task"], doc["classes"], dict(doc["train_args"])
args["batch"] = BATCH  # noqa: F821
info = {"model_name": MODEL, "label_source": doc["label_source"], "task": task, "classes": classes, "ultralytics": ultralytics.__version__,  # noqa: F821
        "torch": torch.__version__, "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None,
        "base_weights": doc["base_weights"], "train_args": args, "folds": {}, "final": None, "extra_val_missing": [n for n in EXTRA_VAL if n not in manifests]}  # noqa: F821
predict_args = {"imgsz": args["imgsz"], **doc.get("predict_args", {})}
for fold in doc["folds"]:
    if fold["fold"] not in FOLDS:  # noqa: F821
        continue
    k = fold["fold"]
    out_dir = os.path.join(WORK, f"fold_{k}")
    start = time.time()
    yaml_path = data_yaml(f"{MODEL}_fold_{k}", images_dir, fold["train"], fold["val"], classes)  # noqa: F821
    model = YOLO(doc["base_weights"])
    model.train(data=yaml_path, project=out_dir, name="train", exist_ok=True, plots=False, **args)
    weights = os.path.join(out_dir, "train", "weights")
    for name in ("best.pt", "last.pt"):
        if os.path.exists(os.path.join(weights, name)):
            shutil.move(os.path.join(weights, name), os.path.join(out_dir, name))
    for name in ("results.csv", "args.yaml"):
        if os.path.exists(os.path.join(out_dir, "train", name)):
            shutil.copyfile(os.path.join(out_dir, "train", name), os.path.join(out_dir, name))
    scores = {}
    for weight in ("best.pt", "last.pt"):
        trained = YOLO(os.path.join(out_dir, weight))
        scores[weight] = {"own_val": class_metrics(trained.val(data=yaml_path, imgsz=args["imgsz"], batch=args["batch"], plots=False, verbose=False), task, classes)}
        for name, (extra_doc, extra_images) in extra.items():
            extra_fold = next(f for f in extra_doc["folds"] if f["fold"] == k)
            if extra_fold["val"]:
                extra_yaml = data_yaml(f"{name}_val_fold_{k}", extra_images, extra_fold["train"][:1], extra_fold["val"], classes)
                scores[weight][f"val_of_{name}"] = class_metrics(trained.val(data=extra_yaml, imgsz=args["imgsz"], batch=args["batch"], plots=False, verbose=False), task, classes)
    json.dump({"fold": k, "label_source": doc["label_source"], "n_train": len(fold["train"]), "n_val": len(fold["val"]), "scores": scores},
              open(os.path.join(out_dir, "val_metrics.json"), "w"), indent=1)
    best = YOLO(os.path.join(out_dir, "best.pt"))
    preds = {"own_val": predictions(best, [os.path.join(images_dir, n + ".jpg") for n in fold["val"]], task, predict_args)}
    for name, (extra_doc, extra_images) in extra.items():
        extra_fold = next(f for f in extra_doc["folds"] if f["fold"] == k)
        preds[f"val_of_{name}"] = predictions(best, [os.path.join(extra_images, n + ".jpg") for n in extra_fold["val"]], task, predict_args)
    json.dump(preds, open(os.path.join(out_dir, "predictions_val.json"), "w"))
    shutil.rmtree(os.path.join(out_dir, "train", "weights"), ignore_errors=True)
    info["folds"][k] = {"seconds": round(time.time() - start, 1)}
    json.dump(info, open(os.path.join(WORK, "run_info.json"), "w"), indent=1)
    print(f"fold {k} done in {time.time() - start:.0f} s", flush=True)

if FINAL:  # noqa: F821
    start = time.time()
    out_dir = os.path.join(WORK, "final")
    names = [item["name"] for item in doc["images"]]
    yaml_path = data_yaml(f"{MODEL}_final", images_dir, names, names[:1], classes)  # noqa: F821
    model = YOLO(doc["base_weights"])
    model.train(data=yaml_path, project=out_dir, name="train", exist_ok=True, plots=False, val=False, **args)
    shutil.move(os.path.join(out_dir, "train", "weights", "last.pt"), os.path.join(out_dir, "last.pt"))
    for name in ("results.csv", "args.yaml"):
        if os.path.exists(os.path.join(out_dir, "train", name)):
            shutil.copyfile(os.path.join(out_dir, "train", name), os.path.join(out_dir, name))
    shutil.rmtree(os.path.join(out_dir, "train", "weights"), ignore_errors=True)
    photos_json = glob.glob(os.path.join(INPUT, "**", "photos.json"), recursive=True)
    if photos_json:
        root = os.path.dirname(photos_json[0])
        photos = json.load(open(photos_json[0], encoding="utf-8"))["photos"]
        final = YOLO(os.path.join(out_dir, "last.pt"))
        preds = predictions(final, [os.path.join(root, os.path.basename(p["work_file"])) for p in photos], task, predict_args)
        size = {p["file_id"]: p["orig_size"] for p in photos}
        orig = {fid: [{**it, "box": [round(it["box_n"][0] * size[fid][0], 1), round(it["box_n"][1] * size[fid][1], 1),
                                     round(it["box_n"][2] * size[fid][0], 1), round(it["box_n"][3] * size[fid][1], 1)]} for it in items]
                for fid, items in preds.items()}
        json.dump({"label_source": doc["label_source"], "model_name": MODEL, "predict_args": predict_args,  # noqa: F821
                   "coordinates": "original photo pixels (EXIF orientation applied)", "photos": orig},
                  open(os.path.join(out_dir, "predictions_photos.json"), "w"))
    info["final"] = {"seconds": round(time.time() - start, 1), "images": len(names), "photos_predicted": bool(photos_json)}
    json.dump(info, open(os.path.join(WORK, "run_info.json"), "w"), indent=1)
    print(f"final done in {time.time() - start:.0f} s", flush=True)
print("all done")
