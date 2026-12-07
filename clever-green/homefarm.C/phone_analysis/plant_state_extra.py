"""Phase S2 extras on the leaf unit: colour values without the variegation split, and shape values of the mask.

  python -m phone_analysis.plant_state_extra   # CONTRACT_S2_EXTRA.md, then plant_state_extra.csv + plant_state_leaves_extra.csv

Declared in config/plant_state.json `features_extra` before anything is computed; no value was tuned. It computes values
only, no verdict. The same leaves (`plant_state.plant_leaves` + `leaf_label_map`) and the same usable-pixel rule as the
leaf unit; the variegation split is NOT applied (that is the point). The existing CSVs are not touched.
"""

import json
import sys
from collections import Counter

import cv2
import numpy as np

from phone_analysis import colour, common, plant_mask
from phone_analysis import plant_state as ps


def pixel_matrix(px: np.ndarray, fc: dict) -> np.ndarray:
    """px: N x 3 uint8 sRGB -> N x len(colour_columns) float, in the order of fc['colour_columns']."""
    f = px.astype(np.float64)
    red, green, blue = f[:, 0], f[:, 1], f[:, 2]
    total = red + green + blue
    total = np.where(total > 0, total, np.nan)
    r, g, b = red / total, green / total, blue / total
    denominator = (green + red - blue) / 255.0
    vari = np.where(np.abs(denominator) >= fc["vari_min_denominator"], (green - red) / np.where(denominator == 0, np.nan, denominator * 255.0), np.nan)
    hsv = cv2.cvtColor(px.reshape(-1, 1, 3), cv2.COLOR_RGB2HSV).reshape(-1, 3).astype(np.float64)
    lab = ps._lab(px).astype(np.float64)
    columns = {"R": red, "G": green, "B": blue, "r": r, "g": g, "b": b, "exg": 2 * g - r - b, "gli": (2 * green - red - blue) / (2 * green + red + blue),
               "vari": vari, "hue_deg": hsv[:, 0] * 2, "sat": hsv[:, 1] / 255.0, "val": hsv[:, 2] / 255.0,
               "L": lab[:, 0], "a": lab[:, 1], "b_lab": lab[:, 2], "chroma": np.hypot(lab[:, 1], lab[:, 2])}
    return np.stack([columns[c] for c in fc["colour_columns"]], axis=1)


def shape_values(sub: np.ndarray, fc: dict) -> dict:
    """sub: bool mask of one leaf's own pixels (cropped with a margin; margins counted as not touching)."""
    area = int(sub.sum())
    contours = cv2.findContours(sub.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0]
    out = {"shape_area_px": area, "shape_measured": area >= fc["min_px"]}
    if not contours or area < fc["min_px"]:
        return out
    biggest = max(contours, key=cv2.contourArea)
    points = np.concatenate(contours)
    hull = cv2.contourArea(cv2.convexHull(points))
    perimeter = cv2.arcLength(biggest, True)
    (_, _), (w, h), _ = cv2.minAreaRect(points)
    out.update(solidity=area / hull if hull else None, circularity=4 * np.pi * area / perimeter ** 2 if perimeter else None,
               aspect=max(w, h) / min(w, h) if min(w, h) > 0 else None,
               fragments=int(sum(cv2.contourArea(c) >= fc["fragment_min_px"] for c in contours)))
    return out


def measure(rgb: np.ndarray, label: np.ndarray, leaves: list[dict], group: str, fc: dict, pixels: dict) -> tuple[dict, list[dict]]:
    height, width = label.shape
    names = fc["colour_columns"]
    column = {n: i for i, n in enumerate(names)}
    leaf_rows, blocks = [], []
    for i, meta in enumerate(leaves, start=1):
        ys, xs = np.nonzero(label == i)
        row = {"leaf_id": meta["leaf_id"], "leaf_source": meta["source"], "colour_measured": False}
        leaf_rows.append(row)
        if len(ys) == 0:
            row.update(shape_area_px=0, shape_measured=False)
            continue
        y0, y1, x0, x1 = max(0, ys.min() - 2), min(height, ys.max() + 3), max(0, xs.min() - 2), min(width, xs.max() + 3)
        sub = label[y0:y1, x0:x1] == i
        row.update(shape_values(sub, fc), touches_crop_border=bool(ys.min() == 0 or xs.min() == 0 or ys.max() == height - 1 or xs.max() == width - 1))
        keep, _ = colour.usable_pixels(rgb[y0:y1, x0:x1], sub, pixels, glare=group != "variegated")
        px = rgb[y0:y1, x0:x1][keep]
        row["usable_px"] = int(len(px))
        if len(px) < fc["min_px"]:
            continue
        matrix = pixel_matrix(px, fc)
        blocks.append(matrix)
        row["colour_measured"] = True
        for n, v in zip(names, np.nanmedian(matrix, axis=0)):
            row[f"med_{n}"] = float(v)
        for n in fc["std_columns"]:
            row[f"std_{n}"] = float(np.nanstd(matrix[:, column[n]]))
    colour_rows = [r for r in leaf_rows if r["colour_measured"]]
    shape_rows = [r for r in leaf_rows if r["shape_measured"]]
    plant = {"leaf_n": len(leaves), "leaf_colour_measured_n": len(colour_rows), "leaf_shape_measured_n": len(shape_rows),
             "leaf_border_n": sum(bool(r.get("touches_crop_border")) for r in leaf_rows), "plant_area_px": int((label > 0).sum())}
    if blocks:
        pooled = np.vstack(blocks)
        plant["usable_px"] = int(len(pooled))
        for n, v in zip(names, np.nanmedian(pooled, axis=0)):
            plant[f"med_{n}"] = float(v)
        for n in fc["std_columns"]:
            plant[f"std_{n}"] = float(np.nanstd(pooled[:, column[n]]))
        for n in fc["spread_columns"]:
            medians = [r[f"med_{n}"] for r in colour_rows]
            plant[f"spread_{n}"] = float(max(medians) - min(medians))
    if shape_rows:
        areas = np.array([r["shape_area_px"] for r in shape_rows], float)
        plant.update(area_largest_share=float(areas.max() / areas.sum()), area_ratio_min_max=float(areas.min() / areas.max()))
        for n in ("solidity", "circularity", "aspect"):
            values = [r[n] for r in shape_rows if r.get(n) is not None]
            if values:
                plant[f"{n}_med"] = float(np.median(values))
        plant["solidity_min"] = float(min(r["solidity"] for r in shape_rows if r.get("solidity") is not None))
        plant["aspect_max"] = float(max(r["aspect"] for r in shape_rows if r.get("aspect") is not None))
        plant["fragments_max"] = int(max(r["fragments"] for r in shape_rows))
        points = np.argwhere(label > 0)[:, ::-1].astype(np.int32)
        plant["plant_solidity"] = float((label > 0).sum() / cv2.contourArea(cv2.convexHull(points)))
    return plant, leaf_rows


def contract_text(cfg: dict, fc: dict, pixels: dict, sha: str) -> str:
    dump = json.dumps({k: v for k, v in fc.items() if not k.startswith("_")}, ensure_ascii=False, indent=1)
    return f"""# CONTRACT S2 extra values (leaf unit) — {cfg['run_id']}

Written before any value of this contract was computed. Owner request 2026-11-27: list what can be scored from the leaf
masks (brightness, RGB, ...); first step = the values that do not go through the variegation split. Decision C37 addendum.
params_sha256: {sha}

## What is measured
- Leaves, masks, usable pixels: exactly as CONTRACT_S2_LEAF.md (kept parts + merged + drawn; overlap to the smaller leaf;
  usable-pixel rule of config/config.json thresholds.leaf_colour.pixels, glare rule off for the variegated group).
- NOT applied: the variegation split. Every usable pixel of a leaf counts, so these values do not depend on the assumed split.
- Colour values per leaf: the median (and the standard deviation for std_columns) over the leaf's usable pixels. Plant row:
  the pooled usable pixels of its colour-measured leaves, plus spread_* = max - min of the leaf medians.
- Shape values per leaf from the mask pixels the leaf owns; plant row: area_largest_share, area_ratio_min_max,
  median / min / max of solidity, circularity, aspect, fragments_max, plant_solidity (mask / convex hull of the whole mask).
- Definitions, thresholds and caveats are in the config block below (`_note`). Nothing here is a score or a verdict; no
  weighting of values into one number is done, because 3 colour-state plants cannot check a weighting.

## Pixels (unchanged)
{json.dumps({k: v for k, v in pixels.items() if not k.startswith('_')}, ensure_ascii=False, indent=1)}

## Config (config/plant_state.json features_extra, status {fc['status']}, engineering values without a source)
{dump}

## Known limits
Uncorrected colour (R, G, B, V, L* depend on the light of each photo; chromatic coordinates r, g, b, ExG, GLI, VARI cancel
brightness only, not the colour of the light); no pattern removed, so a variegated leaf mixes its green and pale parts in one
median; shapes of leaves hidden by another leaf or cut by the crop border are cut (flagged: touches_crop_border, leaf_border_n);
px units of area do not compare between photos of different distance; one device family and place; small sample.
"""


def run(cfg: dict) -> None:
    fc = cfg["features_extra"]
    _, pixels, _, _ = ps._settings(cfg, "features_leaf")
    sha = ps.params_sha256(fc, pixels, {})
    answers = plant_mask.read_answers(common.REPO_ROOT / cfg["page"]["mask_human_dir"], "plant_mask")
    contract = common.REPO_ROOT / "runs" / cfg["run_id"] / "CONTRACT_S2_EXTRA.md"
    if not contract.exists():
        plant_mask.write_new(contract, contract_text(cfg, fc, pixels, sha), text=True)
    elif f"params_sha256: {sha}" not in contract.read_text(encoding="utf-8"):
        raise SystemExit(f"{contract} declares other parameters; the declared ones may not change after the fact")
    plants, leaf_table = [], []
    for crop_id, answer, info, proposal, mask, rgb in ps._plants(cfg, answers):
        leaves, subtracted = ps.plant_leaves(answer, proposal)
        label = ps.leaf_label_map((mask.shape[1], mask.shape[0]), leaves, subtracted)
        if not np.array_equal(label > 0, mask):
            raise SystemExit(f"{crop_id}: the leaves do not add up to the approved mask")
        plant, leaf_rows = measure(rgb, label, leaves, info["group"], fc, pixels)
        plants.append({"crop_id": crop_id, "group": info["group"], "params_sha256": sha, **plant})
        leaf_table += [{"crop_id": crop_id, "group": info["group"], "params_sha256": sha, **r} for r in leaf_rows]
        print(crop_id, plant["leaf_colour_measured_n"], plant["leaf_n"], flush=True)
    n = ps._write_csv(common.REPO_ROOT / fc["out_csv"], plants, lambda r: r["crop_id"])
    ps._write_csv(common.REPO_ROOT / fc["out_leaf_csv"], leaf_table, lambda r: (r["crop_id"], r["leaf_id"]))
    print(json.dumps({"tool": "plant_state_extra", "plants": len(plants), "leaves": len(leaf_table), "columns": n, "csv": fc["out_csv"], "params_sha256": sha}))


if __name__ == "__main__":
    run(plant_mask.load())
