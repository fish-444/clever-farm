"""Kaggle kernel: SAM 2.1 automatic masks inside each canopy box (box + margin), mapped back to the photo.

Public, untuned SAM 2.1 base+: leaf PROPOSALS for an automatic draft run (label_source auto_draft), never results.
Inputs (attached datasets): photos.json + <file_id>.jpg (the work photos), sam_job.json (canopy boxes, margin,
generator arguments, checkpoint URL and sha256), masks.py (phone_analysis/masks.py) and the sam2 package code
(Tomato 3D vendored copy, read only). Writes /kaggle/working/masks/<file_id>.json and run_info.json.
Polygons are in ORIGINAL-photo pixels. Nothing is filtered here except by the generator's own thresholds;
the centre-inside-box rule and the label filter run on the PC.
"""

import glob
import hashlib
import json
import os
import subprocess
import sys
import time
import urllib.request
import zipfile

INPUT = os.environ.get("HOMEFARM_INPUT", "/kaggle/input")
WORK = os.environ.get("HOMEFARM_WORK", "/kaggle/working")


def find(name):
    hits = sorted(glob.glob(os.path.join(INPUT, "**", name), recursive=True))
    if not hits:
        for archive in glob.glob(os.path.join(INPUT, "**", "*.zip"), recursive=True):
            target = os.path.join(WORK, "unzipped", os.path.splitext(os.path.basename(archive))[0])
            if not os.path.isdir(target):
                zipfile.ZipFile(archive).extractall(target)
        hits = sorted(glob.glob(os.path.join(WORK, "unzipped", "**", name), recursive=True))
    return hits[0] if hits else None


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


job = json.load(open(find("sam_job.json"), encoding="utf-8"))
photos_json = find("photos.json")
photo_root = os.path.dirname(photos_json)
photos = {p["file_id"]: p for p in json.load(open(photos_json, encoding="utf-8"))["photos"]}
sys.path.insert(0, os.path.dirname(find("masks.py")))
import masks as masks_mod  # noqa: E402

predictor_file = find("sam2_image_predictor.py")
if predictor_file:
    sys.path.insert(0, os.path.dirname(os.path.dirname(predictor_file)))
    if os.environ.get("HOMEFARM_SKIP_PIP") != "1":
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", "hydra-core==1.3.2", "iopath==0.1.10"], check=True)
else:
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "git+https://github.com/facebookresearch/sam2.git"], check=True)

ckpt = os.environ.get("HOMEFARM_CKPT") or find(os.path.basename(job["sam"]["checkpoint_url"]))
if ckpt is None:
    ckpt = os.path.join(WORK, "ckpt", os.path.basename(job["sam"]["checkpoint_url"]))
    os.makedirs(os.path.dirname(ckpt), exist_ok=True)
    urllib.request.urlretrieve(job["sam"]["checkpoint_url"], ckpt)
ckpt_sha = sha256(ckpt)
if ckpt_sha != job["sam"]["checkpoint_sha256"]:
    raise SystemExit(f"checkpoint sha256 {ckpt_sha} differs from sam_job.json")

import numpy as np  # noqa: E402
import torch  # noqa: E402
from PIL import Image  # noqa: E402
from sam2.automatic_mask_generator import SAM2AutomaticMaskGenerator  # noqa: E402
from sam2.build_sam import build_sam2  # noqa: E402

device = "cuda" if torch.cuda.is_available() else "cpu"
model = build_sam2(job["sam"]["model_config"], ckpt, device=device, apply_postprocessing=False)
generator = SAM2AutomaticMaskGenerator(model, **job["sam"]["auto_generator_args"])
os.makedirs(os.path.join(WORK, "masks"), exist_ok=True)
fp16, fp16_note = device == "cuda", None
limit = int(os.environ.get("HOMEFARM_LIMIT", "0")) or None
items = list(job["photos"].items())[:limit]
seconds, failed, n_canopies = [], [], 0
for k, (file_id, entry) in enumerate(items):
    photo = photos[file_id]
    scale = photo["scale"]
    image = Image.open(os.path.join(photo_root, os.path.basename(photo["work_file"]))).convert("RGB")
    width, height = image.size
    done = []
    for canopy in entry["canopies"]:
        n_canopies += 1
        try:
            x1, y1, x2, y2 = (v * scale for v in canopy["box"])
            mx, my = job["sam"]["crop_margin_share"] * (x2 - x1), job["sam"]["crop_margin_share"] * (y2 - y1)
            left, top = max(0, int(x1 - mx)), max(0, int(y1 - my))
            right, bottom = min(width, int(np.ceil(x2 + mx))), min(height, int(np.ceil(y2 + my)))
            rgb = np.asarray(image.crop((left, top, right, bottom)))
            start = time.time()
            try:
                with torch.inference_mode(), torch.autocast(device, dtype=torch.float16, enabled=fp16):
                    found = generator.generate(rgb)
            except Exception as exc:
                if not fp16:
                    raise
                fp16, fp16_note = False, f"fp16 failed on {canopy['canopy_id']} ({type(exc).__name__}: {exc}); fp32 from there on"
                print(fp16_note, flush=True)
                with torch.inference_mode():
                    found = generator.generate(rgb)
            seconds.append(time.time() - start)
            out = []
            for item in sorted(found, key=lambda m: -m["area"]):
                polygons = masks_mod.mask_to_polygons(item["segmentation"], job["sam"]["polygon_tolerance_px"], job["sam"]["min_part_share"])
                if polygons:
                    out.append({"polygons": [[[round((x + left) / scale, 1), round((y + top) / scale, 1)] for x, y in p] for p in polygons],
                                "predicted_iou": round(float(item["predicted_iou"]), 4),
                                "stability_score": round(float(item["stability_score"]), 4),
                                "area_work_px": int(item["area"])})
            done.append({"canopy_id": canopy["canopy_id"], "box": canopy["box"],
                         "crop_box": [round(left / scale, 1), round(top / scale, 1), round(right / scale, 1), round(bottom / scale, 1)],
                         "crop_at_photo_edge": {"left": left == 0, "top": top == 0, "right": right == width, "bottom": bottom == height},
                         "masks": out})
            print(f"{k + 1}/{len(items)} {canopy['canopy_id']}: {len(out)} masks, {seconds[-1]:.1f} s", flush=True)
        except Exception as exc:  # one bad canopy must not lose the others
            failed.append({"canopy_id": canopy["canopy_id"], "reason": f"{type(exc).__name__}: {exc}"})
            print(f"{canopy['canopy_id']}: FAILED {exc}", flush=True)
    json.dump({"file_id": file_id, "label_source": "auto_draft", "model": job["sam"]["model_name"], "canopies": done},
              open(os.path.join(WORK, "masks", f"{file_id}.json"), "w", encoding="utf-8"))

seconds.sort()
json.dump({"model_name": job["sam"]["model_name"], "public_untuned": True, "label_source": "auto_draft", "checkpoint_sha256": ckpt_sha,
           "auto_generator_args": job["sam"]["auto_generator_args"], "crop_margin_share": job["sam"]["crop_margin_share"],
           "device": device, "gpu": torch.cuda.get_device_name(0) if device == "cuda" else None, "torch": torch.__version__,
           "fp16_autocast_at_end": fp16, "fp16_note": fp16_note, "photos": len(items), "canopies": n_canopies,
           "failed": failed, "seconds_per_canopy_median": seconds[len(seconds) // 2] if seconds else None,
           "seconds_total": round(sum(seconds), 1)},
          open(os.path.join(WORK, "run_info.json"), "w", encoding="utf-8"), indent=1)
print("done canopies", n_canopies, "failed", len(failed))
