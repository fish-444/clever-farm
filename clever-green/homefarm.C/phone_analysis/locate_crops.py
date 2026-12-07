"""Find where the crops of a Roboflow "isolated object" export sit in their original photos.

Why: the Roboflow `canopy seg` export holds one image per plant: the bounding box of a human-drawn
canopy outline, cut out of the original photo, stretched to a fixed size, black outside the outline.
The position of each cut-out in the original photo is not recorded. This tool recovers it, so that
the human-drawn canopy outlines can be offered as canopy boxes on the original photos (decision C21).

How, per crop: SIFT keypoints of the crop (inside its outline only) and of the original photo are
matched (ratio test), an affine map crop -> photo is fitted with RANSAC, and the fit is checked by
warping the photo back onto the crop and correlating the two inside the outline (`match_score`, a
zero-mean normalised correlation, 1 = identical). A crop is accepted when the map is a plain
stretch (no flip, little rotation or shear), has at least `min_inliers` inliers and a `match_score`
of at least `min_score`; the others are listed with the reason. Overlapping results for the same
photo (IoU above `duplicate_iou`) are reduced to the better one.
The located boxes are proposals: the owner checks or corrects them on the label page.

Output: `paths.canopy_boxes_json`, `{"photos": {<photo stem, lower case>: [{"box", "polygon",
"match_score", "inliers", "roboflow_class", "crop_file", "export_id", "export_version"}]}}`,
merged with what the file already holds for other exports. `raw/` and the export are only read.

Use: python -m phone_analysis.locate_crops --config config/config.json --export <export id> --session <session>
"""

import argparse
import json
from collections import Counter
from pathlib import Path

import cv2
import numpy as np

from phone_analysis import common, sources
from phone_analysis.common import EXIT_BAD_CONFIG, EXIT_OK, ToolError

TOOL = "locate_crops"


def _iou(a: list[float], b: list[float]) -> float:
    ix, iy = max(0.0, min(a[2], b[2]) - max(a[0], b[0])), max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    return inter / max((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter, 1e-9)


def photo_features(photo_gray: np.ndarray) -> tuple:
    """SIFT keypoints and descriptors of a photo (computed once per photo, used for all its crops)."""
    return cv2.SIFT_create().detectAndCompute(photo_gray, None)


def locate(photo_gray: np.ndarray, crop_gray: np.ndarray, crop_mask: np.ndarray, cfg: dict, features: tuple | None = None) -> dict:
    """Fit the affine map crop -> photo. -> {"ok": bool, "reason", "matrix" (2 x 3), "inliers", "match_score"}.

    photo_gray, crop_gray: uint8 images; crop_mask: bool, the part of the crop that shows the photo.
    features: `photo_features(photo_gray)`, when already computed.
    """
    kp_crop, des_crop = cv2.SIFT_create().detectAndCompute(crop_gray, crop_mask.astype(np.uint8) * 255)
    kp_photo, des_photo = features or photo_features(photo_gray)
    if des_crop is None or des_photo is None or len(kp_crop) < cfg["min_inliers"]:
        return {"ok": False, "reason": "too_few_keypoints", "inliers": 0, "match_score": None}
    pairs = cv2.BFMatcher(cv2.NORM_L2).knnMatch(des_crop, des_photo, k=2)
    good = [p[0] for p in pairs if len(p) == 2 and p[0].distance < cfg["ratio"] * p[1].distance]
    if len(good) < cfg["min_inliers"]:
        return {"ok": False, "reason": "too_few_matches", "inliers": len(good), "match_score": None}
    src = np.float32([kp_crop[m.queryIdx].pt for m in good])
    dst = np.float32([kp_photo[m.trainIdx].pt for m in good])
    matrix, inlier_mask = cv2.estimateAffine2D(src, dst, method=cv2.RANSAC, ransacReprojThreshold=cfg["ransac_px"])
    inliers = int(inlier_mask.sum()) if inlier_mask is not None else 0
    if matrix is None or inliers < cfg["min_inliers"]:
        return {"ok": False, "reason": "no_consistent_map", "inliers": inliers, "match_score": None}
    (a, b), (c, d) = matrix[0, :2], matrix[1, :2]
    if a <= 0 or d <= 0 or abs(b) > cfg["max_shear"] * a or abs(c) > cfg["max_shear"] * d:
        return {"ok": False, "reason": "not_a_plain_stretch", "inliers": inliers, "match_score": None, "matrix": matrix}
    # check: bring the photo onto the crop's grid and compare inside the outline
    back = cv2.warpAffine(photo_gray, matrix, (crop_gray.shape[1], crop_gray.shape[0]), flags=cv2.INTER_AREA | cv2.WARP_INVERSE_MAP)
    x, y = crop_gray[crop_mask].astype(np.float64), back[crop_mask].astype(np.float64)
    x, y = x - x.mean(), y - y.mean()
    denom = np.sqrt((x * x).sum() * (y * y).sum())
    score = float((x * y).sum() / denom) if denom > 0 else 0.0
    ok = score >= cfg["min_score"]
    return {"ok": ok, "reason": None if ok else "low_match_score", "inliers": inliers, "match_score": score, "matrix": matrix}


def map_points(matrix: np.ndarray, points: np.ndarray, scale: float) -> np.ndarray:
    """Crop points (N x 2) -> photo pixels; `scale` is working photo / original photo."""
    return (points @ matrix[:, :2].T + matrix[:, 2]) / scale


def run(args: argparse.Namespace) -> tuple[int, dict]:
    config = common.load(args.config)
    cfg = config["locate_crops"]
    kind, export_dir = sources.resolve(config, args.export)
    session_kind, session_dir = sources.resolve(config, args.session)
    if kind != "roboflow" or session_kind != "phone":
        raise ToolError(EXIT_BAD_CONFIG, "--export must be a Roboflow export and --session a phone session")
    originals = {p.stem.lower(): p for p in (session_dir / "raw").iterdir() if p.is_file()}

    crops = []  # (original stem, crop path, annotation, class name, export version)
    for coco_path in sorted(export_dir.rglob("_annotations.coco.json")):
        coco = json.loads(coco_path.read_text(encoding="utf-8"))
        names = {c["id"]: c["name"] for c in coco["categories"]}
        version = (coco.get("info") or {}).get("version")
        by_image = {}
        for ann in coco["annotations"]:
            by_image.setdefault(ann["image_id"], []).append(ann)
        for image in coco["images"]:
            original = Path((image.get("extra") or {}).get("name") or image["file_name"].split("_jpg.rf.")[0]).stem.lower()
            for ann in by_image.get(image["id"], []):
                crops.append((original, coco_path.parent / image["file_name"], ann, names[ann["category_id"]], version))

    located, not_located, per_pass = {}, [], []
    crops.sort(key=lambda item: (item[0], item[1].name))  # photo by photo
    todo = []
    for crop in crops:
        original, crop_path, ann = crop[:3]
        entry = {"crop_file": crop_path.relative_to(export_dir).as_posix(), "original": original}
        if original not in originals:
            not_located.append({**entry, "reason": "original_not_in_session"})
        elif not isinstance(ann["segmentation"], list) or not ann["segmentation"]:
            not_located.append({**entry, "reason": "outline_is_not_a_polygon"})
        else:
            todo.append(crop)
    # one pass per working size: a crop that a coarse photo cannot place (a small plant) is tried again on a
    # finer photo. The acceptance test is the same in every pass.
    for work_px in cfg["work_px"]:
        cache, failed, found = {}, [], 0
        for crop in todo:
            original, crop_path, ann, cls, version = crop
            if original not in cache:
                cache.clear()  # one photo at a time in memory
                rgb = np.asarray(common.read_image(originals[original]).convert("RGB"))
                scale = min(1.0, work_px / max(rgb.shape[:2]))
                small = cv2.resize(rgb, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale < 1 else rgb
                gray = cv2.cvtColor(small, cv2.COLOR_RGB2GRAY)
                cache[original] = (gray, scale, (rgb.shape[1], rgb.shape[0]), photo_features(gray))
            photo_gray, scale, (width, height), features = cache[original]
            crop_gray = cv2.cvtColor(np.asarray(common.read_image(crop_path).convert("RGB")), cv2.COLOR_RGB2GRAY)
            polygon = np.asarray(max(ann["segmentation"], key=len), np.float64).reshape(-1, 2)
            mask = np.zeros(crop_gray.shape, np.uint8)
            cv2.fillPoly(mask, [np.round(polygon).astype(np.int32)], 1)
            result = locate(photo_gray, crop_gray, mask.astype(bool), cfg, features)
            if not result["ok"]:
                failed.append((crop, result))
                continue
            outline = map_points(result["matrix"], polygon, scale)
            outline[:, 0] = np.clip(outline[:, 0], 0, width)
            outline[:, 1] = np.clip(outline[:, 1], 0, height)
            box = [float(outline[:, 0].min()), float(outline[:, 1].min()), float(outline[:, 0].max()), float(outline[:, 1].max())]
            found += 1
            located.setdefault(original, []).append({
                "box": [round(v, 1) for v in box], "polygon": [[round(x, 1), round(y, 1)] for x, y in outline],
                "match_score": round(result["match_score"], 3), "inliers": result["inliers"], "roboflow_class": cls,
                "crop_file": crop_path.relative_to(export_dir).as_posix(), "export_id": export_dir.name, "export_version": version,
                "work_px": work_px})
        per_pass.append({"work_px": work_px, "tried": len(todo), "located": found})
        todo = [crop for crop, _ in failed]
    for crop, result in failed if cfg["work_px"] else []:
        not_located.append({"crop_file": crop[1].relative_to(export_dir).as_posix(), "original": crop[0], "reason": result["reason"],
                            "inliers": result["inliers"],
                            "match_score": None if result["match_score"] is None else round(result["match_score"], 3)})

    duplicates = 0
    for original, items in located.items():  # the same plant found twice: keep the better match
        items.sort(key=lambda e: -e["match_score"])
        kept = []
        for item in items:
            if any(_iou(item["box"], k["box"]) > cfg["duplicate_iou"] for k in kept):
                duplicates += 1
            else:
                kept.append(item)
        located[original] = kept

    out_path = common.repo_path(config["paths"]["canopy_boxes_json"])
    doc = json.loads(out_path.read_text(encoding="utf-8")) if out_path.is_file() else {"photos": {}}
    for stem, items in doc["photos"].items():  # replace this export's entries, keep the others
        doc["photos"][stem] = [e for e in items if e.get("export_id") != export_dir.name]
    for stem, items in located.items():
        doc["photos"].setdefault(stem, []).extend(items)
    doc["photos"] = {stem: items for stem, items in sorted(doc["photos"].items()) if items}
    doc["note"] = ("canopy boxes located in the original photos by phone_analysis.locate_crops; human outlines whose position "
                   "was found by matching: proposals for the owner to check; pixels of the original photo, EXIF orientation applied")
    doc["parameters"] = {k: v for k, v in cfg.items() if not k.startswith("_")}
    out_path.parent.mkdir(parents=True, exist_ok=True)
    common.write_json(out_path, doc)

    scores = sorted(e["match_score"] for items in located.values() for e in items)
    return EXIT_OK, {"export": export_dir.name, "session": session_dir.name, "crops": len(crops),
                     "located": sum(len(v) for v in located.values()), "passes": per_pass, "duplicates_removed": duplicates,
                     "photos_with_boxes": len(located), "boxes_per_photo": dict(sorted(Counter(len(v) for v in located.values()).items())),
                     "match_score": {"min": scores[0], "median": scores[len(scores) // 2], "max": scores[-1]} if scores else None,
                     "not_located": len(not_located), "not_located_reasons": dict(Counter(e["reason"] for e in not_located)),
                     "not_located_list": not_located[:40], "canopy_boxes_json": out_path.as_posix()}


def main(argv: list[str] | None = None) -> int:
    parser = common.make_parser(TOOL, "Locate the crops of an isolated-object Roboflow export in the original photos.")
    parser.add_argument("--export", required=True, help="Roboflow export: a folder or its id")
    parser.add_argument("--session", required=True, help="phone session holding the original photos")
    return common.run_cli(TOOL, parser, run, argv)


if __name__ == "__main__":
    raise SystemExit(main())
