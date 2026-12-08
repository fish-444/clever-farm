"""Kaggle kernel (GPU): in-box refinement masks for all candidate prompts, 175 v14 images (CLI prompt 2026-12-07).

Datasets: hfc-fd-leafbox-v14-261123 (images), hfc-fd-samjob-261123-v2 (sam2 package), hfc-inbox-refine-job-261207
(job.json = held-out v14 L / C boxes per image + refine.py). Per image: Depth Anything V2 Small (pinned revision, the
native map is saved for the depth overlap rule) and ONE SAM 2.1 base+ embedding; per box type: refine.run_type with
both negative-point variants and all 9 (band, k) pairs. Saved per box: the step-1, step-1+2 and step-1+2+3 masks as
box-local run lengths, the points used and the SAM call times. Hole filling, overlap rules and every measure run on
the PC (evaluate.py). No threshold is applied here.
Output /kaggle/working/out/: masks.jsonl.gz (one line per image), depth.npz (float16 native maps), run_info.json.
Local smoke test: SMOKE=1 V14=<dir> JOB=<dir> SAM2_DIR=<dir with sam2/> HOMEFARM_CKPT=<pt> HOMEFARM_SKIP_PIP=1 OUT=<dir>
"""

import glob
import gzip
import hashlib
import json
import os
import subprocess
import sys
import time
import urllib.request

SMOKE = os.environ.get("SMOKE") == "1"


def find(pattern, env):
    if os.environ.get(env):
        return os.environ[env]
    hits = sorted(glob.glob(f"/kaggle/input/**/{pattern}", recursive=True))
    if not hits:
        raise FileNotFoundError(f"{pattern} not under /kaggle/input")
    return os.path.dirname(hits[0])


V14 = find("rf000_IMG_7102.jpg", "V14")
JOB = find("job.json", "JOB")
SAM2_DIR = os.environ.get("SAM2_DIR") or os.path.dirname(find("sam2_image_predictor.py", "_none_").rstrip("/"))
sys.path[:0] = [SAM2_DIR, JOB]
if os.environ.get("SAM2_RUNTIME"):                 # local smoke only: hydra / iopath from a vendored folder, last on the path
    sys.path.append(os.environ["SAM2_RUNTIME"])
OUT = os.environ.get("OUT", "/kaggle/working/out")
os.makedirs(OUT, exist_ok=True)
job = json.load(open(os.path.join(JOB, "job.json"), encoding="utf-8"))
if os.environ.get("HOMEFARM_SKIP_PIP") != "1":
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "hydra-core==1.3.2", "iopath==0.1.10"], check=True)
ckpt = os.environ.get("HOMEFARM_CKPT")
if not ckpt:
    ckpt = "/kaggle/working/sam2.1_hiera_base_plus.pt"
    urllib.request.urlretrieve(job["sam"]["checkpoint_url"], ckpt)
if hashlib.sha256(open(ckpt, "rb").read()).hexdigest() != job["sam"]["checkpoint_sha256"]:
    raise SystemExit("checkpoint sha256 differs from the job")

import numpy as np  # noqa: E402
import torch  # noqa: E402
from PIL import Image  # noqa: E402
from sam2.build_sam import build_sam2  # noqa: E402
from sam2.sam2_image_predictor import SAM2ImagePredictor  # noqa: E402
from transformers import AutoImageProcessor, AutoModelForDepthEstimation  # noqa: E402

import refine  # noqa: E402  (job dataset copy of model2/mask_refine/refine.py)

dev = "cuda" if torch.cuda.is_available() else "cpu"
predictor = SAM2ImagePredictor(build_sam2(job["sam"]["model_config"], ckpt, device=dev))
proc = AutoImageProcessor.from_pretrained(job["depth"]["id"], revision=job["depth"]["revision"])
dmodel = AutoModelForDepthEstimation.from_pretrained(job["depth"]["id"], revision=job["depth"]["revision"]).eval().to(dev)
cand = job["candidates"]
BANDS_K = [((b[0], b[1]), k) for b in cand["band"] for k in cand["k"]]


def sync():
    if dev == "cuda":
        torch.cuda.synchronize()


def key_str(key):
    nv, lo, hi, k = key
    return f"{nv}|{lo}-{hi}|{k}"


images = job["images"][:3] if SMOKE else job["images"]
depths, t_all = {}, time.time()
fout = gzip.open(os.path.join(OUT, "masks.jsonl.gz"), "wt", encoding="utf-8")
for n, im in enumerate(images):
    rgb = np.asarray(Image.open(os.path.join(V14, im["name"] + ".jpg")).convert("RGB"))
    H, W = rgb.shape[:2]
    rec = {"name": im["name"], "size": [W, H], "t": {}}
    with torch.inference_mode():
        sync(); t = time.perf_counter()
        d = dmodel(**{k: v.to(dev) for k, v in proc(images=rgb, return_tensors="pt").items()}).predicted_depth[0].float().cpu().numpy()
        sync(); rec["t"]["depth"] = time.perf_counter() - t
        depths[im["name"]] = d.astype(np.float16)
        t = time.perf_counter()
        predictor.set_image(rgb)
        sync(); rec["t"]["embed"] = time.perf_counter() - t
        for typ in ("L", "C"):
            boxes = [b[:4] for b in im[typ]]
            rs = refine.run_type(predictor, boxes, H, W, negs=cand["neg"], bands_k=BANDS_K, seed=job["band_seed"])
            recs = []
            for b, r in zip(boxes, rs):
                bb = refine.box_bounds(b, H, W)
                recs.append({"score1": round(r["score1"], 4), "t1": r["t1"],
                             "s1": refine.rle(r["s1"], bb),
                             "s12": {nv: refine.rle(m, bb) for nv, m in r["s12"].items()},
                             "neg": r["neg"], "t12": r["t12"],
                             "s123": {key_str(kk): refine.rle(m, bb) for kk, m in r["s123"].items()},
                             "band": {key_str(kk): v for kk, v in r["band"].items()},
                             "t123": {key_str(kk): v for kk, v in r["t123"].items()}})
            rec[typ] = recs
    fout.write(json.dumps(rec) + "\n")
    if n % 10 == 0:
        print(n, im["name"], len(im["L"]), len(im["C"]), round(time.time() - t_all, 1), flush=True)
fout.close()
np.savez_compressed(os.path.join(OUT, "depth.npz"), **depths)
import transformers  # noqa: E402
json.dump({"images": len(images), "seconds": round(time.time() - t_all, 1), "device": dev,
           "gpu": torch.cuda.get_device_name(0) if dev == "cuda" else None, "torch": torch.__version__,
           "transformers": transformers.__version__, "smoke": SMOKE, "sam_sha256": job["sam"]["checkpoint_sha256"],
           "depth": job["depth"], "bands_k": BANDS_K, "negs": cand["neg"]},
          open(os.path.join(OUT, "run_info.json"), "w"), indent=1)
print("done", len(images), round(time.time() - t_all, 1))
