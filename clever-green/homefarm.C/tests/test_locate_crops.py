"""`locate_crops` on synthetic data: a textured "photo", plant cut-outs made the way the Roboflow
`canopy seg` export is (bounding box of an outline, stretched to 432 x 432, black outside the outline),
and the positions recovered from the images alone.
"""

import json

import cv2
import numpy as np
from PIL import Image

from phone_analysis import common, fill_photos_csv, locate_crops, new_session, propose
from test_step2 import call, proposal, repo  # noqa: F401  (repo is a fixture)

W, H = 1200, 900
PLANTS = {"IMG_1.jpg": [(150, 100, 520, 560), (640, 320, 1100, 800)], "IMG_2.jpg": [(300, 200, 900, 700)]}


def textured_photo(seed: int) -> np.ndarray:
    """Smooth random blobs with fine detail on top: enough structure for keypoints, like leaves and pots."""
    rng = np.random.default_rng(seed)
    coarse = cv2.resize(rng.integers(0, 256, (H // 40, W // 40, 3), dtype=np.uint8), (W, H), interpolation=cv2.INTER_CUBIC)
    fine = cv2.resize(rng.integers(0, 256, (H // 6, W // 6, 3), dtype=np.uint8), (W, H), interpolation=cv2.INTER_CUBIC)
    return cv2.addWeighted(coarse, 0.6, fine, 0.4, 0)


def cut_out(photo: np.ndarray, box: tuple) -> tuple[np.ndarray, list[float]]:
    """A 432 x 432 crop of the box, black outside an octagon, and the octagon as a flat COCO polygon."""
    x1, y1, x2, y2 = box
    crop = cv2.resize(photo[y1:y2, x1:x2], (432, 432), interpolation=cv2.INTER_AREA)
    outline = np.array([[130, 0], [302, 0], [432, 130], [432, 302], [302, 432], [130, 432], [0, 302], [0, 130]], np.int32)
    mask = np.zeros((432, 432), np.uint8)
    cv2.fillPoly(mask, [outline], 1)
    crop[mask == 0] = 0
    return crop, [float(v) for v in outline.reshape(-1)]


def build(repo: dict) -> dict:
    """A session of two photos and an export of three cut-outs (plus one whose original is not in the session)."""
    assert new_session.main(["--config", str(repo["config"]), "--session", "old"]) == 0
    session = repo["root"] / "data" / "phone" / "old"
    export = repo["root"] / "data" / "roboflow" / "canopy_v1" / "train"
    export.mkdir(parents=True)
    images, annotations = [], []
    for k, (name, boxes) in enumerate(PLANTS.items()):
        photo = textured_photo(k)
        Image.fromarray(photo).save(session / "raw" / name, quality=95)
        for box in boxes:
            crop, polygon = cut_out(photo, box)
            file_name = f"{name.replace('.', '_')}.rf.{len(images):04d}.jpg"
            Image.fromarray(crop).save(export / file_name, quality=90)
            images.append({"id": len(images), "file_name": file_name, "width": 432, "height": 432, "extra": {"name": name}})
            annotations.append({"id": len(annotations), "image_id": images[-1]["id"], "category_id": 1, "bbox": [0, 0, 432, 432],
                                "segmentation": [polygon]})
    stray, polygon = cut_out(textured_photo(9), (100, 100, 500, 500))
    Image.fromarray(stray).save(export / "IMG_9_jpg.rf.9999.jpg")
    images.append({"id": 99, "file_name": "IMG_9_jpg.rf.9999.jpg", "width": 432, "height": 432, "extra": {"name": "IMG_9.jpg"}})
    annotations.append({"id": 99, "image_id": 99, "category_id": 1, "bbox": [0, 0, 432, 432], "segmentation": [polygon]})
    common.write_json(export / "_annotations.coco.json", {"info": {"version": "1"}, "images": images, "annotations": annotations,
                                                          "categories": [{"id": 1, "name": "canopy-seg"}]})
    return {"session": session, "export": export.parent}


def iou(a, b) -> float:
    ix, iy = max(0, min(a[2], b[2]) - max(a[0], b[0])), max(0, min(a[3], b[3]) - max(a[1], b[1]))
    return ix * iy / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - ix * iy)


def test_cut_outs_are_found_in_their_original_photos(repo, capsys):
    made = build(repo)
    raw_before = {p.name: p.read_bytes() for p in (made["session"] / "raw").iterdir()}
    code, out = call(locate_crops, ["--config", str(repo["config"]), "--export", "canopy_v1", "--session", "old"], capsys)
    assert code == 0 and out["crops"] == 4 and out["located"] == 3 and out["photos_with_boxes"] == 2
    assert out["not_located_reasons"] == {"original_not_in_session": 1} and out["match_score"]["min"] > 0.9
    doc = json.loads((repo["root"] / "data" / "roboflow" / "canopy_boxes.json").read_text(encoding="utf-8"))
    for name, boxes in PLANTS.items():
        found = doc["photos"][name.split(".")[0].lower()]
        assert len(found) == len(boxes)
        for box in boxes:                                   # every true box is recovered almost exactly
            best = max(found, key=lambda e: iou(e["box"], box))
            assert iou(best["box"], box) > 0.95, (box, best["box"])
            assert best["roboflow_class"] == "canopy-seg" and best["export_id"] == "canopy_v1" and len(best["polygon"]) == 8
    assert {p.name: p.read_bytes() for p in (made["session"] / "raw").iterdir()} == raw_before
    # a second run replaces this export's entries instead of adding to them
    code, out = call(locate_crops, ["--config", str(repo["config"]), "--export", "canopy_v1", "--session", "old"], capsys)
    again = json.loads((repo["root"] / "data" / "roboflow" / "canopy_boxes.json").read_text(encoding="utf-8"))
    assert {k: len(v) for k, v in again["photos"].items()} == {"img_1": 2, "img_2": 1}


def test_a_crop_from_another_photo_is_refused():
    photo, other = textured_photo(1), textured_photo(2)
    crop, polygon = cut_out(other, (300, 200, 900, 700))
    mask = np.zeros((432, 432), np.uint8)
    cv2.fillPoly(mask, [np.asarray(polygon, np.int32).reshape(-1, 2)], 1)
    cfg = json.loads((common.REPO_ROOT / "config" / "config.example.json").read_text(encoding="utf-8"))["locate_crops"]
    result = locate_crops.locate(cv2.cvtColor(photo, cv2.COLOR_RGB2GRAY), cv2.cvtColor(crop, cv2.COLOR_RGB2GRAY), mask.astype(bool), cfg)
    assert result["ok"] is False and result["reason"] in ("too_few_matches", "no_consistent_map", "not_a_plain_stretch", "low_match_score")


def test_located_canopies_become_canopy_objects_of_the_proposals(repo, capsys):
    build(repo)
    assert call(fill_photos_csv, ["--config", str(repo["config"]), "--session", "old", "--crop", "foliage", "--plant-id", "unknown"], capsys)[0] == 0
    assert call(locate_crops, ["--config", str(repo["config"]), "--export", "canopy_v1", "--session", "old"], capsys)[0] == 0
    assert call(propose, ["--config", str(repo["config"]), "--task", "foliage_leaf_mask", "--source", "old", "--provider", "demo"], capsys)[0] == 0
    doc = proposal(repo, repo["root"] / "data" / "phone" / "old", "foliage_leaf_mask", "IMG_1")
    located = [o for o in doc["objects"] if o.get("origin") == "roboflow_canopy_seg_located"]
    assert len(located) == 2 and all(o["cls"] == "canopy" and o["polygons"] is None and o["score"] > 0.9 for o in located)
    assert doc["centre_plant"]["flag"] is None                 # the photo has canopies now
