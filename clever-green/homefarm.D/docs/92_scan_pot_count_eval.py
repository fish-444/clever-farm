"""Part A of the "pots in this photo" prompt (2026-12-09): does a typed count help the shelf scan? Offline only.

Photos: the 123 shelf-proxy photos inside canopy v14 training (homefarm.C runs/261204_shelf_register/s0_photos.csv,
set == v1_train and shelf_proxy == 1). "Human count" = the owner's v14 canopy boxes in that photo (COCO export
data/roboflow/find_old_leaf_v14_coco). These are plant (canopy) boxes, not pots: v14 has one pot box in total.

Detector: canopy v14, the fold model that did NOT train on the photo (same recipe as the app's final last.pt),
imgsz 1024, ultralytics default NMS. One run at conf DETECT_FLOOR is cached; every floor is a filter of it
(NMS keeps the higher score, so filtering equals running at that conf). The app runs the final model at 0.25: the
final model is also run once as an in-sample reference row (it trained on these photos, so it looks better).

Uses (typed = human count, then human ± 1):
  U1 flag only : nothing changes; flag when found != typed.
  U2 trim      : found > typed -> the lowest-score extras become "check" (the count if the user accepts = typed).
  U3 fill      : found < typed -> add the best boxes under SCAN_FLOOR down to FILL_FLOOR until typed is reached.
  U2+U3        : both.

Run (homefarm.D, analysis venv):  python docs/92_scan_pot_count_eval.py
Reads homefarm.C read-only. Writes the cache to WORK and docs/92_scan_pot_count_eval_photos.csv + _summary.json.
"""

from __future__ import annotations

import csv
import json
import statistics
import sys
from pathlib import Path

D = Path(__file__).resolve().parents[1]
C = D.parent / "homefarm.C"
WORK = Path("C:/homefarm_data/homefarm_d_work/pot_count_261209")
COCO = C / "data/roboflow/find_old_leaf_v14_coco"
MODELS = C / "models/canopy_detector_v14/v0.1_human_v14"

SCAN_FLOOR = 0.25          # the app's canopy confidence today (clever_green_models/manifest.json)
FILL_FLOORS = (0.15, 0.10, 0.05)  # placeholder FILL_FLOOR: how far U3 may go down. Not chosen.
DETECT_FLOOR = 0.01
IMGSZ = 1024
HIT_IOU = 0.5


# ---------------------------------------------------------------- boxes

def iou(a, b):
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def inside(a, b):
    """Share of box a that lies inside box b."""
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    area = (a[2] - a[0]) * (a[3] - a[1])
    return ix * iy / area if area > 0 else 0.0


def match(human, preds):
    """One-to-one hits (IoU >= HIT_IOU), greedy by IoU. Returns {pred index: human index}."""
    pairs = sorted(((iou(h, p), hi, pi) for hi, h in enumerate(human) for pi, p in enumerate(preds)), reverse=True)
    used_h, out = set(), {}
    for v, hi, pi in pairs:
        if v < HIT_IOU:
            break
        if hi not in used_h and pi not in out:
            used_h.add(hi)
            out[pi] = hi
    return out


def kinds(human, preds):
    """Per photo: hit / merged / split / false boxes and missed plants.

    merged = a box holding at least half of two or more human boxes; split = a human box with two or more boxes
    mostly (>= half) inside it (both: only when not already a hit); false = a box that is none of these and not a hit; missed = a human box that is not
    hit, not inside a merged box and not split."""
    hits = match(human, preds)
    hit_h = set(hits.values())
    # only boxes / plants that are not already a one-to-one hit: 37 photos label a clump AND plants inside it
    merged = {pi for pi, p in enumerate(preds) if pi not in hits and sum(inside(h, p) >= 0.5 for h in human) >= 2}
    split_h = {hi for hi, h in enumerate(human) if hi not in hit_h and sum(inside(p, h) >= 0.5 for p in preds) >= 2}
    split_p = {pi for pi, p in enumerate(preds) for hi in split_h if inside(p, human[hi]) >= 0.5}
    in_merged = {hi for hi, h in enumerate(human) for pi in merged if inside(h, preds[pi]) >= 0.5}
    false = {pi for pi in range(len(preds)) if pi not in hits and pi not in merged and pi not in split_p}
    missed = {hi for hi in range(len(human)) if hi not in hit_h and hi not in in_merged and hi not in split_h}
    return {"hit": len(hits), "merged": len(merged), "split": len(split_h), "false": len(false), "missed": len(missed),
            "hit_idx": set(hits)}


# ---------------------------------------------------------------- uses

def apply_use(dets, typed, use, fill_floor):
    """(kept boxes, review boxes): kept = what the scan shows as sure; review = "확인 필요" boxes it adds or demotes.

    The count "if the user accepts the suggestion" is len(kept) for U2 (trimmed boxes dropped) and
    len(kept) + len(review) for U3 (added boxes kept)."""
    base = sorted([d for d in dets if d["conf"] >= SCAN_FLOOR], key=lambda d: -d["conf"])
    if use in ("U2", "U2+U3") and len(base) > typed:
        return base[:typed], base[typed:]
    if use in ("U3", "U2+U3") and len(base) < typed:
        extra = sorted([d for d in dets if fill_floor <= d["conf"] < SCAN_FLOOR], key=lambda d: -d["conf"])
        return base, extra[:typed - len(base)]
    return base, []


def score_photo(human, dets, typed, use, fill_floor):
    kept, review = apply_use(dets, typed, use, fill_floor)
    trim = use in ("U2", "U2+U3") and len(kept) == typed and review
    final = kept if trim else kept + review   # boxes left if the user accepts every suggestion
    k = kinds(human, [d["box"] for d in final])
    # which review boxes were right to raise: a trimmed box should not be a hit, an added box should be one
    allk = kinds(human, [d["box"] for d in kept + review])
    review_hits = sum(1 for i in range(len(kept), len(kept) + len(review)) if i in allk["hit_idx"])
    return {"count": len(final), "review": len(review), "review_hits": review_hits, "trim": bool(trim), **{x: k[x] for x in
            ("hit", "merged", "split", "false", "missed")}}


# ---------------------------------------------------------------- data

def load_photos():
    rows = [r for r in csv.DictReader(open(C / "runs/261204_shelf_register/s0_photos.csv", encoding="utf-8-sig"))
            if r["set"] == "v1_train" and r["shelf_proxy"] == "1"]
    m = json.load(open(C / "runs/261123_foliage_leafseg_auto_draft/canopy_v14_match.json", encoding="utf-8"))
    by_key = {"rf_" + x["name"].split("_", 1)[1]: x for x in m["matches"]}
    fold_of = {n: f["fold"] for f in m["folds"] for n in f["val"]}
    coco = {}
    for split in ("train", "valid", "test"):
        d = json.load(open(COCO / split / "_annotations.coco.json", encoding="utf-8"))
        cat = {c["id"]: c["name"] for c in d["categories"]}
        ims = {i["id"]: i for i in d["images"]}
        for i in d["images"]:
            coco[f"{split}/{i['file_name']}"] = []
        for a in d["annotations"]:
            if cat[a["category_id"]] == "canopy":
                x, y, w, h = a["bbox"]
                if w > 1 and h > 1:  # the one degenerate box (canopy_v14_match: canopy_degenerate 1)
                    coco[f"{split}/{ims[a['image_id']]['file_name']}"].append([x, y, x + w, y + h])
    out = []
    for r in rows:
        x = by_key[r["key"]]
        out.append({"key": r["key"], "name": x["name"], "file": x["roboflow_file"], "fold": fold_of[x["name"]],
                    "view": r["view_by_claude"], "human": coco[x["roboflow_file"]]})
    return out


def detect(photos):
    cache = WORK / "detections.json"
    if cache.exists():
        return json.loads(cache.read_text(encoding="utf-8"))
    from ultralytics import YOLO
    models = {f"fold_{f}": YOLO(str(MODELS / f"fold_{f}" / "last.pt")) for f in range(1, 6)}
    models["final"] = YOLO(str(MODELS / "final" / "last.pt"))
    out = {}
    for n, p in enumerate(photos, 1):
        img = str(COCO / p["file"])
        out[p["key"]] = {}
        for which, model in (("heldout", models[f"fold_{p['fold']}"]), ("final", models["final"])):
            r = model.predict(img, conf=DETECT_FLOOR, imgsz=IMGSZ, device="cpu", verbose=False)[0]
            out[p["key"]][which] = [{"box": [round(float(v), 1) for v in b.xyxy[0]], "conf": round(float(b.conf[0]), 4)}
                                    for b in r.boxes]
        print(f"{n}/{len(photos)}", flush=True)
    cache.write_text(json.dumps(out), encoding="utf-8")
    return out


# ---------------------------------------------------------------- report

def summarize(per):
    diffs = [r["count"] - r["typed_true"] for r in per]
    return {"photos": len(per), "exact": sum(d == 0 for d in diffs), "exact_rate": round(sum(d == 0 for d in diffs) / len(per), 3),
            "mae": round(statistics.mean(abs(d) for d in diffs), 3), "over": sum(d > 0 for d in diffs),
            "under": sum(d < 0 for d in diffs), "flagged": sum(r["flag"] for r in per),
            "boxes": sum(r["count"] for r in per), "hit": sum(r["hit"] for r in per), "merged": sum(r["merged"] for r in per),
            "split": sum(r["split"] for r in per), "false": sum(r["false"] for r in per), "missed": sum(r["missed"] for r in per),
            "review": sum(r["review"] for r in per), "review_right": sum((r["review"] - r["review_hits"]) if r["trim"] else r["review_hits"] for r in per)}


def self_check():
    h = [[0, 0, 10, 10], [20, 0, 30, 10]]
    assert kinds(h, [[0, 0, 10, 10], [20, 0, 30, 10]])["hit"] == 2
    assert kinds(h, [[0, 0, 30, 10]])["merged"] == 1 and kinds(h, [[0, 0, 30, 10]])["missed"] == 0
    assert kinds([[0, 0, 20, 10]], [[0, 0, 9, 10], [11, 0, 20, 10]])["split"] == 1
    assert kinds(h, [[50, 50, 60, 60]])["false"] == 1 and kinds(h, [[50, 50, 60, 60]])["missed"] == 2
    dets = [{"box": [0, 0, 10, 10], "conf": 0.9}, {"box": [20, 0, 30, 10], "conf": 0.3}, {"box": [40, 0, 50, 10], "conf": 0.2},
            {"box": [60, 0, 70, 10], "conf": 0.08}]
    assert apply_use(dets, 1, "U2", 0.1) == (dets[:1], dets[1:2])
    assert apply_use(dets, 4, "U3", 0.1) == (dets[:2], dets[2:3])  # floor stops at 0.1: 0.08 not added
    assert apply_use(dets, 2, "U2+U3", 0.1) == (dets[:2], [])


def main():
    self_check()
    photos = load_photos()
    assert len(photos) == 123, len(photos)
    dets = detect(photos)
    scenarios = [("baseline", "none", None)]
    for use in ("U1", "U2"):
        scenarios.append((use, use, None))
    for use in ("U3", "U2+U3"):
        for f in FILL_FLOORS:
            scenarios.append((f"{use} floor {f}", use, f))
    summary, csv_rows = {}, []
    for model in ("heldout", "final"):
        for off in (0, +1, -1):
            for label, use, floor in scenarios:
                if label == "baseline" and off:
                    continue
                per = []
                for p in photos:
                    typed = max(1, len(p["human"]) + off)
                    s = score_photo(p["human"], dets[p["key"]][model], typed, use, floor or SCAN_FLOOR)
                    s["typed_true"] = len(p["human"])
                    found = sum(d["conf"] >= SCAN_FLOOR for d in dets[p["key"]][model])
                    s["flag"] = label != "baseline" and found != typed  # U1 rule; U2/U3 flag the same photos
                    per.append(s)
                    if model == "heldout" and off == 0:
                        csv_rows.append({"key": p["key"], "view": p["view"], "fold": p["fold"], "use": label,
                                         "human": len(p["human"]), "found": s["count"], "diff": s["count"] - len(p["human"]),
                                         **{x: s[x] for x in ("hit", "merged", "split", "false", "missed", "review", "review_hits")}})
                summary[f"{model} | typed {'human' if not off else f'human{off:+d}'} | {label}"] = summarize(per)
    with open(D / "docs/92_scan_pot_count_eval_photos.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(csv_rows[0]))
        w.writeheader()
        w.writerows(csv_rows)
    # label facts for section 4: boxes inside another canopy box (several plants may share a pot / clump)
    nested_photos = sum(1 for p in photos if any(i != j and inside(a, b) >= 0.8 for i, a in enumerate(p["human"])
                                                  for j, b in enumerate(p["human"])))
    nested = sum(1 for p in photos for i, a in enumerate(p["human"]) for j, b in enumerate(p["human"]) if i != j and inside(a, b) >= 0.8)
    summary["_labels"] = {"photos": len(photos), "human_canopy_boxes": sum(len(p["human"]) for p in photos),
                          "per_photo_median": statistics.median(len(p["human"]) for p in photos),
                          "per_photo_range": [min(len(p["human"]) for p in photos), max(len(p["human"]) for p in photos)],
                          "canopy_box_80pct_inside_another": nested, "photos_with_nested_boxes": nested_photos,
                          "views": {v: sum(p["view"] == v for p in photos) for v in sorted({p["view"] for p in photos})}}
    (D / "docs/92_scan_pot_count_eval_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    for k, v in summary.items():
        print(k, json.dumps(v, ensure_ascii=False))


if __name__ == "__main__":
    sys.exit(main())
