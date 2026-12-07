"""Kaggle kernel: one SAM 2.1 mask per leaf box (box prompt + negative points, best of the multimask outputs), pixel
overlaps resolved by the higher logit, largest piece kept. Public, untuned SAM 2.1 base+: proposals only.

Inputs (attached datasets): photos.json + <file_id>.jpg (work photos); sam2 package + masks.py (samjob dataset);
leafbox_sam_job.json + instance_core.py (this job). Writes /kaggle/working/instances/<file_id>.json (polygons in
ORIGINAL-photo pixels, one record per leaf box, in box order) and run_info.json. The Step 3 clean-up runs on the PC.
"""

import glob
import hashlib
import json
import os
import subprocess
import sys
import time
import urllib.request

INPUT = os.environ.get("HOMEFARM_INPUT", "/kaggle/input")
WORK = os.environ.get("HOMEFARM_WORK", "/kaggle/working")
CKPT_DIR = os.environ.get("HOMEFARM_CKPT_DIR", "/tmp/hfc_ckpt")  # outside the kernel output


def find(name):
    hits = sorted(glob.glob(os.path.join(INPUT, "**", name), recursive=True))
    return hits[0] if hits else None


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


job = json.load(open(find("leafbox_sam_job.json"), encoding="utf-8"))
photos_json = find("photos.json")
photo_root = os.path.dirname(photos_json)
photos = {p["file_id"]: p for p in json.load(open(photos_json, encoding="utf-8"))["photos"]}
sys.path.insert(0, os.path.dirname(find("masks.py")))
sys.path.insert(0, os.path.dirname(find("instance_core.py")))
import instance_core  # noqa: E402
import masks as masks_mod  # noqa: E402

predictor_file = find("sam2_image_predictor.py")
sys.path.insert(0, os.path.dirname(os.path.dirname(predictor_file)))
if os.environ.get("HOMEFARM_SKIP_PIP") != "1":
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "hydra-core==1.3.2", "iopath==0.1.10"], check=True)
ckpt = os.environ.get("HOMEFARM_CKPT")
if not ckpt:
    os.makedirs(CKPT_DIR, exist_ok=True)
    ckpt = os.path.join(CKPT_DIR, os.path.basename(job["sam"]["checkpoint_url"]))
    urllib.request.urlretrieve(job["sam"]["checkpoint_url"], ckpt)
if sha256(ckpt) != job["sam"]["checkpoint_sha256"]:
    raise SystemExit("checkpoint sha256 differs from the job")

import numpy as np  # noqa: E402
import torch  # noqa: E402
from PIL import Image  # noqa: E402
from sam2.build_sam import build_sam2  # noqa: E402
from sam2.sam2_image_predictor import SAM2ImagePredictor  # noqa: E402

device = "cuda" if torch.cuda.is_available() else "cpu"
predictor = SAM2ImagePredictor(build_sam2(job["sam"]["model_config"], ckpt, device=device))
os.makedirs(os.path.join(WORK, "instances"), exist_ok=True)
thr = job["mask_logit_threshold"]
limit = int(os.environ.get("HOMEFARM_LIMIT", "0")) or None
items = list(job["photos"].items())[:limit]
seconds, failed, n_boxes, n_masks = [], [], 0, 0
for k, (fid, entry) in enumerate(items):
    start = time.time()
    try:
        photo = photos[fid]
        scale = photo["scale"]
        rgb = np.asarray(Image.open(os.path.join(photo_root, os.path.basename(photo["work_file"]))).convert("RGB"))
        boxes = [[v * scale for v in b["box"]] for b in entry["leaf_boxes"]]
        logits, scores, negs = [], [], []
        with torch.inference_mode(), torch.autocast(device, dtype=torch.float16, enabled=device == "cuda"):
            if boxes:
                predictor.set_image(rgb)
            for i, box in enumerate(boxes):
                pts = instance_core.negative_points(boxes, i)
                out_masks, out_scores, _ = predictor.predict(
                    point_coords=np.array(pts, np.float32) if pts else None,
                    point_labels=np.zeros(len(pts), np.int32) if pts else None,
                    box=np.array(box, np.float32), multimask_output=job["multimask_output"], return_logits=True)
                best = int(np.argmax(out_scores))
                logits.append(np.asarray(out_masks[best], np.float32))
                scores.append(float(out_scores[best]))
                negs.append(len(pts))
        resolved, own_px = instance_core.resolve_overlaps(logits, thr)
        records = []
        for i, (b, mask) in enumerate(zip(entry["leaf_boxes"], resolved)):
            piece, pieces, dropped = instance_core.largest_piece(mask) if mask.any() else (mask, 0, 0)
            polys = masks_mod.mask_to_polygons(piece, job["polygon_tolerance_px"], 0.0) if piece.any() else []
            polys = [[[round(x / scale, 1), round(y / scale, 1)] for x, y in p] for p in polys[:1]]
            records.append({"leaf_id": b["leaf_id"], "box": b["box"], "box_conf": b["conf"], "sam_score": round(scores[i], 4),
                            "negative_points": negs[i], "own_px_work": own_px[i], "resolved_px_work": int(mask.sum()),
                            "pieces": pieces, "dropped_px_work": dropped, "kept_px_work": int(piece.sum()), "polygons": polys})
        n_boxes += len(boxes)
        n_masks += len(records)
        json.dump({"file_id": fid, "label_source": "auto_proposal", "model": job["sam"]["model_name"], "work_scale": scale,
                   "records": records}, open(os.path.join(WORK, "instances", f"{fid}.json"), "w", encoding="utf-8"))
        seconds.append(time.time() - start)
        print(f"{k + 1}/{len(items)} {fid}: {len(boxes)} boxes -> {len(records)} masks, {seconds[-1]:.1f} s", flush=True)
    except Exception as exc:  # one bad photo must not lose the others
        failed.append({"file_id": fid, "reason": f"{type(exc).__name__}: {exc}"})
        print(f"{fid}: FAILED {exc}", flush=True)

seconds.sort()
json.dump({"model_name": job["sam"]["model_name"], "public_untuned": True, "device": device,
           "gpu": torch.cuda.get_device_name(0) if device == "cuda" else None, "torch": torch.__version__,
           "photos": len(items), "boxes": n_boxes, "masks": n_masks, "failed": failed,
           "seconds_per_photo_median": seconds[len(seconds) // 2] if seconds else None, "seconds_total": round(sum(seconds), 1)},
          open(os.path.join(WORK, "run_info.json"), "w", encoding="utf-8"), indent=1)
print("done boxes", n_boxes, "masks", n_masks, "failed", len(failed))
