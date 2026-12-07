"""Section 1 (prompt rev 4): canopy box proposals.

Step 1 boxes (`human_roboflow_v14` / `our_canopy_model`) or, where there are none, the fallback (`zero_shot`);
then the located Roboflow outlines (`located_roboflow`, step 2); then the clean-up (step 4).
Boxes are [x1, y1, x2, y2] in original-photo pixels (EXIF orientation applied). Written only under
data/labels/foliage_canopy_boxes/auto/<run_id>/ (never human/).
"""

import json

from phone_analysis import common
from phone_analysis.foliage_draft import run

PRIORITY = {"human_roboflow_v14": 0, "our_canopy_model": 1, "located_roboflow": 2, "zero_shot": 3}


def area(box) -> float:
    return max(0.0, box[2] - box[0]) * max(0.0, box[3] - box[1])


def intersection(a, b) -> float:
    return area([max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])])


def iou(a, b) -> float:
    inter = intersection(a, b)
    union = area(a) + area(b) - inter
    return inter / union if union > 0 else 0.0


def inside_share(a, b) -> float:
    """Share of box a that lies inside box b."""
    return intersection(a, b) / area(a) if area(a) > 0 else 0.0


def _entry(box, source: str, score, **extra) -> dict:
    return {"box": [round(float(v), 1) for v in box], "box_source": source, "score": None if score is None else round(float(score), 4), **extra}


def clean(boxes: list[dict], img_size: tuple[int, int], merge_cfg: dict) -> tuple[list[dict], list[dict]]:
    """Step 4: size limits, duplicates above nms_iou (priority, then score), nested zero-shot boxes."""
    image_area = float(img_size[0] * img_size[1])
    kept, dropped = [], []
    for entry in sorted(boxes, key=lambda b: (PRIORITY[b["box_source"]], -(b["score"] or 0.0))):
        share = area(entry["box"]) / image_area
        reason = None
        if share > merge_cfg["max_image_share"]:
            reason = f"covers_most_of_image:{share:.3f}"
        elif share < merge_cfg["min_image_share"]:
            reason = f"tiny:{share:.4f}"
        elif any(iou(entry["box"], other["box"]) > merge_cfg["nms_iou"] for other in kept):
            reason = "duplicate"
        (dropped.append({**entry, "drop_reason": reason}) if reason else kept.append(entry))
    # a zero-shot box mostly inside a larger zero-shot box is the same plant (or one of its leaves)
    out = []
    for entry in sorted(kept, key=lambda b: -area(b["box"])):
        if entry["box_source"] == "zero_shot" and any(
                big["box_source"] == "zero_shot" and inside_share(entry["box"], big["box"]) >= merge_cfg["nested_in_drop"] for big in out):
            dropped.append({**entry, "drop_reason": "nested_in_larger_box"})
        else:
            out.append(entry)
    out.sort(key=lambda b: (PRIORITY[b["box_source"]], -(b["score"] or 0.0)))
    return out, dropped


def merge(step1: list[dict], fallback: list[dict], located: list[dict], img_size: tuple[int, int], cfg: dict) -> dict:
    """One photo. step1 / fallback: [{"box", "score", "box_source", ...}]; located: canopy_boxes.json entries.
    The fallback is used only when step 1 has no box for the photo.
    -> {"canopies", "dropped", "review_located_mismatch", "fallback_used"}."""
    merge_cfg = cfg["canopy"]["merge"]
    primary = step1 if step1 else fallback
    primary_kept, dropped = clean(primary, img_size, merge_cfg)
    review = False
    extra = []
    for item in located:
        entry = _entry(item["box"], "located_roboflow", item["match_score"], crop_file=item.get("crop_file"))
        if item["match_score"] < cfg["canopy"]["located"]["min_match_score"]:
            dropped.append({**entry, "drop_reason": "match_score_below_min"})
            continue
        best = max((iou(entry["box"], b["box"]) for b in primary_kept), default=0.0)
        entry["best_iou_with_step1"] = round(best, 4)
        nested = max((inside_share(entry["box"], b["box"]) for b in primary_kept), default=0.0)
        entry["inside_step1_share"] = round(nested, 4)
        if primary_kept and best >= merge_cfg["located_keep_both_below_iou"]:
            dropped.append({**entry, "drop_reason": "same_canopy_as_step1_box"})
        else:
            if primary_kept:
                review = True
            extra.append(entry)
    extra_kept, extra_dropped = clean(extra, img_size, merge_cfg)
    # a located box must not remove a step-1 box: clean the located ones among themselves only.
    # Both are kept as proposals (prompt 1.2); a located box lying >= nested_in_drop inside a step-1 box is the same plant
    # and stays review_only (no SAM, no training label), so that no canopy label is nested in another.
    review_only = [e for e in extra_kept if e["inside_step1_share"] >= merge_cfg["nested_in_drop"]]
    active = [e for e in extra_kept if e["inside_step1_share"] < merge_cfg["nested_in_drop"]]
    return {"canopies": primary_kept + active, "review_only": review_only, "dropped": dropped + extra_dropped,
            "review_located_mismatch": review, "fallback_used": not step1 and bool(fallback)}


def build(cfg: dict, photos: list[dict], step1: dict, fallback: dict) -> dict:
    """All photos -> {file_id: {...merge result, "stem", "img_size"}}; canopy ids <file_id>_cNN."""
    located_all = json.loads((common.REPO_ROOT / "data" / "roboflow" / "canopy_boxes.json").read_text(encoding="utf-8"))["photos"]
    out = {}
    for photo in photos:
        merged = merge(step1.get(photo["file_id"], []), fallback.get(photo["file_id"], []), located_all.get(photo["key"], []),
                       tuple(photo["orig_size"]), cfg)
        for index, canopy in enumerate(merged["canopies"], start=1):
            canopy["canopy_id"] = f"{photo['file_id']}_c{index:02d}"
            canopy["label_source"] = run.LABEL_SOURCE
        out[photo["file_id"]] = {"stem": photo["stem"], "img_size": photo["orig_size"], **merged}
    return out


def zero_shot_entries(detections: dict) -> dict:
    """detect_kernel output {file_id: [{"box", "score", "phrase"}]} -> merge() inputs."""
    return {fid: [_entry(d["box"], "zero_shot", d["score"], phrase=d.get("phrase")) for d in items] for fid, items in detections.items()}
