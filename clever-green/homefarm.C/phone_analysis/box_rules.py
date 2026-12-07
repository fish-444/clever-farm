"""Rules applied to detector boxes after NMS (decision C45, owner 2026-12-04: "추천으로").

drop_weak_duplicates: the detector's NMS removes a box only when IoU >= 0.7, so one leaf can come out as two boxes
(IMG_7222: a shoot as 0.59 + 0.26 at IoU 0.69). Here the weaker box of a pair is dropped when the pair overlaps by
IoU >= iou_ge AND the weaker box's confidence < weak_conf_lt.
Values 0.5 / 0.4 from runs/261204_leaf_overlap_depth/thresholds_survey.json: on the 175 human-labelled images
(held-out v1r predictions, conf 0.25) this fixed the leaf count in 74 pairs and broke it in 7 (two real leaves).
Pure python; boxes are dicts with x1, y1, x2, y2, conf (the app's format).
"""

DUP_IOU_GE = 0.5
DUP_WEAK_CONF_LT = 0.4
DUP_RULE = "drop the weaker box when IoU >= 0.5 and its confidence < 0.4 (C45)"


def iou(a: dict, b: dict) -> float:
    w = min(a["x2"], b["x2"]) - max(a["x1"], b["x1"])
    h = min(a["y2"], b["y2"]) - max(a["y1"], b["y1"])
    if w <= 0 or h <= 0:
        return 0.0
    inter = w * h
    union = (a["x2"] - a["x1"]) * (a["y2"] - a["y1"]) + (b["x2"] - b["x1"]) * (b["y2"] - b["y1"]) - inter
    return inter / union if union > 0 else 0.0


def drop_weak_duplicates(boxes: list, iou_ge: float = DUP_IOU_GE, weak_conf_lt: float = DUP_WEAK_CONF_LT) -> tuple[list, list]:
    """-> (kept boxes in the input order, dropped boxes each with `dropped_for` = {index of the kept box, iou}).
    Strongest first: a box is dropped when a kept, stronger box overlaps it by iou_ge or more and its own confidence
    is below weak_conf_lt."""
    order = sorted(range(len(boxes)), key=lambda i: (-float(boxes[i].get("conf") or 0), i))
    kept_idx, dropped = [], []
    for i in order:
        b = boxes[i]
        hit = None
        if float(b.get("conf") or 0) < weak_conf_lt:
            for k in kept_idx:
                v = iou(boxes[k], b)
                if v >= iou_ge:
                    hit = (k, v)
                    break
        if hit is None:
            kept_idx.append(i)
        else:
            dropped.append(dict(b, dropped_for={"kept_index": hit[0], "iou": round(hit[1], 3), "rule": DUP_RULE}))
    kept_set = set(kept_idx)
    return [b for i, b in enumerate(boxes) if i in kept_set], dropped
