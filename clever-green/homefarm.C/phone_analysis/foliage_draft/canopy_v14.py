"""Section 1, step 1: the owner's Roboflow export v14 -> canopy-only training set, match list, human boxes.

Reads data/roboflow/find_old_leaf_v14_coco/ (a copy unzipped from the owner's Downloads zip; COCO, splits
train/valid/test). Only `canopy` annotations are used; every other class is dropped. No Roboflow call.
When the export folder is missing, `load` returns None and the run uses the zero-shot fallback for every photo.
"""

import json
import random
import re
from pathlib import Path

from phone_analysis import common

SPLITS = ("train", "valid", "test")
RF_NAME = re.compile(r"^(?P<stem>.+?)_(?:jpg|jpeg|png|heic)\.rf\.[0-9a-f]+\.(?:jpg|jpeg|png)$", re.IGNORECASE)


def original_stem(file_name: str, extra_name: str | None = None) -> str:
    """`IMG_7094_jpg.rf.<hash>.jpg` -> `IMG_7094` (or the stem of COCO `extra.name` when given)."""
    if extra_name:
        return Path(extra_name).stem
    hit = RF_NAME.match(Path(file_name).name)
    return hit.group("stem") if hit else Path(file_name).stem


def load(cfg: dict) -> dict | None:
    """-> {"images": [{"file", "stem", "split", "width", "height", "boxes": [[x1, y1, x2, y2]], "dropped_boxes"}],
    "counts": {...}} or None when the export folder is missing."""
    folder = common.REPO_ROOT / cfg["canopy"]["v14"]["folder"]
    if not folder.is_dir():
        return None
    min_side = cfg["canopy"]["v14"]["min_box_side_px"]
    images, counts = [], {"images": 0, "splits": {}, "canopy": 0, "canopy_degenerate": 0, "other_classes_dropped": 0}
    for split in SPLITS:
        path = folder / split / "_annotations.coco.json"
        if not path.is_file():
            continue
        coco = json.loads(path.read_text(encoding="utf-8"))
        canopy_ids = {c["id"] for c in coco["categories"] if c["name"] == "canopy"}
        by_image = {}
        for ann in coco["annotations"]:
            if ann["category_id"] not in canopy_ids:
                counts["other_classes_dropped"] += 1
                continue
            counts["canopy"] += 1
            x, y, w, h = ann["bbox"]
            if w < min_side or h < min_side:
                counts["canopy_degenerate"] += 1
                by_image.setdefault(ann["image_id"], {"boxes": [], "dropped": []})["dropped"].append([x, y, x + w, y + h])
                continue
            by_image.setdefault(ann["image_id"], {"boxes": [], "dropped": []})["boxes"].append([x, y, x + w, y + h])
        counts["splits"][split] = len(coco["images"])
        for img in coco["images"]:
            got = by_image.get(img["id"], {"boxes": [], "dropped": []})
            images.append({"file": f"{split}/{img['file_name']}", "stem": original_stem(img["file_name"], (img.get("extra") or {}).get("name")),
                           "split": split, "width": img["width"], "height": img["height"], "boxes": got["boxes"], "dropped_boxes": got["dropped"]})
    counts["images"] = len(images)
    return {"folder": folder, "images": images, "counts": counts}


def folds(names: list[str], k: int, seed: int) -> list[dict]:
    """Random k-fold: names sorted, shuffled with the seed, dealt round-robin."""
    keys = sorted(names)
    shuffled = keys[:]
    random.Random(seed).shuffle(shuffled)
    out = []
    for index in range(k):
        val = sorted(shuffled[index::k])
        out.append({"fold": index + 1, "val": val, "train": sorted(set(keys) - set(val))})
    return out


def match(export: dict, photos: list[dict], hashes_rf: dict, hashes_ours: dict, max_distance: int) -> list[dict]:
    """Roboflow image -> our photo: by stem first, else the nearest dHash within max_distance (unique).
    hashes_*: {name: bool array}. -> one row per Roboflow image."""
    from phone_analysis.foliage_draft import phash
    by_stem = {p["stem"].lower(): p for p in photos}
    rows = []
    for img in export["images"]:
        row = {"roboflow_file": img["file"], "roboflow_stem": img["stem"], "file_id": None, "how": None, "distance": None}
        photo = by_stem.get(img["stem"].lower())
        if photo is not None:
            row.update(file_id=photo["file_id"], how="file_name_stem")
            if img["file"] in hashes_rf and photo["file_id"] in hashes_ours:
                row["distance"] = phash.distance(hashes_rf[img["file"]], hashes_ours[photo["file_id"]])
        elif img["file"] in hashes_rf:
            ranked = sorted((phash.distance(hashes_rf[img["file"]], h), fid) for fid, h in hashes_ours.items())
            if ranked and ranked[0][0] <= max_distance and (len(ranked) == 1 or ranked[1][0] > ranked[0][0]):
                row.update(file_id=ranked[0][1], how="dhash", distance=ranked[0][0])
        rows.append(row)
    return rows


def human_boxes(img: dict, photo: dict) -> list[list[float]] | None:
    """The export's canopy boxes in our original-photo pixels. The export was auto-oriented and not resized, so the
    sizes must agree (same size: as is; same aspect within 1 %: scaled). Otherwise None (predictions are used)."""
    ow, oh = photo["orig_size"]
    if (img["width"], img["height"]) == (ow, oh):
        return [list(b) for b in img["boxes"]]
    if abs(img["width"] / img["height"] - ow / oh) <= 0.01 * (ow / oh):
        s = ow / img["width"]
        return [[v * s for v in b] for b in img["boxes"]]
    return None


def yolo_lines(img: dict) -> list[str]:
    """One class (0 = canopy), normalised centre / size."""
    lines = []
    for x1, y1, x2, y2 in img["boxes"]:
        cx, cy = (x1 + x2) / 2 / img["width"], (y1 + y2) / 2 / img["height"]
        w, h = (x2 - x1) / img["width"], (y2 - y1) / img["height"]
        lines.append(f"0 {cx:.6f} {cy:.6f} {w:.6f} {h:.6f}")
    return lines
