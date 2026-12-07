"""두 객체가 '같은 것을 두 번 잡은 것'인지 '겹쳐 있는 서로 다른 것'인지 재는 곳.

## 왜 IoU 만으로는 안 되는가

알로카시아는 잎이 실제로 많이 겹친다. 겹침만 보고 지우면 서로 다른 잎을 중복으로
오인한다. 이 저장소는 이미 그 실패를 겪었다 — 캐노피를 겹침으로 정리했다가 한
사진에서 캐노피 10개 중 5개가 이웃에 흡수돼 화분이 9개에서 5개로 줄었다
(main.py 의 '캐노피 앵커' 주석). 그래서 캐노피 겹침 정리는 아예 껐다.

여기서 하려는 건 그 정리를 **되살리는 게 아니라**, 겹침 말고 다른 증거를 같이
보게 만드는 것이다.

## 합치는 방식 — 곱이지 합이 아니다

점수를 가중**평균**으로 합치면 "IoU 만 아주 높아도" 총점이 오른다. 그건 우리가
피하려던 바로 그 동작이다. 그래서 **가중 기하평균**(곱)으로 합친다:

    duplicate_score = overlap^w1 · appearance^w2 · shape^w3     (w 합 = 1)

곱이라 셋 중 하나만 0 에 가까워도 총점이 0 으로 내려간다. 즉 **"겹치고, 색도
같고, 모양도 같다"가 다 성립할 때만** 중복으로 본다. 겹치지만 색이 다르면
(= 서로 다른 잎이 포개진 정상 상황) 총점이 낮게 남는다.

## 임계값을 여기서 정하지 않는다

`compare()` 는 **점수와 근거만** 돌려주고 판정하지 않는다. 자르는 건
`decide()` 가 따로 하고, 그 문턱은 인자다. 라벨이 붙은 자료가 생기면
`evaluate()` 로 문턱과 가중치를 골라 넣으면 된다 — 지금 숫자를 박아 두면
나중에 자료가 생겨도 아무도 안 고친다.

`SCALES` 는 '거리 얼마면 반쯤 닮은 것으로 볼까'를 정하는 값이다. 이것도 눈대중
초기값이고, 튜닝 대상이라는 뜻으로 한곳에 모아 뒀다.
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

from .features import normalized_hist, pair_spatial

# 거리 → 유사도로 바꿀 때 쓰는 기준. sim = exp(-거리/scale) 라, scale 만큼
# 떨어지면 유사도가 1/e(≈0.37)로 떨어진다. **눈대중 초기값이다.**
SCALES = {
    "lab_de": 12.0,      # Lab ΔE. 사람이 "다른 색"이라 하는 경계가 대략 10~15
    "rgb": 40.0,         # RGB 유클리드 거리(0~441)
    "hue_deg": 25.0,     # 색상각 차이(도)
    "sat": 0.18,         # 채도 차이(0~1)
    "val": 0.20,         # 명도 차이(0~1)
    "center_rel": 0.35,  # 박스 크기로 나눈 중심 거리
}

# 세 덩어리를 곱으로 합칠 때의 지수. 합이 1 이 되게 둔다.
GROUP_WEIGHTS = {"overlap": 0.40, "appearance": 0.40, "shape": 0.20}

# 각 덩어리 안에서의 가중치(가중평균).
APPEARANCE_WEIGHTS = {"lab": 0.30, "hue": 0.20, "hist_rgb": 0.25, "hist_hue": 0.25}
SHAPE_WEIGHTS = {"area_ratio": 0.35, "aspect": 0.25, "mask_fill": 0.20, "solidity": 0.20}


def _sim(dist: float, scale: float) -> float:
    """거리를 0~1 유사도로. 값이 없으면 중립(0.5)."""
    if dist is None or not np.isfinite(dist):
        return 0.5
    return float(math.exp(-abs(dist) / max(1e-9, scale)))


def _ang_diff(a: float, b: float) -> float:
    """각도 차이(0~180). 색상은 원형이라 그냥 빼면 안 된다."""
    if a is None or b is None or not np.isfinite(a) or not np.isfinite(b):
        return float("nan")
    return abs(((a - b + 180.0) % 360.0) - 180.0)


# --------------------------------------------------------------------------- 히스토그램
def bhattacharyya(h1: Sequence[float], h2: Sequence[float]) -> float:
    """두 분포가 겹치는 정도 0~1. 1 이면 같은 분포.

    평균만 비교하면 '위는 노랗고 아래는 초록인 잎'과 '전체가 연두인 잎'이 같은
    값으로 나온다. 분포를 통째로 비교해야 그 둘이 갈린다.

    Bhattacharyya 계수 = Σ sqrt(p_i · q_i). 칸 하나씩 곱해 더하는 거라 칸이
    어긋나면 값이 뚝 떨어진다 — 그래서 칸 수는 양쪽이 같아야 한다.
    """
    p, q = normalized_hist(h1), normalized_hist(h2)
    if p.shape != q.shape:
        raise ValueError(f"히스토그램 칸 수가 다릅니다: {p.shape} vs {q.shape}")
    return float(np.sqrt(p * q).sum())


def hist_similarity(a: Dict, b: Dict, key: str = "hist",
                    channels: Sequence[str] = ("r", "g", "b")) -> float:
    """색 특징 두 벌의 히스토그램 유사도 평균."""
    ha, hb = a.get(key), b.get(key)
    if not isinstance(ha, dict) or not isinstance(hb, dict):
        return 0.5
    vals = []
    for c in channels:
        if c in ha and c in hb and len(ha[c]) == len(hb[c]):
            vals.append(bhattacharyya(ha[c], hb[c]))
    return float(np.mean(vals)) if vals else 0.5


# --------------------------------------------------------------------------- 덩어리별
def appearance_scores(a: Dict, b: Dict) -> Dict[str, float]:
    """색이 얼마나 닮았나. 평균색·색상각·분포를 함께 본다."""
    def g(d, k):
        v = d.get(k)
        return float(v) if isinstance(v, (int, float)) and np.isfinite(v) else None

    lab_a = [g(a, "lab_L_mean"), g(a, "lab_a_mean"), g(a, "lab_b_mean")]
    lab_b = [g(b, "lab_L_mean"), g(b, "lab_a_mean"), g(b, "lab_b_mean")]
    if None in lab_a or None in lab_b:
        de = None
    else:
        # CIE76 (Lab 위 유클리드 거리). ΔE2000 이 더 정확하지만 식이 길고,
        # 여기서는 '닮았나'만 보면 되므로 76 으로 충분하다.
        de = math.dist(lab_a, lab_b)

    rgb_a = [g(a, "r_mean"), g(a, "g_mean"), g(a, "b_mean")]
    rgb_b = [g(b, "r_mean"), g(b, "g_mean"), g(b, "b_mean")]
    rgb_d = (math.dist(rgb_a, rgb_b)
             if None not in rgb_a and None not in rgb_b else None)

    return {
        "lab": _sim(de, SCALES["lab_de"]),
        "rgb": _sim(rgb_d, SCALES["rgb"]),
        "hue": _sim(_ang_diff(g(a, "hsv_h_circmean"), g(b, "hsv_h_circmean")),
                    SCALES["hue_deg"]),
        "sat": _sim(None if g(a, "hsv_s_mean") is None or g(b, "hsv_s_mean") is None
                    else g(a, "hsv_s_mean") - g(b, "hsv_s_mean"), SCALES["sat"]),
        "val": _sim(None if g(a, "hsv_v_mean") is None or g(b, "hsv_v_mean") is None
                    else g(a, "hsv_v_mean") - g(b, "hsv_v_mean"), SCALES["val"]),
        "hist_rgb": hist_similarity(a, b, "hist", ("r", "g", "b")),
        "hist_hue": hist_similarity(a, b, "hist_hsv", ("h",)),
        "hist_hsv": hist_similarity(a, b, "hist_hsv", ("h", "s", "v")),
    }


def shape_scores(a: Dict, b: Dict, sp: Dict) -> Dict[str, float]:
    """크기·형태가 얼마나 닮았나. 마스크가 있으면 마스크 모양도 본다."""
    def g(d, k, dflt=None):
        v = d.get(k)
        return float(v) if isinstance(v, (int, float)) and np.isfinite(v) else dflt

    out = {"area_ratio": float(sp.get("area_ratio", 0.0))}
    aa, ab = g(a, "aspect"), g(b, "aspect")
    out["aspect"] = _sim(None if aa is None or ab is None else aa - ab, 0.6)
    fa, fb = g(a, "mask_fill"), g(b, "mask_fill")
    out["mask_fill"] = _sim(None if fa is None or fb is None else fa - fb, 0.20)
    sa, sb = g(a, "mask_solidity"), g(b, "mask_solidity")
    out["solidity"] = _sim(None if sa is None or sb is None else sa - sb, 0.20)
    return out


def overlap_scores(sp: Dict) -> Dict[str, float]:
    """자리를 얼마나 같이 차지하나."""
    return {
        "iou": float(sp.get("iou", 0.0)),
        # 포함비. 큰 박스 안에 작은 박스가 통째로 들면 IoU 는 낮아도 이건 1 이다
        "io_min": float(sp.get("io_min", 0.0)),
        "center": _sim(sp.get("center_dist_rel"), SCALES["center_rel"]),
    }


def _wmean(scores: Dict[str, float], weights: Dict[str, float]) -> float:
    num = sum(scores.get(k, 0.5) * w for k, w in weights.items())
    den = sum(weights.values())
    return float(num / den) if den else 0.0


# --------------------------------------------------------------------------- 비교
def compare(a: Dict, b: Dict, *,
            group_weights: Optional[Dict[str, float]] = None,
            appearance_weights: Optional[Dict[str, float]] = None,
            shape_weights: Optional[Dict[str, float]] = None) -> Dict:
    """두 객체 → 근거가 다 보이는 점수표. **판정은 하지 않는다.**

    a, b 는 `spatial_features` + `color_features` + `mask_features` 를 합쳐 둔
    딕셔너리다(즉 `plants.build_object()` 가 만드는 것).

    돌려주는 것:
      spatial     — IoU, 포함비, 중심 거리 등 원자료
      overlap/appearance/shape — 항목별 0~1 점수
      groups      — 세 덩어리의 요약 점수
      duplicate_score — 셋의 가중 기하평균 (0~1, 높을수록 같은 객체 같음)
      why         — 사람이 읽을 한 줄
    """
    gw = {**GROUP_WEIGHTS, **(group_weights or {})}
    aw = {**APPEARANCE_WEIGHTS, **(appearance_weights or {})}
    sw = {**SHAPE_WEIGHTS, **(shape_weights or {})}

    sp = pair_spatial({"x1": a["bbox"][0], "y1": a["bbox"][1],
                       "x2": a["bbox"][2], "y2": a["bbox"][3]},
                      {"x1": b["bbox"][0], "y1": b["bbox"][1],
                       "x2": b["bbox"][2], "y2": b["bbox"][3]},
                      a.get("image_w", 0), a.get("image_h", 0))

    ov = overlap_scores(sp)
    ap = appearance_scores(a, b)
    sh = shape_scores(a, b, sp)

    groups = {
        # 겹침은 IoU 와 포함비 중 큰 쪽 — 크기가 많이 다른 중복도 잡으려고
        "overlap": max(ov["iou"], ov["io_min"]) * 0.7 + ov["center"] * 0.3,
        "appearance": _wmean(ap, aw),
        "shape": _wmean(sh, sw),
    }
    # 가중 기하평균. 로그로 계산해 0 을 안전하게 다룬다
    tot_w = sum(gw.values()) or 1.0
    logsum = sum(w * math.log(max(1e-6, groups[k])) for k, w in gw.items())
    dup = float(math.exp(logsum / tot_w))

    why = []
    if groups["overlap"] >= 0.5 and groups["appearance"] < 0.5:
        why.append("겹치지만 색이 다르다 — 포개진 다른 객체일 가능성")
    elif groups["overlap"] >= 0.5 and groups["appearance"] >= 0.7:
        why.append("겹치고 색도 닮았다 — 중복 탐지 가능성")
    elif groups["overlap"] < 0.2:
        why.append("거의 안 겹친다")
    if sp["io_min"] > 0.8 and sp["area_ratio"] < 0.5:
        why.append("작은 쪽이 큰 쪽 안에 들어앉았다 — 이웃 개체일 수 있다")

    return {"spatial": sp, "overlap": ov, "appearance": ap, "shape": sh,
            "groups": {k: round(v, 4) for k, v in groups.items()},
            "duplicate_score": round(dup, 4),
            "why": "; ".join(why) or "특이사항 없음"}


def decide(cmp_result: Dict, threshold: float = 0.62,
           min_overlap: float = 0.3) -> bool:
    """중복으로 볼 것인가. **문턱은 인자다 — 여기서 정하지 않는다.**

    min_overlap 은 안전장치다. 아예 안 겹치는 두 잎이 색·모양만 닮았다고
    중복으로 묶이면 안 된다(같은 포기의 잎끼리는 원래 닮았다).

    기본값 0.62 는 라벨 자료가 없는 상태의 **자리표시**다. `evaluate()` 에
    라벨을 넣어 고른 값으로 바꿔 쓸 것.
    """
    if max(cmp_result["overlap"]["iou"], cmp_result["overlap"]["io_min"]) < min_overlap:
        return False
    return cmp_result["duplicate_score"] >= threshold


def pairwise_table(objects: List[Dict], min_iou: float = 0.0, **kw) -> List[Dict]:
    """겹치는 쌍을 전부 비교해 표로. 안 겹치는 쌍은 기본으로 건너뛴다(N² 방지)."""
    rows = []
    for i in range(len(objects)):
        for j in range(i + 1, len(objects)):
            a, b = objects[i], objects[j]
            c = compare(a, b, **kw)
            if c["spatial"]["iou"] < min_iou and c["spatial"]["io_min"] < min_iou:
                continue
            rows.append({"a": a.get("id", i), "b": b.get("id", j),
                         "a_class": a.get("cls"), "b_class": b.get("cls"),
                         **{f"sp_{k}": v for k, v in c["spatial"].items()},
                         **{f"g_{k}": v for k, v in c["groups"].items()},
                         "duplicate_score": c["duplicate_score"], "why": c["why"]})
    rows.sort(key=lambda r: -r["duplicate_score"])
    return rows


# --------------------------------------------------------------------------- 문턱 고르기
def evaluate(scores: Sequence[float], labels: Sequence[int]) -> Dict:
    """점수와 정답(1=중복, 0=다른 객체) → 어디서 자르는 게 좋은지.

    라벨 자료가 생기면 이걸 돌려 문턱을 고른다. 지금 `decide()` 의 기본값은
    자리표시일 뿐이고, 이 함수가 그 자리를 채우라고 있는 것이다.

    돌려주는 것: 문턱 후보마다 정밀도·재현율·F1, 그리고 AUC.
    **재현율보다 정밀도를 봐야 한다** — 중복이 아닌 것을 중복으로 지우면 실제
    개체가 사라지고, 그건 되돌릴 수 없다. 반대로 중복을 못 지우면 잎이 좀
    많이 세어질 뿐이라 사람이 고칠 수 있다.
    """
    s = np.asarray(scores, dtype=float)
    y = np.asarray(labels, dtype=int)
    if s.size == 0 or len(np.unique(y)) < 2:
        return {"n": int(s.size), "auc": float("nan"), "rows": [],
                "note": "양쪽 라벨이 다 있어야 계산할 수 있습니다"}

    # AUC = 무작위로 고른 (중복, 비중복) 쌍에서 중복 점수가 더 높을 확률
    order = np.argsort(s)
    ranks = np.empty_like(order, dtype=float)
    ranks[order] = np.arange(1, s.size + 1)
    # 동점은 평균 순위로
    for v in np.unique(s):
        m = s == v
        if m.sum() > 1:
            ranks[m] = ranks[m].mean()
    n1, n0 = int((y == 1).sum()), int((y == 0).sum())
    auc = float((ranks[y == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))

    rows = []
    for t in np.unique(np.round(s, 3)):
        pred = s >= t
        tp = int((pred & (y == 1)).sum())
        fp = int((pred & (y == 0)).sum())
        fn = int((~pred & (y == 1)).sum())
        prec = tp / (tp + fp) if tp + fp else 1.0
        rec = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
        rows.append({"threshold": float(t), "precision": round(prec, 4),
                     "recall": round(rec, 4), "f1": round(f1, 4),
                     "tp": tp, "fp": fp, "fn": fn})
    best = max(rows, key=lambda r: r["f1"]) if rows else None
    # 정밀도 0.98 이상을 지키면서 재현율이 가장 높은 문턱 — 지우는 판단이라 이쪽을 권한다
    safe = [r for r in rows if r["precision"] >= 0.98]
    return {"n": int(s.size), "n_dup": n1, "auc": round(auc, 4), "rows": rows,
            "best_f1": best,
            "safe": max(safe, key=lambda r: r["recall"]) if safe else None}
