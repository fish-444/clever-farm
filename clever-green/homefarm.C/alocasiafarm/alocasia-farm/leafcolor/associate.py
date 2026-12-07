"""잎이 어느 캐노피 것인지 정한다 — 기하가 주인공, 색은 거들 뿐.

## 이 파일에서 제일 중요한 규칙

**색만으로 캐노피를 정하지 않는다.** 같은 품종이 나란히 있으면 색이 거의 같다.
색에 큰 몫을 주면 옆 포기 잎을 서로 바꿔 붙이게 되는데, 그건 잎 수를 틀리게
만들 뿐 아니라 시계열까지 오염시킨다(어제는 A5 잎이던 게 오늘 A6 잎이 된다).

그래서 코드 구조로 막았다:

    총점 = 기하점수(0~1) + 색보너스(0 ~ COLOR_MAX_BONUS)

색은 **더하기**로만 들어오고 상한이 0.15 다. 기하가 0.8 인 캐노피를 기하 0.1 인
캐노피가 색으로 이기는 일이 산술적으로 불가능하다. 색은 기하가 비슷비슷할 때
(겹쳐 놓인 두 포기 사이에 낀 잎) 저울을 기울이는 데만 쓴다.

## 기하 점수는 main.py 의 규칙을 그대로 따른다

앱의 `group_by_canopies_indexed` / `_canopy_owner` 가 실제 사진으로 검증된
규칙을 갖고 있다(bench_real.py). 여기서 새 규칙을 만들면 두 벌이 갈라지므로,
같은 근거를 같은 우선순위로 쓴다:

1. 잎 중심이 캐노피 안에 있나 (가장 강한 증거)
2. 캐노피가 캐노피 안에 들어앉았으면 **안쪽이 임자**
3. 나란히 걸치면 **잎을 더 온전히 감싼 쪽**
4. 밖으로 조금 나간 잎은 제 크기의 CANOPY_MARGIN 배 안이면 가장 가까운 캐노피

다른 점은 두 가지다. 박스 대신 **마스크로 덮인 비율**을 쓸 수 있고(잎 박스는
캐노피를 삐져나가도 실제 잎 픽셀은 안 나가는 경우가 많다), 결과에 **점수와
근거**를 남겨서 왜 그렇게 붙었는지 볼 수 있게 한다.
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

from .features import intersection_over_min
from .similarity import appearance_scores, hist_similarity

# main.py 와 같은 값. 환경변수 이름도 같게 둬서 한쪽만 바뀌는 일을 줄인다.
CANOPY_MARGIN = 0.5          # 캐노피 밖 잎을 되찾는 거리 (잎 크기 배수)
CANOPY_NESTED_IN = 0.8       # 이만큼 덮이면 '안에 들어앉았다'

# 색이 총점에 더할 수 있는 최대치. **이 값이 이 파일의 안전장치다.**
# 올리면 색이 기하를 이길 수 있게 되므로, 올릴 때는 왜 안전한지 근거가 있어야 한다.
COLOR_MAX_BONUS = 0.15

GEOMETRY_WEIGHTS = {"inside": 0.45, "coverage": 0.35, "distance": 0.20}


def _center(box: Sequence[float]) -> Tuple[float, float]:
    return ((box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0)


def _contains(box: Sequence[float], x: float, y: float) -> bool:
    return box[0] <= x <= box[2] and box[1] <= y <= box[3]


def _dist_to_box(box: Sequence[float], x: float, y: float) -> float:
    dx = max(box[0] - x, 0.0, x - box[2])
    dy = max(box[1] - y, 0.0, y - box[3])
    return math.hypot(dx, dy)


def box_coverage(leaf_box: Sequence[float], canopy_box: Sequence[float]) -> float:
    """잎 박스가 캐노피에 덮인 비율 (0~1). main.py 의 _covered_by 와 같은 정의."""
    ix1, iy1 = max(leaf_box[0], canopy_box[0]), max(leaf_box[1], canopy_box[1])
    ix2, iy2 = min(leaf_box[2], canopy_box[2]), min(leaf_box[3], canopy_box[3])
    inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
    area = (leaf_box[2] - leaf_box[0]) * (leaf_box[3] - leaf_box[1])
    return float(inter / area) if area > 0 else 0.0


def mask_coverage(leaf_obj: Dict, canopy_box: Sequence[float]) -> Optional[float]:
    """**실제 잎 픽셀**이 캐노피 안에 든 비율. 마스크가 없으면 None.

    박스 기준보다 정확하다. 잎 박스는 사각형이라 비스듬히 누운 잎이면 박스
    귀퉁이가 캐노피 밖으로 나가는데, 정작 잎 픽셀은 안에 다 들어 있는 경우가
    흔하다. 그런 잎을 박스로 재면 '반쯤 밖'으로 보여 임자를 잘못 고른다.
    """
    m = leaf_obj.get("_mask")
    org = leaf_obj.get("_crop_origin")
    if m is None or org is None:
        return None
    m = np.asarray(m, dtype=bool)
    if not m.any():
        return None
    ox, oy = org
    ys, xs = np.nonzero(m)
    gx, gy = xs + ox, ys + oy                    # 크롭 좌표 → 이미지 좌표
    inside = ((gx >= canopy_box[0]) & (gx <= canopy_box[2]) &
              (gy >= canopy_box[1]) & (gy <= canopy_box[3]))
    return float(inside.sum() / m.sum())


# --------------------------------------------------------------------------- 점수
def nested_map(canopies: List[Dict]) -> Dict[int, List[int]]:
    """{바깥 캐노피 index: [안에 들어앉은 캐노피 index들]}. main.py 와 같은 규칙."""
    out: Dict[int, List[int]] = {}
    for i, outer in enumerate(canopies):
        for j, inner in enumerate(canopies):
            if i == j:
                continue
            ai = (inner["bbox"][2] - inner["bbox"][0]) * (inner["bbox"][3] - inner["bbox"][1])
            ao = (outer["bbox"][2] - outer["bbox"][0]) * (outer["bbox"][3] - outer["bbox"][1])
            if ai >= ao:
                continue
            if box_coverage(inner["bbox"], outer["bbox"]) >= CANOPY_NESTED_IN:
                out.setdefault(i, []).append(j)
    return out


def association_scores(leaf: Dict, canopy: Dict) -> Dict:
    """잎 하나 ↔ 캐노피 하나. 항목별 근거와 기하/색 점수를 낸다."""
    lb, cb = leaf["bbox"], canopy["bbox"]
    lx, ly = _center(lb)
    leaf_diag = math.hypot(lb[2] - lb[0], lb[3] - lb[1])

    inside = _contains(cb, lx, ly)
    cov_box = box_coverage(lb, cb)
    cov_mask = mask_coverage(leaf, cb)
    cov = cov_mask if cov_mask is not None else cov_box

    dist = _dist_to_box(cb, lx, ly)
    # 잎 크기로 나눈 거리. 큰 잎에 20px 은 가깝고 작은 잎엔 멀다
    dist_rel = dist / leaf_diag if leaf_diag > 0 else float("inf")
    # 캐노피 안이면 1, CANOPY_MARGIN 배에서 0 으로 선형 감소
    reach = max(0.0, 1.0 - dist_rel / CANOPY_MARGIN) if CANOPY_MARGIN > 0 else 0.0

    geo_parts = {"inside": 1.0 if inside else 0.0,
                 "coverage": float(cov),
                 "distance": float(reach)}
    geo = sum(geo_parts[k] * w for k, w in GEOMETRY_WEIGHTS.items()) / sum(GEOMETRY_WEIGHTS.values())

    ap = appearance_scores(leaf, canopy)
    # 색 점수는 Lab·색상·분포의 평균. 한 항목이 튀어도 크게 안 흔들리게.
    color = float(np.mean([ap["lab"], ap["hue"], ap["hist_rgb"], ap["hist_hue"]]))

    # 상대 위치 — 캐노피 안 어디쯤인지(0~1). 가장자리 잎인지 가운데 잎인지.
    cw, ch = max(1e-6, cb[2] - cb[0]), max(1e-6, cb[3] - cb[1])
    rel = [round((lx - cb[0]) / cw, 4), round((ly - cb[1]) / ch, 4)]

    return {
        "inside": inside,
        "coverage_box": round(cov_box, 4),
        "coverage_mask": None if cov_mask is None else round(cov_mask, 4),
        "coverage_used": round(float(cov), 4),
        "center_dist": round(dist, 1),
        "center_dist_rel": round(dist_rel, 4) if np.isfinite(dist_rel) else None,
        "rel_pos": rel,
        "geometry": round(float(geo), 4),
        "color": round(color, 4),
        "color_parts": {k: round(v, 4) for k, v in ap.items()},
        # 총점 — 색은 더하기로만, 상한 COLOR_MAX_BONUS
        "score": round(float(geo) + COLOR_MAX_BONUS * color, 4),
    }


def associate(leaves: List[Dict], canopies: List[Dict], *,
              color_max_bonus: float = COLOR_MAX_BONUS,
              min_score: float = 0.05) -> List[Dict]:
    """잎마다 가장 그럴듯한 캐노피와 점수를 붙인다.

    돌려주는 것은 잎 순서대로의 목록:
      {leaf_index, canopy_index(없으면 None), score, runner_up, margin, why, all}

    `margin` 은 1등과 2등의 점수 차다. **작으면 사람이 봐야 한다** — 겹친 두
    포기 사이에 낀 잎이 여기서 걸린다. 앱의 '애매한 잎' 표시와 같은 생각이다.

    캐노피가 캐노피 안에 들어앉은 경우, main.py 와 같게 **안쪽을 먼저** 본다.
    안쪽 후보가 하나라도 있으면 바깥 후보는 아예 경쟁에서 뺀다.
    """
    if not canopies:
        return [{"leaf_index": i, "canopy_index": None, "score": 0.0,
                 "runner_up": None, "margin": None,
                 "why": "캐노피가 없습니다", "all": []} for i in range(len(leaves))]

    nested = nested_map(canopies)
    out: List[Dict] = []

    for li, leaf in enumerate(leaves):
        rows = []
        for ci, can in enumerate(canopies):
            s = association_scores(leaf, can)
            if color_max_bonus != COLOR_MAX_BONUS:
                s["score"] = round(s["geometry"] + color_max_bonus * s["color"], 4)
            rows.append((ci, s))

        # 중심을 품은 캐노피가 있으면 그 안에서만 고른다 — 기하가 우선이라는 뜻
        containing = [r for r in rows if r[1]["inside"]]
        pool = containing or rows
        if containing:
            # 들어앉은 캐노피가 후보에 있으면 안쪽만 남긴다 (main.py 와 같은 규칙)
            idxs = {ci for ci, _ in pool}
            innermost = [r for r in pool
                         if not any(j in idxs for j in nested.get(r[0], ()))]
            pool = innermost or pool

        pool.sort(key=lambda r: -r[1]["score"])
        best_ci, best = pool[0]
        second = pool[1] if len(pool) > 1 else None

        why = []
        if best["inside"]:
            why.append("잎 중심이 캐노피 안")
        elif best["center_dist_rel"] is not None and best["center_dist_rel"] <= CANOPY_MARGIN:
            why.append("경계 바로 밖 — 되찾음")
        else:
            why.append("어느 캐노피에도 안 들어감")
        if best["coverage_mask"] is not None:
            why.append(f"잎 픽셀 {best['coverage_mask']:.0%}가 캐노피 안")
        margin = round(best["score"] - second[1]["score"], 4) if second else None
        if margin is not None and margin < 0.08:
            why.append(f"2등과 {margin:.3f} 차 — 애매")

        assigned = best_ci if best["score"] >= min_score else None
        out.append({
            "leaf_index": li,
            "canopy_index": assigned,
            "score": best["score"],
            "geometry": best["geometry"],
            "color": best["color"],
            "runner_up": second[0] if second else None,
            "margin": margin,
            "ambiguous": bool(margin is not None and margin < 0.08),
            "why": "; ".join(why),
            "detail": best,
            "all": [{"canopy_index": ci, "score": s["score"],
                     "geometry": s["geometry"], "color": s["color"]}
                    for ci, s in sorted(rows, key=lambda r: -r[1]["score"])[:4]],
        })
    return out


def group_by_canopy(assignments: List[Dict], n_canopies: int) -> Dict[int, List[int]]:
    """{캐노피 index: [잎 index들]}. 어디에도 안 붙은 잎은 -1 키에 모은다."""
    out: Dict[int, List[int]] = {i: [] for i in range(n_canopies)}
    out[-1] = []
    for a in assignments:
        ci = a["canopy_index"]
        out[ci if ci is not None else -1].append(a["leaf_index"])
    return out
