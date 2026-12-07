"""Leaf self-deviation v2.1 (decision C40): colour of a leaf against the leaf's own median colour.

One leaf in, one dict out:

    params = load_params()                       # config/plant_state.json `leaf_deviation` + pixel rules
    out = measure(rgb, mask, params)             # rgb H x W x 3 uint8 (orientation applied), mask H x W bool

Method (lifted from runs/261202_leaf_deviation_v2/deviation_v2.py, plus the v2.1 brown rule):
- measured pixels = `colour.usable_pixels(glare=False)`;
- shading = robust (Huber IRLS) 2nd-order surface of L*, used only for brightness rules; a*, b* are never changed;
- reference = median (corrected L*, a*, b*) of the leaf; no variegation split;
- classes, first matching rule wins: pattern_or_sheen, brown, yellow, shade_or_dark, pale, normal.
  abnormal = yellow + brown + pale. pattern_or_sheen and shade_or_dark are reported, not counted.

Masks are proposals (SAM 2.1) and colour is uncorrected sRGB; the values are measurements, not a diagnosis.
Pure numpy / OpenCV / the package's colour helpers; no torch.
"""

import hashlib
import json

import cv2
import numpy as np

from phone_analysis import colour
from phone_analysis.common import REPO_ROOT

VERSION = "v2.1"
CLASSES = ("normal", "yellow", "brown", "pale", "pattern_or_sheen", "shade_or_dark")   # codes 0..5
ABNORMAL = ("yellow", "brown", "pale")
CODE = {name: i for i, name in enumerate(CLASSES)}


def load_params(plant_state_path=None, config_path=None) -> dict:
    """The `leaf_deviation` block plus the pixel rules of config.json (thresholds.leaf_colour.pixels)."""
    ps = json.load(open(plant_state_path or REPO_ROOT / "config" / "plant_state.json", encoding="utf-8"))
    cfg = json.load(open(config_path or REPO_ROOT / "config" / "config.json", encoding="utf-8"))
    params = dict(ps["leaf_deviation"])
    params["pixels"] = cfg["thresholds"]["leaf_colour"]["pixels"]
    return params


def params_sha256(params: dict) -> str:
    """sha256 of the parameters (notes left out), so two records can say whether they used the same rules."""
    clean = {k: v for k, v in params.items() if not k.startswith("_")}
    return hashlib.sha256(json.dumps(clean, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def thresholds(params: dict) -> dict:
    return {k: float(v["value"] if isinstance(v, dict) else v) for k, v in params["thresholds"].items()}


def wrap(d):
    return (d + 180.0) % 360.0 - 180.0


# ---------------------------------------------------------------- shading
def shading_fit(L, ys, xs, box, s):
    """Robust 2nd-order surface L(x, y) over the box. -> (surface at the pixels, coefficients)."""
    x0, y0, x1, y1 = box

    def design(yy, xx):
        u = 2 * (xx - x0) / max(x1 - x0, 1) - 1
        v = 2 * (yy - y0) / max(y1 - y0, 1) - 1
        return np.stack([np.ones_like(u), u, v, u * u, u * v, v * v], axis=1)

    rng = np.random.default_rng(int(s["seed"]))
    idx = rng.choice(len(L), min(len(L), int(s["max_sample_px"])), replace=False)
    X, y = design(ys[idx].astype(float), xs[idx].astype(float)), L[idx]
    w = np.ones(len(y))
    coef = np.zeros(6)
    for _ in range(int(s["iterations"])):
        sw = np.sqrt(w)
        coef, *_ = np.linalg.lstsq(X * sw[:, None], y * sw, rcond=None)
        r = y - X @ coef
        scale = 1.4826 * np.median(np.abs(r - np.median(r))) + 1e-9
        a = np.abs(r) / (float(s["huber_k"]) * scale)
        w = np.where(a <= 1, 1.0, 1.0 / np.maximum(a, 1e-12))
    return design(ys.astype(float), xs.astype(float)) @ coef, coef


# ---------------------------------------------------------------- per-pixel metrics and classes
def pixel_metrics(lab_corr, lab_raw, params) -> tuple[dict, np.ndarray]:
    """lab_corr: (corrected L*, a*, b*); lab_raw: raw Lab (a*, b* identical). -> (per-pixel arrays, reference Lab)."""
    ref = np.median(lab_corr, axis=0)
    a, b = lab_raw[:, 1], lab_raw[:, 2]
    C = np.hypot(a, b)
    h = np.degrees(np.arctan2(b, a)) % 360
    href = np.degrees(np.arctan2(ref[2], ref[1])) % 360
    hy, hr = float(params["yellow_hue_deg"]), float(params["red_hue_deg"])
    p = {"da": a - ref[1], "db": b - ref[2], "dC": C - np.hypot(ref[1], ref[2]), "dh": wrap(h - href),
         "dLc": lab_corr[:, 0] - ref[0],
         "yshift": np.abs(wrap(href - hy)) - np.abs(wrap(h - hy)),
         "rshift": np.abs(wrap(href - hr)) - np.abs(wrap(h - hr))}
    p["dEab"] = np.hypot(p["da"], p["db"])
    return p, ref


def classify(p: dict, T: dict) -> np.ndarray:
    """Codes (CLASSES order). Rules in this order, first match wins:
    pattern_or_sheen  dLc >= T_L and dC <= 0
    brown             da >= T_a and dLc < 0 and hue moved toward red by >= T_h_red_deg      (v2.1: hue condition)
    yellow            db >= T_b and hue moved toward yellow by >= T_h_yellow_deg
    shade_or_dark     dLc < 0, hue not moved toward red by T_h_red_deg, and (da >= T_a or dC <= -T_c or dLc <= -T_L)
    pale              dC <= -T_c and |db| < T_b
    normal            everything else
    """
    code = np.zeros(len(p["da"]), np.int8)
    free = np.ones(len(code), bool)
    red = p["rshift"] >= T["T_h_red_deg"]
    darker = p["dLc"] < 0
    rules = [(CODE["pattern_or_sheen"], (p["dLc"] >= T["T_L"]) & (p["dC"] <= 0)),
             (CODE["brown"], (p["da"] >= T["T_a"]) & darker & red),
             (CODE["yellow"], (p["db"] >= T["T_b"]) & (p["yshift"] >= T["T_h_yellow_deg"])),
             (CODE["shade_or_dark"], darker & ~red & ((p["da"] >= T["T_a"]) | (p["dC"] <= -T["T_c"]) | (p["dLc"] <= -T["T_L"]))),
             (CODE["pale"], (p["dC"] <= -T["T_c"]) & (np.abs(p["db"]) < T["T_b"]))]
    for c, rule in rules:
        sel = free & rule
        code[sel] = c
        free &= ~sel
    return code


# ---------------------------------------------------------------- spatial
def tip_axis(mask: np.ndarray, share: float) -> tuple[np.ndarray, dict]:
    """Principal axis of the mask. -> (0 = tip .. 1 = base for every mask pixel, as an H x W map with NaN outside; info).
    The tip end is the narrower end: mean width over the outer `share` of the axis at each end."""
    ys, xs = np.nonzero(mask)
    pts = np.stack([xs, ys], 1).astype(float)
    mu = pts.mean(0)
    _, _, vt = np.linalg.svd((pts - mu)[:: max(1, len(pts) // 200000)], full_matrices=False)
    t, s = (pts - mu) @ vt[0], (pts - mu) @ vt[1]
    lo, hi = t.min(), t.max()

    def width(a, b):
        ws = []
        for e0, e1 in zip(np.linspace(a, b, 6)[:-1], np.linspace(a, b, 6)[1:]):
            sel = (t >= e0) & (t < e1)
            if sel.sum() > 10:
                ws.append(np.percentile(s[sel], 99) - np.percentile(s[sel], 1))
        return float(np.mean(ws)) if ws else 0.0

    span = max(hi - lo, 1e-9)
    w_lo, w_hi = width(lo, lo + share * span), width(hi - share * span, hi)
    tn = (t - lo) / span
    if w_hi < w_lo:
        tn = 1 - tn
    tmap = np.full(mask.shape, np.nan)
    tmap[ys, xs] = tn
    tip = pts[tn <= 0.03].mean(0) if (tn <= 0.03).any() else pts[np.argmin(tn)]
    base = pts[tn >= 0.97].mean(0) if (tn >= 0.97).any() else pts[np.argmax(tn)]
    return tmap, {"method": f"narrower end (mean width over the outer {share:g} of the principal axis) = tip",
                  "width_end_a_px": round(w_lo, 1), "width_end_b_px": round(w_hi, 1),
                  "tip_xy": [round(float(v)) for v in tip], "base_xy": [round(float(v)) for v in base]}


def profile(values01: np.ndarray, code: np.ndarray, nb: int) -> list[dict]:
    b = np.minimum((values01 * nb).astype(int), nb - 1)
    out = []
    for i in range(nb):
        sel = b == i
        n = int(sel.sum())
        row = {"bin": i + 1, "n_px": n}
        for c, name in enumerate(CLASSES):
            row[name] = round(float((code[sel] == c).mean()), 4) if n else None
        row["abnormal"] = round(float(np.isin(code[sel], [CODE[a] for a in ABNORMAL]).mean()), 4) if n else None
        out.append(row)
    return out


def blob_stats(cmap: np.ndarray, code: int, measured_n: int, min_px: int) -> tuple[list[dict], int, np.ndarray]:
    """8-connected components of one class on the class map. -> (rows largest first, dropped count, label image)."""
    n, lab, stats, cent = cv2.connectedComponentsWithStats((cmap == code).astype(np.uint8), connectivity=8)
    rows, dropped = [], 0
    for i in range(1, n):
        x, y, w, h, area = (int(v) for v in stats[i])
        if area < min_px:
            dropped += 1
            continue
        crop = (lab[y:y + h, x:x + w] == i).astype(np.uint8)
        cnts, _ = cv2.findContours(np.pad(crop, 1), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        per = sum(cv2.arcLength(c, True) for c in cnts)
        rows.append({"label": i, "area_px": area, "area_pct": round(100 * area / max(measured_n, 1), 3),
                     "circularity": round(float(4 * np.pi * area / per ** 2), 3) if per > 0 else 0.0,
                     "cx": round(float(cent[i][0]), 1), "cy": round(float(cent[i][1]), 1), "bbox": [x, y, w, h]})
    rows.sort(key=lambda r: -r["area_px"])
    return rows, dropped, lab


def _share(sel: np.ndarray, within: np.ndarray):
    return round(float(sel[within].mean()), 4) if within.any() else None


def _ratio(num, den):
    return round(num / den, 3) if (num is not None and den) else None


# ---------------------------------------------------------------- overlaps between leaf masks (C40 extra 1)
def resolve_overlaps(masks: list, confidences: list) -> tuple[list, list[int]]:
    """Where two leaf masks overlap, the leaf whose box has the higher detector confidence keeps the pixels and they
    are taken out of the other leaf (ties: the earlier leaf keeps them). No new SAM call.
    -> (new masks, pixels removed from each leaf)."""
    order = sorted(range(len(masks)), key=lambda i: (-float(confidences[i]), i))
    taken = None
    out, moved = [None] * len(masks), [0] * len(masks)
    for i in order:
        m = masks[i]
        if m is None:
            continue
        m = np.asarray(m, bool)
        if taken is None:
            taken = np.zeros_like(m)
        keep = m & ~taken
        moved[i] = int(m.sum() - keep.sum())
        out[i] = keep
        taken |= keep
    return out, moved


def mask_solidity(mask: np.ndarray) -> float:
    """Mask area / area of the convex hull of all its parts (0..1). A leaf blade is high (owner masks of the v14
    export: median 0.94, 1st percentile 0.43); a SAM mask that follows only a leaf edge, or covers two leaves, is
    low (C45: runs/261204_leaf_overlap_depth/mask_shape_survey.json)."""
    m = np.asarray(mask, bool)
    if not m.any():
        return 0.0
    cs, _ = cv2.findContours(m.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    hull = cv2.contourArea(cv2.convexHull(np.vstack(cs)))
    return float(m.sum()) / hull if hull > 0 else 0.0


def resolve_overlaps_by_depth(masks: list, confidences: list, depth: np.ndarray, ring_px: int = 15,
                              min_overlap_px: int = 50, min_ring_px: int = 30) -> tuple[list, list[int], list[dict]]:
    """Like resolve_overlaps, but the overlap goes to the leaf IN FRONT, read from a relative depth map (owner
    2026-12-04, C45 addition). depth: H x W, larger = nearer (Depth Anything V2 relative inverse depth), aligned
    with the masks.

    Per overlapping pair: the overlap's depth median is compared with each leaf's own (not overlapped) pixels in a
    ring of ring_px around the overlap; the overlap is the visible surface of the leaf whose ring is closer in depth,
    so that leaf is in front. No threshold on the depth gap (relative values, no unit): the gap is recorded. When a
    ring has fewer than min_ring_px pixels, the pair falls back to detector confidence (decided_by "confidence").
    Leaves are then processed front first (number of pairs won, then confidence), as in resolve_overlaps.
    -> (new masks, pixels removed from each leaf, one record per overlapping pair).
    Pixels removed from a leaf mean its measured area is a minimum (it is partly hidden)."""
    n = len(masks)
    ms = [None if m is None else np.asarray(m, bool) for m in masks]
    conf = [float(c or 0) for c in confidences]
    depth = np.asarray(depth, np.float32)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * ring_px + 1, 2 * ring_px + 1))
    wins, pairs = [0] * n, []
    for a in range(n):
        for b in range(a + 1, n):
            if ms[a] is None or ms[b] is None:
                continue
            ov = ms[a] & ms[b]
            k = int(ov.sum())
            if k < min_overlap_px:
                continue
            ring = cv2.dilate(ov.astype(np.uint8), kernel).astype(bool) & ~ov
            ra, rb = ring & ms[a] & ~ms[b], ring & ms[b] & ~ms[a]
            rec = {"a": a, "b": b, "overlap_px": k, "ring_px": [int(ra.sum()), int(rb.sum())]}
            if ra.sum() >= min_ring_px and rb.sum() >= min_ring_px:
                d_ov, d_a, d_b = (float(np.median(depth[x])) for x in (ov, ra, rb))
                front = a if abs(d_ov - d_a) < abs(d_ov - d_b) else b if abs(d_ov - d_b) < abs(d_ov - d_a) else None
                rec.update({"depth_overlap": round(d_ov, 4), "depth_ring": [round(d_a, 4), round(d_b, 4)],
                            "decided_by": "depth" if front is not None else "confidence"})
            else:
                front, rec["decided_by"] = None, "confidence"
            if front is None:
                front = a if (conf[a], -a) >= (conf[b], -b) else b
            rec["front"] = front
            wins[front] += 1
            pairs.append(rec)
    order = sorted(range(n), key=lambda i: (-wins[i], -conf[i], i))
    taken, out, moved = None, [None] * n, [0] * n
    for i in order:
        if ms[i] is None:
            continue
        if taken is None:
            taken = np.zeros_like(ms[i])
        keep = ms[i] & ~taken
        moved[i] = int(ms[i].sum() - keep.sum())
        out[i] = keep
        taken |= keep
    return out, moved, pairs


# ---------------------------------------------------------------- the entry
def measure(rgb: np.ndarray, mask: np.ndarray, params: dict, return_maps: bool = False) -> dict:
    """One leaf. rgb: H x W x 3 uint8; mask: H x W bool (photo pixels). -> JSON-ready dict (fractions 0..1).
    With return_maps, `_maps` holds the class map etc. for pictures (not JSON; drop it before storing)."""
    mask = np.asarray(mask, bool)
    out = {"version": params.get("version", VERSION), "params_sha256": params_sha256(params),
           "mask_px": int(mask.sum()), "measured": False}
    if not mask.any():
        out["reason"] = "empty mask"
        return out
    ys0, xs0 = np.nonzero(mask)
    y0, y1, x0, x1 = ys0.min(), ys0.max() + 1, xs0.min(), xs0.max() + 1
    crop, m = np.ascontiguousarray(rgb[y0:y1, x0:x1]), mask[y0:y1, x0:x1]
    scale = 1.0
    side = params.get("work_max_side_px")
    if side and max(m.shape) > side:
        scale = side / max(m.shape)
        size = (max(1, round(m.shape[1] * scale)), max(1, round(m.shape[0] * scale)))
        crop = cv2.resize(crop, size, interpolation=cv2.INTER_AREA)
        m = cv2.resize(m.astype(np.uint8), size, interpolation=cv2.INTER_NEAREST).astype(bool)
    keep, excluded = colour.usable_pixels(crop, m, params["pixels"], glare=False)
    ys, xs = np.nonzero(keep)
    out.update({"measured_px": int(len(ys)), "work_scale": round(scale, 4), **excluded})
    if len(ys) < 50:
        out["reason"] = "too few measured pixels"
        return out
    lab = colour.srgb_to_lab(crop[ys, xs])
    surf, coef = shading_fit(lab[:, 0], ys, xs, (0, 0, m.shape[1], m.shape[0]), params["shading"])
    lab_c = lab.copy()
    lab_c[:, 0] = lab[:, 0] - surf + np.median(surf)
    p, ref = pixel_metrics(lab_c, lab, params)
    code = classify(p, thresholds(params))
    n = len(code)
    abn = np.isin(code, [CODE[a] for a in ABNORMAL])
    yellow = code == CODE["yellow"]

    dist = cv2.distanceTransform(m.astype(np.uint8), cv2.DIST_L2, 5)
    dn = dist[ys, xs] / max(float(dist[m].max()), 1e-9)
    tmap, tip = tip_axis(m, float(params["tip_end_share"]))
    tn = tmap[ys, xs]
    nb = int(params["bins"])
    e0, e1 = params["edge_range"]
    c0, c1 = params["centre_range"]
    edge, centre = (dn >= e0) & (dn < e1), (dn >= c0) & (dn <= c1)
    tip_bin = tn < 1.0 / nb

    cmap = np.full(m.shape, -1, np.int8)
    cmap[ys, xs] = code
    blobs, blob_rows = {}, {}
    for name in CLASSES[1:]:
        rows, dropped, _ = blob_stats(cmap, CODE[name], n, int(params["blob_min_px"]))
        blob_rows[name] = rows
        blobs[name] = {"count": len(rows), "dropped_below_min": dropped,
                       "median_area_px": float(np.median([r["area_px"] for r in rows])) if rows else None,
                       "max_area_px": max((r["area_px"] for r in rows), default=None),
                       "max_area_frac": round(max((r["area_px"] for r in rows), default=0) / n, 4),
                       "median_circularity": float(np.median([r["circularity"] for r in rows])) if rows else None}

    # tip / base points back to photo pixels
    for k in ("tip_xy", "base_xy"):
        tip[k] = [round(tip[k][0] / scale + x0), round(tip[k][1] / scale + y0)]
    out.update({
        "measured": True,
        "fractions": {name: round(float((code == i).mean()), 4) for i, name in enumerate(CLASSES)},
        "abnormal": round(float(abn.mean()), 4),
        "reference_lab": [round(float(v), 2) for v in ref],
        "edge_centre": {"profile": profile(dn, code, nb), "edge_range": list(params["edge_range"]),
                        "centre_range": list(params["centre_range"]),
                        "abnormal_edge": _share(abn, edge), "abnormal_centre": _share(abn, centre),
                        "yellow_edge": _share(yellow, edge), "yellow_centre": _share(yellow, centre)},
        "tip_base": {"profile": profile(tn, code, nb), "tip": tip,
                     "brown_tip_bin": _share(code == CODE["brown"], tip_bin),
                     "yellow_tip_bin": _share(yellow, tip_bin)},
        "blobs": blobs,
        "blobs_abnormal": sum(blobs[a]["count"] for a in ABNORMAL),
        "shading": {"coef_1_x_y_x2_xy_y2": [round(float(c), 3) for c in coef],
                    "L_std_before": round(float(lab[:, 0].std()), 2), "L_std_after": round(float(lab_c[:, 0].std()), 2)},
    })
    out["edge_centre"]["abnormal_ratio"] = _ratio(out["edge_centre"]["abnormal_edge"], out["edge_centre"]["abnormal_centre"])
    if return_maps:
        out["_maps"] = {"origin_xy": (int(x0), int(y0)), "scale": scale, "class_map": cmap, "keep": keep, "mask": m,
                        "ys": ys, "xs": xs, "code": code, "dn": dn, "tn": tn, "L": lab[:, 0], "L_corr": lab_c[:, 0],
                        "surface": surf, "blob_rows": blob_rows, "pixel": p}
    return out
