"""색 측정이 맞는지 — 특히 '마스크 밖은 절대 안 센다'를 지키는지.

실행:  python test_leafcolor_color.py
"""

import numpy as np

from leafcolor import color as C


# --------------------------------------------------------------------------- 이름
def test_stat_group_keys_never_collide():
    """다섯 통계 묶음이 같은 키를 내면 뒤엣것이 앞엣것을 조용히 덮어쓴다.

    실제로 이걸로 한 번 당했다 — Lab 의 b*(파랑↔노랑)와 RGB 의 파랑이 둘 다
    b_mean 이라, 표에는 한 칸만 남고 파랑이 사라졌다. 파랑을 본다고 생각하며
    노랑축을 보게 되는데 값이 그럴듯해서 눈으로는 못 잡는다.
    """
    px = np.array([[30.0, 90.0, 40.0], [40.0, 120.0, 50.0], [200.0, 190.0, 60.0]])
    seen = {}
    for fn in (C.rgb_stats, C.ratio_stats, C.chroma_stats, C.hsv_stats, C.lab_stats):
        for k in fn(px):
            assert k not in seen, f"{fn.__name__} 와 {seen[k]} 가 '{k}' 를 함께 씁니다"
            seen[k] = fn.__name__
    # 빈 입력일 때도 같은 키를 내야 한다 — 안 그러면 CSV 칸이 줄마다 달라진다
    empty = np.zeros((0, 3))
    for fn in (C.rgb_stats, C.ratio_stats, C.chroma_stats, C.hsv_stats, C.lab_stats):
        assert set(fn(empty)) == set(fn(px)), f"{fn.__name__}: 빈 입력의 키가 다릅니다"


# --------------------------------------------------------------------------- 마스크
def _leaf_on(bg, leaf=(45, 105, 55), size=40):
    """가운데 정사각형만 잎, 나머지는 배경. 마스크는 잎 영역 그대로."""
    img = np.zeros((size, size, 3), dtype=np.uint8)
    img[:, :] = bg
    m = np.zeros((size, size), dtype=bool)
    q = size // 4
    img[q:size - q, q:size - q] = leaf
    m[q:size - q, q:size - q] = True
    return img, m


def test_background_color_does_not_leak_into_stats():
    """배경을 무슨 색으로 바꿔도 측정값이 같아야 한다. 이 도구의 존재 이유다."""
    leaf = (45, 105, 55)
    ref = None
    for bg in [(0, 0, 0), (255, 255, 255), (200, 30, 30), (30, 30, 200),
               (96, 68, 48), (0, 255, 0)]:
        img, m = _leaf_on(bg, leaf)
        s = C.analyze(img, m)
        got = (s["r_mean"], s["g_mean"], s["b_mean"])
        assert np.allclose(got, leaf), f"배경 {bg} 에서 {got} — 잎 색 {leaf} 이어야 합니다"
        if ref is None:
            ref = s
        else:
            for k in ("exg_mean", "lab_b_mean", "hsv_h_circmean", "r_over_g"):
                assert np.isclose(s[k], ref[k]), f"배경 {bg} 에서 {k} 가 달라졌습니다"


def test_mask_is_what_keeps_the_background_out():
    """마스크를 빼면 값이 실제로 틀려야 한다 — 안 틀리면 마스크가 일을 안 하는 것이다.

    배경색은 흙색으로 잡는다. 검정·흰색으로 잡으면 아래 시험이 증명력을 잃는다:
    그 둘은 반사·그늘 필터에 우연히 걸려서, 마스크가 없어도 값이 맞아 보인다.
    """
    leaf = (45, 105, 55)
    img, m = _leaf_on((96, 68, 48), leaf)       # 흙색 — 어떤 필터에도 안 걸린다
    good = C.analyze(img, m)
    bad = C.analyze(img, np.ones_like(m))
    assert np.allclose((good["r_mean"], good["g_mean"], good["b_mean"]), leaf)
    assert bad["r_mean"] > leaf[0] * 1.5, "마스크 없이 재면 흙의 붉은기가 섞여야 정상입니다"


def test_blackened_background_is_caught_twice():
    """배경 제거한 PNG 를 통째로 평균 내는 흔한 사고. 안전망이 두 겹이다.

    1) 마스크 — 이게 본 방어다.
    2) 그늘 필터 — 마스크를 깜빡해도 새까만 픽셀은 어차피 빠진다. 다만 이건
       배경이 검을 때만 듣는 우연이라 여기에 기대면 안 된다. 필터를 끄면
       그대로 틀린다는 것도 함께 못박아 둔다.
    """
    leaf = (45, 105, 55)
    img, m = _leaf_on((0, 0, 0), leaf)
    assert np.allclose(C.analyze(img, m)["g_mean"], leaf[1])                 # 1
    assert np.allclose(C.analyze(img, np.ones_like(m))["g_mean"], leaf[1])   # 2
    off = C.analyze(img, np.ones_like(m), drop_specular=False)
    assert off["g_mean"] < leaf[1] * 0.5, "두 방어를 다 끄면 검정이 섞여 어두워져야 합니다"


def test_mask_coverage_and_counts():
    img, m = _leaf_on((96, 68, 48), size=40)
    s = C.analyze(img, m)
    assert s["n_mask_pixels"] == 20 * 20
    assert s["n_box_pixels"] == 40 * 40
    assert np.isclose(s["mask_coverage"], 0.25)


def test_specular_and_shadow_pixels_are_dropped():
    """잎 위의 흰 반사와 새까만 그늘은 잎 색이 아니라 조명이다."""
    img, m = _leaf_on((96, 68, 48), leaf=(45, 105, 55), size=40)
    img[12:14, 12:14] = 255                     # 반사
    img[16:18, 16:18] = 2                       # 그늘
    on = C.analyze(img, m, drop_specular=True)
    off = C.analyze(img, m, drop_specular=False)
    assert on["specular_dropped"] == 8, on["specular_dropped"]
    assert np.allclose((on["r_mean"], on["g_mean"], on["b_mean"]), (45, 105, 55))
    assert not np.allclose(off["g_mean"], 105), "안 걸러내면 값이 밀려야 정상입니다"


def test_empty_mask_gives_nan_not_crash():
    img, m = _leaf_on((10, 10, 10))
    s = C.analyze(img, np.zeros_like(m))
    assert s["n_pixels"] == 0
    assert np.isnan(s["r_mean"]) and np.isnan(s["lab_b_mean"])


def test_mask_shape_mismatch_is_an_error():
    img, m = _leaf_on((10, 10, 10), size=20)
    try:
        C.analyze(img, np.ones((10, 10), dtype=bool))
    except ValueError:
        return
    raise AssertionError("크기가 다른 마스크는 막아야 합니다")


# --------------------------------------------------------------------------- 색공간
def test_rgb_to_lab_matches_known_values():
    """알려진 기준값과 맞춘다. 감마를 빼먹으면 여기서 걸린다."""
    px = np.array([[1.0, 1.0, 1.0], [0.0, 0.0, 0.0],
                   [1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0],
                   [0.5, 0.5, 0.5]])
    lab = C.rgb_to_lab(px)
    assert np.allclose(lab[0], [100, 0, 0], atol=0.02), lab[0]
    assert np.allclose(lab[1], [0, 0, 0], atol=0.02), lab[1]
    assert np.allclose(lab[2], [53.24, 80.09, 67.20], atol=0.1), lab[2]
    assert np.allclose(lab[3], [87.73, -86.18, 83.18], atol=0.1), lab[3]
    assert np.allclose(lab[4], [32.30, 79.19, -107.86], atol=0.1), lab[4]
    # 중간 회색: 감마를 안 벗기면 L* 이 50 근처로 나오지만 실제로는 53.4 다
    assert 53.0 < lab[5][0] < 53.8, f"감마 처리가 빠진 듯합니다: L*={lab[5][0]:.2f}"


def test_yellow_leaf_has_higher_lab_b_than_green():
    """b* 는 노랑축이다 — 노엽 판별의 주 축이라 방향이 맞는지 못박아 둔다."""
    green = C.rgb_to_lab(np.array([[45, 105, 55]]) / 255.0)[0]
    yellow = C.rgb_to_lab(np.array([[200, 190, 60]]) / 255.0)[0]
    assert yellow[2] > green[2] + 20, (green[2], yellow[2])
    assert yellow[1] > green[1], "노래지면 a*(초록기)도 올라가야 합니다"


def test_rgb_to_hsv_matches_colorsys():
    import colorsys
    rng = np.random.default_rng(0)
    px = rng.random((200, 3))
    got = C.rgb_to_hsv(px)
    for i in range(px.shape[0]):
        h, s, v = colorsys.rgb_to_hsv(*px[i])
        assert np.isclose(got[i, 0], h * 360.0, atol=1e-6), (i, got[i, 0], h * 360)
        assert np.isclose(got[i, 1], s, atol=1e-9)
        assert np.isclose(got[i, 2], v, atol=1e-9)


def _ang_close(a, b, tol=0.01):
    """각도끼리 비교. 0도와 360도는 같은 각이므로 그냥 빼면 안 된다."""
    return abs(((a - b + 180.0) % 360.0) - 180.0) < tol


def test_circular_mean_wraps():
    """0도와 359도의 평균은 180도가 아니다."""
    assert _ang_close(C.circular_mean_deg(np.array([0.0, 359.0])), 359.5)
    assert _ang_close(C.circular_mean_deg(np.array([10.0, 350.0])), 0.0)
    assert _ang_close(C.circular_mean_deg(np.array([100.0, 140.0])), 120.0)
    assert C.circular_std_deg(np.array([90.0] * 5)) < 1e-6
    assert C.circular_std_deg(np.array([0.0, 90.0, 180.0, 270.0])) > 100


def test_grey_pixels_do_not_steer_hue():
    """무채색은 색상이 아무 값이나 된다 — Hue 평균에서 빠져야 한다."""
    px = np.vstack([np.tile([45.0, 105.0, 55.0], (100, 1)),
                    np.tile([128.0, 128.0, 128.0], (50, 1))])
    h = C.hsv_stats(px)["hsv_h_circmean"]
    assert 100 < h < 160, f"초록 잎인데 Hue 가 {h:.0f}도입니다"


# --------------------------------------------------------------------------- 비율
def test_exg_matches_the_written_formula():
    px = np.array([[10.0, 100.0, 20.0], [50.0, 60.0, 70.0]])
    s = C.ratio_stats(px)
    assert np.isclose(s["exg_mean"], np.mean([2 * 100 - 10 - 20, 2 * 60 - 50 - 70]))
    assert np.isclose(s["r_over_g"], 30.0 / 80.0)     # 평균의 비
    assert np.isclose(s["g_over_b"], 80.0 / 45.0)


def test_ratios_do_not_explode_on_dark_pixels():
    """G 가 0 인 픽셀이 섞여도 R/G 가 무한대로 안 간다 — '평균의 비'라서."""
    px = np.vstack([np.tile([40.0, 100.0, 50.0], (99, 1)), [[10.0, 0.0, 10.0]]])
    s = C.ratio_stats(px)
    assert np.isfinite(s["r_over_g"]) and 0.1 < s["r_over_g"] < 1.0, s["r_over_g"]
    assert np.isfinite(s["exg_norm_mean"])


def test_chroma_is_brightness_invariant():
    """노출이 두 배여도 색도 좌표는 그대로 — 사진 간 비교에 이걸 써야 한다."""
    px = np.array([[40.0, 100.0, 50.0]])
    a = C.chroma_stats(px)
    b = C.chroma_stats(px * 2.0)
    for k in a:
        assert np.isclose(a[k], b[k], equal_nan=True), k
    # raw 평균은 당연히 두 배가 된다
    assert np.isclose(C.rgb_stats(px * 2.0)["g_mean"], 200.0)


def test_exg_norm_is_brightness_invariant_but_exg_is_not():
    px = np.array([[40.0, 100.0, 50.0], [60.0, 120.0, 70.0]])
    assert np.isclose(C.ratio_stats(px)["exg_norm_mean"],
                      C.ratio_stats(px * 1.7)["exg_norm_mean"])
    assert not np.isclose(C.ratio_stats(px)["exg_mean"],
                          C.ratio_stats(px * 1.7)["exg_mean"])


# --------------------------------------------------------------------------- 히스토그램
def test_histogram_counts_only_masked_pixels():
    img, m = _leaf_on((255, 255, 255), leaf=(45, 105, 55), size=40)
    s = C.analyze(img, m, bins=8)
    for ch in "rgb":
        assert sum(s["hist"][ch]) == s["n_pixels"] == 400, ch
    # 흰 배경(마지막 칸)이 하나도 안 들어가야 한다
    assert s["hist"]["r"][-1] == 0, s["hist"]["r"]
    assert len(s["hist"]["bin_edges"]) == 9


def test_white_reference_shifts_toward_neutral():
    """분홍 조명 아래에서 찍힌 사진을 흰 기준면으로 되돌린다."""
    img, m = _leaf_on((0, 0, 0), leaf=(60, 100, 80))
    plain = C.analyze(img, m)
    fixed = C.analyze(img, m, white_ref=[220, 200, 210])   # 붉은기 도는 조명
    assert plain["white_balanced"] is False and fixed["white_balanced"] is True
    # R 이득이 1보다 작아져 R 이 내려가야 한다
    assert fixed["r_mean"] < plain["r_mean"], (plain["r_mean"], fixed["r_mean"])


if __name__ == "__main__":
    ts = [v for k, v in sorted(globals().items())
          if k.startswith("test_") and callable(v)]
    for t in ts:
        t()
        print(f"  ✔ {t.__name__}")
    print(f"\n{len(ts)}개 통과")
