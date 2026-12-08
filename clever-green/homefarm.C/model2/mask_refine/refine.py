"""In-box SAM mask refinement (CLI prompt 2026-12-07). Switch: FARM_MASK_REFINE=off|inbox, default off.

Every mask stays strictly inside its YOLO box as the detector gives it (xyxy, no margin, no shrink):
    1  SAM box prompt, clipped to the box (one image embedding per photo for all boxes)
    2  + negative points: centres of other same-type boxes inside this box (variant: + their step-1 mask centroids)
    3  + uncertain-band points: k points where low < p < high inside the box, labelled by the current mask; one re-run
    4  fill holes <= hole_fill_max_px inside the box (no opening / erosion: petioles stay)
    5  overlap: each pixel claimed by two masks goes to one box (score | depth | distance)
A box pixel is a pixel whose centre lies inside xyxy. Masks are proposals (source yolo_v14 + sam2.1), never answers.

Only numpy / cv2 here; the SAM predictor is passed in (duck-typed SAM2ImagePredictor), so the Kaggle kernel and the
app can share this file. Overlap rules score / depth reuse phone_analysis.leaf_deviation (imported on use).
"""

import os
import time

import cv2
import numpy as np

MODE_ENV = "FARM_MASK_REFINE"
SOURCE = ["yolo_v14", "sam2.1"]


def mode() -> str:
    """'inbox' only when FARM_MASK_REFINE=inbox; anything else (unset included) is 'off' = current app behaviour."""
    return "inbox" if os.environ.get(MODE_ENV, "off").strip().lower() == "inbox" else "off"


# ---------------------------------------------------------------- box geometry
def box_bounds(xyxy, H: int, W: int) -> tuple:
    """Pixel index range (y0, y1, x0, x1), half-open, of the pixels whose centre (i + 0.5) is inside xyxy."""
    x1, y1, x2, y2 = (float(v) for v in xyxy[:4])
    x0, xe = max(0, int(np.ceil(x1 - 0.5))), min(W, int(np.floor(x2 - 0.5)) + 1)
    y0, ye = max(0, int(np.ceil(y1 - 0.5))), min(H, int(np.floor(y2 - 0.5)) + 1)
    return y0, max(y0, ye), x0, max(x0, xe)


def clip(mask: np.ndarray, b: tuple) -> np.ndarray:
    out = np.zeros(mask.shape, bool)
    out[b[0]:b[1], b[2]:b[3]] = mask[b[0]:b[1], b[2]:b[3]]
    return out


def inside(pt, xyxy) -> bool:
    return xyxy[0] <= pt[0] <= xyxy[2] and xyxy[1] <= pt[1] <= xyxy[3]


def centre(xyxy) -> tuple:
    return ((xyxy[0] + xyxy[2]) / 2.0, (xyxy[1] + xyxy[3]) / 2.0)


def centroid(mask: np.ndarray):
    ys, xs = np.nonzero(mask)
    return (float(xs.mean()), float(ys.mean())) if len(xs) else None


# ---------------------------------------------------------------- prompts
def neg_points(i: int, boxes: list, s1_masks: list, variant: str) -> list:
    """Negative points for box i: centres of the other same-type boxes that lie inside box i; with
    'centres_centroids' also the step-1 mask centroids of the other boxes that lie inside box i."""
    pts = []
    for j, o in enumerate(boxes):
        if j == i:
            continue
        cands = [centre(o)]
        if variant == "centres_centroids" and s1_masks[j] is not None:
            cands.append(centroid(s1_masks[j]))
        for c in cands:
            if c is not None and inside(c, boxes[i]):
                c = (round(c[0], 1), round(c[1], 1))
                if c not in pts:
                    pts.append(c)
    return pts


def band_points(prob: np.ndarray, mask: np.ndarray, b: tuple, low: float, high: float, k: int, rng) -> tuple:
    """k points (fewer if the band is smaller) drawn from the box pixels with low < p < high.
    -> ([(x, y)], [1 if inside the current mask else 0])."""
    sub = prob[b[0]:b[1], b[2]:b[3]]
    ys, xs = np.nonzero((sub > low) & (sub < high))
    if not len(xs):
        return [], []
    pick = rng.choice(len(xs), size=min(k, len(xs)), replace=False)
    pts = [(float(xs[p] + b[2]), float(ys[p] + b[0])) for p in pick]
    labels = [int(mask[int(y), int(x)]) for x, y in pts]
    return pts, labels


def _predict(predictor, xyxy, pts, labels):
    kw = {"box": np.asarray(xyxy[:4], np.float32), "multimask_output": False, "return_logits": True}
    if pts:
        kw.update(point_coords=np.asarray(pts, np.float32), point_labels=np.asarray(labels, np.int32))
    m, s, _ = predictor.predict(**kw)
    logit = np.asarray(m[0], np.float32)
    return logit, float(s[0])


def sigmoid(x):
    return 1.0 / (1.0 + np.exp(-np.clip(x, -30, 30)))


# ---------------------------------------------------------------- steps 1-3 for one photo, one box type
def run_type(predictor, boxes: list, H: int, W: int, negs=("centres",), bands_k=(((0.3, 0.7), 4),), seed: int = 0,
             keep_prob: bool = False) -> list:
    """predictor.set_image must already have been called for this photo. boxes: [xyxy] of ONE type.
    Returns one dict per box: s1 (mask), s12 {neg: mask}, s123 {(neg, low, high, k): mask}, with the points and the
    SAM call times (s). Step 2 without any negative point keeps the step-1 mask (no SAM call); step 3 with an empty
    band keeps the step-2 mask."""
    bnds = [box_bounds(b, H, W) for b in boxes]
    out = []
    for i, xyxy in enumerate(boxes):
        t = time.perf_counter()
        logit, score = _predict(predictor, xyxy, [], [])
        out.append({"s1": clip(logit > 0, bnds[i]), "s1_logit": logit, "score1": score, "t1": time.perf_counter() - t,
                    "s12": {}, "s12_logit": {}, "neg": {}, "t12": {}, "s123": {}, "band": {}, "t123": {}, "p123": {}})
    s1 = [r["s1"] for r in out]
    for i, xyxy in enumerate(boxes):
        r = out[i]
        for nv in negs:
            pts = neg_points(i, boxes, s1, nv)
            r["neg"][nv] = pts
            if pts:
                t = time.perf_counter()
                logit, _ = _predict(predictor, xyxy, pts, [0] * len(pts))
                r["t12"][nv] = time.perf_counter() - t
                r["s12"][nv], r["s12_logit"][nv] = clip(logit > 0, bnds[i]), logit
            else:
                r["t12"][nv] = 0.0
                r["s12"][nv], r["s12_logit"][nv] = r["s1"], r["s1_logit"]
            prob = sigmoid(r["s12_logit"][nv])
            for (low, high), k in bands_k:
                key = (nv, low, high, k)
                rng = np.random.default_rng([seed, i, int(low * 100), int(high * 100), k])
                bp, bl = band_points(prob, r["s12"][nv], bnds[i], low, high, k, rng)
                r["band"][key] = list(zip(bp, bl))
                if bp:
                    t = time.perf_counter()
                    logit, _ = _predict(predictor, xyxy, pts + bp, [0] * len(pts) + bl)
                    r["t123"][key] = time.perf_counter() - t
                    r["s123"][key] = clip(logit > 0, bnds[i])
                else:
                    r["t123"][key] = 0.0
                    r["s123"][key] = r["s12"][nv]
                    logit = r["s12_logit"][nv]
                if keep_prob:                            # box crop only: a full-photo float map per box is too big
                    y0, y1, x0, x1 = bnds[i]
                    r["p123"][key] = sigmoid(logit[y0:y1, x0:x1])
        r.pop("s1_logit")
        r.pop("s12_logit")
    return out


# ---------------------------------------------------------------- step 4
def fill_small_holes(mask: np.ndarray, b: tuple, max_px: int) -> np.ndarray:
    """Fill background pieces inside the box that do not touch the box border and have <= max_px pixels."""
    sub = mask[b[0]:b[1], b[2]:b[3]]
    if not sub.any():
        return mask
    n, lab, st, _ = cv2.connectedComponentsWithStats((~sub).astype(np.uint8), connectivity=4)
    h, w = sub.shape
    fill = np.zeros(n, bool)
    for c in range(1, n):
        x, y, cw, ch, a = st[c]
        fill[c] = a <= max_px and x > 0 and y > 0 and x + cw < w and y + ch < h
    out = mask.copy()
    out[b[0]:b[1], b[2]:b[3]] = sub | fill[lab]
    return out


# ---------------------------------------------------------------- CRF (between step 3 and step 4)
def crf_masks(rgb: np.ndarray, probs: list, bnds: list, param, guard_prob: float) -> list:
    """Dense CRF (SimpleCRF densecrf) per box crop, same as kernel_crf.py (Kaggle run 2026-12-08). probs: box crops of
    the SAM probability. Other boxes' pixels with probability > guard_prob are fixed background. -> full-size masks."""
    try:
        import denseCRF  # SimpleCRF, BSD-3-Clause; only needed when CRF is on
    except ImportError as e:  # no silent fallback: masks without CRF would not be the owner's setting
        raise ImportError("SimpleCRF (module denseCRF) is not installed; install it or set FARM_MASK_REFINE=off") from e
    H, W = rgb.shape[:2]
    out = []
    for i, (y0, y1, x0, x1) in enumerate(bnds):
        guard = np.zeros((y1 - y0, x1 - x0), bool)
        for j, (c0, c1, d0, d1) in enumerate(bnds):
            a0, a1, b0, b1 = max(y0, c0), min(y1, c1), max(x0, d0), min(x1, d1)
            if j != i and a0 < a1 and b0 < b1:
                guard[a0 - y0:a1 - y0, b0 - x0:b1 - x0] |= probs[j][a0 - c0:a1 - c0, b0 - d0:b1 - d0] > guard_prob
        m = np.zeros((H, W), bool)
        if y1 > y0 and x1 > x0:
            p = np.clip(probs[i], 1e-4, 1 - 1e-4)
            p[guard] = 1e-4
            P = np.ascontiguousarray(np.stack([1 - p, p], axis=2).astype(np.float32))
            lab = denseCRF.densecrf(np.ascontiguousarray(rgb[y0:y1, x0:x1]), P, tuple(param))
            m[y0:y1, x0:x1] = (np.asarray(lab) == 1) & ~guard
        out.append(m)
    return out


# ---------------------------------------------------------------- step 5
def resolve_by_distance(masks: list) -> list:
    """A pixel claimed by two or more masks goes to the claimant whose mask centroid is nearest (ties: earlier box)."""
    ms = [None if m is None else np.asarray(m, bool) for m in masks]
    live = [m for m in ms if m is not None]
    if not live:
        return ms
    count = np.sum(live, axis=0)
    multi = count >= 2
    if not multi.any():
        return ms
    ys, xs = np.nonzero(multi)
    best = np.full(len(xs), np.inf)
    owner = np.full(len(xs), -1)
    for i, m in enumerate(ms):
        if m is None or not m.any():                    # an empty mask claims nothing
            continue
        c = centroid(m)
        claim = m[ys, xs]
        d = np.hypot(xs - c[0], ys - c[1])
        better = claim & (d < best)
        best[better], owner[better] = d[better], i
    out = []
    for i, m in enumerate(ms):
        if m is None:
            out.append(None)
            continue
        keep = m & ~multi
        sel = owner == i
        keep[ys[sel], xs[sel]] = True
        out.append(keep)
    return out


def resolve(rule: str, masks: list, scores: list, depth=None, depth_params=None) -> list:
    if rule == "distance":
        return resolve_by_distance(masks)
    from phone_analysis import leaf_deviation as ld
    if rule == "score":
        return ld.resolve_overlaps(masks, scores)[0]
    if rule == "depth":
        return ld.resolve_overlaps_by_depth(masks, scores, depth, **(depth_params or {}))[0]
    raise ValueError(rule)


# ---------------------------------------------------------------- flags
def edge_sides(mask: np.ndarray, b: tuple) -> list:
    """Box sides the mask touches (its first / last row or column inside the box)."""
    sub = mask[b[0]:b[1], b[2]:b[3]]
    if not sub.any():
        return []
    return [s for s, hit in (("left", sub[:, 0].any()), ("top", sub[0].any()),
                             ("right", sub[:, -1].any()), ("bottom", sub[-1].any())) if hit]


def touches_photo_edge(mask: np.ndarray, px: int = 2) -> bool:
    return bool(mask[:px].any() or mask[-px:].any() or mask[:, :px].any() or mask[:, -px:].any())


# ---------------------------------------------------------------- box-local run-length code
def rle(mask: np.ndarray, b: tuple) -> dict:
    """Row-major run lengths of the box crop, starting with a 0-run: {"o": [x0, y0], "s": [h, w], "c": [...]}."""
    sub = mask[b[0]:b[1], b[2]:b[3]].ravel()
    if not sub.size:
        return {"o": [b[2], b[0]], "s": [0, 0], "c": []}
    edges = np.flatnonzero(np.diff(sub.astype(np.int8))) + 1
    runs = np.diff(np.concatenate([[0], edges, [sub.size]]))
    c = runs.tolist() if not sub[0] else [0] + runs.tolist()
    return {"o": [b[2], b[0]], "s": [b[1] - b[0], b[3] - b[2]], "c": c}


def unrle(r: dict, H: int, W: int) -> np.ndarray:
    h, w = r["s"]
    flat = np.repeat(np.arange(len(r["c"])) % 2 == 1, r["c"]) if r["c"] else np.zeros(0, bool)
    out = np.zeros((H, W), bool)
    if h and w:
        out[r["o"][1]:r["o"][1] + h, r["o"][0]:r["o"][0] + w] = flat.reshape(h, w)
    return out


# ---------------------------------------------------------------- one setting, end to end (app entry)
def refine_masks(predictor, rgb: np.ndarray, boxes: list, scores: list, steps: str = "1234", neg: str = "centres",
                 band=(0.3, 0.7), k: int = 4, overlap_rule: str = "score", depth=None, hole_max_px: int = 100,
                 seed: int = 0, set_image: bool = True, crf=None, guard_prob: float = 0.7) -> list:
    """Final masks for ONE box type and ONE setting. Returns [bool H x W] in box order. The caller decides the
    setting; with FARM_MASK_REFINE=off the app should not call this (current behaviour = steps '1', rule 'score').
    crf: SimpleCRF params (w1, alpha, beta, w2, gamma, iters), applied to the step-3 result before step 4."""
    H, W = rgb.shape[:2]
    if set_image:
        predictor.set_image(rgb)
    if crf is not None and "3" not in steps:
        raise ValueError("crf needs steps 1-2-3 (its unary is the step-3 SAM probability)")
    rs = run_type(predictor, boxes, H, W, negs=(neg,), bands_k=((tuple(band), k),), seed=seed, keep_prob=crf is not None)
    masks = [pick(r, steps, neg, band, k) for r in rs]
    if crf is not None:
        key = (neg, band[0], band[1], k)
        masks = crf_masks(rgb, [r["p123"][key] for r in rs], [box_bounds(b, H, W) for b in boxes], crf, guard_prob)
    if "4" in steps:
        masks = [fill_small_holes(m, box_bounds(b, H, W), hole_max_px) for m, b in zip(masks, boxes)]
    masks = resolve(overlap_rule, masks, scores, depth)
    return [clip(m, box_bounds(b, H, W)) for m, b in zip(masks, boxes)]


def pick(r: dict, steps: str, neg: str, band, k: int) -> np.ndarray:
    if steps == "1":
        return r["s1"]
    if steps == "12":
        return r["s12"][neg]
    return r["s123"][(neg, band[0], band[1], k)]
