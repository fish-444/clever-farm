"""DRAFT (Phase 0, not pushed, never run): suggest one of the 20 shape presets from a plant photo. Kaggle only.

Methods (no backbone fine-tuning):
  zero-shot  BioCLIP 2 (MIT) and OpenCLIP ViT-B-32 laion2b (MIT, re-check card) with 3 look prompts per shape, averaged
  probe      frozen image embeddings (DINOv2-base Apache-2.0, BioCLIP 2) + logistic regression and kNN on genus-derived labels
Test sets: iNaturalist held-out split (by observer), Mendeley (test only), owner's 1,016 Alocasia canopy crops (expected
broad_leaf; never used for training here, so the session split only labels the rows). Every output row is a proposal.
No threshold is chosen: coverage.csv lists coverage and error for a grid of score / margin cut values; the owner picks.
Domain-gap check (S-7): up to CROP_PER_SHAPE iNaturalist test photos per shape are also cropped to the best OWLv2
box (Apache-2.0) and scored as source "inaturalist_cropped"; crop_detect.csv lists every box and the photos with none.
Not in this script: the 30 check images, the owner's label-noise marks (contact sheets: hfc-shape-sheets-261207).
Inputs (private, on Kaggle): kernels hfc-inat-foliage-261206, hfc-inat-shapes-261207, hfc-mendeley-indoor-261206;
datasets hfc-foliage-canopy-crops-448-261206 and a small table dataset with taxon_to_shape.csv, prompts.csv,
owner_sessions.csv (to be created in Phase 1).
"""
import csv
import io
import random
import subprocess
import sys
import tarfile
import time
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

subprocess.run([sys.executable, "-m", "pip", "install", "-q", "open_clip_torch"], check=True)
import numpy as np  # noqa: E402
import open_clip  # noqa: E402
import torch  # noqa: E402
from PIL import Image  # noqa: E402
from sklearn.linear_model import LogisticRegression  # noqa: E402
from transformers import AutoImageProcessor, AutoModel, Owlv2ForObjectDetection, Owlv2Processor  # noqa: E402

INPUT, OUT = Path("/kaggle/input"), Path("/kaggle/working")
SEED = 0
TRAIN_PER_SHAPE = 2000  # data-volume cap for probe training (OPEN choice S-5), not tuned
KNN_K = 10  # fixed, not tuned
CROP_PER_SHAPE = 100  # sample size of the cropped domain-gap check, not tuned
DETECT_QUERIES = ["a potted plant", "a plant"]
DETECT_MIN = 0.1  # value from the transformers OWLv2 example, not tuned; below it the photo counts as "no box"
BATCH = 64
CUTS = [round(0.05 * i, 2) for i in range(20)]  # grid for the coverage table only; the owner picks a value
MENDELEY_SHAPE = {"aglaonema": "broad_leaf", "devil_s ivy": "vine", "devil's ivy": "vine", "n-joy pothos": "vine",
                  "heartleaf philodendron": "vine", "rhaphidophora": "vine", "zz plant": "broad_leaf"}  # Cryptanthus: OPEN
device = "cuda" if torch.cuda.is_available() else "cpu"


def find(name):
    hits = sorted(INPUT.rglob(name))
    print(name, "->", [str(h) for h in hits][:3], flush=True)
    return hits


def read_csv(path):
    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader(f))


table = {r["taxon"]: r for r in read_csv(find("taxon_to_shape.csv")[0]) if r["shape_key"]}
GROUP = {r["shape_key"]: r["crop_group"] for r in table.values()}
prompts = read_csv(find("prompts.csv")[0])
GROUP.update({r["shape_key"]: r["crop_group"] for r in prompts})
ZS_SHAPES = sorted({r["shape_key"] for r in prompts})  # 19: every shape but unknown_cone (not a look)
session = {r["photo_id"]: r["capture_date"] or "no_date" for r in read_csv(find("owner_sessions.csv")[0])}

# ---- which images: all test images, train capped per shape
items, rng = [], random.Random(SEED)
for manifest in find("manifest_inaturalist.csv"):
    for r in read_csv(manifest):
        shape = (table.get(r["query_taxon"]) or {}).get("shape_key")
        if shape:
            items.append({"source": "inaturalist_" + ("captive" if r["captive"] == "True" else "wild"), "split": r["split"],
                          "image_id": r["photo_id"], "shape": shape, "tar_dir": manifest.parent, "session": ""})
by_shape = defaultdict(list)
for it in items:
    if it["split"] == "train":
        by_shape[it["shape"]].append(it)
keep = {id(it) for v in by_shape.values() for it in rng.sample(v, min(len(v), TRAIN_PER_SHAPE))}
items = [it for it in items if it["split"] == "test" or id(it) in keep]
wanted = {(str(it["tar_dir"]), it["image_id"]): it for it in items}
print("inaturalist images selected", Counter((it["split"], it["shape"]) for it in items), flush=True)
test_by_shape = defaultdict(list)
for it in items:
    if it["split"] == "test":
        test_by_shape[it["shape"]].append(it)
to_crop = {id(it) for v in test_by_shape.values() for it in rng.sample(v, min(len(v), CROP_PER_SHAPE))}
owl_proc = Owlv2Processor.from_pretrained("google/owlv2-base-patch16-ensemble")
owl = Owlv2ForObjectDetection.from_pretrained("google/owlv2-base-patch16-ensemble").to(device).eval()
detect_rows = []


def crop_to_plant(it, data):
    """Best OWLv2 box over the queries, or None when no box reaches DETECT_MIN."""
    img = Image.open(io.BytesIO(data)).convert("RGB")
    with torch.no_grad():
        inputs = owl_proc(text=[DETECT_QUERIES], images=img, return_tensors="pt").to(device)
        size = max(img.size)  # OWLv2 pads to a square: boxes are relative to the padded side
        res = owl_proc.image_processor.post_process_object_detection(  # the processor-level method was removed
            owl(**inputs), threshold=DETECT_MIN, target_sizes=torch.tensor([[size, size]]).to(device))[0]
    if len(res["scores"]) == 0:
        detect_rows.append([it["image_id"], it["shape"], "", "", ""])
        return None
    best = int(res["scores"].argmax())
    x1, y1, x2, y2 = [int(v) for v in res["boxes"][best].tolist()]
    x1, y1, x2, y2 = max(x1, 0), max(y1, 0), min(x2, img.width), min(y2, img.height)
    detect_rows.append([it["image_id"], it["shape"], round(float(res["scores"][best]), 4),
                        round((x2 - x1) * (y2 - y1) / (img.width * img.height), 4), DETECT_QUERIES[int(res["labels"][best])]])
    if x2 - x1 < 8 or y2 - y1 < 8:
        return None
    out = io.BytesIO()
    img.crop((x1, y1, x2, y2)).save(out, "JPEG", quality=95)
    return out.getvalue()


def images():
    """Yield (meta, bytes)."""
    for tar_dir in sorted({it["tar_dir"] for it in items}):
        for tar_path in sorted(tar_dir.glob("photos_*.tar")):
            with tarfile.open(tar_path) as tar:
                for member in tar:
                    it = wanted.get((str(tar_dir), Path(member.name).stem))
                    if it:
                        data = tar.extractfile(member).read()
                        yield it, data
                        if id(it) in to_crop:
                            cropped = crop_to_plant(it, data)
                            if cropped:
                                yield {**it, "source": "inaturalist_cropped"}, cropped
    for z_path in find("original_data.zip"):
        with zipfile.ZipFile(z_path) as z:
            for n in sorted(z.namelist()):
                cls = Path(n).parent.name.strip().lower()
                if n.lower().endswith((".jpg", ".jpeg", ".png")) and cls in MENDELEY_SHAPE:
                    yield {"source": "mendeley", "split": "test", "image_id": n, "shape": MENDELEY_SHAPE[cls],
                           "session": ""}, z.read(n)
    for d in find("crops_448"):
        for p in sorted(d.rglob("*.jpg")):
            yield {"source": "owner_canopy_crop", "split": "test", "image_id": p.stem, "shape": "broad_leaf",
                   "session": session.get(p.stem.split("_")[0], "unknown")}, p.read_bytes()


# ---- encoders: each returns L2-normalised image embeddings for a list of PIL images
def clip_encoder(name, pretrained=None):
    model, _, pre = open_clip.create_model_and_transforms(name, pretrained=pretrained)
    model = model.to(device).eval()
    tok = open_clip.get_tokenizer(name)

    def enc(pils):
        f = model.encode_image(torch.stack([pre(p) for p in pils]).to(device))
        return f / f.norm(dim=-1, keepdim=True)

    def shape_text():  # mean of the normalised prompt embeddings of each shape
        rows = []
        for s in ZS_SHAPES:
            t = model.encode_text(tok([r["prompt"] for r in prompts if r["shape_key"] == s]).to(device))
            t = (t / t.norm(dim=-1, keepdim=True)).mean(0)
            rows.append(t / t.norm())
        return torch.stack(rows), model.logit_scale.exp()
    return enc, shape_text


def dino_encoder(name="facebook/dinov2-base"):
    proc, model = AutoImageProcessor.from_pretrained(name), AutoModel.from_pretrained(name).to(device).eval()

    def enc(pils):
        f = model(**proc(images=pils, return_tensors="pt").to(device)).pooler_output
        return f / f.norm(dim=-1, keepdim=True)
    return enc, None


ENCODERS = {"bioclip2": clip_encoder("hf-hub:imageomics/bioclip-2"),
            "openclip_b32": clip_encoder("ViT-B-32", "laion2b_s34b_b79k"),
            "dinov2_base": dino_encoder()}

meta, feats, seconds, unreadable, batch = [], defaultdict(list), Counter(), 0, []


def flush():
    pils = [b[1] for b in batch]
    with torch.no_grad():
        for name, (enc, _) in ENCODERS.items():
            t0 = time.time()
            feats[name].append(enc(pils).float().cpu().numpy().astype(np.float16))
            seconds[name] += time.time() - t0
    meta.extend(b[0] for b in batch)
    batch.clear()


for m, data in images():
    try:
        batch.append((m, Image.open(io.BytesIO(data)).convert("RGB")))
    except Exception:
        unreadable += 1
        continue
    if len(batch) == BATCH:
        flush()
        if len(meta) % (BATCH * 50) == 0:
            print("images", len(meta), flush=True)
if batch:
    flush()
feats = {k: np.concatenate(v).astype(np.float32) for k, v in feats.items()}
is_train = np.array([m["split"] == "train" for m in meta])
y = np.array([m["shape"] for m in meta])
print("images", len(meta), "| unreadable", unreadable, "| train", int(is_train.sum()), flush=True)
with open(OUT / "crop_detect.csv", "w", newline="") as f:
    csv.writer(f).writerows([["image_id", "shape_key", "box_score", "box_area_share", "query"]] + detect_rows)
print("cropped check | photos", len(detect_rows), "| no box", sum(r[2] == "" for r in detect_rows), flush=True)
with open(OUT / "runtime.csv", "w", newline="") as f:
    csv.writer(f).writerows([["encoder", "seconds_per_image", "device"]] +
                            [[k, round(v / max(len(meta), 1), 5), device] for k, v in seconds.items()])


def report(method, classes, probs):
    """Write per-shape, confusion, coverage and owner tables for one method (test rows only)."""
    d = OUT / method
    d.mkdir(exist_ok=True)
    classes = np.array(classes)
    order = np.argsort(-probs, axis=1)
    top1, top3 = classes[order[:, 0]], classes[order[:, :3]]
    p_sorted = np.take_along_axis(probs, order, axis=1)
    score, margin = p_sorted[:, 0], p_sorted[:, 0] - p_sorted[:, 1]
    test = ~is_train
    sources = sorted({m["source"] for m, t in zip(meta, test) if t})
    src = np.array([m["source"] for m in meta])
    with open(d / "per_shape.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["source", "shape_key", "crop_group", "images", "top1_correct", "top3_correct", "group_correct"])
        for s in sources:
            for shape in sorted(set(y[test & (src == s)])):
                k = test & (src == s) & (y == shape)
                w.writerow([s, shape, GROUP[shape], int(k.sum()), int((top1[k] == shape).sum()),
                            int((top3[k] == shape).any(axis=1).sum()),
                            int(sum(GROUP[p] == GROUP[shape] for p in top1[k]))])
    for level, f_ in (("shape", lambda v: v), ("group", lambda v: GROUP[v])):
        for s in sources:
            k = test & (src == s)
            c = Counter((f_(a), f_(b)) for a, b in zip(y[k], top1[k]))
            labels = sorted({a for a, _ in c} | {b for _, b in c})
            with open(d / f"confusion_{level}_{s}.csv", "w", newline="") as f:
                w = csv.writer(f)
                w.writerow(["true \\ predicted", *labels])
                w.writerows([a, *[c[(a, b)] for b in labels]] for a in labels)
    with open(d / "coverage.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["source", "rule", "cut", "images", "shown", "coverage", "wrong_when_shown", "error_when_shown"])
        for s in sources:
            k = test & (src == s)
            for rule, v in (("score", score), ("margin", margin)):
                for cut in CUTS:
                    shown = k & (v >= cut)
                    wrong = int((top1[shown] != y[shown]).sum())
                    w.writerow([s, rule, cut, int(k.sum()), int(shown.sum()), round(shown.sum() / max(k.sum(), 1), 4),
                                wrong, round(wrong / max(shown.sum(), 1), 4)])
    own = src == "owner_canopy_crop"
    with open(d / "owner_crops.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["session", "crops", "top1_broad_leaf", "top1_counts"])
        sess = np.array([m["session"] for m in meta])
        for s in ["all", *sorted(set(sess[own]))]:
            k = own if s == "all" else own & (sess == s)
            w.writerow([s, int(k.sum()), int((top1[k] == "broad_leaf").sum()),
                        "; ".join(f"{a} {b}" for a, b in Counter(top1[k]).most_common())])
    with open(d / "suggestions.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["source", "image_id", "true_shape", "top1", "score1", "top2", "score2", "top3", "score3", "is_proposal"])
        for i in np.where(test)[0]:
            w.writerow([meta[i]["source"], meta[i]["image_id"], y[i],
                        *[v for j in range(3) for v in (classes[order[i, j]], round(float(p_sorted[i, j]), 4))], "true"])
    print(method, "| test top1", round(float((top1[test] == y[test]).mean()), 4), flush=True)


# ---- zero-shot
for name, (_, shape_text) in ENCODERS.items():
    if shape_text:
        with torch.no_grad():
            text, scale = shape_text()
        logits = scale.item() * feats[name] @ text.float().cpu().numpy().T
        report(f"zeroshot_{name}", ZS_SHAPES, torch.tensor(logits).softmax(-1).numpy())

# ---- probes (trained on public train rows only; bonsai has no labels, so the probe cannot output it)
for name in ("bioclip2", "dinov2_base"):
    X = feats[name]
    clf = LogisticRegression(max_iter=3000, class_weight="balanced").fit(X[is_train], y[is_train])
    report(f"probe_logreg_{name}", list(clf.classes_), clf.predict_proba(X))
    Xt, yt = X[is_train], y[is_train]
    knn_classes = sorted(set(yt))
    probs = np.zeros((len(X), len(knn_classes)), dtype=np.float32)
    for n in range(0, len(X), 4096):
        sim = X[n:n + 4096] @ Xt.T
        nn = np.argpartition(-sim, KNN_K, axis=1)[:, :KNN_K]
        for row, idx in enumerate(nn):
            for lab in yt[idx]:
                probs[n + row, knn_classes.index(lab)] += 1 / KNN_K
    report(f"probe_knn_{name}", knn_classes, probs)
