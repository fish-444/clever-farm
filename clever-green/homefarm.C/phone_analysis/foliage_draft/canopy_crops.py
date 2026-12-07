"""Canopy crops for the owner's group assignment (owner request 2026-11-24 night). No analysis here.

  python -m phone_analysis.foliage_draft.canopy_crops build   # crops (PNG), review copies (JPEG), crops.csv, near-duplicates
  python -m phone_analysis.foliage_draft.canopy_crops page    # the group page: tiles, keys 1 / 2 / 0, saves to human/

Crops: data/crops/foliage_canopy_v1/<photo_id>_<canopy>.png (original pixels, sRGB, orientation applied).
Coordinates: crop pixel (u, v) = original pixel (u + crop_x1, v + crop_y1); see to_crop / to_original.
"""

import csv
import json
import shutil
import sys
from concurrent.futures import ProcessPoolExecutor

import cv2
import numpy as np
from PIL import Image

from phone_analysis import common, preprocess
from phone_analysis.foliage_draft import canopy_crop_review, kernels, leaf_instances, phash, run

PAGE = common.REPO_ROOT / "phone_analysis" / "foliage_draft" / "group_page.html"


def crop_box(box, margin_share: float, size) -> tuple[list[int], bool]:
    """Box + margin on each side, as whole pixels clipped to the photo. -> ([x1, y1, x2, y2) exclusive end], cut_edge)."""
    w, h = size
    x1, y1, x2, y2 = box
    mx, my = margin_share * (x2 - x1), margin_share * (y2 - y1)
    want = [int(np.floor(x1 - mx)), int(np.floor(y1 - my)), int(np.ceil(x2 + mx)), int(np.ceil(y2 + my))]
    got = [max(0, want[0]), max(0, want[1]), min(w, want[2]), min(h, want[3])]
    return got, got != want


def to_crop(points, crop):
    """Original-photo pixel coordinates -> crop coordinates."""
    return [[x - crop[0], y - crop[1]] for x, y in points]


def to_original(points, crop):
    """Crop pixel coordinates -> original-photo coordinates."""
    return [[u + crop[0], v + crop[1]] for u, v in points]


def _one(job):
    fid, src, orig_size, canopies, leaves, out_dir, cfg_c = job
    with Image.open(src) as image:
        image.load()
        rgb_img, info = preprocess.to_srgb(image)
    if list(rgb_img.size) != list(orig_size):
        raise SystemExit(f"{fid}: decoded size {rgb_img.size} != {orig_size}")
    rgb = np.asarray(rgb_img)
    rows = []
    for c in canopies:
        crop, cut = crop_box(c["box"], cfg_c["margin_share"], orig_size)
        x1, y1, x2, y2 = crop
        part = rgb[y1:y2, x1:x2]
        short = c["canopy_id"].split("_")[-1]
        crop_id = f"{fid}_{short}"
        png = out_dir / f"{crop_id}.png"
        run.assert_not_human(png)
        if png.exists():
            raise run.WouldOverwrite(str(png))
        Image.fromarray(part).save(png)
        # review copy (v2 masks): other canopies' leaves blurred. The same function remakes ONLY these copies later
        # from other masks: python -m phone_analysis.foliage_draft.canopy_crop_review --masks human
        img, n_other = canopy_crop_review.review_copy(part, crop, leaves, c["canopy_id"], cfg_c)
        img.save(out_dir / "review" / f"{crop_id}.jpg", quality=cfg_c["review_jpeg_quality"])
        flags = (["crop_cut_edge"] if cut else []) + [f for f in c.get("flags", []) if f]
        rows.append({"crop_id": crop_id, "photo_id": fid, "canopy_id": c["canopy_id"], "box_source": c["box_source"],
                     "score": c["score"], "box_x1": round(c["box"][0], 1), "box_y1": round(c["box"][1], 1), "box_x2": round(c["box"][2], 1),
                     "box_y2": round(c["box"][3], 1), "margin_share": cfg_c["margin_share"], "crop_x1": x1, "crop_y1": y1, "crop_x2": x2, "crop_y2": y2,
                     "width": x2 - x1, "height": y2 - y1, "other_leaves_blurred": n_other, "flags": ";".join(flags),
                     "dhash": "".join("1" if b else "0" for b in phash.dhash(Image.fromarray(part), 16))})
    return rows


def build(cfg):
    rdir = run.run_dir(cfg)
    cc = cfg["canopy_crops"]
    out = common.REPO_ROOT / cc["out_dir"]
    (out / "review").mkdir(parents=True, exist_ok=False)
    photos = kernels.load_json(rdir / "photos.json")["photos"]
    merged = kernels.load_json(run.canopy_boxes_path(cfg))["photos"]
    v2 = common.REPO_ROOT / "data" / "proposals" / "foliage_box_v1" / "leaf_instances_v2"
    seen = {m["file_id"] for m in kernels.load_json(rdir / "canopy_v14_match.json")["matches"] if m["file_id"]}
    jobs = []
    for p in photos:
        canopies = merged[p["file_id"]]["canopies"]
        leaves = [{"polygons": leaf["polygons"], "owner": leaf_instances.owner_canopy(leaf["box"], canopies)}
                  for leaf in kernels.load_json(v2 / f"{p['file_id']}.json")["leaves"]]
        jobs.append((p["file_id"], p["src"], p["orig_size"], canopies, leaves, out, cc))
    rows = []
    with ProcessPoolExecutor(max_workers=5) as pool:
        for part in pool.map(_one, jobs, chunksize=2):
            rows += part
    for r in rows:
        r["seen_by_canopy_model"] = r["photo_id"] in seen
    # near-duplicate crop pairs
    bits = {r["crop_id"]: np.array([c == "1" for c in r["dhash"]]) for r in rows}
    ids = sorted(bits)
    pairs = []
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            d = int(np.count_nonzero(bits[a] != bits[b]))
            if d <= cc["near_duplicate_max_dhash"]:
                pairs.append({"a": a, "b": b, "dhash_distance": d, "same_photo": a.split("_")[0] == b.split("_")[0]})
    fields = ["crop_id", "photo_id", "canopy_id", "box_source", "score", "box_x1", "box_y1", "box_x2", "box_y2", "margin_share",
              "crop_x1", "crop_y1", "crop_x2", "crop_y2", "width", "height", "seen_by_canopy_model", "other_leaves_blurred", "flags"]
    path = run.write_new(out / "crops.csv", "", text=True)
    with open(path, "w", newline="", encoding="utf-8") as handle:
        w = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(sorted(rows, key=lambda r: r["crop_id"]))
    summary = {"crops": len(rows), "photos": len({r["photo_id"] for r in rows}), "by_source": dict(sorted(
        {s: sum(r["box_source"] == s for r in rows) for s in {r["box_source"] for r in rows}}.items())),
        "crop_cut_edge": sum("crop_cut_edge" in r["flags"] for r in rows), "seen_by_canopy_model": sum(r["seen_by_canopy_model"] for r in rows),
        "near_duplicate_pairs": len(pairs), "near_duplicate_pairs_same_photo": sum(p["same_photo"] for p in pairs),
        "near_duplicate_pairs_across_photos": sum(not p["same_photo"] for p in pairs), "rule": cc}
    run.write_new(out / "crops_summary.json", {**summary, "near_duplicate_list": pairs})
    run.log(cfg, "canopy crops built (data/crops/foliage_canopy_v1)", json.dumps({k: v for k, v in summary.items() if k != "rule"}))
    print(json.dumps({k: v for k, v in summary.items() if k != "rule"}))


def page(cfg, review="review"):
    """The group page. Built from the merged v2 canopies (the same crop ids as the build), so it can be used while the
    crops are still being written; thumbnails = the review copies in data/crops/foliage_canopy_v1/<review>/."""
    cc = cfg["canopy_crops"]
    rdir = run.run_dir(cfg)
    page_dir = common.REPO_ROOT / "data" / "labels" / "foliage_canopy_group" / "page"
    page_dir.mkdir(parents=True, exist_ok=False)
    (common.REPO_ROOT / "data" / "labels" / "foliage_canopy_group" / "human").mkdir(parents=True, exist_ok=True)
    shutil.copyfile(PAGE, page_dir / "index.html")
    photos = kernels.load_json(rdir / "photos.json")["photos"]
    merged = kernels.load_json(run.canopy_boxes_path(cfg))["photos"]
    seen = {m["file_id"] for m in kernels.load_json(rdir / "canopy_v14_match.json")["matches"] if m["file_id"]}
    items = []
    for p in photos:
        for c in merged[p["file_id"]]["canopies"]:
            crop_id = f"{p['file_id']}_{c['canopy_id'].split('_')[-1]}"
            _, cut = crop_box(c["box"], cc["margin_share"], p["orig_size"])
            items.append({"crop_id": crop_id, "photo_id": p["file_id"], "canopy_id": c["canopy_id"], "box_source": c["box_source"],
                          "seen": p["file_id"] in seen, "flags": "crop_cut_edge" if cut else "",
                          "thumb": f"../../../crops/foliage_canopy_v1/{review}/{crop_id}.jpg",
                          "full": f"../../../crops/foliage_canopy_v1/{crop_id}.png"})
    run.write_new(page_dir / "data.js", "window.GROUP_DATA = " + json.dumps({"task": "foliage_canopy_group", "human_dir": "data/labels/foliage_canopy_group/human",
                                                                            "items": items}, ensure_ascii=False) + ";\n", text=True)
    run.log(cfg, "canopy group page built (data/labels/foliage_canopy_group/page)", f"{len(items)} crops; keys 1 variegated / 2 non_variegated / 0 unknown; no automatic group used")
    print(json.dumps({"page": (page_dir / "index.html").as_posix(), "crops": len(items)}))


if __name__ == "__main__":
    {"build": build, "page": page}[sys.argv[1]](run.load())
