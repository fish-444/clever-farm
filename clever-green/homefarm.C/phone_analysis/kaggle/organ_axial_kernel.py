"""Kaggle kernel: axial-organ (petiole) segmentation for homefarm.C, phase G4 (decision C39).

Cross-validation by photo folds: for each fold and each loss (baseline = BCE + soft Dice; cldice = baseline +
0.5 x (1 - soft clDice)) a U-Net with a torchvision ResNet-34 encoder (ImageNet weights) is trained on 512 px tiles
of the work images (fp16 AMP on the T4) and scored on the fold's held-out photos with two inference modes (tiled at
work resolution, mapped back; whole valid region resized to 1024). Masks come from the owner's G1 lines (labels.json);
pixels outside the photo's valid regions are ignored. Every input file's sha256 is checked first. No secrets, no pip.

Outputs (/kaggle/working/): run_info.json, fold_<k>/<loss>/{train_log.csv, metrics.json, last.pt, preview_<photo>.png},
summary.json. The owner starts this kernel; numbers are reported as they are (no threshold, no verdict).
Local smoke test: HOMEFARM_INPUT=<folder> HOMEFARM_WORK=<folder> HOMEFARM_SMOKE=1 python kernel.py (CPU, a few steps).
"""

import csv
import glob
import hashlib
import json
import math
import os
import random
import time

import cv2
import numpy as np

INPUT = os.environ.get("HOMEFARM_INPUT", "/kaggle/input")
WORK = os.environ.get("HOMEFARM_WORK", "/kaggle/working")
SMOKE = os.environ.get("HOMEFARM_SMOKE") == "1"
# Set by organ_g4r2 prepare (one JSON line, replaced in the copied kernel.py): train one model on every labelled photo
# and predict the listed photos. None = the G4 cross-validation run.
FINAL_PLAN = None
# Set by organ_g4 prepare for a later run (several labels.json may be mounted): the run_id of the labels to use.
LABELS_RUN = None


# ---------------------------------------------------------------- data
def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def find_labels(root):
    found = glob.glob(os.path.join(root, "**", "labels.json"), recursive=True)
    docs = [(p, json.load(open(p, encoding="utf-8"))) for p in found]
    docs = [(p, d) for p, d in docs if d.get("schema") == "homefarm-c-organ-g4-labels-1"]
    if LABELS_RUN is not None:
        docs = [(p, d) for p, d in docs if d.get("run_id") == LABELS_RUN]
    if len(docs) != 1:
        raise SystemExit(f"expected one G4 labels.json under {root}, found {[p for p, _ in docs]}")
    return docs[0]


def find_image(root, photo):
    """The work JPG with the recorded sha256 (searched by file name anywhere under the input root)."""
    name = os.path.basename(photo["file"])
    for p in glob.glob(os.path.join(root, "**", name), recursive=True):
        if sha256(p) == photo["sha256"]:
            return p
    raise SystemExit(f"{photo['file_id']}: no input file {name} with sha256 {photo['sha256'][:12]}")


def rasterise(photo, shape):
    """-> (truth uint8, valid bool, centreline bool) in work pixels."""
    h, w = shape
    truth = np.zeros((h, w), np.uint8)
    centre = np.zeros((h, w), np.uint8)
    for ln in photo["lines"]:
        pts = np.round(np.asarray(ln["points_work"], np.float64)).astype(np.int32).reshape(-1, 1, 2)
        cv2.polylines(truth, [pts], False, 1, thickness=max(1, int(round(ln["width_work"]))), lineType=cv2.LINE_8)
        cv2.polylines(centre, [pts], False, 1, thickness=1, lineType=cv2.LINE_8)
    valid = np.zeros((h, w), bool)
    for x0, y0, x1, y1 in photo["valid_regions_work_xyxy"]:
        valid[max(0, int(math.floor(y0))):min(h, int(math.ceil(y1))), max(0, int(math.floor(x0))):min(w, int(math.ceil(x1)))] = True
    return truth, valid, (centre > 0) & valid


def load_photos(root, doc):
    out = []
    for p in doc["photos"]:
        path = find_image(root, p)
        img = cv2.cvtColor(cv2.imread(path, cv2.IMREAD_COLOR), cv2.COLOR_BGR2RGB)
        if [img.shape[1], img.shape[0]] != p["work_size"]:
            raise SystemExit(f"{p['file_id']}: image size {img.shape[1::-1]} differs from labels {p['work_size']}")
        truth, valid, centre = rasterise(p, img.shape[:2])
        out.append({"meta": p, "img": img, "truth": truth, "valid": valid, "centre": centre})
    return out


# ---------------------------------------------------------------- model and losses (torch imported lazily)
def build_model(pretrained=True):
    import torch
    import torch.nn as nn
    import torchvision

    class Up(nn.Module):
        def __init__(self, cin, cskip, cout):
            super().__init__()
            self.conv = nn.Sequential(nn.Conv2d(cin + cskip, cout, 3, padding=1, bias=False), nn.BatchNorm2d(cout), nn.ReLU(inplace=True),
                                      nn.Conv2d(cout, cout, 3, padding=1, bias=False), nn.BatchNorm2d(cout), nn.ReLU(inplace=True))

        def forward(self, x, skip):
            x = nn.functional.interpolate(x, size=skip.shape[-2:], mode="bilinear", align_corners=False)
            return self.conv(torch.cat([x, skip], 1))

    class UNetR34(nn.Module):
        def __init__(self):
            super().__init__()
            weights = torchvision.models.ResNet34_Weights.IMAGENET1K_V1 if pretrained else None
            r = torchvision.models.resnet34(weights=weights)
            self.stem = nn.Sequential(r.conv1, r.bn1, r.relu)          # /2, 64
            self.pool = r.maxpool
            self.l1, self.l2, self.l3, self.l4 = r.layer1, r.layer2, r.layer3, r.layer4   # /4 64, /8 128, /16 256, /32 512
            self.u4, self.u3, self.u2, self.u1 = Up(512, 256, 256), Up(256, 128, 128), Up(128, 64, 64), Up(64, 64, 32)
            self.head = nn.Sequential(nn.Conv2d(32, 16, 3, padding=1), nn.ReLU(inplace=True), nn.Conv2d(16, 1, 1))

        def forward(self, x):
            s0 = self.stem(x)
            s1 = self.l1(self.pool(s0))
            s2 = self.l2(s1)
            s3 = self.l3(s2)
            s4 = self.l4(s3)
            y = self.u1(self.u2(self.u3(self.u4(s4, s3), s2), s1), s0)
            return nn.functional.interpolate(self.head(y), size=x.shape[-2:], mode="bilinear", align_corners=False)

    return UNetR34()


def soft_skeleton(p, iterations):
    """Soft skeleton (min-pool erosion / max-pool dilation), clDice paper (Shit et al. 2021); own implementation."""
    import torch
    import torch.nn.functional as F

    def erode(x):
        return torch.min(-F.max_pool2d(-x, (3, 1), 1, (1, 0)), -F.max_pool2d(-x, (1, 3), 1, (0, 1)))

    def dilate(x):
        return F.max_pool2d(x, 3, 1, 1)

    skel = F.relu(p - dilate(erode(p)))
    for _ in range(iterations):
        p = erode(p)
        delta = F.relu(p - dilate(erode(p)))
        skel = skel + F.relu(delta - skel * delta)
    return skel


def losses(logits, target, valid, kind, iterations):
    import torch
    import torch.nn.functional as F
    v = valid.float()
    bce = (F.binary_cross_entropy_with_logits(logits, target, reduction="none") * v).sum() / v.sum().clamp(min=1)
    p = torch.sigmoid(logits) * v
    t = target * v
    dice = 1 - (2 * (p * t).sum() + 1) / (p.sum() + t.sum() + 1)
    total = bce + dice
    out = {"bce": float(bce.detach()), "dice": float(dice.detach())}
    if kind == "cldice":
        sp, st = soft_skeleton(p, iterations), soft_skeleton(t, iterations)
        tprec = ((sp * t).sum() + 1) / (sp.sum() + 1)
        tsens = ((st * p).sum() + 1) / (st.sum() + 1)
        cl = 2 * tprec * tsens / (tprec + tsens)
        total = total + 0.5 * (1 - cl)
        out["soft_cldice"] = float(cl.detach())
    out["total"] = float(total.detach())
    return total, out


# ---------------------------------------------------------------- tiles
MEAN, STD = np.array([0.485, 0.456, 0.406], np.float32), np.array([0.229, 0.224, 0.225], np.float32)


def sample_tile(ph, cfg, rng):
    tile = cfg["tile_px"]
    s = rng.uniform(*cfg["scale_jitter"])
    size = int(round(tile / s))
    h, w = ph["truth"].shape
    ys, xs = np.nonzero(ph["truth"] & ph["valid"]) if rng.random() < cfg["positive_tile_share"] else (None, None)
    if ys is not None and len(ys):
        k = rng.randrange(len(ys))
        cy, cx = ys[k], xs[k]
    else:
        vy, vx = np.nonzero(ph["valid"][::8, ::8])
        k = rng.randrange(len(vy))
        cy, cx = vy[k] * 8, vx[k] * 8
    y0 = int(np.clip(cy - size // 2, 0, max(0, h - size)))
    x0 = int(np.clip(cx - size // 2, 0, max(0, w - size)))
    sl = (slice(y0, y0 + size), slice(x0, x0 + size))
    img, tr, va = ph["img"][sl], ph["truth"][sl], ph["valid"][sl]
    pad = ((0, size - img.shape[0]), (0, size - img.shape[1]))
    img = np.pad(img, pad + ((0, 0),))
    tr, va = np.pad(tr, pad), np.pad(va, pad)
    img = cv2.resize(img, (tile, tile), interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR)
    tr = cv2.resize(tr, (tile, tile), interpolation=cv2.INTER_NEAREST)
    va = cv2.resize(va.astype(np.uint8), (tile, tile), interpolation=cv2.INTER_NEAREST).astype(bool)
    if cfg["hflip"] and rng.random() < 0.5:
        img, tr, va = img[:, ::-1], tr[:, ::-1], va[:, ::-1]
    x = img.astype(np.float32) / 255
    j = cfg["colour_jitter"]
    x = np.clip((x - 0.5) * rng.uniform(1 - j, 1 + j) + 0.5 + rng.uniform(-j, j) * 0.5, 0, 1)
    return (x - MEAN) / STD, tr.astype(np.float32), va


def to_tensor(x):
    import torch
    return torch.from_numpy(np.ascontiguousarray(x.transpose(2, 0, 1)))


def predict_tiled(model, img, region, tile, stride, device):
    """Probability map of the region box (work pixels), from overlapping tiles averaged; mapped back to the region."""
    import torch
    x0, y0, x1, y1 = region
    sub = img[y0:y1, x0:x1]
    h, w = sub.shape[:2]
    H, W = max(h, tile), max(w, tile)
    padded = np.zeros((H, W, 3), np.uint8)
    padded[:h, :w] = sub
    acc = np.zeros((H, W), np.float32)
    cnt = np.zeros((H, W), np.float32)
    ys = list(range(0, max(1, H - tile + 1), stride)) + ([H - tile] if (H - tile) % stride else [])
    xs = list(range(0, max(1, W - tile + 1), stride)) + ([W - tile] if (W - tile) % stride else [])
    with torch.no_grad():
        for y in sorted(set(ys)):
            for x in sorted(set(xs)):
                t = (padded[y:y + tile, x:x + tile].astype(np.float32) / 255 - MEAN) / STD
                with torch.autocast(device_type=device.type, dtype=torch.float16, enabled=device.type == "cuda"):
                    p = torch.sigmoid(model(to_tensor(t)[None].to(device)).float())[0, 0].cpu().numpy()
                acc[y:y + tile, x:x + tile] += p
                cnt[y:y + tile, x:x + tile] += 1
    return (acc / np.maximum(cnt, 1))[:h, :w]


def predict_whole(model, img, region, long_side, device):
    import torch
    x0, y0, x1, y1 = region
    sub = img[y0:y1, x0:x1]
    h, w = sub.shape[:2]
    s = long_side / max(h, w)
    nh, nw = max(32, int(round(h * s / 32)) * 32), max(32, int(round(w * s / 32)) * 32)
    t = (cv2.resize(sub, (nw, nh), interpolation=cv2.INTER_AREA).astype(np.float32) / 255 - MEAN) / STD
    with torch.no_grad():
        with torch.autocast(device_type=device.type, dtype=torch.float16, enabled=device.type == "cuda"):
            p = torch.sigmoid(model(to_tensor(t)[None].to(device)).float())[0, 0].cpu().numpy()
    return cv2.resize(p, (w, h), interpolation=cv2.INTER_LINEAR)


# ---------------------------------------------------------------- metrics
def metrics(pred, truth, valid, centre):
    from skimage.morphology import skeletonize
    p, t = (pred > 0) & valid, (truth > 0) & valid
    inter, union = int((p & t).sum()), int((p | t).sum())
    sp, st = skeletonize(p), skeletonize(t)
    tprec = float((sp & t).sum() / sp.sum()) if sp.sum() else None
    tsens = float((st & p).sum() / st.sum()) if st.sum() else None
    cl = 2 * tprec * tsens / (tprec + tsens) if tprec and tsens else None
    nt, lt = cv2.connectedComponents(t.astype(np.uint8), connectivity=8)
    npc, lp = cv2.connectedComponents(p.astype(np.uint8), connectivity=8)
    bridges = 0
    for c in range(1, npc):
        touched = len(set(np.unique(lt[lp == c])) - {0})
        bridges += touched * (touched - 1) // 2
    return {"iou": inter / union if union else None, "dice": 2 * inter / (p.sum() + t.sum()) if (p.sum() + t.sum()) else None,
            "cldice": cl, "skeleton_precision": tprec, "skeleton_sensitivity": tsens,
            "centreline_recall": float((centre & p).sum() / centre.sum()) if centre.sum() else None,
            "false_bridges": bridges, "truth_components": nt - 1, "pred_components": npc - 1,
            "truth_px": int(t.sum()), "pred_px": int(p.sum()), "valid_px": int(valid.sum())}


def region_box(valid):
    ys, xs = np.nonzero(valid)
    return int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1


# ---------------------------------------------------------------- run
def train_one(train, cfg, loss_kind, iterations, device, log_path, steps):
    import torch
    rng = random.Random(cfg["seed"])
    torch.manual_seed(cfg["seed"])
    model = build_model(pretrained=not SMOKE).to(device)
    opt = torch.optim.AdamW(model.parameters(), lr=cfg["lr"], weight_decay=cfg["weight_decay"])
    warm = min(100, max(1, steps // 10))
    sched = torch.optim.lr_scheduler.LambdaLR(opt, lambda s: (s + 1) / warm if s < warm else 0.5 * (1 + math.cos(math.pi * (s - warm) / max(1, steps - warm))))
    scaler = torch.amp.GradScaler("cuda", enabled=device.type == "cuda")
    weights = [max(1, p["meta"]["n_lines"]) for p in train]
    with open(log_path, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["step", "total", "bce", "dice", "soft_cldice", "lr", "seconds"])
        t0 = time.time()
        model.train()
        for step in range(steps):
            batch = [sample_tile(rng.choices(train, weights)[0], cfg, rng) for _ in range(cfg["batch"])]
            x = torch.stack([to_tensor(b[0]) for b in batch]).to(device)
            y = torch.stack([torch.from_numpy(b[1])[None] for b in batch]).to(device)
            v = torch.stack([torch.from_numpy(b[2].copy())[None] for b in batch]).to(device)
            with torch.autocast(device_type=device.type, dtype=torch.float16, enabled=device.type == "cuda"):
                logits = model(x)
            loss, parts = losses(logits.float(), y, v, loss_kind, iterations)
            opt.zero_grad(set_to_none=True)
            scaler.scale(loss).backward()
            scaler.step(opt)
            scaler.update()
            sched.step()
            if step % 25 == 0 or step == steps - 1:
                w.writerow([step, parts["total"], parts["bce"], parts["dice"], parts.get("soft_cldice", ""), opt.param_groups[0]["lr"], round(time.time() - t0, 1)])
    model.eval()
    return model


def main():
    import torch
    import torchvision
    import skimage
    labels_path, doc = find_labels(INPUT)
    photos = load_photos(INPUT, doc)
    cfg, ev = doc["train"], doc["eval"]
    steps = 3 if SMOKE else cfg["steps"]
    iterations = doc["losses"]["soft_skeleton_iterations"]
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    os.makedirs(WORK, exist_ok=True)
    info = {"labels_sha256": sha256(labels_path), "photos": [{"file_id": p["meta"]["file_id"], "sha256": p["meta"]["sha256"], "fold": p["meta"]["fold"]} for p in photos],
            "versions": {"torch": torch.__version__, "torchvision": torchvision.__version__, "numpy": np.__version__, "opencv": cv2.__version__, "skimage": skimage.__version__},
            "device": str(device), "gpu": torch.cuda.get_device_name(0) if device.type == "cuda" else None, "smoke": SMOKE, "steps": steps}
    if FINAL_PLAN is not None:
        return final(photos, cfg, iterations, device, steps, info)
    json.dump(info, open(os.path.join(WORK, "run_info.json"), "w"), indent=1)
    folds = sorted({p["meta"]["fold"] for p in photos})
    if SMOKE:
        folds = folds[:1]
    summary = {"note": "cross-validation on photo folds; work-image pixels; owner lines as truth; no threshold, no verdict", "folds": {}}
    for k in folds:
        train = [p for p in photos if p["meta"]["fold"] != k]          # photos without lines stay in as negatives
        val = [p for p in photos if p["meta"]["fold"] == k]
        for kind in doc.get("kinds", ["baseline", "cldice"]):
            d = os.path.join(WORK, f"fold_{k}", kind)
            os.makedirs(d, exist_ok=True)
            t0 = time.time()
            model = train_one(train, cfg, kind, iterations, device, os.path.join(d, "train_log.csv"), steps)
            train_s = time.time() - t0
            torch.save(model.state_dict(), os.path.join(d, "last.pt"))
            rows = []
            for p in val:
                box = region_box(p["valid"])
                x0, y0, x1, y1 = box
                tr, va, ce = p["truth"][y0:y1, x0:x1], p["valid"][y0:y1, x0:x1], p["centre"][y0:y1, x0:x1]
                for mode in ("tiled", "whole"):
                    prob = predict_tiled(model, p["img"], box, cfg["tile_px"], 384, device) if mode == "tiled" else predict_whole(model, p["img"], box, 1024, device)
                    m = metrics(prob >= ev["threshold"], tr, va, ce)
                    rows.append({"file_id": p["meta"]["file_id"], "mode": mode, "n_lines": p["meta"]["n_lines"], **m})
                    if mode == "tiled":
                        cv2.imwrite(os.path.join(d, f"preview_{p['meta']['file_id']}.png"), np.clip(prob * 255, 0, 255).astype(np.uint8))
            json.dump({"fold": k, "loss": kind, "train_seconds": round(train_s, 1), "photos": rows}, open(os.path.join(d, "metrics.json"), "w"), indent=1)
            summary["folds"].setdefault(str(k), {})[kind] = {mode: {key: (float(np.mean([r[key] for r in rows if r["mode"] == mode and r[key] is not None]))
                                                                           if any(r["mode"] == mode and r[key] is not None for r in rows) else None)
                                                                     for key in ("iou", "dice", "cldice", "centreline_recall", "false_bridges")}
                                                             for mode in ("tiled", "whole")}
            json.dump(summary, open(os.path.join(WORK, "summary.json"), "w"), indent=1)
            del model
            if device.type == "cuda":
                torch.cuda.empty_cache()
    print(json.dumps(summary)[:2000])


def final(photos, cfg, iterations, device, steps, info):
    """One model on every labelled photo, then whole-image probability maps of FINAL_PLAN["predict"] (uint8 PNG, work pixels)."""
    import torch
    plan = FINAL_PLAN
    targets = []
    for p in plan["predict"]:
        path = find_image(INPUT, p)
        img = cv2.cvtColor(cv2.imread(path, cv2.IMREAD_COLOR), cv2.COLOR_BGR2RGB)
        if [img.shape[1], img.shape[0]] != p["work_size"]:
            raise SystemExit(f"{p['file_id']}: image size {img.shape[1::-1]} differs from the plan {p['work_size']}")
        targets.append((p, img))
    info = {**info, "mode": "final", "plan": plan}
    json.dump(info, open(os.path.join(WORK, "run_info.json"), "w"), indent=1)
    t0 = time.time()
    model = train_one(photos, cfg, plan["loss"], iterations, device, os.path.join(WORK, "train_log.csv"), steps)
    train_s = time.time() - t0
    torch.save(model.state_dict(), os.path.join(WORK, "final.pt"))
    os.makedirs(os.path.join(WORK, "predict"), exist_ok=True)
    rows = []
    for p, img in targets:
        h, w = img.shape[:2]
        prob = predict_whole(model, img, (0, 0, w, h), plan["long_side"], device)
        out = np.clip(np.round(prob * 255), 0, 255).astype(np.uint8)
        cv2.imwrite(os.path.join(WORK, "predict", f"{p['file_id']}.png"), out)
        rows.append({"file_id": p["file_id"], "work_size": [w, h], "png_sha256": sha256(os.path.join(WORK, "predict", f"{p['file_id']}.png")),
                     "share_above_threshold": float((prob >= plan["threshold"]).mean())})
    json.dump({"train_seconds": round(train_s, 1), "photos": rows}, open(os.path.join(WORK, "predict.json"), "w"), indent=1)
    print(json.dumps({"train_seconds": round(train_s, 1), "predicted": len(rows)}))


if __name__ == "__main__":
    main()
