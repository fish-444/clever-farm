"""Export the chosen shape suggester (D-012) for a server and time it on CPU. Kaggle only.
Owner rule 2026-12-08: wild (non-captive) iNaturalist photos are excluded. Train = captive train rows (seed 0,
up to 2,000 per shape), BioCLIP 2 embeddings, logistic regression. Re-checks D-012 on captive test rows and owner crops.
Writes shape_probe.npz (coef, intercept, classes), shape_suggester.json (model id, cut 0.5, licence), cpu_timing.csv,
check_owner.csv, check_captive_test.csv (top-1 and the 0.5 cut, to compare with eval v2: owner 951 / 1,016).
"""
import csv
import io
import json
import random
import subprocess
import sys
import tarfile
import time
from collections import defaultdict
from pathlib import Path

subprocess.run([sys.executable, "-m", "pip", "install", "-q", "open_clip_torch"], check=True)
import numpy as np  # noqa: E402
import open_clip  # noqa: E402
import torch  # noqa: E402
from PIL import Image  # noqa: E402
from sklearn.linear_model import LogisticRegression  # noqa: E402

INPUT, OUT = Path("/kaggle/input"), Path("/kaggle/working")
MODEL_ID, AUTO_CUT, TRAIN_PER_SHAPE = "hf-hub:imageomics/bioclip-2", 0.5, 2000
device = "cuda" if torch.cuda.is_available() else "cpu"


def read_csv(path):
    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader(f))


table = {r["taxon"]: r for r in read_csv(next(INPUT.rglob("taxon_to_shape.csv"))) if r["shape_key"]}
items, tests, rng = [], [], random.Random(0)
for manifest in sorted(INPUT.rglob("manifest_inaturalist.csv")):
    for r in read_csv(manifest):
        shape = (table.get(r["query_taxon"]) or {}).get("shape_key")
        if not shape or r["captive"] != "True":  # wild photos excluded (owner, 2026-12-08)
            continue
        (items if r["split"] == "train" else tests).append({"image_id": r["photo_id"], "shape": shape, "tar_dir": manifest.parent})
by_shape = defaultdict(list)
for it in items:
    by_shape[it["shape"]].append(it)
train = [it for v in by_shape.values() for it in rng.sample(v, min(len(v), TRAIN_PER_SHAPE))]
for it in train:
    it["split"] = "train"
for it in tests:
    it["split"] = "test"
wanted = {(str(it["tar_dir"]), it["image_id"]): it for it in train + tests}
print("train", len(train), "| captive test", len(tests), flush=True)
print("train per shape", sorted((k, min(len(v), TRAIN_PER_SHAPE)) for k, v in by_shape.items()), flush=True)

model, _, pre = open_clip.create_model_and_transforms(MODEL_ID)
model = model.to(device).eval()


def embed(pils):
    with torch.no_grad():
        f = model.encode_image(torch.stack([pre(p) for p in pils]).to(device)).float()
    return (f / f.norm(dim=-1, keepdim=True)).cpu().numpy()


X, y, split, batch = [], [], [], []
for tar_dir in sorted({it["tar_dir"] for it in train}):
    for tar_path in sorted(tar_dir.glob("photos_*.tar")):
        with tarfile.open(tar_path) as tar:
            for m in tar:
                it = wanted.get((str(tar_dir), Path(m.name).stem))
                if not it:
                    continue
                try:
                    batch.append(((it["shape"], it["split"]), Image.open(io.BytesIO(tar.extractfile(m).read())).convert("RGB")))
                except Exception:
                    continue
                if len(batch) == 64:
                    X.append(embed([b[1] for b in batch])); y += [b[0][0] for b in batch]; split += [b[0][1] for b in batch]; batch.clear()
                    if len(y) % 6400 == 0:
                        print("embedded", len(y), flush=True)
if batch:
    X.append(embed([b[1] for b in batch])); y += [b[0][0] for b in batch]; split += [b[0][1] for b in batch]
X, y, is_test = np.concatenate(X), np.array(y), np.array(split) == "test"
Xt, yt, X, y = X[is_test], y[is_test], X[~is_test], y[~is_test]
clf = LogisticRegression(max_iter=3000, class_weight="balanced").fit(X, y)
np.savez(OUT / "shape_probe.npz", coef=clf.coef_.astype(np.float32), intercept=clf.intercept_.astype(np.float32),
         classes=np.array(clf.classes_))


def suggest(emb, coef, intercept, classes):
    """What the server runs after embedding: softmax of the linear layer, top 3, auto_shape when score >= cut."""
    z = emb @ coef.T + intercept
    p = np.exp(z - z.max(axis=1, keepdims=True))
    p /= p.sum(axis=1, keepdims=True)
    return p


# self-check: the plain numpy softmax equals sklearn's predict_proba
assert np.allclose(suggest(X[:200], clf.coef_, clf.intercept_, clf.classes_), clf.predict_proba(X[:200]), atol=1e-5)

pt = suggest(Xt, clf.coef_, clf.intercept_, clf.classes_)
t1, auto = clf.classes_[pt.argmax(1)], pt.max(1) >= AUTO_CUT
with open(OUT / "check_captive_test.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["shape_key", "images", "top1_correct", "auto_shape_at_cut", "auto_and_wrong"])
    for s_ in ["all", *sorted(set(yt))]:
        k = np.ones(len(yt), bool) if s_ == "all" else yt == s_
        w.writerow([s_, int(k.sum()), int((t1[k] == yt[k]).sum()), int(auto[k].sum()), int((auto[k] & (t1[k] != yt[k])).sum())])
print("captive test top1", round(float((t1 == yt).mean()), 4), flush=True)
owner = sorted(p for d in INPUT.rglob("crops_448") for p in d.rglob("*.jpg"))
probs = np.concatenate([suggest(embed([Image.open(p).convert("RGB") for p in owner[i:i + 64]]),
                                clf.coef_, clf.intercept_, clf.classes_) for i in range(0, len(owner), 64)])
top1 = clf.classes_[probs.argmax(1)]
with open(OUT / "check_owner.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["crops", "top1_broad_leaf", "auto_shape_at_cut", "auto_and_wrong"])
    auto = probs.max(1) >= AUTO_CUT
    w.writerow([len(owner), int((top1 == "broad_leaf").sum()), int(auto.sum()), int((auto & (top1 != "broad_leaf")).sum())])
print("owner broad_leaf", int((top1 == "broad_leaf").sum()), "/", len(owner), flush=True)

# CPU timing, one photo at a time as a server request would
model = model.to("cpu")
device = "cpu"
rows = []
for p in owner[:30]:
    t0 = time.time()
    suggest(embed([Image.open(p).convert("RGB")]), clf.coef_, clf.intercept_, clf.classes_)
    rows.append(time.time() - t0)
n_params = sum(p.numel() for p in model.visual.parameters())
with open(OUT / "cpu_timing.csv", "w", newline="") as f:
    csv.writer(f).writerows([["images", "first_s", "median_s_after_first", "torch_threads", "visual_params"],
                             [len(rows), round(rows[0], 3), round(float(np.median(rows[1:])), 3),
                              torch.get_num_threads(), n_params]])
json.dump({"model": MODEL_ID, "model_licence": "MIT", "head": "shape_probe.npz (logistic regression, 2,000/shape)",
           "auto_cut": AUTO_CUT, "decision": "D-012", "training_data": "iNaturalist cc0/cc-by, captive only", "commercial_ok": False,
           "is_proposal": True, "classes": list(map(str, clf.classes_))},
          open(OUT / "shape_suggester.json", "w"), indent=1)
print("cpu median s", round(float(np.median(rows[1:])), 3), "| params", n_params, flush=True)
