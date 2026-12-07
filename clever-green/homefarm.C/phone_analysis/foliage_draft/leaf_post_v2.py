"""Leaf mask post-processing v2 (owner request 2026-11-24 evening), WITHOUT re-running SAM.

  python -m phone_analysis.foliage_draft.leaf_post_v2 measure   # pair features + distributions (thresholds are chosen from them)
  python -m phone_analysis.foliage_draft.leaf_post_v2 apply     # needs data/proposals/foliage_box_v1/post_v2_thresholds.json
  python -m phone_analysis.foliage_draft.leaf_post_v2 compare   # v1 / v2 images of chosen photos
  python -m phone_analysis.foliage_draft.leaf_post_v2 page      # the foliage_leaf_mask review page filled with v2

Input: the v1 proposals data/proposals/foliage_box_v1/leaf_instances/<file_id>.json (cleaned masks). The kernel kept no
logits, only the masks after the logit overlap step, so "the overlapped pixels" of rule 1 are reconstructed: the pixels
of the small mask that lie inside the convex hull of the large mask go back to the large mask (then the Step 3 clean-up
again); the small mask is kept and flagged. Rules 2-4 only add flags or marks; nothing is merged or deleted.
Work-image scale is used for the pair geometry (pixels); areas in the output are original pixels.
"""

import csv
import json
import shutil
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw

from phone_analysis import colour, common, masks
from phone_analysis.foliage_draft import kernels, leaf_filter, run

SRC = "data/proposals/foliage_box_v1"


def _paths(cfg):
    src = common.REPO_ROOT / SRC
    return run.run_dir(cfg), src, src / "leaf_instances", src / "leaf_instances_v2"


def _raster(polys, scale, size):
    scaled = [[[x * scale, y * scale] for x, y in p] for p in polys]
    return masks.crop_mask(scaled, size, pad=4)


def _full(crop, off, size):
    m = np.zeros((size[1], size[0]), bool)
    m[off[1]:off[1] + crop.shape[0], off[0]:off[0] + crop.shape[1]] = crop
    return m


def _hull(mask):
    contours, _ = cv2.findContours(mask.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    out = np.zeros(mask.shape, np.uint8)
    if contours:
        cv2.fillPoly(out, [cv2.convexHull(np.concatenate(contours))], 1)
    return out.astype(bool)


def _solidity(mask):
    hull = _hull(mask).sum()
    return float(mask.sum() / hull) if hull else 0.0


def _boundary(mask):
    return mask & ~cv2.erode(mask.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)


def _mean_lab(rgb, mask, params):
    keep, _ = colour.usable_pixels(rgb, mask, params, glare=True)
    px = rgb[keep]
    return colour.srgb_to_lab(px).mean(axis=0) if len(px) >= 20 else None


def photo_pairs(rgb, leaves, scale, size, params):
    """Pair features of the touching or overlapping masks of one photo (work-image pixels)."""
    ms = []
    for leaf in leaves:
        if not leaf["polygons"]:
            ms.append(None)
            continue
        crop, off = _raster(leaf["polygons"], scale, size)
        ms.append((crop, off))
    rows = []
    for i in range(len(leaves)):
        if ms[i] is None:
            continue
        for j in range(i + 1, len(leaves)):
            if ms[j] is None:
                continue
            (ci, oi), (cj, oj) = ms[i], ms[j]
            if oi[0] > oj[0] + cj.shape[1] + 3 or oj[0] > oi[0] + ci.shape[1] + 3 or oi[1] > oj[1] + cj.shape[0] + 3 or oj[1] > oi[1] + ci.shape[0] + 3:
                continue
            x1, y1 = min(oi[0], oj[0]), min(oi[1], oj[1])
            x2, y2 = max(oi[0] + ci.shape[1], oj[0] + cj.shape[1]), max(oi[1] + ci.shape[0], oj[1] + cj.shape[0])
            a = np.zeros((y2 - y1, x2 - x1), bool)
            b = np.zeros_like(a)
            a[oi[1] - y1:oi[1] - y1 + ci.shape[0], oi[0] - x1:oi[0] - x1 + ci.shape[1]] = ci
            b[oj[1] - y1:oj[1] - y1 + cj.shape[0], oj[0] - x1:oj[0] - x1 + cj.shape[1]] = cj
            small, big, si, bi = (a, b, i, j) if a.sum() <= b.sum() else (b, a, j, i)
            if not small.sum():
                continue
            near_big = cv2.dilate(big.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool)
            bnd = _boundary(small)
            shared = int((bnd & near_big).sum())
            overlap = int((small & big).sum())
            if not shared and not overlap:
                continue
            union = a | b
            lab_s = _mean_lab(rgb[y1:y2, x1:x2], small, params)
            lab_b = _mean_lab(rgb[y1:y2, x1:x2], big, params)
            rows.append({"small": leaves[si]["leaf_id"], "big": leaves[bi]["leaf_id"], "small_px": int(small.sum()), "big_px": int(big.sum()),
                         "inside_hull_share": round(float((small & _hull(big)).sum() / small.sum()), 4),
                         "overlap_share": round(overlap / float(small.sum()), 4),
                         "shared_boundary_px": shared, "shared_boundary_share": round(shared / max(1, int(bnd.sum())), 4),
                         "shared_boundary_orig_px": round(shared / scale, 1),
                         "union_solidity": round(_solidity(union), 4), "small_solidity": round(_solidity(small), 4), "big_solidity": round(_solidity(big), 4),
                         "dE2000": None if lab_s is None or lab_b is None else round(colour.delta_e2000(lab_s, lab_b), 2)})
    return rows


def _measure_one(job):
    fid, path, img, scale, size = job
    config = common.load(common.REPO_ROOT / "config" / "config.json")
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    rgb = np.asarray(Image.open(img).convert("RGB"))
    rows = photo_pairs(rgb, doc["leaves"], scale, size, config["thresholds"]["leaf_colour"]["pixels"])
    for r in rows:
        r["file_id"] = fid
    return rows


def measure(cfg):
    from concurrent.futures import ProcessPoolExecutor
    rdir, src, v1, _ = _paths(cfg)
    photos = kernels.load_json(rdir / "photos.json")["photos"]
    jobs = [(p["file_id"], str(v1 / f"{p['file_id']}.json"), str(rdir / "kaggle" / "ds_photos" / "images" / f"{p['file_id']}.jpg"),
             p["scale"], tuple(p["work_size"])) for p in photos]
    rows = []
    with ProcessPoolExecutor(max_workers=6) as pool:
        for part in pool.map(_measure_one, jobs, chunksize=4):
            rows += part
    path = run.write_new(src / "post_v2_pairs.csv", "", text=True)
    with open(path, "w", newline="", encoding="utf-8") as handle:
        w = csv.DictWriter(handle, fieldnames=["file_id"] + [k for k in rows[0] if k != "file_id"])
        w.writeheader()
        w.writerows(rows)
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(2, 3, figsize=(15, 8))
    panels = [("inside_hull_share", "small mask share inside the big mask's convex hull"), ("overlap_share", "small mask share overlapping the big mask"),
              ("shared_boundary_share", "share of the small mask's boundary along the big mask"), ("shared_boundary_orig_px", "shared boundary length (original px)"),
              ("union_solidity", "solidity of the two masks together"), ("dE2000", "CIEDE2000 between mean Lab colours")]
    for a, (k, label) in zip(ax.flat, panels):
        v = np.array([r[k] for r in rows if r[k] is not None], float)
        a.hist(np.log10(np.clip(v, 1, None)) if k == "shared_boundary_orig_px" else v, bins=60, color="#4a7a4a")
        a.set_xlabel(("log10 " if k == "shared_boundary_orig_px" else "") + label)
        a.set_ylabel("touching mask pairs")
    fig.suptitle(f"Leaf mask pairs that touch or overlap ({len(rows)} pairs, 267 photos) — distributions for the v2 thresholds")
    fig.tight_layout()
    fig.savefig(src / "post_v2_pair_histograms.png", dpi=90)
    plt.close(fig)
    q = {k: [round(float(x), 4) for x in np.quantile([r[k] for r in rows if r[k] is not None], [.05, .1, .25, .5, .75, .9, .95])]
         for k in ("inside_hull_share", "overlap_share", "shared_boundary_share", "shared_boundary_orig_px", "union_solidity", "dE2000")}
    run.log(cfg, "post v2 measure: touching/overlapping leaf mask pairs", f"{len(rows)} pairs; quantiles 5-95 % {json.dumps(q)}")
    print(json.dumps({"pairs": len(rows), "quantiles_5_10_25_50_75_90_95": q}))


def _apply_one(job):
    fid, path, img, scale, size, orig_size, thr, pairs = job
    cfg = run.load()
    config = common.load(common.REPO_ROOT / "config" / "config.json")
    params = leaf_filter.clean_params(config)
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    leaves = {leaf["leaf_id"]: dict(leaf, flags=list(leaf["flags"]), v2={}) for leaf in doc["leaves"]}
    full = {lid: _full(*_raster(l["polygons"], scale, size), size) for lid, l in leaves.items() if l["polygons"]}
    counts = {"nested_in_larger": 0, "possible_same_leaf_pairs": 0, "big_masks_given_pixels": 0}
    # rule 1: nested small masks give the pixels inside the big mask's hull back to the big mask
    give = {}
    nested_pairs = [p for p in pairs if p["inside_hull_share"] >= thr["nested_share"] and p["small_px"] / max(1, p["big_px"]) <= thr["nested_max_area_ratio"]]
    best = {}
    for p in nested_pairs:
        if p["small"] not in best or p["big_px"] > best[p["small"]]["big_px"]:
            best[p["small"]] = p
    for small, p in best.items():
        big = p["big"]
        leaves[small]["flags"].append("nested_in_larger")
        leaves[small]["v2"]["nested_in"] = big
        counts["nested_in_larger"] += 1
        back = full[small] & _hull(full[big])
        give[big] = give.get(big, np.zeros_like(back)) | back
    for big, extra in give.items():
        merged = full[big] | extra
        polys = masks.mask_to_polygons(merged, 0.5, 0.0)
        polys = [[[x / scale, y / scale] for x, y in poly] for poly in polys[:1]]
        cleaned, offset, info = leaf_filter.clean_instance(polys, orig_size, params)
        clean_polys = masks.mask_to_polygons(cleaned, cfg["leaf_instances"]["polygon_tolerance_px"], 0.0, offset)[:1]
        leaf = leaves[big]
        leaf["v2"].update({"pixels_given_back_work_px": int((extra & ~full[big]).sum()), "area_v1_px": leaf["clean_area_px"], "area_v2_px": info["clean_area_px"]})
        leaf["polygons"], leaf["clean_area_px"] = clean_polys, info["clean_area_px"]
        leaf["flags"].append("received_nested_pixels")
        if masks.touches_border(cleaned, offset, orig_size) and "touches_photo_border" not in leaf["flags"]:
            leaf["flags"].append("touches_photo_border")
        counts["big_masks_given_pixels"] += 1
    # rule 2: possible same leaf (recorded pairs only, never merged)
    same = []
    for p in pairs:
        if p["small"] in best and best[p["small"]]["big"] == p["big"]:
            continue
        if (p["shared_boundary_orig_px"] >= thr["same_min_shared_px"] and p["shared_boundary_share"] >= thr["same_min_shared_share"]
                and p["union_solidity"] >= thr["same_min_union_solidity"] and p["dE2000"] is not None and p["dE2000"] <= thr["same_max_dE2000"]):
            same.append({"a": p["small"], "b": p["big"], "shared_boundary_orig_px": p["shared_boundary_orig_px"],
                         "shared_boundary_share": p["shared_boundary_share"], "union_solidity": p["union_solidity"], "dE2000": p["dE2000"]})
            for lid, other in ((p["small"], p["big"]), (p["big"], p["small"])):
                if "possible_same_leaf" not in leaves[lid]["flags"]:
                    leaves[lid]["flags"].append("possible_same_leaf")
                leaves[lid]["v2"].setdefault("same_leaf_with", []).append(other)
    counts["possible_same_leaf_pairs"] = len(same)
    # rules 3-4: marks only
    for leaf in leaves.values():
        leaf["shape_excluded"] = "touches_photo_border" in leaf["flags"]
        leaf["analysis_excluded"] = "no_canopy" in leaf["flags"]
        if leaf["shape_excluded"]:
            leaf["v2"]["shape_excluded_reason"] = "edge_touch: area, length and width are not computed; colour is kept"
        if leaf["analysis_excluded"]:
            leaf["v2"]["analysis_excluded_reason"] = "outside every canopy box: not analysed (kept, not deleted)"
    counts["shape_excluded"] = sum(l["shape_excluded"] for l in leaves.values())
    counts["analysis_excluded"] = sum(l["analysis_excluded"] for l in leaves.values())
    out = {**doc, "version": "v2", "post_v2": {"thresholds": thr, "possible_same_leaf": same,
                                              "note": "rule 1 reconstruction: no logits were saved; pixels of the nested mask inside the big mask's convex hull go back to the big mask"},
           "leaves": list(leaves.values())}
    return fid, out, counts


def apply(cfg):
    from concurrent.futures import ProcessPoolExecutor
    rdir, src, v1, v2 = _paths(cfg)
    thr = kernels.load_json(src / "post_v2_thresholds.json")["thresholds"]
    photos = kernels.load_json(rdir / "photos.json")["photos"]
    pairs = {}
    with open(src / "post_v2_pairs.csv", encoding="utf-8") as handle:
        for r in csv.DictReader(handle):
            for k, v in r.items():
                if k not in ("file_id", "small", "big"):
                    r[k] = None if v == "" else float(v)
            pairs.setdefault(r["file_id"], []).append(r)
    v2.mkdir(parents=True, exist_ok=False)
    jobs = [(p["file_id"], str(v1 / f"{p['file_id']}.json"), None, p["scale"], tuple(p["work_size"]), tuple(p["orig_size"]), thr, pairs.get(p["file_id"], []))
            for p in photos]
    total = {}
    with ProcessPoolExecutor(max_workers=6) as pool:
        for fid, doc, counts in pool.map(_apply_one, jobs, chunksize=4):
            run.write_new(v2 / f"{fid}.json", doc)
            for k, v in counts.items():
                total[k] = total.get(k, 0) + v
    masks_n = sum(len(kernels.load_json(v2 / f"{p['file_id']}.json")["leaves"]) for p in photos)
    total["masks_v2"] = masks_n
    run.write_new(src / "summary_v2.json", total)
    run.log(cfg, "post v2 apply (rules 1-4)", json.dumps(total))
    print(json.dumps(total))


def _draw(rdir, photo, doc, side, title):
    image = Image.open(rdir / "kaggle" / "ds_photos" / "images" / f"{photo['file_id']}.jpg").convert("RGB")
    s = side / max(image.size)
    image = image.resize((round(image.width * s), round(image.height * s)))
    draw = ImageDraw.Draw(image, "RGBA")
    sc = photo["scale"] * s
    rng = np.random.default_rng(7)
    for leaf in doc["leaves"]:
        col = tuple(int(v) for v in rng.integers(60, 255, 3))
        f = set(leaf["flags"])
        edge = (255, 0, 255, 255) if "possible_same_leaf" in f else (255, 150, 0, 255) if "nested_in_larger" in f else (0, 255, 255, 255) if "received_nested_pixels" in f else col + (255,)
        for poly in leaf["polygons"]:
            pts = [(x * sc, y * sc) for x, y in poly]
            if len(pts) >= 3:
                draw.polygon(pts, fill=col + (95,), outline=edge, width=3 if edge[:3] != col else 1)
    draw.rectangle([0, 0, side, 18], fill=(0, 0, 0, 200))
    draw.text((4, 3), title, fill=(255, 255, 255, 255))
    return image


def compare(cfg, ids=("ph0003", "ph0007", "ph0014", "ph0015")):
    rdir, src, v1, v2 = _paths(cfg)
    photos = {p["file_id"]: p for p in kernels.load_json(rdir / "photos.json")["photos"]}
    rows = []
    for fid in ids:
        a = _draw(rdir, photos[fid], kernels.load_json(v1 / f"{fid}.json"), 700, f"{fid}  v1")
        d2 = kernels.load_json(v2 / f"{fid}.json")
        n = {k: sum(k in l["flags"] for l in d2["leaves"]) for k in ("nested_in_larger", "received_nested_pixels", "possible_same_leaf")}
        b = _draw(rdir, photos[fid], d2, 700, f"{fid}  v2  nested {n['nested_in_larger']} (orange), got pixels back {n['received_nested_pixels']} (cyan), same-leaf? {n['possible_same_leaf']} (magenta)")
        row = Image.new("RGB", (a.width + b.width + 10, max(a.height, b.height)), (30, 30, 30))
        row.paste(a, (0, 0))
        row.paste(b, (a.width + 10, 0))
        rows.append(row)
    sheet = Image.new("RGB", (max(r.width for r in rows), sum(r.height for r in rows) + 10 * len(rows)), (30, 30, 30))
    y = 0
    for r in rows:
        sheet.paste(r, (0, y))
        y += r.height + 10
    path = src / "post_v2_compare_ph0003_ph0007_ph0014_ph0015.jpg"
    if path.exists():
        raise run.WouldOverwrite(str(path))
    sheet.save(path, quality=88)
    print(path.as_posix())


def page(cfg):
    from phone_analysis import overlay
    rdir, src, v1, v2 = _paths(cfg)
    photos = kernels.load_json(rdir / "photos.json")["photos"]
    page_dir = common.REPO_ROOT / "data" / "labels" / "foliage_leaf_mask" / "page"
    page_dir.mkdir(parents=True, exist_ok=False)
    (common.REPO_ROOT / "data" / "labels" / "foliage_leaf_mask" / "human").mkdir(parents=True, exist_ok=True)
    shutil.copyfile(common.REPO_ROOT / "phone_analysis" / "label_page.html", page_dir / "index.html")
    tag = {"possible_same_leaf": "SAME", "nested_in_larger": "NEST", "received_nested_pixels": "BACK", "touches_photo_border": "EDGE", "no_canopy": "OUT"}
    items = []
    for p in photos:
        doc = kernels.load_json(v2 / f"{p['file_id']}.json")
        objects = [{"id": c["canopy_id"].split("_")[-1], "cls": "canopy", "stage": None, "box": c["box"], "polygons": None, "score": c["score"],
                    "box_source": c["box_source"], "label_source": "auto_proposal"} for c in doc["canopies"]]
        flags_here = set()
        for leaf in doc["leaves"]:
            if not leaf["polygons"]:
                continue
            f = set(leaf["flags"])
            flags_here |= f
            short = "".join("·" + t for k, t in tag.items() if k in f)
            objects.append({"id": leaf["leaf_id"].split("_")[-1] + short, "cls": "leaf", "stage": None,
                            "box": [round(v, 1) for v in masks.polygons_box(leaf["polygons"])], "polygons": leaf["polygons"],
                            "score": leaf["sam_score"], "flags": leaf["flags"], "label_source": "auto_proposal_v2"})
        rank = 0 if "possible_same_leaf" in flags_here else 1 if "nested_in_larger" in flags_here else 2 if flags_here else 3
        items.append((rank, p["file_id"], {
            "schema": "proposal-1", "task": "foliage_leaf_mask", "kind": "model_proposal",
            "note": "leaf masks v2 (SAM 2.1 in leaf_box_detector_v14 boxes + post v2); proposals to correct, never human truth until saved",
            "key": f"photos-1-001__{p['stem']}", "review_priority": ["possible_same_leaf", "nested_in_larger", "other_flags", "no_flag"][rank],
            "source": {"kind": "sort_manifest", "id": "Photos-1-001", "photo_id": p["file_id"], "image": p["src"], "roboflow": None},
            "photo": {"plant_id": None, "crop": "foliage", "group": None, "cultivar": "", "date_time": p["exif_datetime"], "tray_pos": None,
                      "source_tag": "phone_export", "photo_class": "foliage_whole", "view": None, "tray_id": None, "tray_group": None},
            "img_size": p["orig_size"], "provider": {"name": "leaf_box_detector_v14 v1 + SAM 2.1 base+ + post v2"},
            "centre_plant": {"canopy_id": None, "flag": None, "mode": "all_canopies", "mode_source": "proposal", "params": {}},
            "objects": objects,
            "image_url": "../../../../runs/" + cfg["run_id"] + f"/kaggle/ds_photos/images/{p['file_id']}.jpg"}))
    items.sort(key=lambda t: (t[0], t[1]))
    data = {"task": "foliage_leaf_mask", "built_at": run.datetime.now().astimezone().isoformat(timespec="seconds"),
            "colours": overlay.COLOURS, "canopy_colours": overlay.CANOPY_COLOURS, "human_dir": "data/labels/foliage_leaf_mask/human",
            "items": [t[2] for t in items]}
    run.write_new(page_dir / "data.js", "window.LABEL_DATA = " + json.dumps(data, ensure_ascii=False) + ";\n", text=True)
    order = {k: sum(1 for t in items if t[0] == i) for i, k in enumerate(["possible_same_leaf", "nested_in_larger", "other_flags", "no_flag"])}
    run.log(cfg, "foliage_leaf_mask review page filled with v2 (data/labels/foliage_leaf_mask/page/)", json.dumps(order))
    print(json.dumps({"page": (page_dir / "index.html").as_posix(), "order": order}))


if __name__ == "__main__":
    {"measure": measure, "apply": apply, "compare": compare, "page": page}[sys.argv[1]](run.load())
