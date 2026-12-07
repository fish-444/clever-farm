"""Review copies of the canopy crops: leaves that do NOT belong to the crop's canopy are blurred. Separate from the crop
build so that ONLY these copies can be remade when the leaf masks change (owner request 2026-11-24).

  python -m phone_analysis.foliage_draft.canopy_crop_review --masks v2      # v2 proposals (what the first build used)
  python -m phone_analysis.foliage_draft.canopy_crop_review --masks human   # the owner's saved leaf answers (later)

Reads the crops (PNG, original pixels) and crops.csv; writes data/crops/foliage_canopy_v1/review_<masks>_<yymmdd>/ (never
overwrites; the first build's copies are in review/). The crops themselves are never changed. Leaf ownership: the canopy
whose box holds the leaf's box centre (leaf_instances.owner_canopy), against the merged v2 canopies.
"""

import argparse
import csv
import json
from datetime import datetime

import cv2
import numpy as np
from PIL import Image

from phone_analysis import common, masks
from phone_analysis.foliage_draft import kernels, leaf_instances, run

EXCLUDED_VERDICTS = {"reject", "merged_into", "split", "not_a_leaf"}  # as in label_page.html


def review_copy(part: np.ndarray, crop, leaves: list[dict], canopy_id: str, cfg_c: dict) -> tuple[Image.Image, int]:
    """part: the crop (H x W x 3, original pixels); crop: [x1, y1, x2, y2] in the photo; leaves: [{"polygons", "owner"}]."""
    others = np.zeros(part.shape[:2], np.uint8)
    n = 0
    for leaf in leaves:
        if leaf["owner"] == canopy_id or not leaf["polygons"]:
            continue
        for poly in leaf["polygons"]:
            pts = np.round(np.asarray(poly, np.float64) - [crop[0], crop[1]]).astype(np.int32)
            if pts[:, 0].max() < 0 or pts[:, 1].max() < 0 or pts[:, 0].min() >= part.shape[1] or pts[:, 1].min() >= part.shape[0]:
                continue
            cv2.fillPoly(others, [pts], 1)
            n += 1
    review = part.copy()
    if others.any():
        sigma = max(cfg_c["blur_sigma_min_px"], cfg_c["blur_sigma_share"] * max(part.shape[:2]))
        blurred = cv2.GaussianBlur(part, (0, 0), sigma)
        review[others.astype(bool)] = blurred[others.astype(bool)]
    img = Image.fromarray(review)
    s = min(1.0, cfg_c["review_long_side_px"] / max(img.size))
    if s < 1.0:
        img = img.resize((round(img.width * s), round(img.height * s)), Image.LANCZOS)
    return img, n


def leaves_v2(fid: str, canopies: list[dict]) -> list[dict]:
    doc = kernels.load_json(common.REPO_ROOT / "data" / "proposals" / "foliage_box_v1" / "leaf_instances_v2" / f"{fid}.json")
    return [{"polygons": l["polygons"], "owner": leaf_instances.owner_canopy(l["box"], canopies)} for l in doc["leaves"]]


def leaves_human(stem: str, canopies: list[dict]) -> list[dict] | None:
    """The owner's saved answer of the foliage_leaf_mask page, or None when the photo has none."""
    path = common.REPO_ROOT / "data" / "labels" / "foliage_leaf_mask" / "human" / f"photos-1-001__{stem}.json"
    if not path.is_file():
        return None
    answer = json.loads(path.read_text(encoding="utf-8"))
    out = []
    for o in answer.get("objects", []):
        if o.get("cls") == "canopy" or not o.get("polygons") or o.get("verdict") in EXCLUDED_VERDICTS:
            continue
        out.append({"polygons": o["polygons"], "owner": leaf_instances.owner_canopy(masks.polygons_box(o["polygons"]), canopies)})
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--masks", choices=["v2", "human"], required=True)
    parser.add_argument("--out", help="folder name under data/crops/foliage_canopy_v1 (default review_<masks>_<yymmdd>)")
    args = parser.parse_args(argv)
    cfg = run.load()
    cc = cfg["canopy_crops"]
    root = common.REPO_ROOT / cc["out_dir"]
    out = root / (args.out or f"review_{args.masks}_{datetime.now():%y%m%d}")
    out.mkdir(parents=False, exist_ok=False)
    photos = {p["file_id"]: p for p in kernels.load_json(run.run_dir(cfg) / "photos.json")["photos"]}
    merged = kernels.load_json(run.canopy_boxes_path(cfg))["photos"]
    with open(root / "crops.csv", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    cache, made, skipped = {}, 0, 0
    for r in rows:
        fid = r["photo_id"]
        if fid not in cache:
            canopies = merged[fid]["canopies"]
            cache = {fid: leaves_v2(fid, canopies) if args.masks == "v2" else leaves_human(photos[fid]["stem"], canopies)}
        leaves = cache[fid]
        if leaves is None:  # no human answer for this photo: no copy (the v2 copy stays the one to use)
            skipped += 1
            continue
        crop = [int(r["crop_x1"]), int(r["crop_y1"]), int(r["crop_x2"]), int(r["crop_y2"])]
        part = np.asarray(Image.open(root / f"{r['crop_id']}.png").convert("RGB"))
        img, _ = review_copy(part, crop, leaves, r["canopy_id"], cc)
        img.save(out / f"{r['crop_id']}.jpg", quality=cc["review_jpeg_quality"])
        made += 1
    run.log(cfg, f"canopy crop review copies remade from {args.masks} masks", f"{made} made, {skipped} skipped (no answer) -> {out.relative_to(common.REPO_ROOT).as_posix()}")
    print(json.dumps({"out": out.as_posix(), "made": made, "skipped_no_answer": skipped}))


if __name__ == "__main__":
    main()
