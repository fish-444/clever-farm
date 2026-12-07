"""Relative colour and its distribution inside approved plant masks (plant-state prompt 2026-11-26, phase S2).

  python -m phone_analysis.plant_state features        # plant unit (first pass): CONTRACT_S2.md, data/features/plant_state.csv
  python -m phone_analysis.plant_state features_leaf   # leaf unit, then per plant: CONTRACT_S2_LEAF.md, plant_state_leafunit.csv + plant_state_leaves.csv
  python -m phone_analysis.plant_state check      # mask check + state counts of the random sample -> runs/<run_id>/random_sample_check.json

Everything is relative to a reference taken from the same photo: the median L*a*b* of the green (non-pattern)
measured pixels of the plant (first pass) or of each leaf (leaf unit, the owner's choice after the first result). Colour is uncorrected sRGB (`colour_level = uncorrected`); the reference itself is recorded so a
later reader can see when the light changed. The mask is the owner's approved plant mask (`plant_mask.resolve`);
no colour rule makes or trims it. Every parameter is in config/plant_state.json `features` and is written to
runs/<run_id>/CONTRACT_S2.md before anything is computed. None is tuned on results.

Direction rules (a pixel may match several or none; they are counted among the off-colour pixels of each k):
  toward_yellow  db >= min_delta and |da| <= yellow_max_abs_da
  toward_brown   da >= min_delta and dL <= -min_delta
  toward_pale    dL >= min_delta and dC <= -min_delta
  toward_dark    dL <= dark_max_dL
"""

import csv
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from phone_analysis import colour, common, plant_mask, quality

DIRECTIONS = ("yellow", "brown", "pale", "dark")
CHUNK = 2_000_000


def delta_e2000_to(lab: np.ndarray, ref) -> np.ndarray:
    """CIEDE2000 of N x 3 L*a*b* pixels to one reference colour (the vector form of `colour.delta_e2000`)."""
    out = np.empty(len(lab), np.float32)
    l1, a1, b1 = (float(v) for v in ref)
    for start in range(0, len(lab), CHUNK):
        part = np.asarray(lab[start:start + CHUNK], np.float64)
        l2, a2, b2 = part[:, 0], part[:, 1], part[:, 2]
        c_bar = (np.hypot(a1, b1) + np.hypot(a2, b2)) / 2
        g = 0.5 * (1 - np.sqrt(c_bar ** 7 / (c_bar ** 7 + 25.0 ** 7)))
        a1p, a2p = (1 + g) * a1, (1 + g) * a2
        c1p, c2p = np.hypot(a1p, b1), np.hypot(a2p, b2)
        h1p = np.where(c1p > 0, np.degrees(np.arctan2(b1, a1p)) % 360, 0.0)
        h2p = np.where(c2p > 0, np.degrees(np.arctan2(b2, a2p)) % 360, 0.0)
        dl, dc = l2 - l1, c2p - c1p
        zero = c1p * c2p == 0
        dh = h2p - h1p
        dh = np.where(zero, 0.0, np.where(dh > 180, dh - 360, np.where(dh < -180, dh + 360, dh)))
        dh_big = 2 * np.sqrt(c1p * c2p) * np.sin(np.radians(dh / 2))
        l_bar, c_bar_p, h_sum = (l1 + l2) / 2, (c1p + c2p) / 2, h1p + h2p
        h_bar = np.where(zero, h_sum, np.where(np.abs(h1p - h2p) <= 180, h_sum / 2, np.where(h_sum < 360, (h_sum + 360) / 2, (h_sum - 360) / 2)))
        t = (1 - 0.17 * np.cos(np.radians(h_bar - 30)) + 0.24 * np.cos(np.radians(2 * h_bar))
             + 0.32 * np.cos(np.radians(3 * h_bar + 6)) - 0.20 * np.cos(np.radians(4 * h_bar - 63)))
        d_theta = 30 * np.exp(-((h_bar - 275) / 25) ** 2)
        r_c = 2 * np.sqrt(c_bar_p ** 7 / (c_bar_p ** 7 + 25.0 ** 7))
        s_l = 1 + 0.015 * (l_bar - 50) ** 2 / np.sqrt(20 + (l_bar - 50) ** 2)
        s_c, s_h = 1 + 0.045 * c_bar_p, 1 + 0.015 * c_bar_p * t
        r_t = -np.sin(np.radians(2 * d_theta)) * r_c
        out[start:start + CHUNK] = np.sqrt((dl / s_l) ** 2 + (dc / s_c) ** 2 + (dh_big / s_h) ** 2 + r_t * (dc / s_c) * (dh_big / s_h))
    return out


def _lab(rgb: np.ndarray) -> np.ndarray:
    out = np.empty((len(rgb), 3), np.float32)
    for start in range(0, len(rgb), CHUNK):
        out[start:start + CHUNK] = colour.srgb_to_lab(rgb[start:start + CHUNK])
    return out


def _hist(values: np.ndarray, bins: int, lo: float, hi: float) -> str:
    index = np.clip(((values - lo) / (hi - lo) * bins).astype(np.int64), 0, bins - 1)
    return ";".join(str(int(v)) for v in np.bincount(index, minlength=bins))


def _share(part, whole):
    return float(part) / float(whole) if whole else None


def params_sha256(fc: dict, pixels: dict, variegation: dict) -> str:
    clean = lambda d: {k: v for k, v in d.items() if not k.startswith("_")}
    return hashlib.sha256(json.dumps([clean(fc), clean(pixels), clean(variegation)], sort_keys=True).encode()).hexdigest()


def measure(rgb: np.ndarray, mask: np.ndarray, group: str, fc: dict, pixels: dict, variegation: dict, leaf_boxes=()) -> tuple[dict, dict]:
    """One plant: rgb H x W x 3 uint8 (sRGB crop), mask H x W bool (approved plant mask, crop pixels).

    group: "variegated" -> pattern pixels are split off (`colour.variegation_split` on the whole plant) and the glare
    rule is not applied; anything else -> no split. leaf_boxes: [x1, y1, x2, y2] in crop pixels.
    -> (row of values, layers for the check image: {"tint": H x W uint8, "pattern": H x W bool}).
    Shares are over the measured pixels = usable (edge band, clipped, dark, glare left out) and not pattern."""
    area = int(mask.sum())
    keep, excluded = colour.usable_pixels(rgb, mask, pixels, glare=group != "variegated")
    index = np.flatnonzero(keep)
    px = rgb.reshape(-1, 3)[index]
    row = {"mask_area_px": area, "usable_px": int(len(index)), **excluded, "tone": "not_split", "pattern_share": None, "cluster_dE": None}
    pattern = np.zeros(len(index), bool)
    if group == "variegated":
        split = colour.variegation_split(px, variegation)
        row.update(tone=split["tone"], cluster_dE=split["cluster_dE"], pattern_share=split["pattern_fraction"] or 0.0)
        if split["pattern"] is not None:
            pattern = split["pattern"]
    layers = {"tint": np.zeros(mask.shape, np.uint8), "pattern": np.zeros(mask.shape, bool)}
    layers["pattern"].flat[index[pattern]] = True
    index, px = index[~pattern], px[~pattern]
    n = len(index)
    row["measured_px"] = int(n)
    ks = [float(k) for k in fc["offcolour_k"]]
    names = lambda k: f"k{k:g}"
    if n == 0:
        return {**row, "ref_L": None}, layers
    lab = _lab(px)
    ref = np.median(lab, axis=0).astype(np.float64)
    ref_c, ref_h = float(np.hypot(ref[1], ref[2])), float(np.degrees(np.arctan2(ref[2], ref[1])) % 360)
    d_l, d_a, d_b = lab[:, 0] - ref[0], lab[:, 1] - ref[1], lab[:, 2] - ref[2]
    d_c = np.hypot(lab[:, 1], lab[:, 2]) - ref_c
    d_e = delta_e2000_to(lab, ref)
    row.update(ref_L=float(ref[0]), ref_a=float(ref[1]), ref_b=float(ref[2]), ref_C=ref_c, ref_h=ref_h)
    for name, values in (("dL", d_l), ("da", d_a), ("db", d_b), ("dE", d_e)):
        got = np.percentile(values, fc["percentiles"])
        row.update({f"{name}_p{p:g}": float(v) for p, v in zip(fc["percentiles"], got)})
        row[f"{name}_iqr"] = float(np.percentile(values, 75) - np.percentile(values, 25))
    lo, hi = fc["histogram"]["range"]
    row["hist_da"], row["hist_db"] = _hist(d_a, fc["histogram"]["bins"], lo, hi), _hist(d_b, fc["histogram"]["bins"], lo, hi)

    rule = fc["direction"]
    m = float(rule["min_delta"])
    direction = {"yellow": (d_b >= m) & (np.abs(d_a) <= rule["yellow_max_abs_da"]), "brown": (d_a >= m) & (d_l <= -m),
                 "pale": (d_l >= m) & (d_c <= -m), "dark": d_l <= rule["dark_max_dL"]}
    matched = direction["yellow"] | direction["brown"] | direction["pale"] | direction["dark"]

    distance = cv2.distanceTransform(mask.astype(np.uint8), cv2.DIST_L2, 5)
    band = (distance <= fc["edge_band_share"] * np.sqrt(area / np.pi)).reshape(-1)[index]   # outer band of the plant silhouette
    row["edge_band_measured_px"] = int(band.sum())
    measured_map = np.zeros(mask.shape, np.uint8)
    measured_map.flat[index] = 1
    boxes = []
    for x1, y1, x2, y2 in leaf_boxes:
        x1, y1, x2, y2 = max(0, int(round(x1))), max(0, int(round(y1))), min(mask.shape[1], int(round(x2))), min(mask.shape[0], int(round(y2)))
        if x2 > x1 and y2 > y1 and measured_map[y1:y2, x1:x2].any():
            boxes.append((x1, y1, x2, y2))
    row["leafbox_n"] = len(boxes)
    for k in ks:
        tag = names(k)
        off = d_e > k
        n_off = int(off.sum())
        row[f"offcolour_share_{tag}"] = n_off / n
        for name in DIRECTIONS:
            row[f"toward_{name}_{tag}"] = _share((off & direction[name]).sum(), n_off)
        row[f"toward_none_{tag}"] = _share((off & ~matched).sum(), n_off)
        row[f"edge_share_{tag}"] = _share(off[band].sum(), band.sum())
        row[f"inside_share_{tag}"] = _share(off[~band].sum(), (~band).sum())
        off_map = np.zeros(mask.shape, np.uint8)
        off_map.flat[index[off]] = 1
        areas = cv2.connectedComponentsWithStats(off_map, connectivity=8)[2][1:, cv2.CC_STAT_AREA]
        areas = areas[areas >= fc["component_min_px"]]
        row[f"comp_count_{tag}"] = int(len(areas))
        row[f"comp_med_share_{tag}"] = float(np.median(areas)) / area if len(areas) else None
        row[f"comp_max_share_{tag}"] = float(areas.max()) / area if len(areas) else None
        row[f"comp_max_of_offcolour_{tag}"] = _share(areas.max(), n_off) if len(areas) else None
        per_box = [off_map[y1:y2, x1:x2].sum() / measured_map[y1:y2, x1:x2].sum() for x1, y1, x2, y2 in boxes]
        row[f"leafbox_max_{tag}"] = float(max(per_box)) if per_box else None
        row[f"leafbox_med_{tag}"] = float(np.median(per_box)) if per_box else None
        if k == float(fc["check_image"]["k"]):   # display only: one colour per pixel, first matching rule in this order
            tint = np.where(direction["brown"], 1, np.where(direction["yellow"], 2, np.where(direction["pale"], 3, np.where(direction["dark"], 4, 5))))
            layers["tint"].flat[index[off]] = tint[off]
    return row, layers


def check_image(rgb: np.ndarray, mask: np.ndarray, layers: dict, ci: dict, pattern: bool = False) -> Image.Image:
    """The crop with the mask outline and, tinted: off-colour pixels by direction (or, `pattern`, the pattern pixels)."""
    out = rgb.astype(np.float32)
    alpha = float(ci["alpha"])
    if pattern:
        out[layers["pattern"]] = (1 - alpha) * out[layers["pattern"]] + alpha * np.array(ci["pattern_colour"], np.float32)
    else:
        for code, name in enumerate(("brown", "yellow", "pale", "dark", "none"), start=1):
            hit = layers["tint"] == code
            out[hit] = (1 - alpha) * out[hit] + alpha * np.array(ci["colours"][name], np.float32)
    out = out.astype(np.uint8)
    scale = min(1.0, ci["max_side_px"] / max(mask.shape))
    size = (max(1, round(mask.shape[1] * scale)), max(1, round(mask.shape[0] * scale)))
    small = cv2.resize(out, size, interpolation=cv2.INTER_AREA)
    contours, _ = cv2.findContours(cv2.resize(mask.astype(np.uint8), size, interpolation=cv2.INTER_NEAREST), cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
    cv2.drawContours(small, contours, -1, tuple(ci["outline_colour"]), 2)
    return Image.fromarray(small)


# ---------------------------------------------------------------- leaf unit (owner decision 2026-11-27)
def leaf_label_map(size: tuple[int, int], leaves: list[dict], subtracted=()) -> np.ndarray:
    """Every plant pixel gets ONE leaf. size = (width, height); leaves: [{"polygons": crop pixels}, ...].
    -> H x W int16, 0 = no leaf, i = leaves[i - 1]. Where leaf masks overlap the pixel goes to the leaf with the
    smaller mask area (assumed: nothing here knows which leaf is in front). Cut-out polygons belong to no leaf."""
    width, height = size
    label = np.zeros((height, width), np.int16)

    def fill(polygons):
        canvas = np.zeros((height, width), np.uint8)
        for polygon in polygons:
            cv2.fillPoly(canvas, [np.round(np.asarray(polygon, np.float64)).astype(np.int32)], 1)
        return canvas.astype(bool)

    filled = [fill(leaf["polygons"]) for leaf in leaves]
    for i in sorted(range(len(leaves)), key=lambda i: -int(filled[i].sum())):
        label[filled[i]] = i + 1
    if len(subtracted):
        label[fill(subtracted)] = 0
    return label


def _directions(d_l, d_a, d_b, d_c, rule: dict) -> dict:
    m = float(rule["min_delta"])
    return {"yellow": (d_b >= m) & (np.abs(d_a) <= rule["yellow_max_abs_da"]), "brown": (d_a >= m) & (d_l <= -m),
            "pale": (d_l >= m) & (d_c <= -m), "dark": d_l <= rule["dark_max_dL"]}


def _k_block(row: dict, tag: str, off: np.ndarray, direction: dict, band: np.ndarray) -> int:
    n_off = int(off.sum())
    matched = direction["yellow"] | direction["brown"] | direction["pale"] | direction["dark"]
    row[f"offcolour_share_{tag}"] = n_off / len(off)
    for name in DIRECTIONS:
        row[f"toward_{name}_{tag}"] = _share((off & direction[name]).sum(), n_off)
    row[f"toward_none_{tag}"] = _share((off & ~matched).sum(), n_off)
    row[f"edge_share_{tag}"] = _share(off[band].sum(), band.sum())
    row[f"inside_share_{tag}"] = _share(off[~band].sum(), (~band).sum())
    return n_off


def measure_leaves(rgb: np.ndarray, label: np.ndarray, leaves: list[dict], group: str, fc: dict, pixels: dict, variegation: dict) -> tuple[dict, list[dict], dict]:
    """One plant, measured leaf by leaf and then put together.

    label: `leaf_label_map`; leaves: [{"leaf_id", "source"}, ...] in the label order. For each leaf on its own: the
    usable pixels, the variegation split (variegated group only), the reference = median L*a*b* of the leaf's measured
    pixels, and every pixel's difference to THAT reference. A leaf with fewer than `leaf_min_measured_px` measured
    pixels is not measured. The plant row pools the pixels of its measured leaves (within-leaf part) and adds how far
    the leaves' references lie from the plant's reference = the median of the leaf references (between-leaf part).
    -> (plant row, leaf rows, layers for the check image)."""
    height, width = label.shape
    area = int((label > 0).sum())
    ks = [float(k) for k in fc["offcolour_k"]]
    layers = {"tint": np.zeros(label.shape, np.uint8), "pattern": np.zeros(label.shape, bool)}
    pooled = {k: [] for k in ("index", "dL", "da", "db", "dC", "dE", "band")}
    totals = Counter()
    leaf_rows, refs, weights = [], [], []
    for i, meta in enumerate(leaves, start=1):
        ys, xs = np.nonzero(label == i)
        lrow = {"leaf_id": meta["leaf_id"], "leaf_source": meta["source"], "leaf_area_px": int(len(ys)), "measured": False, "reason": None}
        leaf_rows.append(lrow)
        if len(ys) == 0:
            lrow["reason"] = "no_own_pixel"
            continue
        y0, y1, x0, x1 = max(0, ys.min() - 2), min(height, ys.max() + 3), max(0, xs.min() - 2), min(width, xs.max() + 3)
        sub, part = label[y0:y1, x0:x1] == i, rgb[y0:y1, x0:x1]
        keep, excluded = colour.usable_pixels(part, sub, pixels, glare=group != "variegated")
        ky, kx = np.nonzero(keep)
        px = part[ky, kx]
        lrow.update(usable_px=int(len(px)), **excluded, tone="not_split", pattern_share=None, cluster_dE=None)
        totals.update(usable_px=len(px), **excluded)
        pattern = np.zeros(len(px), bool)
        if group == "variegated":
            split = colour.variegation_split(px, variegation)
            lrow.update(tone=split["tone"], cluster_dE=split["cluster_dE"], pattern_share=split["pattern_fraction"] or 0.0)
            if split["pattern"] is not None:
                pattern = split["pattern"]
        index = (ky + y0).astype(np.int64) * width + (kx + x0)
        layers["pattern"].flat[index[pattern]] = True
        totals["pattern_px"] += int(pattern.sum())
        index, px, ky, kx = index[~pattern], px[~pattern], ky[~pattern], kx[~pattern]
        lrow["measured_px"] = int(len(px))
        if len(px) < fc["leaf_min_measured_px"]:
            lrow["reason"] = "too_few_measured_px"
            continue
        lab = _lab(px)
        ref = np.median(lab, axis=0).astype(np.float64)
        d_l, d_a, d_b = lab[:, 0] - ref[0], lab[:, 1] - ref[1], lab[:, 2] - ref[2]
        d_c = np.hypot(lab[:, 1], lab[:, 2]) - float(np.hypot(ref[1], ref[2]))
        d_e = delta_e2000_to(lab, ref)
        distance = cv2.distanceTransform(sub.astype(np.uint8), cv2.DIST_L2, 5)
        band = distance[ky, kx] <= fc["edge_band_share"] * np.sqrt(sub.sum() / np.pi)   # outer band of this leaf
        direction = _directions(d_l, d_a, d_b, d_c, fc["direction"])
        lrow.update(measured=True, ref_L=float(ref[0]), ref_a=float(ref[1]), ref_b=float(ref[2]), dE_p50=float(np.median(d_e)), dE_p95=float(np.percentile(d_e, 95)))
        for k in ks:
            _k_block(lrow, f"k{k:g}", d_e > k, direction, band)
        refs.append(ref)
        weights.append(len(px))
        for name, values in (("index", index), ("dL", d_l), ("da", d_a), ("db", d_b), ("dC", d_c), ("dE", d_e), ("band", band)):
            pooled[name].append(values)

    measured = [r for r in leaf_rows if r["measured"]]
    row = {"mask_area_px": area, "usable_px": int(totals["usable_px"]), **{k: int(totals[k]) for k in ("excluded_edge_px", "excluded_clipped_px", "excluded_dark_px", "excluded_glare_px")},
           "pattern_share": _share(totals["pattern_px"], totals["usable_px"]) if group == "variegated" else None,
           "leaf_n": len(leaves), "leaf_measured_n": len(measured), "leaf_two_tone_n": sum(r.get("tone") == "two_tone" for r in leaf_rows),
           "measured_px": int(sum(weights))}
    if not measured:
        return {**row, "ref_L": None}, leaf_rows, layers
    index, d_l, d_a, d_b, d_c, d_e, band = (np.concatenate(pooled[k]) for k in ("index", "dL", "da", "db", "dC", "dE", "band"))
    n = len(index)
    plant_ref = np.median(np.array(refs), axis=0)                  # the median of the leaf references, each leaf counted once
    ref_de = delta_e2000_to(np.array(refs), plant_ref)
    for lrow, value in zip(measured, ref_de):
        lrow["ref_dE_to_plant"] = float(value)
    row.update(ref_L=float(plant_ref[0]), ref_a=float(plant_ref[1]), ref_b=float(plant_ref[2]), leafref_dE_max=float(ref_de.max()), leafref_dE_med=float(np.median(ref_de)))
    for name, values in (("dL", d_l), ("da", d_a), ("db", d_b), ("dE", d_e)):
        got = np.percentile(values, fc["percentiles"])
        row.update({f"{name}_p{p:g}": float(v) for p, v in zip(fc["percentiles"], got)})
        row[f"{name}_iqr"] = float(np.percentile(values, 75) - np.percentile(values, 25))
    lo, hi = fc["histogram"]["range"]
    row["hist_da"], row["hist_db"] = _hist(d_a, fc["histogram"]["bins"], lo, hi), _hist(d_b, fc["histogram"]["bins"], lo, hi)
    direction = _directions(d_l, d_a, d_b, d_c, fc["direction"])
    row["edge_band_measured_px"] = int(band.sum())
    weights = np.array(weights)
    for k in ks:
        tag = f"k{k:g}"
        off = d_e > k
        n_off = _k_block(row, tag, off, direction, band)
        off_map = np.zeros(label.shape, np.uint8)
        off_map.flat[index[off]] = 1
        areas = cv2.connectedComponentsWithStats(off_map, connectivity=8)[2][1:, cv2.CC_STAT_AREA]
        areas = areas[areas >= fc["component_min_px"]]
        row[f"comp_count_{tag}"] = int(len(areas))
        row[f"comp_med_share_{tag}"] = float(np.median(areas)) / area if len(areas) else None
        row[f"comp_max_share_{tag}"] = float(areas.max()) / area if len(areas) else None
        row[f"comp_max_of_offcolour_{tag}"] = _share(areas.max(), n_off) if len(areas) else None
        per_leaf = [r[f"offcolour_share_{tag}"] for r in measured]
        row[f"leaf_max_{tag}"], row[f"leaf_med_{tag}"] = float(max(per_leaf)), float(np.median(per_leaf))
        row[f"leafref_px_share_{tag}"] = float(weights[ref_de > k].sum() / n)   # measured pixels in leaves whose own reference is off the plant's
        if k == float(fc["check_image"]["k"]):
            tint = np.where(direction["brown"], 1, np.where(direction["yellow"], 2, np.where(direction["pale"], 3, np.where(direction["dark"], 4, 5))))
            layers["tint"].flat[index[off]] = tint[off]
    return row, leaf_rows, layers


# ---------------------------------------------------------------- the run
def _settings(cfg: dict, key: str = "features") -> tuple[dict, dict, dict, str]:
    fc = cfg[key]
    leaf_colour = plant_mask._json(common.REPO_ROOT / "config" / "config.json")["thresholds"]["leaf_colour"]
    pixels, variegation = leaf_colour["pixels"], leaf_colour["variegation"]
    return fc, pixels, variegation, params_sha256(fc, pixels, variegation)


def contract_text(cfg: dict, fc: dict, pixels: dict, variegation: dict, sha: str, counts: dict) -> str:
    dump = lambda d: json.dumps({k: v for k, v in d.items() if not k.startswith("_")}, ensure_ascii=False, indent=1)
    leaf = fc.get("unit") == "leaf"
    unit = """## Unit: LEAF, then put together per plant (owner decision 2026-11-27, after the plant-unit result of RANDOM64_S2.md)
- Leaves of a plant = the kept leaf parts of the proposal, the merged leaf masks and each polygon the owner drew
  (one leaf each), minus the cut-out polygons. A pixel in several leaf masks goes to the leaf with the smaller mask
  area (assumed). The leaves together are exactly the approved plant mask.
- Per leaf: usable pixels, variegation split (variegated group only), reference = median L*, a*, b* of the leaf's
  measured pixels, differences to that reference, edge band of the leaf. A leaf under leaf_min_measured_px measured
  pixels is not measured (it stays in the leaf file with the reason).
- Per plant: the measured pixels of its measured leaves pooled (within-leaf part: offcolour_share_*, toward_*, edge_*,
  comp_*), leaf_max / leaf_med of the leaf shares, and the between-leaf part: plant reference = median of the leaf
  references (each leaf once), leafref_dE_max / _med, leafref_px_share_k = measured pixels in leaves whose reference
  is more than k (dE2000) from the plant reference.
- Known blind spot, by construction: a leaf that is off-colour all over is its own reference, so it shows in the
  between-leaf part only.
""" if leaf else """## Reference
Median L*, a*, b* (each channel on its own) of the measured pixels of this plant in this photo.
"""
    return f"""# CONTRACT S2{' (leaf unit)' if leaf else ''} — {cfg['run_id']} (relative colour inside approved plant masks)

Written before any feature of this contract was computed. Prompt: CLI_PROMPT_HOMEFARM_C_PLANT_MASK_RELATIVE_COLOUR_STATE_2026-11-26 §4; decision C37.
params_sha256: {sha}

## Masks
- Source: the owner's answers in {cfg['page']['mask_human_dir']} resolved on proposal {cfg['plant_mask']['proposal_name']}
  (`plant_mask.resolve`: kept leaf parts + merged leaf masks + added polygons, minus cut-out polygons). `rejected` is left out.
- No clean-up, no colour rule on the mask. Answers when this was written: {json.dumps(counts)}
- Image: data crops ({cfg['sources']['crops_dir']}/<crop_id>.png), original pixels, sRGB, orientation applied. Colour level: uncorrected.

## Pixels (config/config.json thresholds.leaf_colour.pixels, unchanged)
{dump(pixels)}
- Variegated canopies (owner's group): the glare rule is not applied; pattern pixels are split off with
  `colour.variegation_split` ({'one leaf at a time, as the function was written' if leaf else 'run on the whole plant (it was written for one leaf)'}; assumed method, unchecked):
{dump(variegation)}
- Measured pixels = usable and not pattern. Every share below is over measured pixels.

{unit}
## Features (config/plant_state.json {'features_leaf' if leaf else 'features'}; status {fc['status']}, engineering values without a source, not tuned)
{dump(fc)}
- off-colour: dE2000 to the reference above k, for every k in offcolour_k. Nobody picks a k by eye; S3 chooses inside training folds.
- direction rules (a pixel may match several or none; counted among off-colour pixels):
  toward_yellow db >= min_delta and |da| <= yellow_max_abs_da; toward_brown da >= min_delta and dL <= -min_delta;
  toward_pale dL >= min_delta and dC <= -min_delta; toward_dark dL <= dark_max_dL; toward_none = no rule.
- edge band: distance to the {'leaf' if leaf else 'plant-mask'} outline <= edge_band_share x sqrt(area / pi).
- components: 8-connected off-colour pixels, components under component_min_px dropped; areas as a share of the mask area.
- cropq_*: `quality.measure` on the crop (not the whole photo).
- change over time: no plant_id links these photos, so `change_reason` = no_plant_id and nothing is compared.
- check image: display only, k = check_image.k, one colour per pixel by the first matching rule in the order brown, yellow, pale, dark, none.

## Known limits
Uncorrected colour; relative to the same {'leaf' if leaf else 'photo'} only; one device family and place; the yellow rule asks for a
small da although green turning yellow also raises a*; small sample.
"""


def _fmt(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        return repr(round(value, 5))
    return str(value)


def _declare(cfg: dict, key: str, name: str):
    fc, pixels, variegation, sha = _settings(cfg, key)
    answers = plant_mask.read_answers(common.REPO_ROOT / cfg["page"]["mask_human_dir"], "plant_mask")
    counts = {"answers": len(answers), **Counter(a["verdict"] for a in answers.values()), **Counter(a["sample"] for a in answers.values())}
    contract = common.REPO_ROOT / "runs" / cfg["run_id"] / name
    if not contract.exists():
        plant_mask.write_new(contract, contract_text(cfg, fc, pixels, variegation, sha, counts), text=True)
    elif f"params_sha256: {sha}" not in contract.read_text(encoding="utf-8"):
        raise SystemExit(f"{contract} declares other parameters; the declared ones may not change after the fact")
    return fc, pixels, variegation, sha, answers


def _plants(cfg: dict, answers: dict):
    """Every approved (not rejected) plant: (crop_id, answer, crop row with group, proposal, approved mask, sRGB crop)."""
    rows_by_crop = {r["crop_id"]: r for r in plant_mask.eligible(cfg)[0]}
    for crop_id, answer in sorted(answers.items()):
        if answer["verdict"] == "rejected":
            continue
        proposal = plant_mask._json(common.REPO_ROOT / cfg["plant_mask"]["out_dir"] / f"{crop_id}.json")
        with Image.open(common.REPO_ROOT / cfg["sources"]["crops_dir"] / f"{crop_id}.png") as image:
            rgb = np.asarray(image.convert("RGB"))
        yield crop_id, answer, rows_by_crop[crop_id], proposal, plant_mask.resolve(answer, proposal), rgb


def _identity(cfg: dict, crop_id: str, answer: dict, info: dict, sha: str) -> dict:
    return {"crop_id": crop_id, "photo_id": info["photo_id"], "canopy_id": info["canopy_id"], "group": info["group"], "sample": answer["sample"],
            "mask_verdict": answer["verdict"], "mask_source": f"human:{cfg['page']['mask_human_dir']} on {cfg['plant_mask']['proposal_name']}",
            "colour_level": "uncorrected", "params_sha256": sha}


def _quality(rgb: np.ndarray, pixels: dict) -> dict:
    q = quality.measure(rgb, pixels, 16)
    return {**{f"cropq_{k}": q[k] for k in ("brightness_mean", "clipped_low_share", "clipped_high_share", "glare_share", "blur_laplacian_var",
                                            "illuminant_r", "illuminant_g", "illuminant_b")}, "change_reason": "no_plant_id"}


def _save_images(check_dir: Path, crop_id: str, rgb, mask, layers, ci) -> None:
    for suffix, make in (("", lambda: check_image(rgb, mask, layers, ci)),
                         ("_photo", lambda: check_image(rgb, mask, {"tint": np.zeros(mask.shape, np.uint8)}, ci)),
                         ("_pattern", lambda: check_image(rgb, mask, layers, ci, pattern=True) if layers["pattern"].any() else None)):
        target = check_dir / f"{crop_id}{suffix}.jpg"
        if not target.exists():
            image = make()
            if image is not None:
                image.save(target, quality=88)


def _write_csv(target: Path, rows: list[dict], key) -> int:
    """Rows already in the file may not change; new ones are added."""
    columns = list(dict.fromkeys(c for r in rows for c in r))
    table = [{c: _fmt(r.get(c)) for c in columns} for r in rows]
    if target.exists():
        with open(target, encoding="utf-8", newline="") as handle:
            old = {key(r): r for r in csv.DictReader(handle)}
        new = {key(r): r for r in table}
        changed = [k for k, r in old.items() if new.get(k) != r]
        if changed:
            raise SystemExit(f"{target}: {len(changed)} existing rows would change ({changed[:5]})")
    target.parent.mkdir(parents=True, exist_ok=True)
    with open(target, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(table)
    return len(columns)


def features(cfg: dict) -> None:
    """Plant unit (first pass): one reference for the whole plant."""
    fc, pixels, variegation, sha, answers = _declare(cfg, "features", "CONTRACT_S2.md")
    check_dir = common.REPO_ROOT / fc["check_dir"]
    check_dir.mkdir(parents=True, exist_ok=True)
    leaves, out = {}, []
    for crop_id, answer, info, proposal, mask, rgb in _plants(cfg, answers):
        fid = info["photo_id"]
        if fid not in leaves:
            leaves[fid] = {leaf["leaf_id"]: leaf["box"] for leaf in plant_mask._json(common.REPO_ROOT / cfg["sources"]["leaf_masks_dir"] / f"{fid}.json")["leaves"]}
        x0, y0 = proposal["crop"][:2]
        ids = [p["leaf_id"] for p in proposal["parts"] if p["leaf_id"] not in set(answer.get("removed_parts", []))] + [m["leaf_id"] for m in answer.get("merged_parts", [])]
        boxes = [[b[0] - x0, b[1] - y0, b[2] - x0, b[3] - y0] for b in (leaves[fid][i] for i in ids)]
        values, layers = measure(rgb, mask, info["group"], fc, pixels, variegation, boxes)
        out.append({**_identity(cfg, crop_id, answer, info, sha), **values, **_quality(rgb, pixels)})
        _save_images(check_dir, crop_id, rgb, mask, layers, fc["check_image"])
        print(crop_id, values["measured_px"], flush=True)
    n = _write_csv(common.REPO_ROOT / fc["out_csv"], out, lambda r: r["crop_id"])
    print(json.dumps({"tool": "plant_state.features", "rows": len(out), "columns": n, "csv": fc["out_csv"], "params_sha256": sha}))


def plant_leaves(answer: dict, proposal: dict) -> tuple[list[dict], list]:
    """The leaves of an approved plant mask in crop pixels: kept proposal parts, merged leaf masks, each drawn polygon.
    -> ([{"leaf_id", "source", "polygons"}], cut-out polygons)."""
    x0, y0 = proposal["crop"][:2]
    removed = set(answer.get("removed_parts", []))
    out = [{"leaf_id": p["leaf_id"], "source": "own", "polygons": [[[x - x0, y - y0] for x, y in poly] for poly in p["polygons"]]}
           for p in proposal["parts"] if p["leaf_id"] not in removed]
    out += [{"leaf_id": m["leaf_id"], "source": "merged", "polygons": m["polygons"]} for m in answer.get("merged_parts", [])]
    out += [{"leaf_id": f"{answer['crop_id']}_drawn{i:02d}", "source": "drawn", "polygons": [poly]} for i, poly in enumerate(answer.get("added", []), start=1)]
    return out, answer.get("subtracted", [])


def features_leaf(cfg: dict) -> None:
    """Leaf unit: every leaf against its own reference, then put together per plant."""
    fc, pixels, variegation, sha, answers = _declare(cfg, "features_leaf", "CONTRACT_S2_LEAF.md")
    check_dir = common.REPO_ROOT / fc["check_dir"]
    check_dir.mkdir(parents=True, exist_ok=True)
    plants, leaf_table = [], []
    for crop_id, answer, info, proposal, mask, rgb in _plants(cfg, answers):
        leaves, subtracted = plant_leaves(answer, proposal)
        label = leaf_label_map((mask.shape[1], mask.shape[0]), leaves, subtracted)
        if not np.array_equal(label > 0, mask):
            raise SystemExit(f"{crop_id}: the leaves do not add up to the approved mask")
        values, leaf_rows, layers = measure_leaves(rgb, label, leaves, info["group"], fc, pixels, variegation)
        plants.append({**_identity(cfg, crop_id, answer, info, sha), **values, **_quality(rgb, pixels)})
        leaf_table += [{"crop_id": crop_id, "group": info["group"], "params_sha256": sha, **r} for r in leaf_rows]
        _save_images(check_dir, crop_id, rgb, mask, layers, fc["check_image"])
        print(crop_id, values["leaf_measured_n"], values["leaf_n"], values["measured_px"], flush=True)
    n = _write_csv(common.REPO_ROOT / fc["out_csv"], plants, lambda r: r["crop_id"])
    _write_csv(common.REPO_ROOT / fc["out_leaf_csv"], leaf_table, lambda r: (r["crop_id"], r["leaf_id"]))
    print(json.dumps({"tool": "plant_state.features_leaf", "plants": len(plants), "leaves": len(leaf_table), "columns": n, "csv": fc["out_csv"],
                      "leaf_csv": fc["out_leaf_csv"], "params_sha256": sha}))


def wilson(k: int, n: int, z: float = 1.96) -> list[float]:
    """Wilson 95 % interval of a share k / n."""
    if not n:
        return [None, None]
    p, d = k / n, 1 + z * z / n
    half = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(float((p + z * z / (2 * n)) / d - half), 3), round(float((p + z * z / (2 * n)) / d + half), 3)]


def check(cfg: dict) -> None:
    """Random sample only: can the leaf-union proposal stand in for the approved mask, and how common is each state."""
    masks_ = {k: a for k, a in plant_mask.read_answers(common.REPO_ROOT / cfg["page"]["mask_human_dir"], "plant_mask").items() if a["sample"] == "random"}
    states = {k: a for k, a in plant_mask.read_answers(common.REPO_ROOT / cfg["page"]["state_human_dir"], "plant_state").items() if a["sample"] == "random"}
    groups = {r["crop_id"]: r["group"] for r in plant_mask.eligible(cfg)[0]}
    n = len(masks_)
    per = []
    for crop_id, answer in sorted(masks_.items()):
        proposal = plant_mask._json(common.REPO_ROOT / cfg["plant_mask"]["out_dir"] / f"{crop_id}.json")
        base = plant_mask.union_mask(proposal["parts"], proposal["crop"])
        approved = plant_mask.resolve(answer, proposal)
        item = {"crop_id": crop_id, "group": groups[crop_id], "verdict": answer["verdict"], "removed": len(answer.get("removed_parts", [])),
                "merged": len(answer.get("merged_parts", [])), "added": len(answer.get("added", [])), "subtracted": len(answer.get("subtracted", [])), "iou": None}
        if approved is not None:
            item["iou"] = round(float((base & approved).sum() / max(1, (base | approved).sum())), 4)
            item["proposal_px_not_approved_share"] = round(float((base & ~approved).sum() / max(1, base.sum())), 4)
            item["approved_px_not_proposed_share"] = round(float((approved & ~base).sum() / max(1, approved.sum())), 4)
        per.append(item)
    ious = np.array([p["iou"] for p in per if p["iou"] is not None])
    summary = lambda v: {"n": int(len(v)), "median": round(float(np.median(v)), 4), "p10": round(float(np.percentile(v, 10)), 4), "min": round(float(v.min()), 4),
                         "share_iou_ge_0.9": round(float((v >= 0.9).mean()), 3), "share_iou_ge_0.95": round(float((v >= 0.95).mean()), 3)}
    verdicts = Counter(p["verdict"] for p in per)
    doc = {"run_id": cfg["run_id"], "label": f"random sample only, same device family / same place, n = {n}",
           "mask": {"verdict": {v: {"n": verdicts[v], "share": round(verdicts[v] / n, 3), "wilson95": wilson(verdicts[v], n)} for v in ("ok", "edited", "rejected")},
                    "verdict_by_group": {g: dict(Counter(p["verdict"] for p in per if p["group"] == g)) for g in cfg["sample"]["groups"]},
                    "edit_kinds_among_edited": {k: sum(p[k] > 0 for p in per if p["verdict"] == "edited") for k in ("removed", "merged", "added", "subtracted")},
                    "iou_proposal_vs_approved": {"all_not_rejected": summary(ious), "edited_only": summary(np.array([p["iou"] for p in per if p["verdict"] == "edited"])),
                                                 **{g: summary(np.array([p["iou"] for p in per if p["group"] == g and p["iou"] is not None])) for g in cfg["sample"]["groups"]}}},
           "states": {s: {"n": (k := sum(s in a["states"] for a in states.values())), "share": round(k / len(states), 3), "wilson95": wilson(k, len(states)),
                          "by_group": {g: sum(s in a["states"] for c, a in states.items() if groups[c] == g) for g in cfg["sample"]["groups"]}}
                      for s in cfg["page"]["states"]},
           "state_answers": len(states), "canopies": per}
    target = common.REPO_ROOT / "runs" / cfg["run_id"] / "random_sample_check.json"
    if not target.exists():
        plant_mask.write_new(target, doc)
    print(json.dumps({k: doc[k] for k in ("label", "mask", "states")}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    {"features": features, "features_leaf": features_leaf, "check": check}[sys.argv[1]](plant_mask.load())
