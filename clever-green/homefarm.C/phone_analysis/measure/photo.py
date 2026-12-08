"""One plant photo -> the per-plant values (shared, R1 WP1, 2026-12-08).

Moved from alocasia-farm/main.py (the path behind _analyze_file) so the old app's /api/v1/measure and the D analysis
server's /v1/measure run one copy. Plain functions: no web app, no database file, no photo folder, no engine switch.
The comments of the moved code are kept as they were (Korean); thresholds and env names are unchanged.

    detect_boxes(image, detector, enrich)              -> (boxes, img_area)   one detector, noise dropped, duplicates merged
    analyze_photo(raw, detect, top, stage)              -> (metrics, image, boxes_stage, img_area)
    box_colour(image, boxes, box_to_px)                 -> colour_box_* values
"""

import base64
import io
import math
import os
from typing import Callable, Dict, List

from PIL import Image, ImageOps


class PhotoError(ValueError):
    """The photo cannot be read as an image."""


MSG_UNREADABLE = "이미지를 읽을 수 없어요."
COLOUR_LABEL = "상자 안 전경 · 보정 안 함"


# leafcolor 는 **있으면 쓰고 없으면 안 쓴다.** numpy 가 필요한데, 이 앱은 지금까지
# numpy 없이도 돌았고 그 성질을 깨고 싶지 않다(placement.py 는 의존성이 0 이다).
# 못 불러오면 아래 두 곳이 예전 동작 그대로 돌아간다:
#   · leaf_features()  — 박스 가운데를 8x8 로 줄여 평균 HSV (배경이 좀 섞인다)
#   · dedupe_leaves()  — IoU 만으로 중복 판정
try:
    from .leafcolor import color as _lc_color
    from .leafcolor import segment as _lc_segment
    from .leafcolor import similarity as _lc_sim
    import numpy as _lc_np
    LEAFCOLOR = True
except Exception:                       # numpy 미설치 등
    LEAFCOLOR = False


# numpy 가 없을 때의 대체 마스커. 순수 PIL/파이썬이라 어디서든 돈다.
# 크롭 테두리의 중앙값을 배경으로 잡고, '초록이거나 배경과 충분히 다른' 픽셀만
# 남긴다. leafcolor 의 kmeans 보다 거칠지만, **마스크가 아예 없는 것보다 훨씬
# 낫다** — 예전 대체 경로는 박스 가운데 60% 를 그냥 평균 내서 흙이 섞였다.
try:
    from . import colour_post as _vp
    PILMASK = True
except Exception:
    PILMASK = False


# 색을 잴 때 마스크를 만드는 해상도. 경계를 정밀하게 딸 필요가 없고 **평균 색만**
# 필요해서 작게 잡는다. 스캔 한 번에 잎이 수십 장이라 이 값이 그대로 대기 시간이다.
LEAFCOLOR_SEG = int(os.environ.get("LEAFCOLOR_SEG", "192"))


# 겹친 부분을 뺀 뒤 남아야 하는 최소 잎 픽셀 수. 이보다 적으면 '이 박스만의
# 영역'이 없다고 보고 전체 마스크로 되돌아간다 — 그 지경이면 두 박스가 사실상
# 같은 자리라 중복으로 보는 게 맞다.
#
# **비율이 아니라 개수인 게 핵심이다.** 처음에 '마스크의 15% 이상'으로 뒀다가
# 조건이 거꾸로 걸렸다: 많이 겹칠수록 남는 비율이 작아지는데, 그 많이 겹치는
# 경우가 바로 이 보정이 필요한 경우다. 실제로 포개진 초록/노랑 잎에서 남은
# 영역이 1827px(마스크의 10.8%)이었고 색은 (45,105,54)로 정확했는데, 비율
# 문턱에 걸려 버려지고 오염된 전체 평균(171,174,59)이 쓰였다.
# 평균 색 하나 내는 데 필요한 픽셀 수는 몇백이면 충분하고, 그건 비율과 무관하다.
LEAF_EXCLUSIVE_MIN_PX = int(os.environ.get("LEAF_EXCLUSIVE_MIN_PX", "150"))


def _masked_leaf_color(image, box: dict, box_to_px: float = 1.0, exclude: dict = None):
    """박스 하나를 잘라 배경을 걷어내고 **잎 픽셀만** 색을 잰다.

    `exclude` 를 주면 그 박스와 겹치는 픽셀을 빼고 잰다. 왜 필요하냐면 —
    두 잎이 심하게 포개지면 A 의 크롭이 대부분 B 의 픽셀이라, A 를 재도 B 의
    색이 나온다. 그 상태로 색을 견주면 "둘이 닮았다"가 되어, 서로 다른 잎이
    중복으로 지워진다. 실제로 이걸 겪었다: 초록 잎 위에 노란 잎이 포개졌을 때
    초록 쪽 박스가 (171,174,59) 로 이미 노랗게 측정됐다.

    겹친 부분을 빼면 A 는 A 만의 픽셀로, B 는 B 만의 픽셀로 재게 된다.
    이건 instance segmentation 이 아니라 그 흉내다 — 완전한 해법은 잎 단위
    마스크를 내는 모델이고, 여기서는 박스 차집합으로 그 근처까지만 간다.

    실패하면 None 을 돌려준다 — 부르는 쪽이 예전 방식으로 되돌아가면 된다.
    앱이 색 하나 때문에 스캔을 통째로 실패하면 안 된다.
    """
    if image is None:
        return None
    if not LEAFCOLOR:
        return _pil_leaf_color(image, box, box_to_px)
    try:
        w, h = box["x2"] - box["x1"], box["y2"] - box["y1"]
        if w <= 0 or h <= 0:
            return None
        # 배경 씨앗을 확보하려고 조금 넓게 자른다. 넓힌 부분은 마스크가 걷어낸다.
        px = w * 0.08 * box_to_px
        py = h * 0.08 * box_to_px
        x1 = max(0, int(box["x1"] * box_to_px - px))
        y1 = max(0, int(box["y1"] * box_to_px - py))
        x2 = min(image.width, int(box["x2"] * box_to_px + px))
        y2 = min(image.height, int(box["y2"] * box_to_px + py))
        if x2 - x1 < 8 or y2 - y1 < 8:
            return None
        crop = _lc_np.array(image.crop((x1, y1, x2, y2)).convert("RGB"))
        mask, _ = _lc_segment.segment(crop, seg_size=LEAFCOLOR_SEG, kind="leaf")
        m = _lc_segment.erode(mask, 1)
        if not m.any():
            m = mask

        if exclude is not None and m.any():
            # 겹친 부분을 마스크에서 뺀다. 좌표를 크롭 기준으로 옮겨서 자른다.
            ex1 = int(exclude["x1"] * box_to_px) - x1
            ey1 = int(exclude["y1"] * box_to_px) - y1
            ex2 = int(exclude["x2"] * box_to_px) - x1
            ey2 = int(exclude["y2"] * box_to_px) - y1
            cut = m.copy()
            cut[max(0, ey1):max(0, ey2), max(0, ex1):max(0, ex2)] = False
            # 남는 게 너무 적으면 '이 박스만의 영역'이 없는 것 — 전체로 되돌린다
            if cut.sum() >= LEAF_EXCLUSIVE_MIN_PX:
                m = cut

        st = _lc_color.analyze(crop, m, bins=16)
        if not st["n_pixels"]:
            return None
    except Exception:
        return None

    # shape_similarity() 가 쓰는 눈금에 맞춘다 — PIL 의 HSV 는 셋 다 0~255 다.
    # 여기서 도(0~360)를 그대로 넣으면 색상 거리가 조용히 틀린다.
    return {"h": st["hsv_h_circmean"] * 255.0 / 360.0,
            "s": st["hsv_s_mean"] * 255.0,
            "v": st["hsv_v_mean"] * 255.0,
            "has_color": True, "masked": True, "via": "leafcolor", "color": st}


def _pil_leaf_color(image, box: dict, box_to_px: float = 1.0):
    """numpy 없이 재는 대체 경로. analysis 의 전경 추출을 쓴다.

    `exclude`(겹침 빼기)는 지원하지 않는다 — 그건 마스크 배열 연산이 필요하고
    여기는 픽셀 목록만 다룬다. 그래서 이 경로에서는 포개진 두 잎을 색으로
    가르는 정확도가 떨어진다. 아래 dedupe 가 그 사실을 알고 더 보수적으로 군다.
    """
    if not PILMASK:
        return None
    try:
        w, h = box["x2"] - box["x1"], box["y2"] - box["y1"]
        if w <= 0 or h <= 0:
            return None
        x1 = max(0, int(box["x1"] * box_to_px))
        y1 = max(0, int(box["y1"] * box_to_px))
        x2 = min(image.width, int(box["x2"] * box_to_px))
        y2 = min(image.height, int(box["y2"] * box_to_px))
        if x2 - x1 < 8 or y2 - y1 < 8:
            return None
        feats, meta = _vp.extract_color_features(image.crop((x1, y1, x2, y2)))
        if not feats.get("valid"):
            return None
    except Exception:
        return None

    hue, sat, val = feats["mean_hsv"]          # 0~360, 0~1, 0~1
    return {"h": hue * 255.0 / 360.0, "s": sat * 255.0, "v": val * 255.0,
            "has_color": True, "masked": True, "via": "analysis",
            # 마스크가 대체(fallback)로 만들어졌으면 색 근거를 못 믿는다
            "trust": meta.get("mask_method") != "center-fallback",
            "pil": feats}


def _color_similarity(a: dict, b: dict) -> float:
    """두 잎의 색이 얼마나 닮았는지 0~1.

    **모르면 1.0 을 돌려준다** — '닮았다'로 둬야 예전 동작(IoU 만으로 판단)이
    그대로 유지된다. 0.0 으로 두면 색을 못 잴 때마다 중복을 안 지우게 되어,
    조용히 다른 알고리즘이 된다.

    잰 방법이 두 가지라 각각의 눈금으로 비교한다. 섞어 쓰면 안 된다 —
    leafcolor 쪽은 Lab·색상·분포의 평균이고, analysis 쪽은 HSV 히스토그램
    교집합이라 같은 0.7 이 다른 뜻이다.
    """
    a, b = a or {}, b or {}
    ca, cb = a.get("color"), b.get("color")
    if ca and cb and LEAFCOLOR:
        sc = _lc_sim.appearance_scores(ca, cb)
        return float(sum(sc[k] for k in ("lab", "hue", "hist_rgb", "hist_hue")) / 4.0)

    pa, pb = a.get("pil"), b.get("pil")
    if pa and pb and PILMASK:
        # 대체 마스크로 잰 값은 못 믿는다 — 색을 근거로 지우지 않는다
        if not (a.get("trust", True) and b.get("trust", True)):
            return 1.0
        return _vp.histogram_similarity({"color_features": pa}, {"color_features": pb})
    return 1.0


# YOLO 가 잡아도 식물이 아닌 걸로 취급해 버리는 클래스 — 잡초/풀 뭉치 등.
# NON_LEAF 와는 역할이 다르다: NON_LEAF(예: pot)는 화분 자리를 찾는 '신호'로
# 계속 쓰이지만, 여긴 그 무엇으로도 안 쓰는 순수 잡음이라 탐지 직후 통째로
# 버린다 — 그룹화의 '화분 자리 후보'로도 안 들어가야 하기 때문이다(잡초 뭉치가
# 가짜 화분처럼 취급되면 근처 잎이 잡초 쪽으로 잘못 붙는다).
# Roboflow 쪽에 별도 클래스(예: weed)를 학습시켜 두면 여기서 자동으로 걸러진다.
NOISE_CLASSES = {c.strip().lower() for c in
                 os.environ.get("NOISE_CLASSES", "weed,weeds,grass").split(",") if c.strip()}


# 한 사진 안에서 같은 잎이 두 번 잡힌 것으로 볼 겹침 정도.
# 워크플로(find-old-leaf-and-others)는 모델을 둘 돌린다. NMS 는 모델별로만
# 돌기 때문에, 한 모델이 old leaf 로 다른 모델이 mature leaf 로 같은 잎을
# 잡으면 둘 다 살아남는다 — extract_boxes 의 중복 키에 클래스명이 들어가서
# 좌표가 같아도 다른 박스로 친다. 그래서 여기서 클래스를 무시하고 한 번 더 거른다.
#
# 문턱을 높게 잡은 이유: 알로카시아는 잎이 실제로 많이 겹친다(겹침 밀도 50% 대가
# 정상이다). 진짜 중복은 거의 같은 박스라 IoU 가 0.8 이상으로 나오고, 서로 다른
# 잎이 이만큼 겹치는 일은 드물다. 실제 사진 두 장에서 0.35 를 넘는 잎 쌍은
# 하나도 없었다(bench_real.py) — 이 값은 그 여유 안에 있다.
LEAF_DUP_IOU = float(os.environ.get("LEAF_DUP_IOU", "0.55"))


# 겹치는 두 잎을 '같은 잎'으로 볼 최소 색 유사도.
# IoU 만으로 지우면, 실제로 포개진 서로 다른 잎(알로카시아에서는 정상이다)이
# 사라진다. 그래서 겹침에 더해 **색도 닮았을 때만** 지운다. 색을 못 재면
# (이미지가 없거나 numpy 가 없거나) 1.0 으로 쳐서 예전 동작 그대로 간다 —
# 새 조건은 지우는 걸 **더 보수적으로** 만들 뿐, 더 지우게 하지 않는다.
LEAF_DUP_COLOR_SIM = float(os.environ.get("LEAF_DUP_COLOR_SIM", "0.55"))


# 중심이 이보다 멀면(작은 쪽 박스 크기 기준) 색이 같아도 중복으로 안 본다.
# codex 쪽 구현에서 가져온 안전장치다. 같은 잎을 두 번 잡으면 중심이 거의
# 겹치는데, 나란히 놓인 같은 품종 잎 두 장은 색·모양이 닮아도 중심이 떨어진다.
# 겹침·색과 **함께** 걸리는 조건이라 지우는 쪽을 더 좁힌다.
LEAF_DUP_CENTER_FRAC = float(os.environ.get("LEAF_DUP_CENTER_FRAC", "0.28"))


def dedupe_leaves(boxes: List[dict], image=None,
                  box_to_px: float = 1.0) -> List[dict]:
    """같은 잎을 두 번 잡은 것을 지운다. 확신도가 높은 쪽을 남긴다.

    캐노피·화분은 건드리지 않는다. 예전에 캐노피를 겹침으로 정리했다가 오히려
    나빠진 적이 있다 — 큰 포기 박스 안에 들어앉은 '작은 이웃 포기' 와 '중복 박스'
    를 겹침만으로는 구분할 수 없어서다. 잎은 사정이 다르다. 잎끼리는 같은 잎을
    두 모델이 각각 잡은 경우가 실제로 생긴다.

    `image` 를 주면 겹친 쌍의 **색까지** 보고 정한다. 겹치는데 색이 다르면
    포개진 다른 잎으로 보고 남긴다. 색은 겹친 쌍이 나왔을 때만 계산한다 —
    실제 사진에서 그런 쌍은 드물어서, 대부분의 스캔에서 추가 비용이 0 이다.
    """
    leaves = [b for b in boxes if b["cls"].lower() not in NON_LEAF]
    if len(leaves) < 2:
        return boxes

    # 쌍마다 서로를 빼고 재므로 캐시 키가 (이 박스, 상대 박스) 다.
    cache: Dict[tuple, dict] = {}

    def color_of(b, other):
        key = (id(b), id(other))
        if key not in cache:
            cache[key] = _masked_leaf_color(image, b, box_to_px, exclude=other) or {}
        return cache[key]

    kept: List[dict] = []
    for b in sorted(leaves, key=lambda x: -(x.get("conf") or 0)):
        dup = False
        for k in kept:
            if _iou(b, k) < LEAF_DUP_IOU:
                continue
            # 중심이 멀면 같은 잎을 두 번 잡은 게 아니다
            span = math.sqrt(max(1.0, min(b.get("area") or 1.0, k.get("area") or 1.0)))
            if math.dist(_center(b), _center(k)) / span > LEAF_DUP_CENTER_FRAC:
                continue
            # 겹친 부분을 서로 빼고 잰다 — 안 그러면 포개진 두 잎이 같은
            # 픽셀을 보고 '닮았다'가 되어 멀쩡한 잎이 지워진다
            if _color_similarity(color_of(b, k), color_of(k, b)) < LEAF_DUP_COLOR_SIM:
                continue                # 겹치지만 색이 다르다 — 서로 다른 잎
            dup = True
            break
        if not dup:
            kept.append(b)
    if len(kept) == len(leaves):
        return boxes                       # 지운 게 없으면 순서를 흐트러뜨리지 않는다
    keep_ids = {id(b) for b in kept}
    return [b for b in boxes
            if b["cls"].lower() in NON_LEAF or id(b) in keep_ids]


def _iou(a, b):
    ix1, iy1 = max(a["x1"], b["x1"]), max(a["y1"], b["y1"])
    ix2, iy2 = min(a["x2"], b["x2"]), min(a["y2"], b["y2"])
    iw, ih = max(0, ix2 - ix1), max(0, iy2 - iy1); inter = iw * ih
    if inter <= 0: return 0.0
    union = a["area"] + b["area"] - inter
    return inter / union if union > 0 else 0.0


# 잎이 아닌 클래스(화분·기준물 등)는 잎 계수에서 제외.
# canopy(그 식물 잎 전체를 감싸는 큰 박스)도 여기 들어간다 — group_plants() 는
# NON_LEAF 박스라면 뭐든 '앵커'로 취급해서, 그 안에 든 잎을 확정으로 묶는다.
# pot 은 화분(작음), canopy 는 그 화분의 잎 전체(큼)라 크기만 다를 뿐 같은 역할이다.
# 알로카시아는 잎이 화분 밖으로 멀리 뻗어 화분 앵커만으론 놓치는 잎이 많은데,
# canopy 는 그 잎 전체를 담고 있어서 거리·생김새 보정 없이도 대부분 확정된다.
NON_LEAF = {"object", "pot", "canopy", "background", "ruler", "marker", "tag"}


# 그중 '식물 한 개체의 잎 전체'를 뜻하는 클래스. 화분 앵커와 규칙이 달라서
# (group_by_canopies_indexed 참고) 따로 알아본다.
CANOPY_CLASSES = {"canopy"}


def _stage(cls: str) -> str:
    """클래스 이름을 잎 단계(shoot/mature/old)로 매핑. 이름 표기 흔들려도 인식."""
    c = cls.lower().replace(" ", "").replace("_", "").replace("-", "")
    if "shoot" in c or "newleaf" in c or c.startswith("new"):
        return "shoot"        # 새순
    if "old" in c or "senes" in c:
        return "old"          # 노엽(노화잎)
    return "mature"           # 성엽(성숙잎) — 'leaf','matureleaf','mature'


def _center(b):
    return ((b["x1"] + b["x2"]) / 2, (b["y1"] + b["y2"]) / 2)


def _span(b):
    """잎 박스의 대표 크기(대각선 길이)."""
    return math.hypot(b["x2"] - b["x1"], b["y2"] - b["y1"])


def _contains(outer, x, y) -> bool:
    """박스 안에 점이 들어오는지. 좌표계는 호출부와 같은 것을 쓴다."""
    return outer["x1"] <= x <= outer["x2"] and outer["y1"] <= y <= outer["y2"]


# --- 캐노피 앵커 -----------------------------------------------------------
# 캐노피 하나 = 화분 하나, 그 안에 든 잎 수 = 그 화분의 잎 수.
#
# 겹쳐 잡힌 캐노피를 '같은 포기를 두 번 잡은 것'으로 보고 합쳐 봤지만, 실제
# 추론 결과로 재 보니 손해였다. 빽빽한 트레이를 위에서 찍으면 작은 포기의
# 캐노피가 큰 이웃 포기의 박스 안에 통째로 들어앉는 게 정상이라, '덮였다'로는
# 중복 박스와 이웃 포기를 구분할 수 없다. 한 사진에서 캐노피 10개 중 5개가
# 이웃에 흡수돼 화분 9개가 5개로 줄었다. 그래서 겹침 정리는 하지 않는다 —
# 같은 박스를 두 번 잡는 진짜 중복은 모델 쪽 NMS 가 이미 걸러 준다.
# 박스 경계에서 이만큼(잎 크기 배수) 안쪽이면 그 캐노피 것으로 본다.
# 캐노피 박스는 잎 끝을 아슬아슬하게 자르는 일이 잦아서, 자기 잎인데 중심이
# 몇 픽셀 밖으로 나가는 경우가 실제로 많다. 그런 잎까지 남남으로 두면
# 캐노피가 통째로 빈 채로 남아 화분이 안 만들어진다.
CANOPY_MARGIN = float(os.environ.get("CANOPY_MARGIN", "0.5"))


def _dist_to_box(box: dict, x: float, y: float) -> float:
    """점에서 박스까지의 거리. 안에 있으면 0."""
    dx = max(box["x1"] - x, 0.0, x - box["x2"])
    dy = max(box["y1"] - y, 0.0, y - box["y2"])
    return math.hypot(dx, dy)


def _covered_by(leaf: dict, canopy: dict) -> float:
    """잎 박스가 캐노피에 얼마나 덮이는지 (0~1).

    겹친 캐노피 중에서 임자를 고를 때 쓴다. 중심점 하나만 보면, 잎을 절반밖에
    안 감싸는 캐노피가 중심이 가깝다는 이유로 이기는 일이 생긴다. 캐노피는
    '그 포기의 잎을 감싸는 박스' 이므로, 잎을 더 온전히 담은 쪽이 임자다.
    """
    ix1, iy1 = max(leaf["x1"], canopy["x1"]), max(leaf["y1"], canopy["y1"])
    ix2, iy2 = min(leaf["x2"], canopy["x2"]), min(leaf["y2"], canopy["y2"])
    iw, ih = max(0.0, ix2 - ix1), max(0.0, iy2 - iy1)
    return (iw * ih) / leaf["area"] if leaf["area"] > 0 else 0.0


# 캐노피가 다른 캐노피에 이만큼 덮이면 '안에 들어앉았다' 로 본다.
CANOPY_NESTED_IN = float(os.environ.get("CANOPY_NESTED_IN", "0.8"))


def _nested_pairs(canopies: List[dict]) -> Dict[int, List[int]]:
    """{바깥 캐노피 index: [그 안에 들어앉은 캐노피 index들]}.

    포기가 다닥다닥 붙으면 작은 포기의 캐노피가 큰 포기의 박스 안에 통째로
    들어간다. 이때 안쪽 포기의 잎까지 바깥 몫으로 세면 잎 수가 부푼다.
    """
    nested: Dict[int, List[int]] = {}
    for i, outer in enumerate(canopies):
        for j, inner in enumerate(canopies):
            if i == j or inner["area"] >= outer["area"]:
                continue
            if _covered_by(inner, outer) >= CANOPY_NESTED_IN:
                nested.setdefault(i, []).append(j)
    return nested


def _canopy_owner(leaf: dict, canopies: List[dict], inside: List[int],
                  nested: Dict[int, List[int]]) -> int:
    """이 잎이 어느 캐노피 몫인지. inside 는 잎 중심을 품은 캐노피 index 목록.

    두 경우를 나눈다:

    · **캐노피가 캐노피 안에 들어앉음** — 안쪽이 임자다. 바깥에서는 뺀다.
      집합으로 쓰면 own(바깥) = 안에 든 잎 − 안쪽 캐노피에 든 잎.
      옆 포기가 큰 포기 박스에 잡아먹히는 걸 막는 게 목적이라, 여기서는
      '누가 더 감쌌나' 를 따지지 않는다 — 안쪽에 들었으면 안쪽 것이다.

    · **나란히 걸침** (어느 쪽도 상대를 품지 않음) — 잎을 더 온전히 감싼 쪽.
      캐노피가 포기 일부만 잡히는 일이 잦아, 중심 거리로는 잘못 고른다.
    """
    lx, ly = _center(leaf)
    # 후보 중 '다른 후보를 품고 있지 않은' 가장 안쪽 캐노피들만 남긴다
    innermost = [i for i in inside
                 if not any(j in inside for j in nested.get(i, ()))]
    pool = innermost or inside
    return max(pool, key=lambda i: (_covered_by(leaf, canopies[i]),
                                    -math.dist(_center(canopies[i]), (lx, ly))))


# 근접 촬영에서 '배경 화분' 을 걸러 낼 초점 기준.
# 주인공보다 이 배수만큼 덜 또렷하면 배경으로 본다. 0 이면 이 판정을 끈다.
LEAF_FOCUS_MIN = float(os.environ.get("LEAF_FOCUS_MIN", "0.35"))


def _sharpness(image: Image.Image, box: dict, box_to_px: float) -> float:
    """잎 박스 안이 얼마나 또렷한지. 가장자리 세기의 표준편차로 잰다.

    근접 촬영에서는 주인공 포기에 초점이 맞고 뒤쪽 화분은 흐리게 날아간다.
    캐노피 박스가 프레임을 거의 덮을 만큼 크면 배경 잎도 그 안에 들어와
    같이 세어지는데, 위치·크기로는 갈라낼 수 없고 또렷함으로는 갈린다.
    """
    from PIL import ImageFilter, ImageStat

    x1, y1 = max(0, box["x1"] * box_to_px), max(0, box["y1"] * box_to_px)
    x2, y2 = min(image.width, box["x2"] * box_to_px), min(image.height, box["y2"] * box_to_px)
    if x2 - x1 < 8 or y2 - y1 < 8:
        return 0.0
    crop = image.crop((int(x1), int(y1), int(x2), int(y2))).convert("L")
    crop.thumbnail((160, 160))                     # 큰 잎도 같은 잣대로 재려고 줄인다
    return ImageStat.Stat(crop.filter(ImageFilter.FIND_EDGES)).stddev[0]


def _drop_out_of_focus(leaves: List[dict], image: Image.Image,
                       box_to_px: float) -> List[dict]:
    """또렷한 잎만 남긴다. 다 비슷하게 또렷하면 아무것도 안 버린다.

    배경이 흐리지 않은 사진(전부 초점이 맞은 경우)에서는 최대·최소 차이가
    작아 자동으로 통과된다 — 잘못 버리는 것보다 다 세는 편이 낫다.
    """
    if LEAF_FOCUS_MIN <= 0 or image is None or len(leaves) < 2:
        return leaves
    sharp = [(_sharpness(image, b, box_to_px), b) for b in leaves]
    top = max(v for v, _ in sharp)
    if top <= 0:
        return leaves
    return [b for v, b in sharp if v >= top * LEAF_FOCUS_MIN]


def focus_on_center_canopy(boxes: List[dict], det_w: float, det_h: float,
                           image: Image.Image = None,
                           box_to_px: float = 1.0) -> List[dict]:
    """개별 사진용 — 사진 가운데 포기 하나만 남긴다.

    개체를 가까이 찍으면 프레임 안에 옆 포기 잎이 같이 들어온다. 그대로 세면
    이 포기 잎이 아닌 것까지 얹혀 잎 수가 부풀고, 크기도 남의 캐노피로 매겨진다.
    가운데 있는 포기가 찍으려던 포기라고 보고, 그 캐노피와 거기 딸린 잎만 남긴다.

    딸린 잎의 기준은 탑뷰 그룹화와 같다 — 박스 안에 들었거나, 제 크기의
    CANOPY_MARGIN 배 이내로 붙어 있으면 그 포기 것이다(캐노피 박스는 잎 끝을
    아슬아슬하게 자른다).

    캐노피를 못 잡았으면 고를 기준이 없으므로 그대로 둔다 — 잘못 골라 버리느니
    예전처럼 다 세는 편이 낫다.
    """
    canopies = [b for b in boxes if b["cls"].lower() in CANOPY_CLASSES]
    if not canopies:
        return boxes

    cx, cy = det_w / 2, det_h / 2
    # 가운데를 품은 캐노피가 있으면 그중에서, 없으면 전체에서 가장 가까운 것
    holding = [c for c in canopies if _contains(c, cx, cy)]
    main = min(holding or canopies, key=lambda c: math.dist(_center(c), (cx, cy)))
    nested = _nested_pairs(canopies)

    kept = [main]
    for b in boxes:
        if b["cls"].lower() in NON_LEAF:
            continue                       # 다른 캐노피·화분 박스는 버린다
        lx, ly = _center(b)
        inside = [i for i, c in enumerate(canopies) if _contains(c, lx, ly)]
        if inside:
            # 가운데 캐노피 안에 있다고 다 이 포기 것은 아니다. 옆 포기의 캐노피가
            # 이 안에 들어앉아 있으면 그 포기 잎까지 흡수해 잎 수가 부푼다.
            # 임자는 탑뷰와 같은 규칙으로 가른다 (_canopy_owner).
            if canopies[_canopy_owner(b, canopies, inside, nested)] is main:
                kept.append(b)
            continue
        # 어느 캐노피에도 안 들었으면, 가운데 캐노피에 붙어 있을 때만 받는다
        if (_dist_to_box(main, lx, ly) <= _span(b) * CANOPY_MARGIN
                and min(canopies, key=lambda c: _dist_to_box(c, lx, ly)) is main):
            kept.append(b)

    # 뒤쪽 화분이 캐노피 안에 걸쳐 들어오는 건 위치로는 못 거른다. 초점으로 거른다.
    leaves = [b for b in kept if b["cls"].lower() not in NON_LEAF]
    focused = _drop_out_of_focus(leaves, image, box_to_px)
    return [main] + focused


def analyze_top(boxes: List[dict], img_area: float, ref_area: float = None) -> dict:
    """모델1: 식물의 '맨 위 잎'(광합성 주력) 크기 → 3D 온실 반영용.

    ref_area: 잎 크기를 재는 기준 면적. 기본은 사진 전체(=식물 1개를 찍은 사진).
    농장 전체를 한 장에 담은 경우엔 식물 1개 몫의 면적을 넘겨야 대/중/소엽이 맞는다.
    """
    leaves = [b for b in boxes if b["cls"].lower() not in NON_LEAF]
    if not leaves:
        return {"top_leaf_size": "없음", "top_leaf_pct": 0.0}
    ref = ref_area or img_area
    top = min(leaves, key=lambda b: b["y1"])          # 사진에서 가장 위쪽 잎
    # 좌표계가 어긋나도 100%를 넘지 않게 (워크플로 리사이즈 등)
    pct = min(round(top["area"] / ref * 100, 1), 100.0) if ref else 0.0
    size = "대엽" if pct > 18 else ("중엽" if pct > 8 else "소엽")
    return {"top_leaf_size": size, "top_leaf_pct": pct}


def analyze_metrics(boxes: List[dict], img_area: float, cm_per_unit: float = None) -> dict:
    """개체 지표. cm_per_unit 을 주면 잎을 실제 길이로 재서 등급을 매긴다.

    cm_per_unit = 선반 폭(cm) / 박스 좌표계 폭. 한 장 스캔이면 사진 폭 기준,
    여러 장 스캔이면 선반 캔버스 기준이라 어느 쪽이든 같은 식으로 구해진다.
    """
    leaves = [b for b in boxes if b["cls"].lower() not in NON_LEAF]
    leaf_count = len(leaves)
    if not leaf_count:
        # 캐노피만 잡히고 잎은 못 잡은 화분. '소품'으로 적으면 진짜 소품과
        # 구분이 안 되므로 '미검출'로 둔다 (_ensure_pot_slots 와 같은 이유).
        return {"size_class": "미검출", "leaf_max_cm": None, "leaf_count": 0,
                "shoot_count": 0, "mature_count": 0, "old_count": 0,
                "overlap_count": 0, "overlap_density": 0, "empty": True}

    # 단계별 개수 (Shoot / Mature / Old)
    counts = {"shoot": 0, "mature": 0, "old": 0}
    for b in leaves:
        counts[_stage(b["cls"])] += 1

    # 겹침
    OVERLAP_IOU = 0.12
    overlapping = set()
    for i in range(len(leaves)):
        for j in range(i + 1, len(leaves)):
            if _iou(leaves[i], leaves[j]) > OVERLAP_IOU:
                overlapping.add(i); overlapping.add(j)
    overlap_count = len(overlapping)
    overlap_density = round(overlap_count / leaf_count * 100) if leaf_count else 0

    # 크기 등급 — 가장 큰 잎의 긴 변 길이
    biggest = max(leaves, key=_leaf_long_side) if leaves else None
    leaf_max_cm = None
    if biggest is not None and cm_per_unit:
        leaf_max_cm = round(_leaf_long_side(biggest) * cm_per_unit, 1)

    # 크기 등급 — 캐노피가 있으면 그걸로 잰다.
    # 잎 한 장은 그 포기의 크기를 대표하지 못한다. 큰 잎 한 장만 달린 어린 포기와
    # 같은 크기 잎이 여덟 장 달린 다 큰 포기가 같은 등급이 돼 버린다. 캐노피는
    # 잎 전체 퍼짐을 담고 있어서 '포기가 얼마나 큰가'에 훨씬 가깝다.
    canopy = max((b for b in boxes if b["cls"].lower() in CANOPY_CLASSES),
                 key=_leaf_long_side, default=None)
    canopy_cm = (round(_leaf_long_side(canopy) * cm_per_unit, 1)
                 if (canopy is not None and cm_per_unit) else None)

    if canopy_cm is not None:
        size_class = grade_by_canopy_cm(canopy_cm)
    elif leaf_max_cm is not None:
        size_class = grade_by_leaf_cm(leaf_max_cm)          # 캐노피를 못 잡은 경우
    else:
        # 실측 배율을 모르는 경우(개체 사진 1장 등)엔 화면 대비 비율로 대신한다
        ref = canopy or biggest
        pct = (ref["area"] / img_area * 100) if (ref and img_area) else 0
        if canopy is not None:
            size_class = "대품" if pct > 30 else ("중품" if pct > 12 else "소품")
        else:
            size_class = "대품" if pct > 18 else ("중품" if pct > 8 else "소품")

    out = {"size_class": size_class, "leaf_max_cm": leaf_max_cm,
           "canopy_cm": canopy_cm,
           "leaf_count": leaf_count,
           "shoot_count": counts["shoot"], "mature_count": counts["mature"],
           "old_count": counts["old"], "overlap_count": overlap_count,
           "overlap_density": overlap_density}

    # 3D 온실이 그리는 크기는 top_leaf_size 를 본다 — size_class 와는 다른 필드다.
    # analyze_top 이 '사진에서 가장 위쪽 잎' 하나의 면적으로 그 값을 정하는데,
    # 맨 위 잎이 그 포기의 큰 잎이라는 보장이 없다. 큰 포기인데 위쪽에 걸린 잎이
    # 작으면 3D 에서 작게 그려진다 — "뒤에 있는 큰 식물이 작게 나온다" 가 이거다.
    # 캐노피를 쟀으면 그 등급을 3D 에도 그대로 물려, 화면과 칩이 따로 놀지 않게 한다.
    if canopy is not None:
        out["top_leaf_size"] = SIZE_TO_TOP_LEAF.get(size_class, "중엽")
    return out


# 클래스별 색 — 모달 사진 위에 그리는 박스.
BOX_COLORS = {"canopy": (255, 150, 40), "shoot": (90, 220, 255),
              "old": (240, 210, 60), "mature": (90, 230, 120)}


def _draw_boxes(image: Image.Image, kept: List[dict], dropped: List[dict],
                img_area: float, size: int = 520) -> Image.Image:
    """센 박스를 사진 위에 그린다. 버린 박스는 흐린 회색으로 같이 보여 준다.

    개수가 이상할 때 '무엇이 세어졌는지' 를 볼 수 있어야 한다. 숫자만 있으면
    모델이 못 잡은 건지, 옆 포기가 섞인 건지, 앱이 버린 건지 구분이 안 된다.
    """
    from PIL import ImageDraw

    out = image.copy()
    out.thumbnail((size, size))
    # 박스는 탐지 좌표계에 있다. 줄어든 썸네일 좌표로 옮긴다.
    det_w = math.sqrt(img_area * (image.width / image.height)) if img_area else image.width
    scale = (out.width / det_w) if det_w else 1.0
    d = ImageDraw.Draw(out, "RGBA")

    for b in dropped:                       # 버린 것 먼저 (아래 깔리게)
        d.rectangle([b["x1"] * scale, b["y1"] * scale, b["x2"] * scale, b["y2"] * scale],
                    outline=(150, 150, 150, 110), width=1)
    for b in kept:
        cls = b["cls"].lower()
        color = BOX_COLORS.get("canopy" if cls in CANOPY_CLASSES else _stage(cls),
                               (90, 230, 120))
        wide = 3 if cls in CANOPY_CLASSES else 2
        d.rectangle([b["x1"] * scale, b["y1"] * scale, b["x2"] * scale, b["y2"] * scale],
                    outline=color + (255,), width=wide)
    return out


# 3D 화분·잎 크기는 top_leaf_size(모델1) 를 본다 — size_class(모델2, 소중대품)와는
# 다른 필드다. 손으로 소/중/대품을 바꿔도 top_leaf_size 를 같이 안 바꾸면 모달
# 표시만 바뀌고 3D 는 그대로라 "고쳤는데 반영이 안 된다"로 보인다.
SIZE_TO_TOP_LEAF = {"소품": "소엽", "중품": "중엽", "대품": "대엽"}


# 품 등급은 '가장 큰 잎의 긴 변 길이(cm)'로 가른다.
# 사진 전체 면적 대비 비율로 재던 예전 방식은 구도에 휘둘렸다 — 같은 식물도
# 가까이 찍으면 대품, 멀리서 찍으면 소품이 됐고, 농장 전체 사진에서는 한 개체가
# 화면의 3~5% 뿐이라 비율 조건이 아예 발동하지 않아 사실상 잎 개수로만 갈렸다.
LEAF_SMALL_CM = float(os.environ.get("LEAF_SMALL_CM", "8"))    # 이하 → 소품


LEAF_LARGE_CM = float(os.environ.get("LEAF_LARGE_CM", "16"))   # 초과 → 대품


def _leaf_long_side(box: dict) -> float:
    """잎 박스의 긴 변. 잎이 어느 방향으로 눕든 같은 값이 나오게."""
    return max(box["x2"] - box["x1"], box["y2"] - box["y1"])


def grade_by_leaf_cm(leaf_cm: float) -> str:
    if leaf_cm <= LEAF_SMALL_CM:
        return "소품"
    return "중품" if leaf_cm <= LEAF_LARGE_CM else "대품"


# 캐노피(포기 전체 폭) 기준 등급. 잎 한 장보다 훨씬 크므로 기준치도 따로 둔다.
# 모달에 실측 cm 이 함께 뜨니, 그 값을 보고 본인 기준에 맞춰 조정하시면 된다.
CANOPY_SMALL_CM = float(os.environ.get("CANOPY_SMALL_CM", "12"))   # 이하 → 소품


CANOPY_LARGE_CM = float(os.environ.get("CANOPY_LARGE_CM", "22"))   # 초과 → 대품


def grade_by_canopy_cm(canopy_cm: float) -> str:
    if canopy_cm <= CANOPY_SMALL_CM:
        return "소품"
    return "중품" if canopy_cm <= CANOPY_LARGE_CM else "대품"


def detect_boxes(image: Image.Image, detector, enrich: bool = True):
    """이미지 → (픽셀 좌표 박스 목록, 이미지 면적 px²). 잡음 클래스를 버리고 같은 잎 두 번 잡은 것을 지운다.

    enrich: 색 특징(color_features)을 박스에 붙인다 (ENABLE_COLOR_POSTPROCESS, 앱 기본 켬).
    """
    boxes, area = detector.detect(image)
    boxes = [b for b in boxes if b["cls"].lower() not in NOISE_CLASSES]
    # 색 특징을 박스에 붙여 둔다 — **판단이 아니라 자료다.** 제공자를
    # EnhancedDetector 로 감쌌으면 이미 붙어 있어서 여기서는 아무것도 안 한다.
    if PILMASK and enrich:
        need = [b for b in boxes if "color_features" not in b
                and (b["cls"].lower() not in NON_LEAF or b["cls"].lower() in CANOPY_CLASSES)]
        if need:
            scale = math.sqrt(image.width * image.height / area) if area > 0 else 1.0
            boxes = _vp.enrich_boxes(image, boxes, box_to_px=scale)
    return dedupe_leaves(boxes, image), area


def analyze_photo(raw: bytes, detect: Callable, top, stage):
    """사진 한 장(한 포기) → (metrics, image, boxes_stage, img_area). Raises PhotoError if unreadable.

    detect(image, detector=None) is the caller's box finder (the old app passes its own detect_boxes so its tests
    can swap it); top / stage are the two detectors: the same object means one inference.
    """
    try:
        image = ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert("RGB")   # 폰 사진의 EXIF 회전을 편다
    except Exception:
        raise PhotoError(MSG_UNREADABLE)

    # 모델1(맨 위 잎) 실행
    boxes_top, img_area = detect(image)
    # 모델2(단계) — 제공자가 다를 때만 따로 호출한다. 같은 객체면 재사용해 크레딧 절약.
    if stage is not top:
        boxes_stage, _ = detect(image, stage)
    else:
        boxes_stage = boxes_top

    # 개별 사진은 '이 포기 하나' 를 찍은 것이다. 프레임에 걸린 옆 포기 잎까지
    # 세면 잎 수가 부풀므로, 가운데 캐노피와 거기 딸린 잎만 남긴다.
    # 박스 좌표계는 사진 픽셀과 다를 수 있어(워크플로 리사이즈) 면적에서 되돌린다.
    det_w = math.sqrt(img_area * (image.width / image.height)) if img_area else image.width
    det_h = (img_area / det_w) if det_w else image.height
    same_detector = boxes_stage is boxes_top
    box_to_px = (image.width / det_w) if det_w else 1.0
    kept_top = focus_on_center_canopy(boxes_top, det_w, det_h, image, box_to_px)
    dropped = [b for b in boxes_top if not any(b is k for k in kept_top)]
    boxes_stage = (kept_top if same_detector
                   else focus_on_center_canopy(boxes_stage, det_w, det_h, image, box_to_px))
    boxes_top = kept_top

    metrics = {}
    metrics.update(analyze_top(boxes_top, img_area))        # 모델1 → 3D
    metrics.update(analyze_metrics(boxes_stage, img_area))  # 모델2 → 모달
    # 무엇이 세어졌는지 사진 위에 그려 준다. 숫자만 보여 주면 개수가 이상해도
    # 어디서 틀렸는지 확인할 방법이 없어서, 매번 코드를 뒤져야 했다.
    thumb = _draw_boxes(image, boxes_top, dropped, img_area)
    tb = io.BytesIO(); thumb.save(tb, format="JPEG", quality=80)
    metrics["thumb"] = "data:image/jpeg;base64," + base64.b64encode(tb.getvalue()).decode()
    return metrics, image, boxes_stage, img_area


def _leaf_rgb(colour: dict):
    """_masked_leaf_color 의 결과 → (r, g, b) 또는 None."""
    st = colour.get("color") or {}
    if all(isinstance(st.get(k), (int, float)) and not math.isnan(st[k]) for k in ("r_mean", "g_mean", "b_mean")):
        return st["r_mean"], st["g_mean"], st["b_mean"]
    rgb = (colour.get("pil") or {}).get("mean_rgb")
    return tuple(rgb) if rgb else None


def box_colour(image, boxes, box_to_px: float) -> dict:
    """센 잎 상자들의 '상자 안 전경' 평균 색. 잎마다 같은 무게로 평균한다. 못 재면 빈 dict."""
    leaves = [b for b in boxes if b["cls"].lower() not in NON_LEAF]
    found, via = [], set()
    for b in leaves:
        c = _masked_leaf_color(image, b, box_to_px)
        rgb = _leaf_rgb(c) if c else None
        if rgb:
            found.append(rgb)
            via.add(c.get("via"))
    if not found:
        return {}
    mean = [round(sum(v[i] for v in found) / len(found), 1) for i in range(3)]
    return {"colour_box_rgb": mean, "colour_box_leaves": len(found), "colour_box_of": len(leaves),
            "colour_box_via": "+".join(sorted(v for v in via if v)), "colour_box_label": COLOUR_LABEL}
