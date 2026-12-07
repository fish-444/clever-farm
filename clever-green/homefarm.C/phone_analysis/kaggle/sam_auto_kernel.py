"""Kaggle kernel: SAM 2.1 automatic masks for the photos of one homefarm.C pack (label proposals only).

Runs on a Kaggle T4 (fp16 autocast; T4 has no bf16). Self-contained: it reads everything from the
attached dataset made by `python -m phone_analysis.kaggle_sam_auto`:

    manifest.json        the photos (already shrunk for SAM), the model and the generator arguments
    images/<stem>.jpg
    code/masks.py        the same mask -> polygon code the PC uses

and writes to /kaggle/working:

    masks/<name>.json    polygons in the ORIGINAL photo's pixel coordinates; <name> is <stem> for a whole
                         photo and <stem>__<canopy id> for one canopy box of a photo
    run_info.json        versions, device, checkpoint sha256, seconds per photo, failures

The model is the public, untuned SAM 2.1: its masks are proposals for a human to check, never results.
The sam2 code and the checkpoint are taken from an attached dataset when one holds them, otherwise
fetched from the internet (the kernel needs internet on); the checkpoint's sha256 must match the manifest.

Local smoke test: set HOMEFARM_INPUT / HOMEFARM_WORK (and HOMEFARM_SAM_REPO, HOMEFARM_CKPT to skip downloads).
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


def find(name: str) -> str | None:
    hits = sorted(glob.glob(os.path.join(INPUT, "**", name), recursive=True))
    return hits[0] if hits else None


def sha256(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


manifest_path = find("manifest.json")
if manifest_path is None:
    raise SystemExit("manifest.json not found under " + INPUT)
manifest = json.load(open(manifest_path, encoding="utf-8"))
root = os.path.dirname(manifest_path)
sam = manifest["sam"]
sys.path.insert(0, os.path.join(root, "code"))
import masks as masks_mod  # noqa: E402  (phone_analysis/masks.py, shipped in the dataset)

# ---- sam2 code: an attached copy, else pip from GitHub
repo = os.environ.get("HOMEFARM_SAM_REPO")
if repo is None:
    hit = find("sam2_image_predictor.py")
    repo = os.path.dirname(os.path.dirname(hit)) if hit else None
if repo:
    sys.path.insert(0, repo)
    runtime = os.environ.get("HOMEFARM_SAM_RUNTIME")
    if runtime:
        sys.path.insert(0, runtime)
    else:
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", "hydra-core", "iopath"], check=True)
else:
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", sam["pip_spec"]], check=True)

# ---- checkpoint: an attached copy, else download; the sha256 must match
ckpt = os.environ.get("HOMEFARM_CKPT") or find(os.path.basename(sam["checkpoint_url"]))
if ckpt is None:
    ckpt = os.path.join(WORK, os.path.basename(sam["checkpoint_url"]))
    urllib.request.urlretrieve(sam["checkpoint_url"], ckpt)
ckpt_sha = sha256(ckpt)
if ckpt_sha != sam["checkpoint_sha256"]:
    raise SystemExit(f"checkpoint sha256 {ckpt_sha} differs from the manifest {sam['checkpoint_sha256']}")

import numpy as np  # noqa: E402
import torch  # noqa: E402
from PIL import Image  # noqa: E402
from sam2.automatic_mask_generator import SAM2AutomaticMaskGenerator  # noqa: E402
from sam2.build_sam import build_sam2  # noqa: E402

device = "cuda" if torch.cuda.is_available() else "cpu"
model = build_sam2(sam["model_config"], ckpt, device=device, apply_postprocessing=False)
generator = SAM2AutomaticMaskGenerator(model, **sam["auto_generator_args"])
os.makedirs(os.path.join(WORK, "masks"), exist_ok=True)

photos = manifest["photos"][:int(os.environ.get("HOMEFARM_LIMIT", "0")) or None]
seconds, failed = {}, []
fp16, fp16_note = device == "cuda", None
for k, photo in enumerate(photos):
    name = photo.get("name", photo["stem"])  # a whole photo, or one canopy box of it (<stem>__<canopy id>)
    offset_x, offset_y = photo.get("offset", [0, 0])
    out_path = os.path.join(WORK, "masks", name + ".json")
    try:
        rgb = np.asarray(Image.open(os.path.join(root, photo["file"])).convert("RGB"))
        start = time.time()
        try:
            with torch.inference_mode(), torch.autocast(device, dtype=torch.float16, enabled=fp16):
                found = generator.generate(rgb)
        except Exception as exc:
            if not fp16:
                raise
            fp16, fp16_note = False, f"fp16 failed on {photo['stem']} ({type(exc).__name__}: {exc}); fp32 from there on"
            print(fp16_note, flush=True)
            with torch.inference_mode():
                found = generator.generate(rgb)
        took = round(time.time() - start, 2)
        scale = photo["scale"]
        items = []
        for item in sorted(found, key=lambda m: -m["area"]):
            polygons = masks_mod.mask_to_polygons(item["segmentation"], manifest["polygon_tolerance_px"], manifest["min_part_share"])
            if polygons:
                items.append({"polygons": [[[round(x / scale + offset_x, 1), round(y / scale + offset_y, 1)] for x, y in p] for p in polygons],
                              "predicted_iou": round(float(item["predicted_iou"]), 4),
                              "stability_score": round(float(item["stability_score"]), 4)})
        json.dump({"schema": "sam-auto-masks-1", "kind": "model_proposal", "pack_id": manifest["pack_id"], "stem": photo["stem"],
                   "key": photo["key"], "raw_sha256": photo["raw_sha256"], "img_size": photo["img_size"], "scale": scale,
                   "name": name, "canopy_id": photo.get("canopy_id"), "crop_box": photo.get("crop_box"),
                   "seconds": took, "masks": items}, open(out_path, "w", encoding="utf-8"))
        seconds[name] = took
        print(f"{k + 1}/{len(photos)} {name}: {len(items)} masks, {took} s", flush=True)
    except Exception as exc:  # one bad photo must not lose the others; it is listed in run_info.json
        failed.append({"stem": photo["stem"], "name": name, "reason": f"{type(exc).__name__}: {exc}"})
        print(f"{k + 1}/{len(photos)} {name}: FAILED {exc}", flush=True)

times = sorted(seconds.values())
json.dump({"pack_id": manifest["pack_id"], "model_name": sam["model_name"], "public_untuned": True, "model_config": sam["model_config"],
           "checkpoint_sha256": ckpt_sha, "auto_generator_args": sam["auto_generator_args"], "device": device,
           "gpu": torch.cuda.get_device_name(0) if device == "cuda" else None, "fp16_autocast_at_end": fp16, "fp16_note": fp16_note,
           "torch": torch.__version__, "photos": len(photos), "done": len(seconds), "failed": failed,
           "seconds_per_photo": {"median": times[len(times) // 2], "max": times[-1]} if times else None},
          open(os.path.join(WORK, "run_info.json"), "w", encoding="utf-8"), indent=1)
print("done", len(seconds), "failed", len(failed))
