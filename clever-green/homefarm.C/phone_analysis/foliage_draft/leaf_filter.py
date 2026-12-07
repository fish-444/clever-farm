"""Sections 3 (after the kernel) and 4: box-limited SAM masks -> clean-up -> automatic label filter.

Phase A, `measure_photo`: every SAM mask of a photo -> its metrics. A mask whose centroid lies outside its
canopy box is dropped (`centre_outside_box`; it belongs to another canopy). Clean-up is THE Step 3 function
`phone_analysis.masks.clean` with `thresholds.leaf_colour.mask` of config/config.json, one instance at a time.
Phase B, `apply_filter`: the declared thresholds -> keep (draft training label) / queue (review queue, ranked by
how close the mask came to passing) / reject; then the canopy-level filter.
Coordinates: original-photo pixels.
"""

import numpy as np

from phone_analysis import masks

QUALITY_TESTS = ("predicted_iou", "stability", "solidity", "photo_border", "crop_edge")


def clean_params(config: dict) -> dict:
    """The clean-up parameters shared with Step 3 (and with human masks later)."""
    return config["thresholds"]["leaf_colour"]["mask"]


def clean_instance(polygons: list, img_size: tuple[int, int], params: dict) -> tuple[np.ndarray, tuple[int, int], dict]:
    """One instance: crop -> opening -> closing -> fill holes (masks.clean). -> (clean crop, offset, info)."""
    raw_area_guess = sum(masks.polygon_area(p) for p in polygons)
    open_px, close_px = masks.kernel_sizes(raw_area_guess, params)
    raw, offset = masks.crop_mask(polygons, img_size, pad=max(open_px, close_px) + 2)
    open_px, close_px = masks.kernel_sizes(float(raw.sum()), params)
    cleaned = masks.clean(raw, open_px, close_px)
    return cleaned, offset, {"raw_area_px": int(raw.sum()), "clean_area_px": int(cleaned.sum()), "open_px": open_px, "close_px": close_px}


def centre_inside(polygons: list, box) -> bool:
    points = np.concatenate([np.asarray(p, np.float64) for p in polygons])
    # area-weighted centroid of the largest polygon (the mask's body)
    largest = max(polygons, key=masks.polygon_area)
    pts = np.asarray(largest, np.float64)
    x, y = pts[:, 0], pts[:, 1]
    cross = x * np.roll(y, -1) - np.roll(x, -1) * y
    a = cross.sum() / 2
    if abs(a) < 1e-9:
        cx, cy = points[:, 0].mean(), points[:, 1].mean()
    else:
        cx = ((x + np.roll(x, -1)) * cross).sum() / (6 * a)
        cy = ((y + np.roll(y, -1)) * cross).sum() / (6 * a)
    return bool(box[0] <= cx <= box[2] and box[1] <= cy <= box[3])


def touches_crop_edge(polygons: list, crop_box, at_photo_edge: dict, tol: float) -> bool:
    """True when the mask reaches an edge of its SAM crop that is not also the photo edge (a cut leaf)."""
    pts = np.concatenate([np.asarray(p, np.float64) for p in polygons])
    left, top, right, bottom = crop_box
    return bool((not at_photo_edge["left"] and pts[:, 0].min() <= left + tol)
                or (not at_photo_edge["top"] and pts[:, 1].min() <= top + tol)
                or (not at_photo_edge["right"] and pts[:, 0].max() >= right - tol)
                or (not at_photo_edge["bottom"] and pts[:, 1].max() >= bottom - tol))


def measure_photo(sam_doc: dict, img_size: tuple[int, int], scale: float, params: dict, sam_cfg: dict) -> list[dict]:
    """Every mask of one photo -> a candidate row with metrics (and its clean polygons when it is not dropped)."""
    rows = []
    tol = 2.0 / scale  # two work-image pixels in original pixels
    for canopy in sam_doc["canopies"]:
        box = canopy["box"]
        box_area = max(1.0, (box[2] - box[0]) * (box[3] - box[1]))
        for index, item in enumerate(canopy["masks"]):
            row = {"mask_id": f"{canopy['canopy_id']}_m{index:03d}", "canopy_id": canopy["canopy_id"],
                   "predicted_iou": item["predicted_iou"], "stability": item["stability_score"]}
            polygons = item["polygons"]
            if not centre_inside(polygons, box):
                rows.append({**row, "stage": "dropped", "drop_reason": "centre_outside_box"})
                continue
            raw_area = sum(masks.polygon_area(p) for p in polygons)
            if raw_area > box_area:  # a mask larger than its whole canopy box cannot be one leaf; not cleaned (cost)
                rows.append({**row, "stage": "measured", "raw_area_px": int(raw_area), "clean_area_px": None,
                             "box_share": raw_area / box_area, "solidity": None, "photo_border": None, "crop_edge": None,
                             "larger_than_box": True, "polygons_raw": polygons})
                continue
            cleaned, offset, info = clean_instance(polygons, img_size, params)
            clean_polys = masks.mask_to_polygons(cleaned, sam_cfg["polygon_tolerance_px"], sam_cfg["min_part_share"], offset)
            shape = masks.shape(cleaned)
            rows.append({**row, "stage": "measured", **info, "box_share": info["clean_area_px"] / box_area,
                         "solidity": shape["solidity"], "parts": shape["parts"],
                         "photo_border": masks.touches_border(cleaned, offset, img_size),
                         "crop_edge": touches_crop_edge(polygons, canopy["crop_box"], canopy["crop_at_photo_edge"], tol),
                         "larger_than_box": False, "polygons_raw": polygons, "polygons": clean_polys})
    return rows


def _shortfalls(row: dict, thr: dict) -> dict:
    """Per failed test: how far the value is from passing (0 = passes), relative to the threshold."""
    out = {}
    if row["predicted_iou"] < thr["min_predicted_iou"]:
        out["predicted_iou"] = (thr["min_predicted_iou"] - row["predicted_iou"]) / thr["min_predicted_iou"]
    if row["stability"] < thr["min_stability"]:
        out["stability"] = (thr["min_stability"] - row["stability"]) / thr["min_stability"]
    share = row["box_share"]
    if row.get("larger_than_box") or share > thr["max_box_share"]:
        out["area_large"] = (share - thr["max_box_share"]) / thr["max_box_share"]
    elif share < thr["min_box_share"]:
        out["area_small"] = (thr["min_box_share"] - share) / thr["min_box_share"]
    solidity = row.get("solidity")
    if not row.get("larger_than_box") and (solidity is None or solidity < thr["min_solidity"]):
        out["solidity"] = 1.0 if solidity is None else (thr["min_solidity"] - solidity) / thr["min_solidity"]
    if thr["drop_border_touching"] and row.get("photo_border"):
        out["photo_border"] = 1.0
    if thr["drop_crop_edge_touching"] and row.get("crop_edge"):
        out["crop_edge"] = 1.0
    return out


def _raster(polygons: list, scale: float, size: tuple[int, int]) -> tuple[np.ndarray, tuple[int, int]]:
    scaled = [[[x * scale, y * scale] for x, y in p] for p in polygons]
    return masks.crop_mask(scaled, size, pad=1)


def _overlap(a, b) -> int:
    (ma, (ax, ay)), (mb, (bx, by)) = a, b
    x1, y1 = max(ax, bx), max(ay, by)
    x2, y2 = min(ax + ma.shape[1], bx + mb.shape[1]), min(ay + ma.shape[0], by + mb.shape[0])
    if x2 <= x1 or y2 <= y1:
        return 0
    return int((ma[y1 - ay:y2 - ay, x1 - ax:x2 - ax] & mb[y1 - by:y2 - by, x1 - bx:x2 - bx]).sum())


def apply_filter(rows: list[dict], thr: dict, scale: float, work_size: tuple[int, int]) -> list[dict]:
    """Phase B on one photo's measured rows: sets `verdict` (keep | queue | reject_area | dropped), `reasons`
    and `closeness` (sum of shortfalls; smaller = closer to passing)."""
    passing = []
    for row in rows:
        if row["stage"] == "dropped":
            row["verdict"], row["reasons"], row["closeness"] = "dropped", [row["drop_reason"]], None
            continue
        short = _shortfalls(row, thr)
        row["reasons"] = sorted(short)
        row["closeness"] = round(float(sum(short.values())), 4)
        row["leaf_sized"] = not ({"area_large", "area_small"} & set(short))
        if short:
            row["verdict"] = "queue" if row["leaf_sized"] else "reject_area"
        else:
            passing.append(row)
    # overlap at photo level: taken in order of predicted_iou x stability
    passing.sort(key=lambda r: -(r["predicted_iou"] * r["stability"]))
    kept = []
    for row in passing:
        raster = _raster(row["polygons"], scale, work_size)
        own = max(1, int(raster[0].sum()))
        worst = max((_overlap(raster, other) / own for _, other in kept), default=0.0)
        row["overlap_share"] = round(worst, 4)
        if worst > thr["max_overlap_share"]:
            row["verdict"], row["reasons"] = "queue", ["overlaps_kept_mask"]
            row["closeness"] = round((worst - thr["max_overlap_share"]) / max(thr["max_overlap_share"], 1e-6), 4)
        else:
            row["verdict"] = "keep"
            kept.append((row, raster))
    return rows


def canopy_verdicts(rows: list[dict], canopy_ids: list[str], thr: dict) -> dict:
    """Canopy level: among leaf-sized masks, the share rejected by the quality tests (overlap not counted).
    -> {canopy_id: {"kept", "leaf_sized", "quality_rejected", "rejected_share", "train": bool, "reason"}}."""
    out = {}
    for canopy_id in canopy_ids:
        mine = [r for r in rows if r["canopy_id"] == canopy_id and r.get("leaf_sized")]
        kept = sum(r["verdict"] == "keep" for r in mine)
        failed = sum(any(t in r["reasons"] for t in QUALITY_TESTS) for r in mine)
        share = failed / len(mine) if mine else None
        reason = None
        if kept < thr["canopy_min_kept"]:
            reason = "no_kept_leaf"
        elif share is not None and share > thr["canopy_max_rejected_share"]:
            reason = "mostly_rejected"
        out[canopy_id] = {"kept": kept, "leaf_sized": len(mine), "quality_rejected": failed,
                          "rejected_share": None if share is None else round(share, 4), "train": reason is None, "reason": reason}
    return out
