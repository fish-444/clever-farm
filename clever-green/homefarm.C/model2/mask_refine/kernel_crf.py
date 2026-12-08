"""Kaggle kernel (GPU for SAM, CPU for CRF): dense CRF inside each YOLO leaf box (CLI addendum 2026-12-08, option a).

Datasets: hfc-fd-leafbox-v14-261123 (images), hfc-fd-samjob-261123-v2 (sam2 package), hfc-crf-job-261208
(crf_job.json + refine.py, built by crf_prepare.py). The first run kept binary masks only, so SAM is re-run with the
stored points to get the probability map of two sources per leaf box: s1 (step 1) and best (steps 1-2-3, neg centres,
band 0.3-0.7, k 4). Per source and CRF setting (crf_params):
  unary    = SAM probability inside the box (clamped to [1e-4, 1 - 1e-4])
  guard    = pixels of the OTHER leaves' confident masks (probability > guard_prob, clipped to their boxes) are fixed
             background for this leaf (unary ~0, and removed again after CRF)
  pairwise = SimpleCRF densecrf (RGB colour + position), only on the box crop; the result is clipped to the box.
Saved per leaf box: re-run vs first-run agreement (IoU), CRF masks as box-local run lengths, CRF seconds, guard pixels.
Step 4, the overlap rules and every measure run on the PC (evaluate.py --phase crf).
Output /kaggle/working/out/: crf.jsonl.gz, run_info.json.
Local smoke test: SMOKE=1 CRF_STUB=1 V14=<dir> JOB=<dir> SAM2_DIR=<dir> SAM2_RUNTIME=<dir> HOMEFARM_CKPT=<pt> HOMEFARM_SKIP_PIP=1 OUT=<dir>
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
# SimpleCRF (BSD-3-Clause) from source: the PyPI 0.2.2 wheel is cp312 only and the 0.2.1.1 sdist fails to build on
# the Kaggle image (Python 3.13); this commit builds there (probe kernel hfc-crf-probe-261208 v2, 2026-12-08)
CRF_PIP = "git+https://github.com/HiLab-git/SimpleCRF.git@134ecd12aa93d8ddb33398fbcfb0966e0ecce4d8"


def find(pattern, env):
    if os.environ.get(env):
        return os.environ[env]
    hits = sorted(glob.glob(f"/kaggle/input/**/{pattern}", recursive=True))
    if not hits:
        raise FileNotFoundError(f"{pattern} not under /kaggle/input")
    return os.path.dirname(hits[0])


V14 = find("rf000_IMG_7102.jpg", "V14")
JOB = find("crf_job.json", "JOB")
SAM2_DIR = os.environ.get("SAM2_DIR") or os.path.dirname(find("sam2_image_predictor.py", "_none_").rstrip("/"))
sys.path[:0] = [SAM2_DIR, JOB]
if os.environ.get("SAM2_RUNTIME"):                 # local smoke only: hydra / iopath from a vendored folder, last on the path
    sys.path.append(os.environ["SAM2_RUNTIME"])
OUT = os.environ.get("OUT", "/kaggle/working/out")
os.makedirs(OUT, exist_ok=True)
job = json.load(open(os.path.join(JOB, "crf_job.json"), encoding="utf-8"))
if os.environ.get("HOMEFARM_SKIP_PIP") != "1":
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "hydra-core==1.3.2", "iopath==0.1.10"], check=True)
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", os.environ.get("CRF_PIP", CRF_PIP)], check=True)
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

import refine  # noqa: E402  (job dataset copy of model2/mask_refine/refine.py)

if os.environ.get("CRF_STUB") == "1":             # local smoke only: no CRF package here; argmax of the unary
    class denseCRF:  # noqa: N801
        @staticmethod
        def densecrf(img, prob, param):
            return prob.argmax(axis=2).astype(np.int32)
else:
    import denseCRF  # noqa: E402  (SimpleCRF)

dev = "cuda" if torch.cuda.is_available() else "cpu"
predictor = SAM2ImagePredictor(build_sam2(job["sam"]["model_config"], ckpt, device=dev))
PARAMS = {k: tuple(float(v) for v in p) for k, p in job["crf_params"].items()}
G = float(job["guard_prob"])
EPS = 1e-4


def sync():
    if dev == "cuda":
        torch.cuda.synchronize()


def source_logit(box, src):
    """Re-run SAM with the stored points of one source (same rules as refine.run_type)."""
    if src == "s1":
        return refine._predict(predictor, box["xyxy"], [], [])[0]
    neg = box["neg"]
    band = [p for p, _ in box["band"]]
    labels = [lab for _, lab in box["band"]]
    if not neg and not band:
        return refine._predict(predictor, box["xyxy"], [], [])[0]
    return refine._predict(predictor, box["xyxy"], neg + band, [0] * len(neg) + labels)[0]


def iou(a, b):
    u = (a | b).sum()
    return round(float((a & b).sum() / u), 4) if u else 1.0


def crf_box(rgb, prob, guard, param):
    p = np.clip(prob, EPS, 1 - EPS)
    p[guard] = EPS
    P = np.ascontiguousarray(np.stack([1 - p, p], axis=2).astype(np.float32))
    lab = denseCRF.densecrf(np.ascontiguousarray(rgb), P, param)
    return (np.asarray(lab) == 1) & ~guard


images = job["images"][:2] if SMOKE else job["images"]
t_all = time.time()
fout = gzip.open(os.path.join(OUT, "crf.jsonl.gz"), "wt", encoding="utf-8")
for n, im in enumerate(images):
    rgb = np.asarray(Image.open(os.path.join(V14, im["name"] + ".jpg")).convert("RGB"))
    H, W = rgb.shape[:2]
    bnds = [refine.box_bounds(b["xyxy"], H, W) for b in im["L"]]
    rec = {"name": im["name"], "L": [{"agree": {}, "crf": {}, "t_crf": {}, "guard_px": {}} for _ in im["L"]]}
    with torch.inference_mode():
        predictor.set_image(rgb)
        for src in ("s1", "best"):
            probs = []                                            # box crops of the SAM probability
            for i, box in enumerate(im["L"]):
                y0, y1, x0, x1 = bnds[i]
                logit = source_logit(box, src)
                m = refine.clip(logit > 0, bnds[i])
                rec["L"][i]["agree"][src] = iou(m, refine.unrle(box[src], H, W))
                probs.append(refine.sigmoid(logit[y0:y1, x0:x1]))
            sync()
            for i in range(len(im["L"])):
                y0, y1, x0, x1 = bnds[i]
                guard = np.zeros((y1 - y0, x1 - x0), bool)
                for j in range(len(im["L"])):
                    if j == i:
                        continue
                    a0, a1, b0, b1 = max(y0, bnds[j][0]), min(y1, bnds[j][1]), max(x0, bnds[j][2]), min(x1, bnds[j][3])
                    if a0 < a1 and b0 < b1:
                        pj = probs[j][a0 - bnds[j][0]:a1 - bnds[j][0], b0 - bnds[j][2]:b1 - bnds[j][2]]
                        guard[a0 - y0:a1 - y0, b0 - x0:b1 - x0] |= pj > G
                rec["L"][i]["guard_px"][src] = int(guard.sum())
                for pk, param in PARAMS.items():
                    t = time.perf_counter()
                    sub = crf_box(rgb[y0:y1, x0:x1], probs[i], guard, param) if y1 > y0 and x1 > x0 else guard
                    rec["L"][i]["t_crf"][f"{src}|{pk}"] = round(time.perf_counter() - t, 4)
                    full = np.zeros((H, W), bool)
                    full[y0:y1, x0:x1] = sub
                    rec["L"][i]["crf"][f"{src}|{pk}"] = refine.rle(full, bnds[i])
    fout.write(json.dumps(rec) + "\n")
    print(n, im["name"], len(im["L"]), round(time.time() - t_all, 1), flush=True)
fout.close()
import importlib.metadata as md  # noqa: E402
json.dump({"images": len(images), "seconds": round(time.time() - t_all, 1), "device": dev,
           "gpu": torch.cuda.get_device_name(0) if dev == "cuda" else None, "torch": torch.__version__,
           "python": sys.version, "simplecrf": None if os.environ.get("CRF_STUB") == "1" else md.version("SimpleCRF"),
           "crf_pip": os.environ.get("CRF_PIP", CRF_PIP), "smoke": SMOKE, "crf_params": job["crf_params"],
           "guard_prob": G, "sam_sha256": job["sam"]["checkpoint_sha256"]},
          open(os.path.join(OUT, "run_info.json"), "w"), indent=1)
print("done", len(images), round(time.time() - t_all, 1))
