"""배경을 걷어내고 식물 픽셀만 True 인 이진 마스크를 만든다.

## 왜 초록으로 자르면 안 되는가 (이 파일에서 제일 중요한 이야기)

배경 제거를 가장 쉽게 하는 방법은 "초록인 픽셀만 남긴다"(ExG=2G-R-B 에 Otsu
문턱)이다. 그런데 우리가 하려는 일은 **신엽·성엽·노엽을 색으로 가르는 것**이라,
마스크가 색을 고르면 학습 자료가 스스로 정답 쪽 신호를 지운다.

여기서 처음에 틀린 짐작을 했다. "ExG 는 노란 잎을 버린다"고 적었는데, 재 보니
**아니었다.** 노랑은 파랑(B)이 낮아 2G-R-B 가 오히려 높다(노랑 200,190,60 →
ExG=+120, 흙 96,68,48 → -8). 색이 고른 잎이면 노랗든 초록이든 ExG 로 깨끗이
갈린다.

실제로 잘리는 건 **갈변한 조직**이다. 그리고 노엽은 통째로 노래지는 게 아니라
가장자리부터 갈변하기 때문에, 잎 한 장 안에서 잘려 나간다. 합성 사진으로 잰 값:

| 잎(긴 축 따라 색 변화) | kmeans IoU | exg IoU | exg 로 잰 b* | 정답 b* |
|---|---|---|---|---|
| 초록 → 노랑     | 1.00 | 1.00 | 46.7 | 46.7 |
| 초록 → 갈변     | 1.00 | 0.83 | 27.2 | 28.3 |
| 노랑 → 갈변     | 0.98 | 0.75 | **50.6** | 46.8 |
| 초록 → 심한갈변 | 0.77 | 0.71 | 22.6 | 23.1 |

'노랑→갈변' 줄이 문제다. ExG 가 갈변한 쪽을 버리니 남은 픽셀이 더 노래서,
b*(노랑축)가 46.8 인 잎을 **50.6 으로 부풀려** 잰다. 노엽 판별에 쓸 축을 바로
그 방향으로 왜곡하는 것이다. 마지막 줄은 kmeans 도 0.77 로 힘든 경우라,
갈변이 심하면 어느 쪽도 완벽하지 않다는 것도 같이 적어 둔다.

그래서 기본 백엔드는 색에 대한 선입견이 없는 쪽으로 골랐다:

| 백엔드 | 어떻게 | 언제 쓰나 |
|---|---|---|
| `rembg` | 학습된 배경제거(U2Net) | 설치돼 있으면 제일 정확하다 |
| `grabcut` | OpenCV GrabCut, 박스로 초기화 | cv2 가 있을 때 |
| `kmeans` | **이 사진에서** 앞/뒤 색을 배워 가른다 (numpy 만) | 기본값. 의존성 없음 |
| `exg` | 초록 문턱 | 비교용으로만. 갈변한 조직을 버린다 |
| `box` | 박스 전체 | 기준선. 배경이 다 섞인다 |

`kmeans` 는 초록을 미리 알지 않는다. 크롭 **네 귀퉁이**를 배경 씨앗으로,
**가운데 타원**을 전경 씨앗으로 삼아 그 사진의 색 분포를 직접 배운다. 잎이
노랗든 붉든, 배경(흙·화분·선반)과 다르기만 하면 갈린다.

## scipy 없이 하는 것들

이 저장소는 의존성을 얇게 유지한다(placement.py 는 의존성이 0 이다). 그래서
형태학 연산·연결요소·구멍 메우기를 numpy 만으로 직접 구현했다. 연결요소는
픽셀마다 도는 대신 **행별 런(run) 단위 union-find** 라 크롭 정도 크기에서는
충분히 빠르다.
"""

from __future__ import annotations

from typing import Dict, List, Optional, Tuple

import numpy as np

from .color import rgb_to_lab

# 마스크를 실제로 계산하는 해상도(긴 변). 잎 하나를 가르는 데 384px 이면 충분하고,
# 원본 해상도로 하면 연결요소·형태학이 느려지기만 한다. 계산 후 원래 크기로 늘린다.
SEG_SIZE = 384

BACKENDS = ("auto", "rembg", "grabcut", "kmeans", "exg", "box")


# --------------------------------------------------------------------------- 형태학
def _shift_or(m: np.ndarray, fill: bool = False) -> np.ndarray:
    """3x3 팽창 — 상하좌우·대각으로 한 칸씩 민 것을 전부 OR.

    `fill` 은 **이미지 바깥에 무엇이 있다고 볼지**다. 이게 이 함수의 핵심이다.

    np.roll 은 쓸 수 없다. roll 은 밖으로 나간 값을 **반대편에서 되감아** 오기
    때문에, 왼쪽 가장자리에 닿은 잎이 오른쪽 가장자리로 샌다. 크롭은 잎이
    테두리에 닿는 게 정상이라(박스를 잎에 맞춰 잘랐으니) 매번 걸린다.

    그리고 팽창과 침식은 바깥을 반대로 봐야 한다:
      · 팽창(전경을 불림)   — 바깥은 배경. fill=False
      · 침식(= 여집합 팽창) — 여집합 입장에서 바깥은 '있는 것'. fill=True

    fill 을 안 넘기면 침식이 **테두리에 닿은 마스크를 안 깎는다.** 그러면 잎과
    배경이 섞인 경계 픽셀이 색 통계에 그대로 남는다. 실제로 이 실수를 했고,
    test_erode_treats_outside_the_image_as_background 가 그걸 잡았다.
    """
    h, w = m.shape
    pad = np.pad(m, 1, constant_values=bool(fill))
    out = m.copy()
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            if dy == 0 and dx == 0:
                continue
            # out[y, x] |= (원본 좌표 (y-dy, x-dx)) — 패딩 배열에서 한 칸 밀어 읽는다
            out |= pad[1 - dy:h + 1 - dy, 1 - dx:w + 1 - dx]
    return out


def dilate(m: np.ndarray, r: int = 1) -> np.ndarray:
    for _ in range(max(0, r)):
        m = _shift_or(m)
    return m


def erode(m: np.ndarray, r: int = 1) -> np.ndarray:
    """침식 = 여집합의 팽창의 여집합.

    여집합을 불릴 때 **이미지 바깥도 여집합(=배경)으로** 본다(fill=True).
    그래야 크롭 테두리에 닿은 잎도 가장자리가 깎여, 잎과 배경이 섞인 경계
    픽셀이 색 통계에서 빠진다.
    """
    for _ in range(max(0, r)):
        m = ~_shift_or(~m, fill=True)
    return m


def opening(m: np.ndarray, r: int = 1) -> np.ndarray:
    """열기 — 점 같은 잡티를 없앤다."""
    return dilate(erode(m, r), r)


def closing(m: np.ndarray, r: int = 1) -> np.ndarray:
    """닫기 — 잎맥·반사 때문에 생긴 작은 구멍을 메운다."""
    return erode(dilate(m, r), r)


# --------------------------------------------------------------------------- 연결요소
def label_components(m: np.ndarray) -> Tuple[np.ndarray, int]:
    """4-이웃 연결요소. (라벨 이미지, 개수). 배경은 0.

    픽셀마다 파이썬 루프를 돌면 크롭 하나에 수십만 번이라 느리다. 행마다
    True 가 이어지는 구간(run)을 찾아 그 단위로 union-find 를 한다 — 런 개수는
    보통 픽셀 수보다 두세 자릿수 작다.
    """
    m = np.asarray(m, dtype=bool)
    h, w = m.shape
    if h == 0 or w == 0 or not m.any():
        return np.zeros((h, w), dtype=np.int32), 0

    # 행별 런 추출
    runs: List[Tuple[int, int, int]] = []        # (row, start, end) end 는 배타적
    row_runs: List[List[int]] = []               # 행 -> 그 행 런들의 인덱스
    for y in range(h):
        row = m[y]
        if not row.any():
            row_runs.append([])
            continue
        # 경계에서 0->1, 1->0 이 되는 지점
        d = np.diff(np.concatenate(([0], row.view(np.int8), [0])))
        starts = np.flatnonzero(d == 1)
        ends = np.flatnonzero(d == -1)
        idxs = []
        for s, e in zip(starts, ends):
            idxs.append(len(runs))
            runs.append((y, int(s), int(e)))
        row_runs.append(idxs)

    parent = list(range(len(runs)))

    def find(a: int) -> int:
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)

    # 위아래로 겹치는 런끼리 잇는다
    for y in range(1, h):
        above, cur = row_runs[y - 1], row_runs[y]
        i = j = 0
        while i < len(above) and j < len(cur):
            _, s1, e1 = runs[above[i]]
            _, s2, e2 = runs[cur[j]]
            if s1 < e2 and s2 < e1:              # 열 구간이 겹친다
                union(above[i], cur[j])
            if e1 <= e2:
                i += 1
            else:
                j += 1

    # 라벨 번호를 1부터 다시 매긴다
    remap: Dict[int, int] = {}
    lab = np.zeros((h, w), dtype=np.int32)
    for ri, (y, s, e) in enumerate(runs):
        root = find(ri)
        if root not in remap:
            remap[root] = len(remap) + 1
        lab[y, s:e] = remap[root]
    return lab, len(remap)


def largest_component(m: np.ndarray, keep_ratio: float = 0.0) -> np.ndarray:
    """제일 큰 덩어리만 남긴다.

    keep_ratio > 0 이면 '제일 큰 것의 이 비율 이상'인 덩어리도 함께 남긴다.
    잎이 잎자루에서 끊겨 보이거나 다른 잎에 가려 두 조각으로 잡힐 때가 있어서,
    무조건 하나만 남기면 멀쩡한 잎 절반이 날아간다.
    """
    lab, n = label_components(m)
    if n == 0:
        return m
    sizes = np.bincount(lab.ravel())
    sizes[0] = 0
    top = int(sizes.max())
    if keep_ratio <= 0:
        return lab == int(sizes.argmax())
    keep = np.flatnonzero(sizes >= max(1, int(top * keep_ratio)))
    return np.isin(lab, keep)


def fill_holes(m: np.ndarray) -> np.ndarray:
    """안쪽 구멍을 메운다.

    바깥 테두리에서 배경을 타고 들어갈 수 있는 곳이 진짜 배경이고, 못 들어가는
    빈 곳은 잎 안의 구멍(잎맥 그늘·반사)이다. 그 구멍만 채운다.
    """
    bg = ~np.asarray(m, dtype=bool)
    lab, n = label_components(bg)
    if n == 0:
        return np.ones_like(bg)
    border = set(np.unique(np.concatenate([lab[0, :], lab[-1, :],
                                           lab[:, 0], lab[:, -1]])).tolist())
    border.discard(0)
    outside = np.isin(lab, list(border)) if border else np.zeros_like(bg)
    return ~outside


# --------------------------------------------------------------------------- 씨앗
def seed_masks(shape: Tuple[int, int], corner: float = 0.16,
               center: float = 0.55) -> Tuple[np.ndarray, np.ndarray]:
    """(전경 씨앗, 배경 씨앗).

    전경 = 가운데 타원. 잎을 감싸는 박스라면 가운데는 거의 확실히 잎이다.
    배경 = 네 귀퉁이. 타원형 잎을 감싸는 사각 박스의 귀퉁이는 거의 확실히 배경이다.
    이 두 가정만 쓰고 색은 안 본다 — 그래서 노란 잎에도 그대로 통한다.
    """
    h, w = shape
    yy, xx = np.mgrid[0:h, 0:w]
    cy, cx = (h - 1) / 2.0, (w - 1) / 2.0
    ry, rx = max(1.0, h * center / 2.0), max(1.0, w * center / 2.0)
    fg = (((yy - cy) / ry) ** 2 + ((xx - cx) / rx) ** 2) <= 1.0

    ch, cw = max(1, int(h * corner)), max(1, int(w * corner))
    bg = np.zeros(shape, dtype=bool)
    bg[:ch, :cw] = True
    bg[:ch, -cw:] = True
    bg[-ch:, :cw] = True
    bg[-ch:, -cw:] = True
    bg &= ~fg
    return fg, bg


# --------------------------------------------------------------------------- k-means
def _kmeans(x: np.ndarray, k: int, iters: int = 12, seed: int = 0) -> np.ndarray:
    """아주 단순한 k-means. 중심 (k,D) 를 돌려준다. 시드 고정이라 결과가 재현된다."""
    if x.shape[0] == 0:
        return np.zeros((0, x.shape[1]))
    k = int(min(k, x.shape[0]))
    rng = np.random.default_rng(seed)

    # k-means++ 초기화 — 무작위로 잡으면 중심 둘이 겹쳐 클러스터가 죽는다
    centers = [x[rng.integers(x.shape[0])]]
    for _ in range(k - 1):
        d = np.min(((x[:, None, :] - np.array(centers)[None, :, :]) ** 2).sum(-1), axis=1)
        tot = d.sum()
        if tot <= 0:
            centers.append(x[rng.integers(x.shape[0])])
            continue
        centers.append(x[rng.choice(x.shape[0], p=d / tot)])
    c = np.array(centers, dtype=np.float64)

    for _ in range(iters):
        d = ((x[:, None, :] - c[None, :, :]) ** 2).sum(-1)
        a = d.argmin(axis=1)
        moved = False
        for j in range(k):
            sel = a == j
            if sel.any():
                nc = x[sel].mean(axis=0)
                if not np.allclose(nc, c[j]):
                    c[j] = nc
                    moved = True
        if not moved:
            break
    return c


def _min_dist(x: np.ndarray, c: np.ndarray) -> np.ndarray:
    if c.shape[0] == 0:
        return np.full(x.shape[0], np.inf)
    return np.sqrt(((x[:, None, :] - c[None, :, :]) ** 2).sum(-1)).min(axis=1)


def mask_kmeans(rgb: np.ndarray, k: int = 3, rounds: int = 3,
                seed: int = 0) -> np.ndarray:
    """이 크롭 안에서 앞/뒤 색을 배워 가른다. numpy 만 쓴다.

    Lab 에서 잰다 — RGB 거리는 사람이 보는 색 차이와 안 맞아서, 어두운 초록과
    어두운 흙이 RGB 로는 가깝게 나온다.
    """
    h, w = rgb.shape[:2]
    lab = rgb_to_lab(rgb.reshape(-1, 3) / 255.0)
    fg_seed, bg_seed = seed_masks((h, w))
    f_idx, b_idx = fg_seed.ravel(), bg_seed.ravel()
    if not f_idx.any() or not b_idx.any():
        return np.ones((h, w), dtype=bool)

    fg_pix, bg_pix = lab[f_idx], lab[b_idx]
    cur = fg_seed.ravel().copy()
    for it in range(max(1, rounds)):
        cf = _kmeans(fg_pix, k, seed=seed + it)
        cb = _kmeans(bg_pix, k, seed=seed + 100 + it)
        cur = _min_dist(lab, cf) < _min_dist(lab, cb)
        if it + 1 >= rounds:
            break
        # 다음 바퀴 씨앗은 이번 결과를 조금 깎아서(확실한 것만) 쓴다
        m2 = cur.reshape(h, w)
        f2, b2 = erode(m2, 2), erode(~m2, 2)
        fg_pix = lab[f2.ravel()] if f2.any() else fg_pix
        bg_pix = lab[b2.ravel()] if b2.any() else bg_pix

    return cur.reshape(h, w)


# --------------------------------------------------------------------------- 다른 백엔드
def mask_exg(rgb: np.ndarray) -> np.ndarray:
    """ExG(2G-R-B)에 Otsu 문턱. **갈변한 조직을 버린다** — 비교용으로만 쓸 것.

    노랑은 안 버린다(B 가 낮아 ExG 가 높다). 문제는 부분 갈변한 노엽이다 —
    갈변한 쪽이 잘려 나가 남은 픽셀이 더 노래 보이고, b*(노랑축)를 부풀려
    잰다. 모듈 맨 위 표에 측정값이 있다.
    """
    x = rgb.astype(np.float64)
    exg = 2 * x[:, :, 1] - x[:, :, 0] - x[:, :, 2]
    v = exg.ravel()
    lo, hi = float(v.min()), float(v.max())
    if hi - lo < 1e-9:
        return np.ones(rgb.shape[:2], dtype=bool)
    hist, edges = np.histogram(v, bins=128, range=(lo, hi))
    p = hist.astype(np.float64) / max(1, hist.sum())
    omega = np.cumsum(p)
    mids = (edges[:-1] + edges[1:]) / 2.0
    mu = np.cumsum(p * mids)
    mu_t = mu[-1]
    denom = omega * (1 - omega)
    with np.errstate(invalid="ignore", divide="ignore"):
        sigma_b = np.where(denom > 1e-12, (mu_t * omega - mu) ** 2 / denom, 0.0)
    return exg > mids[int(np.nanargmax(sigma_b))]


def mask_grabcut(rgb: np.ndarray, iters: int = 5) -> Optional[np.ndarray]:
    """OpenCV GrabCut. cv2 가 없으면 None."""
    try:
        import cv2
    except ImportError:
        return None
    h, w = rgb.shape[:2]
    m = np.full((h, w), cv2.GC_PR_BGD, dtype=np.uint8)
    fg_seed, bg_seed = seed_masks((h, w))
    m[fg_seed] = cv2.GC_PR_FGD
    m[bg_seed] = cv2.GC_BGD
    inner = erode(fg_seed, max(1, min(h, w) // 12))
    m[inner] = cv2.GC_FGD
    bgd, fgd = np.zeros((1, 65), np.float64), np.zeros((1, 65), np.float64)
    try:
        cv2.grabCut(np.ascontiguousarray(rgb[:, :, ::-1]), m, None,
                    bgd, fgd, iters, cv2.GC_INIT_WITH_MASK)
    except Exception:
        return None
    return (m == cv2.GC_FGD) | (m == cv2.GC_PR_FGD)


def mask_rembg(rgb: np.ndarray) -> Optional[np.ndarray]:
    """rembg(U2Net) 알파를 마스크로. 없으면 None.

    설치돼 있으면 이게 제일 정확하다. 다만 첫 실행에 모델(~176MB)을 받으므로
    망이 막힌 곳에서는 못 쓴다 — 그래서 기본값이 아니다.
    """
    try:
        from PIL import Image
        from rembg import remove
    except ImportError:
        return None
    try:
        out = remove(Image.fromarray(rgb.astype(np.uint8), "RGB"))
        a = np.array(out.convert("RGBA"))[:, :, 3]
    except Exception:
        return None
    return a > 127


# --------------------------------------------------------------------------- 다듬기
def cleanup(m: np.ndarray, open_r: int = 1, close_r: int = 2,
            keep_ratio: float = 0.25, fill: bool = True) -> np.ndarray:
    """잡티 제거 → 구멍 메우기 → 큰 덩어리만 남기기."""
    m = np.asarray(m, dtype=bool)
    if not m.any():
        return m
    if open_r:
        m = opening(m, open_r)
    if close_r:
        m = closing(m, close_r)
    if not m.any():
        return m
    if fill:
        m = fill_holes(m)
    return largest_component(m, keep_ratio=keep_ratio)


def _resize_rgb(rgb: np.ndarray, size: Tuple[int, int]) -> np.ndarray:
    from PIL import Image
    return np.array(Image.fromarray(rgb.astype(np.uint8), "RGB")
                    .resize(size, Image.BILINEAR))


def _resize_mask(m: np.ndarray, size: Tuple[int, int]) -> np.ndarray:
    from PIL import Image
    return np.array(Image.fromarray((m.astype(np.uint8) * 255), "L")
                    .resize(size, Image.NEAREST)) > 127


# 객체 종류마다 다듬기 규칙이 다르다. **한 벌로 쓰면 캐노피가 망가진다.**
#
# 잎 하나는 통짜 덩어리라 제일 큰 것만 남기면 되고, 잎맥·반사로 생긴 구멍은
# 메워야 한다. 캐노피는 정반대다 — 원래 잎 여러 장이 **떨어져 있는** 것이라
# 큰 덩어리만 남기면 옆의 작은 새순이 통째로 사라지고, 구멍을 메우면 잎과 잎
# 사이로 보이는 **흙이 잎 색에 섞인다.**
#
# 실제로 이걸로 한 번 틀렸다: 캐노피 하나의 mask_fill 이 예상 0.39 인데 0.26 이
# 나왔고, 원인은 제일 큰 잎의 25% 에 못 미치는 새순이 버려진 것이었다.
CLEAN_PRESETS = {
    # keep_ratio: 제일 큰 덩어리의 이 비율 이상인 덩어리를 남긴다 (0 이면 하나만)
    # fill:       안쪽 구멍을 메울지
    "leaf":   {"keep_ratio": 0.25, "fill": True},
    "canopy": {"keep_ratio": 0.03, "fill": False},
}


def segment(rgb: np.ndarray, backend: str = "auto", *,
            seg_size: int = SEG_SIZE, clean: bool = True,
            keep_ratio: float = 0.25, fill: bool = True,
            kind: str = None) -> Tuple[np.ndarray, str]:
    """크롭 → (이진 마스크, 실제로 쓴 백엔드 이름).

    작은 해상도에서 마스크를 만들고 원래 크기로 늘린다. 색 통계는 **원본
    해상도의 픽셀**로 내므로, 줄여서 잰다고 색이 뭉개지지는 않는다 —
    줄인 건 '어디가 잎이냐'를 정하는 데만 쓴다.

    `kind` 를 주면(‘leaf’/‘canopy’) 그에 맞는 다듬기 규칙을 쓴다. 직접
    keep_ratio·fill 을 준 경우가 우선이다.
    """
    if kind in CLEAN_PRESETS:
        preset = CLEAN_PRESETS[kind]
        keep_ratio = preset["keep_ratio"]
        fill = preset["fill"]
    if backend not in BACKENDS:
        raise ValueError(f"모르는 백엔드: {backend} (가능: {', '.join(BACKENDS)})")
    rgb = np.asarray(rgb)
    if rgb.ndim != 3 or rgb.shape[2] < 3:
        raise ValueError(f"rgb 는 (H,W,3) 이어야 합니다 — 지금은 {rgb.shape}")
    rgb = rgb[:, :, :3]
    h, w = rgb.shape[:2]
    if h == 0 or w == 0:
        return np.zeros((h, w), dtype=bool), "box"

    if backend == "box":
        return np.ones((h, w), dtype=bool), "box"

    # 계산용으로 줄인다
    scale = min(1.0, seg_size / max(h, w))
    small = rgb if scale >= 1.0 else _resize_rgb(rgb, (max(1, int(w * scale)),
                                                      max(1, int(h * scale))))

    order = ["rembg", "grabcut", "kmeans"] if backend == "auto" else [backend]
    m = None
    used = "box"
    for name in order:
        if name == "rembg":
            m = mask_rembg(small)
        elif name == "grabcut":
            m = mask_grabcut(small)
        elif name == "kmeans":
            m = mask_kmeans(small)
        elif name == "exg":
            m = mask_exg(small)
        if m is not None and m.any():
            used = name
            break
        m = None

    if m is None:
        # 어떤 백엔드도 못 만들었다. 박스 전체를 쓰되 이름으로 알린다 —
        # 조용히 배경 섞인 값을 내는 것보다 낫다.
        return np.ones((h, w), dtype=bool), "box(fallback)"

    if clean:
        m = cleanup(m, keep_ratio=keep_ratio, fill=fill)
    if not m.any():
        return np.ones((h, w), dtype=bool), f"{used}(empty->box)"

    if m.shape != (h, w):
        m = _resize_mask(m, (w, h))
    return m, used
