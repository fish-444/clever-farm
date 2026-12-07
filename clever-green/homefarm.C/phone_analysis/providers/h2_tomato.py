"""`h2_tomato`: tomato leaflet masks from H2 = M1 (YOLO11s-seg) + the leaflet-tuned SAM 2.1 tiny v5.

Credit: copied and cut down from Tomato 3D `tomato3d/leafseg/hybrid.py` (read 2026-11-23), with
`_solidity` / `_to_grid` from `tomato3d/leafseg/engine.py` and `_dt_max` from `variant_d.py`.
Nothing is imported from Tomato 3D and nothing there is edited. The constants are its declared
ones (config `providers.h2_tomato.constants`, tag `from_tomato3d_hybrid`).

What is kept: M1 sliced inference with crop mask-IoU NMS, the H2 prompt per M1 instance (padded
box + one positive point at the distance-transform maximum + negatives at up to `n_neg_m1` other
M1 instances centred in the box), the mask choice (predicted IoU x solidity), the merged-blade
suspect drop, the same-leaflet merge and the M1 fallback.

What is NOT here, because it needs per-photo layers that only exist for the Tomato 3D tray runs
(foreground layer, rachis skeleton, per-photo size floor, Roboflow v4 detections): the too-small,
low-foreground and rachis rejections, the rachis negative points and the T1 occlusion tail.
So this is a reduced H2, and it has never been scored on phone photos. Its output is a proposal
for the `tomato_leaf_check` page, nothing more.
"""

import time

import cv2
import numpy as np
from PIL import Image

from phone_analysis import masks as masks_mod
from phone_analysis import segcopy
from phone_analysis.common import EXIT_BAD_CONFIG, ToolError, repo_path
from phone_analysis.providers import sam

OMITTED = ["too_small floor", "low_foreground", "rachis rejection", "rachis negative points", "T1 occlusion tail"]


def _iou_box(a, b) -> float:
    ix = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    return inter / max((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter, 1e-9)


def _crop_iou(a: dict, b: dict) -> float:
    x0, y0 = min(a["box"][0], b["box"][0]), min(a["box"][1], b["box"][1])
    x1, y1 = max(a["box"][2], b["box"][2]), max(a["box"][3], b["box"][3])
    ma = np.zeros((y1 - y0, x1 - x0), bool)
    mb = np.zeros_like(ma)
    ma[a["box"][1] - y0:a["box"][3] - y0, a["box"][0] - x0:a["box"][2] - x0] = a["crop"]
    mb[b["box"][1] - y0:b["box"][3] - y0, b["box"][0] - x0:b["box"][2] - x0] = b["crop"]
    return float((ma & mb).sum() / max((ma | mb).sum(), 1))


def m1_detect(model, rgb: np.ndarray, c: dict) -> list[dict]:
    """M1 on overlapping tiles (last row / column aligned to the edge), then crop mask-IoU NMS."""
    tile, stride = c["tile"], c["stride"]
    height, width = rgb.shape[:2]
    ys = list(range(0, max(height - tile, 0) + 1, stride))
    xs = list(range(0, max(width - tile, 0) + 1, stride))
    if ys[-1] + tile < height:
        ys.append(height - tile)
    if xs[-1] + tile < width:
        xs.append(width - tile)
    cands = []
    for y0 in ys:
        for x0 in xs:
            part = np.ascontiguousarray(rgb[y0:y0 + tile, x0:x0 + tile])
            result = model.predict(part[:, :, ::-1], imgsz=c["imgsz"], conf=c["m1_score"], iou=0.7, max_det=300,
                                   retina_masks=True, verbose=False, device="cpu")[0]
            if result.masks is None or not len(result.masks):
                continue
            for mask, score in zip(result.masks.data.cpu().numpy() > 0.5, result.boxes.conf.cpu().numpy()):
                my, mx = np.nonzero(mask)
                if not len(mx):
                    continue
                by0, by1, bx0, bx1 = my.min(), my.max() + 1, mx.min(), mx.max() + 1
                cands.append({"score": float(score), "crop": mask[by0:by1, bx0:bx1].copy(),
                              "box": [int(x0 + bx0), int(y0 + by0), int(x0 + bx1), int(y0 + by1)]})
    cands.sort(key=lambda cand: -cand["score"])
    kept = []
    for cand in cands:
        if all(_iou_box(cand["box"], k["box"]) == 0 or _crop_iou(cand, k) <= c["tile_nms"] for k in kept):
            kept.append(cand)
    return kept


def _solidity(mask: np.ndarray) -> float:
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), 8)
    if count <= 1:
        return 0.0
    part = (labels == 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))).astype(np.uint8)
    contours, _ = cv2.findContours(part, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    hull_area = cv2.contourArea(cv2.convexHull(np.vstack(contours)))
    return float(part.sum() / hull_area) if hull_area > 0 else 0.0


def _to_grid(full: np.ndarray, gshape: tuple[int, int]) -> np.ndarray:
    return cv2.resize(full.astype(np.float32), (gshape[1], gshape[0]), interpolation=cv2.INTER_AREA) >= 0.5


def _dt_max(region: np.ndarray) -> np.ndarray:
    dt = cv2.distanceTransform(region.astype(np.uint8), cv2.DIST_L2, 5)
    y, x = np.unravel_index(int(np.argmax(dt)), dt.shape)
    return np.array([[x, y]], np.float32)


def padded_box(box, hw, pad: float) -> list[float]:
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    return [max(0.0, x0 - pad * w), max(0.0, y0 - pad * h), min(float(hw[1]), x1 + pad * w), min(float(hw[0]), y1 + pad * h)]


def merge_and_clean(cands: list[dict | None], m1: list[dict], c: dict) -> list[dict]:
    """SAM outputs per M1 instance -> kept masks: merged-blade suspects dropped, same-leaflet masks
    merged (greedy by predicted IoU), and M1's own mask used where SAM gave nothing usable."""
    live = [cand for cand in cands if cand is not None]
    areas = np.array([cand["mask"].sum() for cand in live])
    median = float(np.median(areas)) if len(areas) else 0.0
    centres = []
    for cand in live:
        ys, xs = np.nonzero(cand["mask"])
        centres.append((int(ys.mean()), int(xs.mean())))
    singles = []
    for k, cand in enumerate(live):
        inside = sum(1 for j, (cy, cx) in enumerate(centres) if j != k and cand["mask"][cy, cx])
        if not (median and cand["mask"].sum() > c["big_x_median"] * median and inside >= 2):
            singles.append(cand)
    singles.sort(key=lambda cand: -cand["iou_pred"])
    kept = []
    for cand in singles:
        area = cand["mask"].sum()
        host = None
        for k in kept:
            inter = (cand["mask"] & k["mask"]).sum()
            if (inter / max((cand["mask"] | k["mask"]).sum(), 1) >= c["merge_iou"]
                    or inter / max(min(area, k["mask"].sum()), 1) >= c["merge_cover"]):
                host = k
                break
        if host is None:
            cand["merged_from"] = [cand["m1"]]
            kept.append(cand)
        else:
            host["merged_from"].append(cand["m1"])
    absorbed = {index for k in kept for index in k["merged_from"]}
    for i in sorted(range(len(m1)), key=lambda i: -m1[i]["score"]):
        if i in absorbed:
            continue
        grid = m1[i]["grid"]
        area = grid.sum()
        if area and all((grid & k["mask"]).sum() <= c["fallback_overlap"] * min(area, k["mask"].sum()) for k in kept):
            kept.append({"m1": i, "mask": grid, "score": m1[i]["score"], "iou_pred": None, "source": "M1_fallback",
                         "merged_from": [i]})
    return kept


class H2Tomato:
    name = "h2_tomato"

    def __init__(self, config: dict) -> None:
        self.cfg = config["providers"]["h2_tomato"]
        self.polygon = config["proposals"]
        self.segcopy = config["segcopy"]  # the model sees the segmentation copy (full size here); numbers are never read from it
        sam_cfg = config["providers"]["sam"]
        weights = repo_path(self.cfg["m1_weights"])
        if not weights.is_file():
            raise ToolError(EXIT_BAD_CONFIG, f"M1 weights not found: {weights}")
        m1_sha = sam.file_sha256(weights)
        if self.cfg["m1_sha256"] and m1_sha != self.cfg["m1_sha256"]:
            raise ToolError(EXIT_BAD_CONFIG, f"M1 weights sha256 differs from the config: {weights}")
        try:
            from ultralytics import YOLO
        except ImportError as exc:
            raise ToolError(EXIT_BAD_CONFIG, f"ultralytics cannot be imported ({exc}); see README 'SAM on this PC'") from exc
        self.m1 = YOLO(str(weights))
        self.sam_model, sam_sha = sam.load_model(sam_cfg["repository"], sam_cfg["runtime"], self.cfg["sam_checkpoint"],
                                                 self.cfg["sam_sha256"], self.cfg["sam_model_config"], sam_cfg["threads"])
        self.info = {"model": "H2 reduced: M1 YOLO11s-seg + SAM 2.1 tiny leaflet v5 (Tomato 3D)", "public_untuned": False,
                     "tuned_on": "Tomato 3D tray and dwt photos, not phone photos", "weights_sha256": {"m1": m1_sha, "sam_v5": sam_sha},
                     "omitted_from_h2": OMITTED, "segmentation_copy": segcopy.describe(self.segcopy)}

    def detect(self, image: Image.Image, prompts: list[dict] | None = None) -> dict:
        import torch
        from sam2.sam2_image_predictor import SAM2ImagePredictor

        c = self.cfg["constants"]
        rgb, _ = segcopy.make(image, None, self.segcopy)
        height, width = rgb.shape[:2]
        scale = min(1.0, c["grid_max_px"] / max(height, width))
        gshape = (round(height * scale), round(width * scale))
        start = time.time()
        m1 = []
        for inst in m1_detect(self.m1, rgb, c):
            x0, y0, x1, y1 = inst["box"]
            full = np.zeros((height, width), bool)
            full[y0:y1, x0:x1] = inst["crop"]
            grid = _to_grid(full, gshape)
            if grid.any():
                m1.append({"score": inst["score"], "box": inst["box"], "grid": grid,
                           "centre": [(x0 + x1) / 2, (y0 + y1) / 2]})
        m1_seconds = time.time() - start

        predictor = SAM2ImagePredictor(self.sam_model, max_hole_area=0, max_sprinkle_area=0)
        cands: list[dict | None] = []
        with torch.inference_mode():
            predictor.set_image(rgb)
            for i, inst in enumerate(m1):
                pbox = padded_box(inst["box"], (height, width), c["pad"])
                others = [j for j in range(len(m1)) if j != i and pbox[0] <= m1[j]["centre"][0] <= pbox[2]
                          and pbox[1] <= m1[j]["centre"][1] <= pbox[3]]
                others = sorted(others, key=lambda j: -m1[j]["score"])[:c["n_neg_m1"]]
                points = np.vstack([_dt_max(inst["grid"]) / scale] + [_dt_max(m1[j]["grid"]) / scale for j in others])
                labels = np.r_[1, np.zeros(len(others))].astype(np.int32)
                found, ious, _ = predictor.predict(box=np.asarray(pbox, np.float32), point_coords=points.astype(np.float32),
                                                   point_labels=labels, multimask_output=True)
                best = None
                for mask, iou in zip(found, ious):
                    grid = _to_grid(mask > 0, gshape)
                    score = float(iou) * _solidity(grid)
                    if best is None or score > best["score"]:
                        best = {"m1": i, "mask": grid, "score": score, "iou_pred": float(iou), "source": "H2_sam"}
                cands.append(best if best is not None and best["mask"].any() else None)

        boxes, out = [], []
        for cand in sorted(merge_and_clean(cands, m1, c), key=lambda k: -k["score"]):
            polygons = masks_mod.mask_to_polygons(cand["mask"], self.polygon["polygon_tolerance_px"],
                                                  self.polygon["min_part_share"])
            polygons = [[[x / scale, y / scale] for x, y in polygon] for polygon in polygons]
            if not polygons:
                continue
            x1, y1, x2, y2 = masks_mod.polygons_box(polygons)
            boxes.append({"cls": "leaflet", "conf": round(float(cand["score"]), 4), "x1": x1, "y1": y1, "x2": x2, "y2": y2,
                          "area": (x2 - x1) * (y2 - y1), "origin": cand["source"],
                          "m1_instances_merged": len(cand["merged_from"])})
            out.append(polygons)
        self.info.update(seconds_last_photo=round(time.time() - start, 1), m1_seconds_last_photo=round(m1_seconds, 1),
                         m1_instances_last_photo=len(m1))
        return {"boxes": boxes, "masks": out, "img_size": image.size}
