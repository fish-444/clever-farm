"""Sections 6-7: evaluation vs the automatic labels, contact sheets, the pre-filled review page, numbers for the
morning report. Every number is labelled auto_draft / vs_auto_labels.

  python -m phone_analysis.foliage_draft.report sheets     # contact sheets (after groups)
  python -m phone_analysis.foliage_draft.report evaluate   # after the training outputs are downloaded
  python -m phone_analysis.foliage_draft.report review     # the pre-filled review page
"""

import json
import random
import shutil
import sys

import cv2
import numpy as np
from PIL import Image, ImageDraw

from phone_analysis import common, masks
from phone_analysis.foliage_draft import build, kernels, run

GROUP_RGB = {"variegated": (230, 150, 0), "non_variegated": (40, 170, 60), "unknown": (150, 150, 150)}
VERSION = "v0.1_auto_draft"


def _load(cfg):
    rdir, ldir = run.run_dir(cfg), run.leaf_dir(cfg)
    photos = {p["file_id"]: p for p in kernels.load_json(rdir / "photos.json")["photos"]}
    boxes = kernels.load_json(run.canopy_boxes_path(cfg))["photos"]
    filtered = kernels.load_json(ldir / "leaf_labels_filtered.json")["photos"]
    grouped = {r["canopy_id"]: r for r in kernels.load_json(ldir / "canopy_groups.json")["canopies"]}
    queue = kernels.load_json(ldir / "review_queue.json")
    return rdir, photos, boxes, filtered, grouped, queue


def _thumb(rdir, photo, side=420):
    image = Image.open(rdir / "kaggle" / "ds_photos" / "images" / f"{photo['file_id']}.jpg").convert("RGB")
    s = side / max(image.size)
    return image.resize((round(image.width * s), round(image.height * s))), photo["scale"] * s


def _sheet(tiles, path, cols=5):
    w = max(t.width for t in tiles)
    h = max(t.height for t in tiles)
    sheet = Image.new("RGB", (cols * w, ((len(tiles) + cols - 1) // cols) * h), (20, 20, 20))
    for i, t in enumerate(tiles):
        sheet.paste(t, ((i % cols) * w, (i // cols) * h))
    run.assert_not_human(path)
    if path.exists():
        raise run.WouldOverwrite(str(path))
    sheet.save(path, quality=88)


def sheets(cfg):
    rdir, photos, boxes, filtered, grouped, queue = _load(cfg)
    out = rdir / "contact_sheets"
    out.mkdir(exist_ok=True)
    queue_by_photo = {}
    for q in queue["masks"]:
        queue_by_photo.setdefault(q["file_id"], []).append(q)
    rng = random.Random(42)
    made = []
    for group in ("variegated", "non_variegated", "unknown"):
        fids = sorted({c["canopy_id"].rsplit("_c", 1)[0] for c in grouped.values() if c["canopy_group"] == group})
        pick = sorted(rng.sample(fids, min(20, len(fids))))
        if not pick:
            continue
        for kind in ("canopies", "kept_leaves", "queued_masks"):
            tiles = []
            for fid in pick:
                tile, s = _thumb(rdir, photos[fid])
                draw = ImageDraw.Draw(tile, "RGBA")
                for c in boxes[fid]["canopies"]:
                    g = grouped.get(c["canopy_id"], {}).get("canopy_group", "unknown")
                    width = 4 if g == group else 1
                    draw.rectangle([v * s for v in c["box"]], outline=GROUP_RGB[g] + (255,), width=width)
                    draw.text((c["box"][0] * s + 3, c["box"][1] * s + 2), f"{c['canopy_id'][-3:]} {c['box_source'][:5]}", fill=(255, 255, 255, 255))
                    if kind == "kept_leaves" and g == group:
                        for leaf in filtered.get(fid, {}).get("kept", {}).get(c["canopy_id"], []):
                            colour = tuple(rng.randrange(60, 255) for _ in range(3))
                            for poly in leaf["polygons"]:
                                draw.polygon([(x * s, y * s) for x, y in poly], fill=colour + (110,), outline=colour + (255,))
                if kind == "queued_masks":
                    for q in queue_by_photo.get(fid, []):
                        if grouped.get(q["canopy_id"], {}).get("canopy_group") != group or not q.get("polygons"):
                            continue
                        for poly in q["polygons"]:
                            draw.line([(x * s, y * s) for x, y in poly + poly[:1]], fill=(255, 60, 60, 220), width=1)
                draw.text((4, 4), fid, fill=(255, 255, 0, 255))
                tiles.append(tile)
            path = out / f"{group}_{kind}.jpg"
            _sheet(tiles, path)
            made.append(path.name)
    # canopy sources (all groups), 20 photos
    tiles = []
    colours = {"human_roboflow_v14": (60, 140, 255), "our_canopy_model": (255, 150, 40), "located_roboflow": (200, 80, 255), "zero_shot": (255, 255, 255)}
    for fid in sorted(rng.sample(sorted(boxes), min(20, len(boxes)))):
        tile, s = _thumb(rdir, photos[fid])
        draw = ImageDraw.Draw(tile)
        for c in boxes[fid]["canopies"]:
            draw.rectangle([v * s for v in c["box"]], outline=colours[c["box_source"]], width=3)
        draw.text((4, 4), f"{fid} seen={boxes[fid].get('seen_by_canopy_model')}", fill=(255, 255, 0))
        tiles.append(tile)
    _sheet(tiles, out / "canopy_sources.jpg")
    made.append("canopy_sources.jpg")
    run.log(cfg, "contact sheets", ", ".join(made))
    print(json.dumps({"sheets": made}))


# ---------------------------------------------------------------- evaluation
def _raster(poly, size):
    m = np.zeros((size[1], size[0]), np.uint8)
    cv2.fillPoly(m, [np.round(np.asarray(poly, np.float64)).astype(np.int32)], 1)
    return m.astype(bool)


def _iou(a, b):
    inter = np.logical_and(a, b).sum()
    union = np.logical_or(a, b).sum()
    return inter / union if union else 0.0


def _pred_masks(items, size, cls=0):
    w, h = size
    return [_raster([[x * w, y * h] for x, y in it["poly_n"]], size) for it in items if it["cls"] == cls and it.get("poly_n") and len(it["poly_n"]) >= 3]


def _match_f1(a_list, b_list, thr=0.5):
    used, hits = set(), 0
    for a in a_list:
        best, bi = 0.0, None
        for i, b in enumerate(b_list):
            if i not in used:
                v = _iou(a, b)
                if v > best:
                    best, bi = v, i
        if bi is not None and best >= thr:
            used.add(bi)
            hits += 1
    if not a_list and not b_list:
        return 1.0
    return 2 * hits / (len(a_list) + len(b_list))


def evaluate(cfg):
    rdir, photos, boxes, filtered, grouped, queue = _load(cfg)
    folds = kernels.load_json(rdir / "folds.json")["folds"]
    val_fold = {p: f["fold"] for f in folds for p in f["val"]}
    result = {"label": "vs_auto_labels", "label_source": "auto_draft", "models": {}, "queue_hint": {}, "disagreement": []}
    preds_all = {}
    for model in build.MODEL_ORDER:
        mdir = common.REPO_ROOT / "models" / model / VERSION
        rows = []
        for k in range(1, 6):
            path = mdir / f"fold_{k}" / "val_metrics.json"
            if path.is_file():
                rows.append(kernels.load_json(path))
                pp = mdir / f"fold_{k}" / "predictions_val.json"
                if pp.is_file():
                    preds_all.setdefault(model, {})[k] = kernels.load_json(pp)
        if not rows:
            result["models"][model] = {"status": "not_run_or_not_downloaded"}
            continue
        entry = {"folds_done": [r["fold"] for r in rows]}
        for weight in ("best.pt", "last.pt"):
            for scope in sorted({s for r in rows for s in r["scores"][weight]}):
                for cls in ("leaf", "canopy"):
                    for metric in ("ap50", "ap50_95"):
                        vals = [r["scores"][weight][scope].get(cls, {}).get(metric) for r in rows if scope in r["scores"][weight]]
                        vals = [v for v in vals if v is not None]
                        if vals:
                            entry.setdefault(weight, {}).setdefault(scope, {}).setdefault(cls, {})[metric] = {
                                "per_fold": [round(v, 4) for v in vals], "mean": round(float(np.mean(vals)), 4),
                                "min": round(float(np.min(vals)), 4), "max": round(float(np.max(vals)), 4)}
        result["models"][model] = entry
    # review-queue hint: queued masks in the model's training canopies of its val photos, found by a prediction (mask IoU >= 0.5)
    from phone_analysis.foliage_draft import dataset as ds_mod
    for model, by_fold in preds_all.items():
        groups_ok = ds_mod.MODELS[model]["groups"]
        found = total = 0
        for q in queue["masks"]:
            if not q.get("polygons") or grouped.get(q["canopy_id"], {}).get("canopy_group") not in groups_ok:
                continue
            fid = q["file_id"]
            k = val_fold.get(fid)
            preds = by_fold.get(k, {}).get("own_val", {}).get(fid)
            if preds is None:
                continue
            size = tuple(photos[fid]["work_size"])
            s = photos[fid]["scale"]
            qm = _raster([[x * s, y * s] for x, y in max(q["polygons"], key=masks.polygon_area)], size)
            total += 1
            found += any(_iou(qm, pm) >= 0.5 for pm in _pred_masks(preds, size))
        result["queue_hint"][model] = {"queued_masks_in_val_photos": total, "found_by_model": found,
                                       "share": round(found / total, 4) if total else None, "note": "a hint, not a score"}
    # disagreement: combined vs each group model on the same val photos (the group model's val sets)
    for group_model in ("foliage_variegated", "foliage_non_variegated"):
        if "foliage_combined" not in preds_all or group_model not in preds_all:
            continue
        for k, gp in preds_all[group_model].items():
            cp = preds_all["foliage_combined"].get(k, {}).get(f"val_of_{group_model}", {})
            for fid, items in gp.get("own_val", {}).items():
                if fid not in cp:
                    continue
                size = tuple(photos[fid]["work_size"])
                f1 = _match_f1(_pred_masks(items, size), _pred_masks(cp[fid], size))
                result["disagreement"].append({"file_id": fid, "group_model": group_model, "fold": k, "f1_between_models": round(f1, 4),
                                               "n_group_model": sum(i["cls"] == 0 for i in items), "n_combined": sum(i["cls"] == 0 for i in cp[fid])})
    result["disagreement"].sort(key=lambda r: r["f1_between_models"])
    run.write_new(rdir / "evaluation_vs_auto_labels.json", result)
    run.log(cfg, "evaluate (section 6, vs_auto_labels)", json.dumps({m: e.get("best.pt", {}).get("own_val", {}).get("leaf", {}).get("ap50", {}).get("mean")
                                                                     if isinstance(e, dict) else None for m, e in result["models"].items()}))
    print(json.dumps({"models": list(result["models"]), "queue_hint": result["queue_hint"], "disagreement_rows": len(result["disagreement"])}))


# ---------------------------------------------------------------- review page
def review(cfg):
    rdir, photos, boxes, filtered, grouped, queue = _load(cfg)
    page = rdir / "review" / "foliage_leaf_mask_prefilled"
    page.mkdir(parents=True, exist_ok=False)
    shutil.copyfile(common.REPO_ROOT / "phone_analysis" / "label_page.html", page / "index.html")
    items = []
    for fid in sorted(boxes):
        photo = photos[fid]
        objects = []
        for c in boxes[fid]["canopies"]:
            g = grouped.get(c["canopy_id"], {}).get("canopy_group", "unknown")
            cid = f"c{c['canopy_id'][-2:]}_auto_{g}"
            objects.append({"id": cid, "cls": "canopy", "stage": None, "box": c["box"], "polygons": None, "score": c["score"],
                            "box_source": c["box_source"], "auto_group": g, "label_source": run.LABEL_SOURCE})
            for leaf in filtered.get(fid, {}).get("kept", {}).get(c["canopy_id"], []):
                polys = leaf["polygons"]
                objects.append({"id": leaf["mask_id"].split("_")[-1] + "_" + cid[:3], "cls": "leaf", "stage": None,
                                "box": [round(v, 1) for v in masks.polygons_box(polys)], "polygons": polys,
                                "score": round(leaf["predicted_iou"] * leaf["stability"], 4), "label_source": run.LABEL_SOURCE})
        rel = "../../kaggle/ds_photos/images/" + f"{fid}.jpg"
        items.append({"schema": "proposal-1", "task": "foliage_leaf_mask", "kind": "model_proposal",
                      "note": "automatic draft labels (auto_draft) pre-filled for correction; never human truth until the owner saves",
                      "key": f"photos-1-001__{photo['stem']}",
                      "source": {"kind": "sort_manifest", "id": "Photos-1-001", "photo_id": fid, "image": photo["src"], "roboflow": None},
                      "photo": {"plant_id": None, "crop": "foliage", "group": None, "cultivar": "", "date_time": photo["exif_datetime"],
                                "tray_pos": None, "source_tag": "phone_export", "photo_class": "foliage_whole", "view": None, "tray_id": None, "tray_group": None},
                      "img_size": photo["orig_size"], "provider": {"name": "auto_draft", "run_id": cfg["run_id"]},
                      "centre_plant": {"canopy_id": None, "flag": None, "mode": "all_canopies", "mode_source": "auto_draft", "params": {}},
                      "objects": objects, "image_url": rel})
    from phone_analysis import overlay
    data = {"task": "foliage_leaf_mask", "built_at": run.datetime.now().astimezone().isoformat(timespec="seconds"),
            "colours": overlay.COLOURS, "canopy_colours": overlay.CANOPY_COLOURS, "human_dir": "data/labels/foliage_leaf_mask/human", "items": items}
    run.write_new(page / "data.js", "window.LABEL_DATA = " + json.dumps(data, ensure_ascii=False) + ";\n", text=True)
    run.log(cfg, "review page pre-filled (canopy boxes + group hint in the canopy id + kept leaf masks)", f"{len(items)} photos -> {page.as_posix()}")
    print(json.dumps({"page": (page / "index.html").as_posix(), "photos": len(items)}))


if __name__ == "__main__":
    config_run = run.load()
    {"sheets": sheets, "evaluate": evaluate, "review": review}[sys.argv[1]](config_run)
