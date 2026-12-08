"""마스크 안쪽 픽셀만 골라 색을 재는 곳.

여기서 지키는 약속은 하나다 — **마스크가 True 인 픽셀만 센다.** 배경을 검게
칠하거나 투명하게 만든 이미지를 그대로 평균 내면 그 검정·흰색이 통계에 섞인다.
그래서 이 파일의 모든 함수는 `rgb` 와 `mask` 를 함께 받고, 제일 먼저
`rgb[mask]` 로 유효 픽셀만 1차원으로 뽑아 놓고 시작한다.

## 왜 값을 여러 벌 내는가

같은 잎도 사진마다 다른 값이 나온다. 조명이 다르고(이 온실은 분홍빛 LED 다),
휴대폰이 화이트밸런스를 제멋대로 잡는다. 그래서 세 층으로 낸다.

1. **raw**  — R,G,B 평균·중앙값. 사람이 눈으로 확인할 때 쓴다. 사진 간 비교는
   위험하다.
2. **ratio / chroma** — R/G, 2g-r-b 처럼 밝기가 약분되는 값. 노출이 달라도
   비교적 버틴다. 학습 특징으로는 이쪽이 낫다.
3. **HSV / Lab** — 색상(Hue)과 채도를 밝기와 분리해서 본다. Lab 의 b* 는
   "파랑↔노랑" 축이라 **노엽 판별에 그대로 쓸 수 있는 축**이다.

## 자주 틀리는 두 곳

- **Hue 는 원형이다.** 0도와 359도는 1도 차이인데 산술평균을 내면 180도가
  나온다. 잎(40~160도)만 보면 안 걸리지만, 한 번 틀리면 조용히 틀리므로
  처음부터 원형평균으로 낸다.
- **비율은 '평균의 비'와 '비의 평균'이 다르다.** 어두운 픽셀에서 G 가 0 에
  가까우면 R/G 가 폭발해 평균을 망친다. 그래서 R/G 류는 **평균의 비**로,
  ExG 는 관례대로 **픽셀마다 구한 뒤 평균**으로 낸다. 이름에 그 차이를 적어 둔다.
"""

from __future__ import annotations

import math
from typing import Dict, Optional

import numpy as np

# 히스토그램 기본 칸 수. 32칸이면 8비트 값 8개가 한 칸에 들어간다 — 잎 색을
# 비교하기엔 충분하고, CSV 한 줄에 넣어도 96칸이라 아직 읽을 만하다.
HIST_BINS = 32

# 잎 색이 아닌 픽셀을 마스크 안에서 한 번 더 걷어낼 때 쓰는 기본 문턱.
# 흰 반사(스펙큘러)는 잎 색이 아니라 조명 색이고, 새까만 그늘은 센서 잡음이다.
# 넉넉하게 잡아서 정상 픽셀은 안 버린다.
BRIGHT_CUT = 250.0     # 세 채널이 모두 이 이상이면 반사로 본다
DARK_CUT = 12.0        # 세 채널이 모두 이 이하면 그늘로 본다


# --------------------------------------------------------------------------- 색공간
def _srgb_to_linear(c: np.ndarray) -> np.ndarray:
    """sRGB 감마를 벗긴다. XYZ·Lab 로 가려면 반드시 거쳐야 한다.

    이걸 건너뛰고 바로 행렬을 곱하는 코드가 흔한데, 그러면 L* 이 어두운 쪽에서
    통째로 밀린다.
    """
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


# sRGB(D65) → XYZ. IEC 61966-2-1.
_M_RGB2XYZ = np.array([[0.4124564, 0.3575761, 0.1804375],
                       [0.2126729, 0.7151522, 0.0721750],
                       [0.0193339, 0.1191920, 0.9503041]])
# D65 백색점
_WHITE_D65 = np.array([0.95047, 1.00000, 1.08883])


def rgb_to_lab(rgb01: np.ndarray) -> np.ndarray:
    """(N,3) 0~1 sRGB → (N,3) CIE L*a*b* (D65).

    L* 0~100, a* 초록(-)↔빨강(+), b* 파랑(-)↔노랑(+).
    잎이 노래지면 b* 가 오른다 — 노엽 판별에 가장 직접적인 축이다.
    """
    lin = _srgb_to_linear(np.asarray(rgb01, dtype=np.float64))
    xyz = lin @ _M_RGB2XYZ.T
    t = xyz / _WHITE_D65

    eps = 216.0 / 24389.0            # (6/29)^3
    kappa = 24389.0 / 27.0           # (29/3)^3
    f = np.where(t > eps, np.cbrt(t), (kappa * t + 16.0) / 116.0)

    L = 116.0 * f[:, 1] - 16.0
    a = 500.0 * (f[:, 0] - f[:, 1])
    b = 200.0 * (f[:, 1] - f[:, 2])
    return np.stack([L, a, b], axis=1)


def rgb_to_hsv(rgb01: np.ndarray) -> np.ndarray:
    """(N,3) 0~1 RGB → (N,3) HSV. H 는 **도(0~360)**, S·V 는 0~1.

    colorsys 를 픽셀마다 부르면 수십만 번 파이썬 루프를 돈다. 벡터로 한다.
    """
    r, g, b = rgb01[:, 0], rgb01[:, 1], rgb01[:, 2]
    mx = np.max(rgb01, axis=1)
    mn = np.min(rgb01, axis=1)
    d = mx - mn

    h = np.zeros_like(mx)
    # d 가 0 이면 무채색이라 색상이 정의되지 않는다. 0 으로 두고 나중에 채도로 거른다.
    nz = d > 1e-12
    # 최댓값이 어느 채널이냐로 갈린다
    ismax_r = nz & (mx == r)
    ismax_g = nz & (mx == g) & ~ismax_r
    ismax_b = nz & ~ismax_r & ~ismax_g
    with np.errstate(invalid="ignore", divide="ignore"):
        h[ismax_r] = (60.0 * ((g[ismax_r] - b[ismax_r]) / d[ismax_r])) % 360.0
        h[ismax_g] = (60.0 * ((b[ismax_g] - r[ismax_g]) / d[ismax_g]) + 120.0) % 360.0
        h[ismax_b] = (60.0 * ((r[ismax_b] - g[ismax_b]) / d[ismax_b]) + 240.0) % 360.0

    s = np.zeros_like(mx)
    pos = mx > 1e-12
    s[pos] = d[pos] / mx[pos]
    return np.stack([h, s, mx], axis=1)


def circular_mean_deg(deg: np.ndarray) -> float:
    """각도의 평균. 0도와 359도의 평균은 180도가 아니라 359.5도다."""
    if deg.size == 0:
        return float("nan")
    rad = np.deg2rad(deg.astype(np.float64))
    return float(np.rad2deg(math.atan2(float(np.sin(rad).mean()),
                                       float(np.cos(rad).mean()))) % 360.0)


def circular_std_deg(deg: np.ndarray) -> float:
    """각도의 흩어짐. 0(다 같은 방향)~180(제멋대로)."""
    if deg.size == 0:
        return float("nan")
    rad = np.deg2rad(deg.astype(np.float64))
    R = math.hypot(float(np.cos(rad).mean()), float(np.sin(rad).mean()))
    R = min(1.0, max(1e-12, R))
    return float(np.rad2deg(math.sqrt(-2.0 * math.log(R))))


# --------------------------------------------------------------------------- 픽셀 고르기
def valid_pixels(rgb: np.ndarray, mask: np.ndarray,
                 drop_specular: bool = True,
                 bright_cut: float = BRIGHT_CUT,
                 dark_cut: float = DARK_CUT) -> np.ndarray:
    """마스크 안쪽에서 **잎 색으로 쓸 수 있는** 픽셀만 (N,3) 으로 뽑는다.

    rgb 는 (H,W,3) uint8 또는 float(0~255), mask 는 (H,W) bool.

    마스크만 걸러도 배경은 빠지지만, 잎 위의 흰 반사와 새까만 그늘은 여전히
    남는다. 둘 다 '잎의 색'이 아니라 '조명의 색'과 '신호 없음'이라, 평균에
    들어가면 잎이 실제보다 밝고 채도 낮게 보인다. 기본으로 걷어내되 문턱을
    넉넉히 둬서 멀쩡한 픽셀은 안 버린다. `drop_specular=False` 로 끌 수 있다.
    """
    rgb = np.asarray(rgb)
    mask = np.asarray(mask, dtype=bool)
    if rgb.ndim != 3 or rgb.shape[2] < 3:
        raise ValueError(f"rgb 는 (H,W,3) 이어야 합니다 — 지금은 {rgb.shape}")
    if mask.shape != rgb.shape[:2]:
        raise ValueError(f"마스크 크기가 다릅니다: {mask.shape} vs {rgb.shape[:2]}")

    px = rgb[mask][:, :3].astype(np.float64)
    if px.size == 0 or not drop_specular:
        return px

    keep = ~(np.all(px >= bright_cut, axis=1) | np.all(px <= dark_cut, axis=1))
    kept = px[keep]
    # 전부 걸러졌다면 문턱이 이 사진에 안 맞는 것이다. 걸러내기 전 값을 돌려주는
    # 편이, 픽셀 0개로 통계를 통째로 잃는 것보다 낫다.
    return kept if kept.shape[0] else px


# --------------------------------------------------------------------------- 통계
def _quant(v: np.ndarray) -> Dict[str, float]:
    """한 축의 평균·중앙값·표준편차·최소·최대·사분위."""
    if v.size == 0:
        return {k: float("nan") for k in
                ("mean", "median", "std", "min", "max", "p25", "p75")}
    return {"mean": float(np.mean(v)), "median": float(np.median(v)),
            "std": float(np.std(v)), "min": float(np.min(v)),
            "max": float(np.max(v)),
            "p25": float(np.percentile(v, 25)),
            "p75": float(np.percentile(v, 75))}


def _safe_div(a: float, b: float) -> float:
    return float(a / b) if b not in (0, 0.0) and np.isfinite(b) and abs(b) > 1e-12 else float("nan")


def rgb_stats(px: np.ndarray) -> Dict[str, float]:
    """R,G,B 각각의 평균·중앙값 등 (0~255 눈금)."""
    out = {}
    for i, name in enumerate(("r", "g", "b")):
        for k, v in _quant(px[:, i]).items():
            out[f"{name}_{k}"] = v
    return out


def ratio_stats(px: np.ndarray) -> Dict[str, float]:
    """비율과 식생지수.

    **R/G 류는 '평균의 비'** 다. 픽셀마다 나눠서 평균 내면 어두운 픽셀의 G 가
    0 에 가까워 값이 폭발한다(1/0.001 = 1000). 평균을 먼저 내면 그 폭발이 없다.

    **ExG 는 '픽셀마다 구한 뒤 평균'** 이다. 이쪽이 문헌의 관례이고, 2G-R-B 는
    분모가 없어 폭발하지 않는다. 흩어짐도 같이 내는데, ExG 의 표준편차는
    "이 잎 안에서 초록 정도가 얼마나 고른가"라서 반쯤 노래진 잎을 잡아낸다.

    exg   : 2G-R-B, 원본 0~255 눈금 (사용자가 적은 식 그대로)
    exg_norm : 2g-r-b, g=G/(R+G+B) 인 색도 좌표 (Woebbecke 1995 원형).
               밝기가 약분돼 **사진 간 비교는 이쪽을 써야 한다.**
    """
    if px.size == 0:
        keys = ["r_over_g", "g_over_r", "g_over_b", "b_over_g", "r_over_b",
                "exg_mean", "exg_median", "exg_std",
                "exg_norm_mean", "exg_norm_median", "exg_norm_std",
                "exr_mean", "exgr_mean", "gli_mean", "vari_mean", "ndi_mean"]
        return {k: float("nan") for k in keys}

    R, G, B = px[:, 0], px[:, 1], px[:, 2]
    mR, mG, mB = float(R.mean()), float(G.mean()), float(B.mean())

    # --- 평균의 비 ---
    out = {"r_over_g": _safe_div(mR, mG), "g_over_r": _safe_div(mG, mR),
           "g_over_b": _safe_div(mG, mB), "b_over_g": _safe_div(mB, mG),
           "r_over_b": _safe_div(mR, mB)}

    # --- 픽셀마다 구하는 값 ---
    exg = 2.0 * G - R - B                       # 0~255 눈금
    out["exg_mean"] = float(exg.mean())
    out["exg_median"] = float(np.median(exg))
    out["exg_std"] = float(exg.std())

    total = R + G + B
    ok = total > 1e-9
    if ok.any():
        r_c, g_c, b_c = R[ok] / total[ok], G[ok] / total[ok], B[ok] / total[ok]
        exg_n = 2.0 * g_c - r_c - b_c           # -1 ~ 2
        out["exg_norm_mean"] = float(exg_n.mean())
        out["exg_norm_median"] = float(np.median(exg_n))
        out["exg_norm_std"] = float(exg_n.std())
        out["exr_mean"] = float((1.4 * r_c - g_c).mean())         # Excess Red
        out["exgr_mean"] = float((exg_n - (1.4 * r_c - g_c)).mean())
    else:
        for k in ("exg_norm_mean", "exg_norm_median", "exg_norm_std",
                  "exr_mean", "exgr_mean"):
            out[k] = float("nan")

    # 밝기에 덜 흔들리는 정규화 지수들. 분모가 0 이 되는 픽셀은 빼고 평균 낸다.
    def _mean_where(num: np.ndarray, den: np.ndarray) -> float:
        good = np.abs(den) > 1e-9
        return float((num[good] / den[good]).mean()) if good.any() else float("nan")

    out["gli_mean"] = _mean_where(2.0 * G - R - B, 2.0 * G + R + B)     # Green Leaf Index
    out["vari_mean"] = _mean_where(G - R, G + R - B)                    # VARI
    out["ndi_mean"] = _mean_where(G - R, G + R)                         # 정규화 차이
    return out


def chroma_stats(px: np.ndarray) -> Dict[str, float]:
    """색도 좌표 r,g,b (각 채널 ÷ 세 채널 합). 밝기가 약분된다.

    노출이 두 배여도 값이 안 변하므로, 다른 날 찍은 사진을 견주려면 raw RGB 가
    아니라 이쪽을 봐야 한다. 셋을 더하면 항상 1 이라 실제 자유도는 둘이다.
    """
    if px.size == 0:
        return {f"{c}_chroma_{k}": float("nan")
                for c in "rgb" for k in ("mean", "median", "std")}
    total = px.sum(axis=1)
    ok = total > 1e-9
    out = {}
    for i, name in enumerate("rgb"):
        v = px[ok, i] / total[ok] if ok.any() else np.array([])
        q = _quant(v)
        for k in ("mean", "median", "std"):
            out[f"{name}_chroma_{k}"] = q[k]
    return out


def hsv_stats(px: np.ndarray) -> Dict[str, float]:
    """HSV 통계. H 는 원형평균, S·V 는 보통 평균.

    무채색 픽셀(S≈0)은 색상이 아무 값이나 되므로 H 평균에서 뺀다. 안 그러면
    회색 픽셀 몇 개가 색상 평균을 아무 데로나 끌고 간다.
    """
    if px.size == 0:
        return {k: float("nan") for k in
                ("hsv_h_circmean", "hsv_h_circstd", "hsv_h_median",
                 "hsv_s_mean", "hsv_s_median", "hsv_s_std",
                 "hsv_v_mean", "hsv_v_median", "hsv_v_std")}
    hsv = rgb_to_hsv(px / 255.0)
    h, s, v = hsv[:, 0], hsv[:, 1], hsv[:, 2]
    colored = s > 0.08                      # 이 아래는 색상이 의미 없다
    hh = h[colored] if colored.any() else h
    out = {"hsv_h_circmean": circular_mean_deg(hh),
           "hsv_h_circstd": circular_std_deg(hh),
           "hsv_h_median": float(np.median(hh)) if hh.size else float("nan")}
    for name, arr in (("s", s), ("v", v)):
        q = _quant(arr)
        for k in ("mean", "median", "std"):
            out[f"hsv_{name}_{k}"] = q[k]
    return out


def lab_stats(px: np.ndarray) -> Dict[str, float]:
    """Lab 통계 + 색상각/채도.

    **b* 가 노엽 판별의 주 축이다.** 파랑(-)에서 노랑(+)으로 가는 축이라,
    잎이 노래지면 b* 가 곧장 오른다. a* 는 초록(-)↔빨강(+) 이라 붉은 반점도 잡는다.

    hab(색상각) = atan2(b*, a*) — Lab 평면에서의 각도라 이것도 원형평균으로 낸다.
    cab(채도)  = sqrt(a*^2 + b*^2) — 색이 얼마나 진한가.

    키에 `lab_` 를 붙이는 건 취향이 아니라 필수다. Lab 의 b* 와 RGB 의 파랑이
    둘 다 `b_mean` 이 되어 뒤에 갱신되는 쪽이 앞을 **조용히 덮어썼다**. 표에는
    b_mean 한 칸만 남아서, 파랑을 본다고 생각하며 노랑축을 보게 된다.
    test_color.py 의 이름 충돌 검사가 이걸 막는다.
    """
    if px.size == 0:
        keys = ["lab_L_mean", "lab_L_median", "lab_L_std",
                "lab_a_mean", "lab_a_median", "lab_a_std",
                "lab_b_mean", "lab_b_median", "lab_b_std",
                "lab_hab_circmean", "lab_cab_mean", "lab_cab_median"]
        return {k: float("nan") for k in keys}
    lab = rgb_to_lab(px / 255.0)
    out = {}
    for i, name in enumerate(("L", "a", "b")):
        q = _quant(lab[:, i])
        for k in ("mean", "median", "std"):
            out[f"lab_{name}_{k}"] = q[k]
    hab = np.rad2deg(np.arctan2(lab[:, 2], lab[:, 1])) % 360.0
    cab = np.hypot(lab[:, 1], lab[:, 2])
    out["lab_hab_circmean"] = circular_mean_deg(hab)
    out["lab_cab_mean"] = float(cab.mean())
    out["lab_cab_median"] = float(np.median(cab))
    return out


def histograms(px: np.ndarray, bins: int = HIST_BINS) -> Dict[str, list]:
    """R,G,B 히스토그램 (0~255 를 bins 칸으로).

    비율이 아니라 **개수**로 담는다. 그래야 여러 잎을 나중에 그냥 더할 수 있고,
    픽셀 수가 적은 잎과 많은 잎을 구별할 수 있다. 비율이 필요하면 나눠 쓰면 된다.
    """
    edges = np.linspace(0.0, 255.0, bins + 1)
    out = {}
    for i, name in enumerate(("r", "g", "b")):
        if px.size == 0:
            out[name] = [0] * bins
        else:
            cnt, _ = np.histogram(px[:, i], bins=edges)
            out[name] = [int(c) for c in cnt]
    out["bin_edges"] = [float(e) for e in edges]
    return out


def analyze(rgb: np.ndarray, mask: np.ndarray, *,
            bins: int = HIST_BINS,
            drop_specular: bool = True,
            white_ref: Optional[np.ndarray] = None) -> Dict:
    """마스크 안쪽 픽셀만으로 색 통계 한 벌을 낸다.

    white_ref 를 주면(사진 속 흰/회색 기준면의 RGB) 그레이월드 대신 그 값으로
    채널 이득을 맞춰 화이트밸런스를 보정한 뒤 잰다. 다른 날 찍은 사진을 견줄
    때 필요하다 — 보정 안 하면 조명 색이 잎 색으로 둔갑한다.
    """
    px = valid_pixels(rgb, mask, drop_specular=drop_specular)
    n_mask = int(np.count_nonzero(mask))
    n_box = int(np.asarray(mask).size)

    if white_ref is not None:
        wr = np.asarray(white_ref, dtype=np.float64).reshape(3)
        if np.all(wr > 1e-6):
            gain = wr.mean() / wr             # 기준면이 무채색이 되도록
            px = np.clip(px * gain, 0.0, 255.0)

    out: Dict = {
        "n_pixels": int(px.shape[0]),
        "n_mask_pixels": n_mask,
        "n_box_pixels": n_box,
        "mask_coverage": float(n_mask / n_box) if n_box else float("nan"),
        "specular_dropped": n_mask - int(px.shape[0]),
        "white_balanced": white_ref is not None,
    }
    out.update(rgb_stats(px))
    out.update(ratio_stats(px))
    out.update(chroma_stats(px))
    out.update(hsv_stats(px))
    out.update(lab_stats(px))
    out["hist"] = histograms(px, bins=bins)
    return out
