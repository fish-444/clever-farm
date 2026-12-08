"""Color/spatial post-processing for Alocasia detections.

This module is intentionally dependency-light: Pillow + stdlib only.  It enriches
Roboflow/YOLO boxes without replacing the detector, so the existing app can keep
using its current grouping and API code.
"""

from __future__ import annotations

import colorsys
import math
import json
import logging
import os
import statistics
from typing import Iterable, List, Sequence, Tuple

from PIL import Image

NON_LEAF = {"object", "pot", "canopy", "background", "ruler", "marker", "tag"}
CANOPY = {"canopy"}
YOUNG_NAMES = {"shoot", "new", "new_leaf", "young", "young_leaf", "sprout"}
OLD_NAMES = {"old", "old_leaf", "senescent", "yellow_leaf"}
MATURE_NAMES = {"leaf", "mature", "mature_leaf"}


def _env_float(name: str, default: float) -> float:
    try:
        value = float(os.environ.get(name, default))
        return value if math.isfinite(value) else float(default)
    except (TypeError, ValueError):
        return float(default)


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def _bbox(box: dict, image: Image.Image) -> Tuple[int, int, int, int]:
    x1 = max(0, min(image.width, int(round(box.get("x1", 0)))))
    y1 = max(0, min(image.height, int(round(box.get("y1", 0)))))
    x2 = max(x1 + 1, min(image.width, int(round(box.get("x2", image.width)))))
    y2 = max(y1 + 1, min(image.height, int(round(box.get("y2", image.height)))))
    return x1, y1, x2, y2


def _rgb_to_lab(rgb: Tuple[float, float, float]) -> Tuple[float, float, float]:
    """sRGB 0..255 -> CIELAB(D65), no external dependency."""
    vals = []
    for c in rgb:
        c = c / 255.0
        vals.append(((c + 0.055) / 1.055) ** 2.4 if c > 0.04045 else c / 12.92)
    r, g, b = vals
    x = (0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.95047
    y = (0.2126 * r + 0.7152 * g + 0.0722 * b) / 1.00000
    z = (0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.08883

    def f(t: float) -> float:
        return t ** (1 / 3) if t > 0.008856 else (7.787 * t + 16 / 116)

    fx, fy, fz = f(x), f(y), f(z)
    return 116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)


def _median_rgb(pixels: Sequence[Tuple[int, int, int]]) -> Tuple[float, float, float]:
    return tuple(float(statistics.median(p[i] for p in pixels)) for i in range(3))


def _border_pixels(img: Image.Image) -> List[Tuple[int, int, int]]:
    w, h = img.size
    px = img.load()
    out = []
    step = max(1, min(w, h) // 24)
    for x in range(0, w, step):
        out.append(px[x, 0]); out.append(px[x, h - 1])
    for y in range(0, h, step):
        out.append(px[0, y]); out.append(px[w - 1, y])
    return out


def _foreground_pixels(crop: Image.Image) -> Tuple[List[Tuple[int, int, int]], dict]:
    """Simple plant/background separation with green + border-distance cues.

    It is deliberately a replaceable heuristic, not a claim of true segmentation.
    The output is good enough for color statistics while keeping the project free of
    heavyweight SAM/torch dependencies.  A future masker can keep the same interface.
    """
    max_side = max(2, int(_env_float("COLOR_SAMPLE_MAX", 96)))
    work = crop.convert("RGB")
    scale = min(1.0, max_side / max(work.size))
    if scale < 1.0:
        work = work.resize((max(2, int(work.width * scale)), max(2, int(work.height * scale))))

    pixels = list(work.getdata())
    if not pixels:
        return [], {"mask_ratio": 0.0, "mask_width_px": 0.0, "mask_height_px": 0.0}
    border = _border_pixels(work)
    bg = _median_rgb(border or pixels)
    bg_delta = _env_float("MASK_BG_DELTA", 42.0)
    exg_min = _env_float("MASK_EXG_MIN", 8.0)
    sat_min = _env_float("MASK_SAT_MIN", 0.12)

    kept = []
    xs, ys = [], []
    w, h = work.size
    for idx, (r, g, b) in enumerate(pixels):
        mx, mn = max(r, g, b), min(r, g, b)
        sat = (mx - mn) / mx if mx else 0.0
        exg = 2 * g - r - b
        dist = math.sqrt((r - bg[0]) ** 2 + (g - bg[1]) ** 2 + (b - bg[2]) ** 2)
        greenish = exg >= exg_min and g >= r * 0.88 and g >= b * 0.88
        distinct = dist >= bg_delta and sat >= sat_min
        # Green tissue is kept even when the background is similar; variegated/older
        # tissue is rescued by being sufficiently different from the crop border.
        if greenish or distinct:
            kept.append((r, g, b))
            xs.append(idx % w); ys.append(idx // w)

    fallback = len(kept) < max(6, len(pixels) * 0.03)
    # Avoid catastrophic empty masks: use center pixels as a conservative fallback.
    if len(kept) < max(6, len(pixels) * 0.03):
        kept, xs, ys = [], [], []
        x0, x1 = int(w * 0.2), max(int(w * 0.8), int(w * 0.2) + 1)
        y0, y1 = int(h * 0.2), max(int(h * 0.8), int(h * 0.2) + 1)
        for y in range(y0, min(y1, h)):
            for x in range(x0, min(x1, w)):
                kept.append(work.getpixel((x, y))); xs.append(x); ys.append(y)

    inv = 1.0 / scale if scale > 0 else 1.0
    meta = {
        "mask_ratio": round(len(kept) / max(1, len(pixels)), 4),
        "mask_area_px_est": round(len(kept) * inv * inv, 1),
        "mask_width_px": round((max(xs) - min(xs) + 1) * inv, 1) if xs else 0.0,
        "mask_height_px": round((max(ys) - min(ys) + 1) * inv, 1) if ys else 0.0,
        "mask_method": "border+vegetation-v1",
        "mask_reliable": not fallback,
    }
    return kept, meta


def _hist(values: Iterable[float], lo: float, hi: float, bins: int = 8) -> List[float]:
    counts = [0] * bins
    values = list(values)
    if not values:
        return [0.0] * bins
    span = max(1e-9, hi - lo)
    for v in values:
        i = int((v - lo) / span * bins)
        counts[max(0, min(bins - 1, i))] += 1
    n = float(len(values))
    return [round(c / n, 5) for c in counts]


def extract_color_features(crop: Image.Image) -> Tuple[dict, dict]:
    pixels, mask = _foreground_pixels(crop)
    if not pixels:
        return {"valid": False}, mask

    rs = [p[0] for p in pixels]; gs = [p[1] for p in pixels]; bs = [p[2] for p in pixels]
    hsv = [colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0) for r, g, b in pixels]
    hs = [h * 360.0 for h, _, _ in hsv]; ss = [s for _, s, _ in hsv]; vs = [v for _, _, v in hsv]
    labs = [_rgb_to_lab(p) for p in pixels]
    ls = [p[0] for p in labs]; aa = [p[1] for p in labs]; bb = [p[2] for p in labs]

    mean = lambda arr: sum(arr) / len(arr)
    med = lambda arr: float(statistics.median(arr))
    def std(arr):
        average = mean(arr)
        return math.sqrt(sum((x - average) ** 2 for x in arr) / len(arr))
    mr, mg, mb = mean(rs), mean(gs), mean(bs)
    exg = 2 * mg - mr - mb

    features = {
        "valid": True,
        "mean_rgb": [round(mr, 2), round(mg, 2), round(mb, 2)],
        "median_rgb": [round(med(rs), 2), round(med(gs), 2), round(med(bs), 2)],
        "std_rgb": [round(std(rs), 2), round(std(gs), 2), round(std(bs), 2)],
        "ratios": {
            "r_g": round(mr / max(mg, 1e-6), 4),
            "g_r": round(mg / max(mr, 1e-6), 4),
            "g_b": round(mg / max(mb, 1e-6), 4),
        },
        "exg": round(exg, 2),
        "mean_hsv": [round(mean(hs), 2), round(mean(ss), 4), round(mean(vs), 4)],
        "median_hsv": [round(med(hs), 2), round(med(ss), 4), round(med(vs), 4)],
        "mean_lab": [round(mean(ls), 2), round(mean(aa), 2), round(mean(bb), 2)],
        "median_lab": [round(med(ls), 2), round(med(aa), 2), round(med(bb), 2)],
        "hist_rgb": _hist(rs, 0, 255) + _hist(gs, 0, 255) + _hist(bs, 0, 255),
        "hist_hsv": _hist(hs, 0, 360) + _hist(ss, 0, 1) + _hist(vs, 0, 1),
    }
    return features, mask


def _prior(raw: str) -> Tuple[float, float, float]:
    raw = (raw or "").lower()
    boost = _env_float("STAGE_DETECTOR_PRIOR", 0.28)
    y = m = o = 1.0
    if raw in YOUNG_NAMES: y += boost
    elif raw in OLD_NAMES: o += boost
    elif raw in MATURE_NAMES: m += boost
    return y, m, o


def classify_leaf_stage(features: dict, raw_class: str, rel_y: float = 0.5) -> Tuple[str, float, dict]:
    """Refine detector stage using color + relative vertical position.

    Scores are intentionally exposed so thresholds can later be learned from labeled
    validation data instead of hidden inside the UI.
    """
    y, m, o = _prior(raw_class)
    if not features.get("valid"):
        best = max(((y, "shoot"), (m, "mature"), (o, "old")))
        return best[1], round(best[0] / (y + m + o), 4), {"young": y, "mature": m, "old": o}

    hue, sat, val = features["mean_hsv"]
    lab_l, lab_a, lab_b = features["mean_lab"]
    exg = features["exg"]
    # Old leaves: yellow shift / reduced excess-green.  Young leaves: brighter and
    # usually located higher in the canopy. These are soft scores, not hard labels.
    yellow = _clamp((lab_b - _env_float("OLD_LAB_B_START", 12.0)) / 28.0, 0, 1)
    low_green = _clamp((_env_float("OLD_EXG_CEIL", 35.0) - exg) / 45.0, 0, 1)
    bright = _clamp((val - _env_float("YOUNG_V_START", 0.42)) / 0.40, 0, 1)
    upper = _clamp((0.62 - rel_y) / 0.62, 0, 1)
    fresh_green = _clamp((exg - 18.0) / 75.0, 0, 1)

    o += 0.70 * yellow + 0.45 * low_green
    y += 0.40 * bright + 0.35 * upper + 0.25 * fresh_green
    # Mature is the neutral class and wins when neither edge class has evidence.
    m += 0.35 * (1.0 - yellow) + 0.25 * (1.0 - upper) + 0.20 * sat

    scores = {"young": y, "mature": m, "old": o}
    key = max(scores, key=scores.get)
    total = sum(scores.values()) or 1.0
    cls = {"young": "shoot", "mature": "mature", "old": "old"}[key]
    return cls, round(scores[key] / total, 4), {k: round(v, 4) for k, v in scores.items()}


def _stage_key(raw: str) -> str:
    """탐지 클래스 이름 → shoot/mature/old. main.py 의 _stage() 와 같은 뜻."""
    c = (raw or "").lower().replace(" ", "").replace("_", "").replace("-", "")
    if "shoot" in c or "newleaf" in c or c.startswith("new"):
        return "shoot"
    if "old" in c or "senes" in c:
        return "old"
    return "mature"


def _center(box: dict) -> Tuple[float, float]:
    return ((box["x1"] + box["x2"]) / 2.0, (box["y1"] + box["y2"]) / 2.0)


def _iou(a: dict, b: dict) -> float:
    x1, y1 = max(a["x1"], b["x1"]), max(a["y1"], b["y1"])
    x2, y2 = min(a["x2"], b["x2"]), min(a["y2"], b["y2"])
    inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    aa = max(0.0, a["x2"] - a["x1"]) * max(0.0, a["y2"] - a["y1"])
    bb = max(0.0, b["x2"] - b["x1"]) * max(0.0, b["y2"] - b["y1"])
    return inter / max(aa + bb - inter, 1e-9)


def histogram_similarity(a: dict, b: dict) -> float:
    ha = (a.get("color_features") or {}).get("hist_hsv") or []
    hb = (b.get("color_features") or {}).get("hist_hsv") or []
    if not ha or len(ha) != len(hb):
        return 0.5
    # Histogram intersection, already normalized per channel (3 channels).
    return _clamp(sum(min(x, y) for x, y in zip(ha, hb)) / 3.0, 0.0, 1.0)


def _setting(name, default):
    return _clamp(_env_float(name, default), 0.0, 1.0)


def _debug(event, record, diagnostics=None):
    if diagnostics is not None:
        diagnostics.append({"event": event, **record})
    if os.environ.get("OVERLAP_DEBUG", "0").lower() in {"1", "true", "yes", "on"}:
        logging.getLogger(__name__).warning(json.dumps({"event": event, **record}))


def _dimensions(b):
    w, h = max(0., b["x2"] - b["x1"]), max(0., b["y2"] - b["y1"])
    return w, h, w * h


def color_comparison(a, b):
    fa, fb = a.get("color_features") or {}, b.get("color_features") or {}
    valid = (fa.get("valid") and fb.get("valid")
             and a.get("mask_reliable", False) and b.get("mask_reliable", False)
             and all(len(f.get(k, [])) == n for f in (fa, fb)
                     for k, n in (("hist_rgb", 24), ("hist_hsv", 24), ("mean_lab", 3))))
    if not valid:
        return {"valid": False, "rgb_similarity": None, "hsv_similarity": None,
                "lab_distance": None, "color_score": None}
    intersection = lambda key: _clamp(sum(min(x, y) for x, y in zip(fa[key], fb[key])) / 3, 0, 1)
    rgb, hsv = intersection("hist_rgb"), intersection("hist_hsv")
    lab = math.dist(fa["mean_lab"], fb["mean_lab"])
    lab_sim = math.exp(-lab / max(1e-6, _env_float("COLOR_LAB_SCALE", 20)))
    return {"valid": True, "rgb_similarity": rgb, "hsv_similarity": hsv,
            "lab_distance": lab, "color_score": .4 * hsv + .35 * rgb + .25 * lab_sim}


def duplicate_analysis(a, b, iou_threshold=None):
    aw, ah, aa = _dimensions(a); bw, bh, ba = _dimensions(b)
    ratio = lambda x, y: min(x, y) / max(x, y, 1e-9)
    width, height, area = ratio(aw, bw), ratio(ah, bh), ratio(aa, ba)
    size = min(width, height, area)
    distance = math.dist(_center(a), _center(b)) / max(1e-9, math.sqrt(min(aa, ba)))
    iou = _iou(a, b)
    color = color_comparison(a, b)
    mask_sim = ratio(a.get("mask_ratio", 0), b.get("mask_ratio", 0))
    spatial = .4 * iou + .3 * max(0., 1 - distance) + .3 * size
    score = .7 * spatial + .25 * (color["color_score"] or 0.) + .05 * mask_sim
    thresholds = {
        "iou_min": iou_threshold if iou_threshold is not None else _setting("LEAF_DUP_IOU", .8),
        "center_max": _setting("LEAF_DUP_CENTER_FRAC", .08),
        "size_min": _setting("LEAF_DUP_SIZE_SIM", .85),
        # 이름이 LEAF_DUP_HIST_SIM 인 이유: main.dedupe_leaves 의
        # LEAF_DUP_COLOR_SIM(0.55) 은 Lab·색상·분포의 평균이고 여기 값은
        # HSV 히스토그램 교집합(0.9) 이다. 눈금이 달라서 이름을 갈라 뒀다.
        "hsv_min": _setting("LEAF_DUP_HIST_SIM", .9),
        "rgb_min": _setting("LEAF_DUP_RGB_SIM", .85),
        "lab_max": max(0., _env_float("LEAF_DUP_LAB_MAX", 10)),
        "mask_min": _setting("LEAF_DUP_MASK_SIM", .8),
        "score_min": _setting("LEAF_DUP_SCORE", .88),
    }
    checks = {
        "geometry_valid": aa > 0 and ba > 0,
        "foreground_color_valid": bool(color["valid"]),
        "iou": iou >= thresholds["iou_min"],
        "center": distance <= thresholds["center_max"],
        "size": size >= thresholds["size_min"],
        "hsv": bool(color["valid"]) and color["hsv_similarity"] >= thresholds["hsv_min"],
        "rgb": bool(color["valid"]) and color["rgb_similarity"] >= thresholds["rgb_min"],
        "lab": bool(color["valid"]) and color["lab_distance"] <= thresholds["lab_max"],
        "mask": mask_sim >= thresholds["mask_min"],
        "score": score >= thresholds["score_min"],
    }
    duplicate = all(checks.values())
    return {"iou": iou, "center_distance": distance, "width_similarity": width,
            "height_similarity": height, "area_similarity": area, "size_similarity": size,
            **color, "mask_similarity": mask_sim, "duplicate_score": score,
            "thresholds": thresholds, "failed_checks": [key for key, passed in checks.items() if not passed],
            "confidence_a": a.get("conf", 0), "confidence_b": b.get("conf", 0),
            "decision": "DUPLICATE" if duplicate else "KEEP BOTH"}


def color_aware_dedupe(boxes, iou_threshold=None, diagnostics=None, cross_source_only=False):
    """Require geometry AND reliable foreground color; confidence chooses survivor."""
    kept, removed = [], set()
    for index in sorted(range(len(boxes)), key=lambda i: -(boxes[i].get("conf") or 0)):
        b = boxes[index]
        if str(b.get("cls", "")).lower() in NON_LEAF:
            continue
        for other in kept:
            k = boxes[other]
            if cross_source_only and b.get("source_image") == k.get("source_image"):
                continue
            if _iou(b, k) <= 0:
                continue
            record = duplicate_analysis(b, k, iou_threshold)
            _debug("duplicate", {"leaf_a": b.get("detection_id", index),
                                "leaf_b": k.get("detection_id", other), **record}, diagnostics)
            if record["decision"] == "DUPLICATE":
                removed.add(index)
                break
        if index not in removed:
            kept.append(index)
    return [b for i, b in enumerate(boxes) if i not in removed] if removed else boxes


def associate_leaf(leaf, canopies, candidates=None, diagnostics=None):
    """Return canopy index or None; IDs are local to this detection/grouping call."""
    lx, ly = _center(leaf)
    _, _, area = _dimensions(leaf)
    records = []
    for i in (range(len(canopies)) if candidates is None else candidates):
        c = canopies[i]
        cw, ch, ca = _dimensions(c)
        if area <= 0 or ca <= 0:
            continue
        ix = max(0., min(leaf["x2"], c["x2"]) - max(leaf["x1"], c["x1"]))
        iy = max(0., min(leaf["y2"], c["y2"]) - max(leaf["y1"], c["y1"]))
        coverage = ix * iy / area
        inside = c["x1"] <= lx <= c["x2"] and c["y1"] <= ly <= c["y2"]
        boundary = math.hypot(max(c["x1"]-lx, 0, lx-c["x2"]), max(c["y1"]-ly, 0, ly-c["y2"]))
        relative = [(lx-c["x1"])/cw, (ly-c["y1"])/ch]
        distance = math.hypot(relative[0]-.5, relative[1]-.5) / math.sqrt(.5)
        eligible = inside or coverage > 0 or boundary <= math.sqrt(area) * max(0., _env_float("CANOPY_MARGIN", .5))
        boundary_support = max(0., 1 - boundary / max(1e-9, math.sqrt(area)))
        spatial = .25 * boundary_support + .5 * coverage + .25 * max(0., 1-distance)
        color = color_comparison(leaf, c)
        records.append({"canopy_index": i, "canopy_id": c.setdefault("canopy_id", f"canopy-{i}"),
                        "eligible": eligible, "center_inside": inside, "coverage": coverage,
                        "iou": _iou(leaf, c), "center_distance": distance,
                        "center_distance_units": math.dist((lx, ly), _center(c)),
                        "relative_position": relative, "spatial_score": spatial,
                        **color})
    eligible = [r for r in records if r["eligible"]]
    # Compare candidates on the same scale. Missing color must not give one
    # candidate a spatial-only advantage over a candidate with measured color.
    use_color = bool(eligible) and all(r["valid"] for r in eligible)
    sw = max(0., _env_float("ASSOC_SPATIAL_WEIGHT", .7))
    cwgt = max(0., _env_float("ASSOC_COLOR_WEIGHT", .3)) if use_color else 0.
    if sw + cwgt == 0:
        sw = 1.0
    weight_sum = sw + cwgt
    weights = {"spatial": sw / weight_sum, "color": cwgt / weight_sum}
    minimum = _setting("ASSOC_MIN_SCORE", .2)
    for r in records:
        r["association_score"] = weights["spatial"] * r["spatial_score"] + weights["color"] * (r["color_score"] or 0.)
    pool = [r for r in eligible if r["association_score"] >= minimum]
    best = max(pool, key=lambda r: (r["association_score"], -r["canopy_index"])) if pool else None
    leaf["assigned_canopy_id"] = best["canopy_id"] if best else None
    leaf["association_score"] = best["association_score"] if best else 0.
    _debug("association", {"leaf_id": leaf.get("detection_id"), "candidates": records,
                           "effective_weights": weights, "minimum_score": minimum,
                           "color_fallback": "missing_candidate_color" if eligible and not use_color else None,
                           "assigned_canopy_id": leaf["assigned_canopy_id"],
                           "association_score": leaf["association_score"]}, diagnostics)
    return best["canopy_index"] if best else None


def enrich_boxes(image: Image.Image, boxes: List[dict], refine_stage: bool = True,
                 box_to_px: float = 1.0) -> List[dict]:
    """Extract on original image pixels, preserving detector-space coordinates.

    `refine_stage` 는 기본으로 켜 둔다. 켜 봐야 `stage_advice` 를 적을 뿐
    `cls` 는 건드리지 않으므로 파이프라인 동작이 달라지지 않는다. 켜 두는
    이유는 자료를 모으기 위해서다 — 나중에 라벨과 맞춰 문턱을 정하려면
    모델과 색 판정이 엇갈린 잎(`stage_disagrees`)이 쌓여 있어야 한다.
    꺼 두면 그 자료가 영영 안 생긴다.
    """
    out = []
    for index, box in enumerate(boxes):
        b = dict(box)
        b.setdefault("detection_id", f"detection-{index}")
        raw = str(b.get("cls", "")).lower()
        if raw not in NON_LEAF:
            b.setdefault("assigned_canopy_id", None)
            b.setdefault("association_score", 0.0)
        if raw in NON_LEAF and raw not in CANOPY:
            out.append(b); continue
        pixel_box = {key: b[key] * box_to_px for key in ("x1", "y1", "x2", "y2")}
        x1, y1, x2, y2 = _bbox(pixel_box, image)
        if x1 >= image.width or y1 >= image.height or box["x2"] <= 0 or box["y2"] <= 0 or _dimensions(box)[2] <= 0:
            b["color_features"] = {"valid": False}
            b["mask_reliable"] = False
            out.append(b)
            continue
        crop = image.crop((x1, y1, x2, y2))
        features, mask = extract_color_features(crop)
        b["color_features"] = features
        b.update(mask)
        b["raw_detector_class"] = raw
        b["bbox_center_norm"] = [round(((x1 + x2) / 2) / max(1, image.width), 5),
                                 round(((y1 + y2) / 2) / max(1, image.height), 5)]
        if refine_stage and raw not in NON_LEAF:
            rel_y = b["bbox_center_norm"][1]
            advice, score, all_scores = classify_leaf_stage(features, raw, rel_y)
            b["stage_advice"] = advice
            b["stage_score"] = score
            b["stage_scores"] = all_scores
            # `cls` 는 **건드리지 않는다.** 색으로 고친 단계는 자문으로만 남긴다 —
            # 잎 계수·3D 배치·크기 판정이 전부 cls 를 보고 도는데, 조명 한 번
            # 바뀌면 색 판정이 흔들려 그 아래가 통째로 흔들린다. 모델과 엇갈리면
            # stage_disagrees 를 붙여, 나중에 라벨과 맞춰 볼 수 있게만 해 둔다.
            if advice != _stage_key(raw):
                b["stage_disagrees"] = True
        out.append(b)
    return out


class EnhancedDetector:
    """Drop-in wrapper around the existing provider protocol."""
    def __init__(self, detector):
        self.detector = detector
        self.name = f"{getattr(detector, 'name', 'detector')} + color-post"

    def detect(self, image: Image.Image):
        boxes, area = self.detector.detect(image)
        scale = math.sqrt(image.width * image.height / area) if area > 0 else 1.0
        return enrich_boxes(image, boxes, box_to_px=scale), area


def estimate_canopy_metrics(boxes: List[dict], cm_per_unit: float | None = None) -> dict:
    canopies = [b for b in boxes if str(b.get("cls", "")).lower() == "canopy"]
    if not canopies:
        return {}
    canopy = max(canopies, key=lambda b: b.get("area", 0.0))
    bw = max(0.0, canopy["x2"] - canopy["x1"])
    bh = max(0.0, canopy["y2"] - canopy["y1"])
    method = "bbox"

    if cm_per_unit:
        width_cm, height_cm = bw * cm_per_unit, bh * cm_per_unit
        method = "calibrated-bbox"
    else:
        pot_px = _env_float("POT_REFERENCE_PX", 0.0)
        pot_cm = _env_float("POT_DIAMETER_CM", 12.0)
        mask_w = float(canopy.get("mask_width_px") or bw)
        mask_h = float(canopy.get("mask_height_px") or bh)
        if pot_px > 0:
            width_cm, height_cm = mask_w / pot_px * pot_cm, mask_h / pot_px * pot_cm
            method = "pot-reference+mask"
        else:
            return {"size_estimation_method": "legacy-fallback"}

    small = _env_float("CANOPY_SMALL_CM", 12.0)
    large = _env_float("CANOPY_LARGE_CM", 22.0)
    long_side = max(width_cm, height_cm)
    size_class = "소품" if long_side <= small else ("중품" if long_side <= large else "대품")
    # Continuous scale centered around a 22 cm medium plant. Z is only an estimate
    # because a top-view image cannot directly measure vertical height.
    sx = _clamp(width_cm / 22.0, 0.45, 2.4)
    sy = _clamp(height_cm / 22.0, 0.45, 2.4)
    sz = _clamp(math.sqrt(sx * sy), 0.5, 2.0)
    return {
        "canopy_width_cm": round(width_cm, 2),
        "canopy_height_cm": round(height_cm, 2),
        "canopy_area_estimate_cm2": round(width_cm * height_cm, 2),
        "plant_scale_x": round(sx, 3),
        "plant_scale_y": round(sy, 3),
        "plant_scale_z": round(sz, 3),
        "size_estimation_method": method,
        "size_class_refined": size_class,
    }


def postprocess_enabled() -> bool:
    """색채 후처리 on/off (ENABLE_COLOR_POSTPROCESS, 기본 켬). Moved from alocasia-farm/providers (R1 WP1)."""
    raw = os.environ.get("ENABLE_COLOR_POSTPROCESS", "1").strip().lower()
    return raw not in {"0", "false", "off", "no"}
