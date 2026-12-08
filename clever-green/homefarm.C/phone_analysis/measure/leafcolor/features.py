"""객체 하나(캐노피든 잎이든)에서 뽑는 특징 — 색과 공간.

탐지 결과를 **대체하지 않는다.** 모델이 낸 박스를 그대로 받아, 그 박스가
가리키는 픽셀에서 색을 재고 박스 자체의 기하를 정리해 붙일 뿐이다. 여기서
나온 값은 뒤의 `similarity`·`associate` 가 **보조 근거로만** 쓴다.

## 색 특징 (color_features)

`color.analyze()` 를 그대로 쓴다 — 마스크 안쪽 픽셀만 센다는 약속이 거기 있다.
평균 RGB 뿐 아니라 히스토그램까지 내는 이유는, 색 분포 자체를 비교해야 하기
때문이다. 평균만 보면 '위쪽은 노랗고 아래쪽은 초록인 잎'과 '전체가 연두인 잎'이
같은 값으로 나온다.

## 공간 특징 (spatial_features)

박스 좌표·크기·중심을 픽셀과 **정규화(0~1)** 두 벌로 낸다. 정규화 값이 있어야
해상도가 다른 사진끼리 비교되고, 나중에 학습에 넣을 때도 그대로 쓸 수 있다.

## 쌍 특징 (pair_spatial)

IoU 하나로는 겹침을 판단할 수 없다는 게 이 프로젝트에서 이미 겪은 일이다.
그래서 IoU 와 함께 **포함비(작은 쪽이 큰 쪽에 얼마나 들어갔나)**, 중심 거리,
크기비를 같이 낸다. 캐노피가 캐노피를 품는 경우(작은 포기가 큰 포기 박스 안에
들어앉음)는 IoU 가 낮은데도 포함비가 1 에 가까워서, 이 둘을 갈라 봐야 한다.
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Sequence

import numpy as np

from . import color as color_mod


# --------------------------------------------------------------------------- 색
def color_features(rgb: np.ndarray, mask: np.ndarray, *,
                   bins: int = color_mod.HIST_BINS,
                   drop_specular: bool = True,
                   white_ref: Optional[Sequence[float]] = None) -> Dict:
    """마스크 안쪽 픽셀만으로 색 특징 한 벌.

    HSV 히스토그램도 같이 낸다 — RGB 히스토그램은 밝기가 섞여 있어서, 조명이
    조금만 달라도 분포가 통째로 밀린다. H 히스토그램은 그 영향을 덜 받아
    '색조가 같은가'를 묻기에 낫다.
    """
    out = color_mod.analyze(rgb, mask, bins=bins, drop_specular=drop_specular,
                            white_ref=np.array(white_ref) if white_ref else None)
    px = color_mod.valid_pixels(rgb, mask, drop_specular=drop_specular)
    out["hist_hsv"] = hsv_histograms(px, bins=bins)
    return out


def hsv_histograms(px: np.ndarray, bins: int = color_mod.HIST_BINS) -> Dict[str, list]:
    """H(0~360)·S(0~1)·V(0~1) 히스토그램. 개수로 담는다."""
    out: Dict[str, list] = {}
    if px.size == 0:
        return {"h": [0] * bins, "s": [0] * bins, "v": [0] * bins}
    hsv = color_mod.rgb_to_hsv(px / 255.0)
    for i, (name, hi) in enumerate((("h", 360.0), ("s", 1.0), ("v", 1.0))):
        cnt, _ = np.histogram(hsv[:, i], bins=bins, range=(0.0, hi))
        out[name] = [int(c) for c in cnt]
    return out


def normalized_hist(hist: Sequence[float]) -> np.ndarray:
    """개수 → 확률. 합이 0 이면 균등으로 둔다(비교에서 중립이 되도록)."""
    a = np.asarray(hist, dtype=np.float64)
    s = a.sum()
    return a / s if s > 0 else np.full(a.shape, 1.0 / max(1, a.size))


# --------------------------------------------------------------------------- 공간
def spatial_features(box: Dict, image_w: int, image_h: int) -> Dict:
    """박스 하나의 기하. 픽셀 값과 0~1 정규화 값을 함께 낸다."""
    x1, y1, x2, y2 = float(box["x1"]), float(box["y1"]), float(box["x2"]), float(box["y2"])
    w, h = max(0.0, x2 - x1), max(0.0, y2 - y1)
    cx, cy = (x1 + x2) / 2.0, (y1 + y2) / 2.0
    W, H = float(max(1, image_w)), float(max(1, image_h))
    return {
        "bbox": [round(x1, 1), round(y1, 1), round(x2, 1), round(y2, 1)],
        "bbox_norm": [round(x1 / W, 5), round(y1 / H, 5),
                      round(x2 / W, 5), round(y2 / H, 5)],
        "bbox_w": round(w, 1), "bbox_h": round(h, 1),
        "bbox_w_norm": round(w / W, 5), "bbox_h_norm": round(h / H, 5),
        "bbox_area": round(w * h, 1),
        "bbox_area_norm": round((w * h) / (W * H), 7),
        "center_x": round(cx, 1), "center_y": round(cy, 1),
        "center_x_norm": round(cx / W, 5), "center_y_norm": round(cy / H, 5),
        # 긴 변/짧은 변. 잎이 어느 방향으로 눕든 같은 값이 나오게 한다
        "aspect": round(max(w, h) / min(w, h), 4) if min(w, h) > 0 else 1.0,
        "diag": round(math.hypot(w, h), 1),
        "image_w": int(image_w), "image_h": int(image_h),
    }


def mask_features(mask: np.ndarray, box_area_px: float) -> Dict:
    """마스크 자체의 생김새. 박스와 따로 봐야 하는 이유가 있다.

    잎은 길쭉한 타원이라 박스를 약 78%(=π/4) 채운다. 마스크가 박스를 거의 다
    채우면 배경까지 딸려온 것이고, 20% 도 안 되면 잎을 놓친 것이다. 이 비율
    하나로 마스크가 실패했는지 대충 걸러진다.

    solidity(마스크 넓이 ÷ 마스크를 감싸는 최소 박스 넓이)는 모양이 얼마나
    '통짜'인지 본다. 잎 하나면 높고, 여러 조각이 붙어 잡히면 낮다.
    """
    m = np.asarray(mask, dtype=bool)
    area = int(m.sum())
    out = {"mask_area_px": area,
           "mask_fill": round(area / box_area_px, 4) if box_area_px > 0 else 0.0}
    if area == 0:
        out.update({"mask_w": 0, "mask_h": 0, "mask_aspect": 1.0, "mask_solidity": 0.0,
                    "mask_cx_rel": 0.5, "mask_cy_rel": 0.5})
        return out
    ys, xs = np.nonzero(m)
    mw, mh = int(xs.max() - xs.min() + 1), int(ys.max() - ys.min() + 1)
    out.update({
        "mask_w": mw, "mask_h": mh,
        "mask_aspect": round(max(mw, mh) / min(mw, mh), 4) if min(mw, mh) > 0 else 1.0,
        "mask_solidity": round(area / float(mw * mh), 4),
        # 마스크 무게중심이 크롭 안 어디에 있나 (0~1). 박스가 잎에서 밀려 있으면 치우친다
        "mask_cx_rel": round(float(xs.mean()) / max(1, m.shape[1] - 1), 4),
        "mask_cy_rel": round(float(ys.mean()) / max(1, m.shape[0] - 1), 4),
    })
    return out


# --------------------------------------------------------------------------- 쌍
def iou(a: Dict, b: Dict) -> float:
    """겹친 넓이 ÷ 합친 넓이. main.py 의 _iou 와 같은 정의다."""
    ix1, iy1 = max(a["x1"], b["x1"]), max(a["y1"], b["y1"])
    ix2, iy2 = min(a["x2"], b["x2"]), min(a["y2"], b["y2"])
    iw, ih = max(0.0, ix2 - ix1), max(0.0, iy2 - iy1)
    inter = iw * ih
    if inter <= 0:
        return 0.0
    aa = (a["x2"] - a["x1"]) * (a["y2"] - a["y1"])
    ab = (b["x2"] - b["x1"]) * (b["y2"] - b["y1"])
    union = aa + ab - inter
    return float(inter / union) if union > 0 else 0.0


def intersection_over_min(a: Dict, b: Dict) -> float:
    """겹친 넓이 ÷ **작은 쪽** 넓이 = 포함비.

    IoU 와 갈라 봐야 한다. 작은 캐노피가 큰 캐노피 안에 통째로 들어앉으면
    IoU 는 넓이 차 때문에 낮은데 포함비는 1 이다. 이 둘을 한 숫자로 뭉개면
    '들어앉은 이웃 포기'와 '따로 떨어진 포기'가 구별이 안 된다.
    """
    ix1, iy1 = max(a["x1"], b["x1"]), max(a["y1"], b["y1"])
    ix2, iy2 = min(a["x2"], b["x2"]), min(a["y2"], b["y2"])
    inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
    if inter <= 0:
        return 0.0
    aa = (a["x2"] - a["x1"]) * (a["y2"] - a["y1"])
    ab = (b["x2"] - b["x1"]) * (b["y2"] - b["y1"])
    lo = min(aa, ab)
    return float(inter / lo) if lo > 0 else 0.0


def pair_spatial(a: Dict, b: Dict, image_w: int = 0, image_h: int = 0) -> Dict:
    """두 박스 사이의 공간 관계."""
    acx, acy = (a["x1"] + a["x2"]) / 2, (a["y1"] + a["y2"]) / 2
    bcx, bcy = (b["x1"] + b["x2"]) / 2, (b["y1"] + b["y2"]) / 2
    d = math.hypot(acx - bcx, acy - bcy)
    da = math.hypot(a["x2"] - a["x1"], a["y2"] - a["y1"])
    db = math.hypot(b["x2"] - b["x1"], b["y2"] - b["y1"])
    aa = (a["x2"] - a["x1"]) * (a["y2"] - a["y1"])
    ab = (b["x2"] - b["x1"]) * (b["y2"] - b["y1"])
    out = {
        "iou": round(iou(a, b), 4),
        "io_min": round(intersection_over_min(a, b), 4),
        "center_dist": round(d, 1),
        # 두 박스 크기로 나눈 거리. 큰 잎끼리 100px 은 가깝고 작은 잎끼리는 멀다
        "center_dist_rel": round(d / (0.5 * (da + db)), 4) if (da + db) > 0 else 0.0,
        "area_ratio": round(min(aa, ab) / max(aa, ab), 4) if max(aa, ab) > 0 else 0.0,
    }
    if image_w and image_h:
        out["center_dist_norm"] = round(d / math.hypot(image_w, image_h), 5)
    return out


def neighbor_features(box: Dict, others: List[Dict], image_w: int = 0,
                      image_h: int = 0, top: int = 3) -> Dict:
    """이 박스와 가장 많이 겹치는/가까운 이웃 몇 개를 요약한다.

    사양서의 '다른 BBox 와의 IoU', '다른 객체와의 중심점 거리'가 이것이다.
    전부 저장하면 N² 이라 표가 터지므로, 상위 몇 개만 남기고 나머지는 최대·개수로
    줄인다. 필요하면 `similarity.pairwise_table()` 로 전체를 따로 낼 수 있다.
    """
    rows = []
    for i, o in enumerate(others):
        if o is box:
            continue
        rows.append((i, pair_spatial(box, o, image_w, image_h)))
    if not rows:
        return {"n_overlap": 0, "max_iou": 0.0, "max_io_min": 0.0,
                "nearest_dist": None, "neighbors": []}
    by_iou = sorted(rows, key=lambda r: -r[1]["iou"])
    by_dist = sorted(rows, key=lambda r: r[1]["center_dist"])
    return {
        "n_overlap": sum(1 for _, r in rows if r["iou"] > 0),
        "max_iou": by_iou[0][1]["iou"],
        "max_io_min": max(r["io_min"] for _, r in rows),
        "nearest_dist": by_dist[0][1]["center_dist"],
        "neighbors": [{"index": i, **r} for i, r in by_iou[:top]],
    }
