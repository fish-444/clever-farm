"""배경 제거와 마스크 다듬기.

실행:  python test_leafcolor_segment.py

여기서 지키려는 건 하나다 — **마스크가 색을 고르면 안 된다.** 마스크가 어떤
색의 픽셀을 골라 버리면, 신엽·성엽·노엽을 색으로 가르려고 만드는 자료가
스스로 정답을 지운다.
"""

import numpy as np

from leafcolor import color as C
from leafcolor import segment as S

SOIL = (96, 68, 48)


def _scene(leaf_rgb, size=120, ra=34, rb=22, bg=SOIL, seed=3):
    """흙 배경 위에 타원 잎 하나. (이미지, 정답 마스크)."""
    rng = np.random.default_rng(seed)
    img = np.zeros((size, size, 3), dtype=np.float64)
    img[:, :] = bg
    yy, xx = np.mgrid[0:size, 0:size]
    c = (size - 1) / 2
    ell = ((xx - c) / ra) ** 2 + ((yy - c) / rb) ** 2 <= 1.0
    img[ell] = leaf_rgb
    img += rng.normal(0, 4.0, img.shape)
    return np.clip(img, 0, 255).astype(np.uint8), ell


def _iou(a, b):
    a, b = np.asarray(a, bool), np.asarray(b, bool)
    u = (a | b).sum()
    return float((a & b).sum() / u) if u else 0.0


# --------------------------------------------------------------------------- 형태학
def test_dilate_and_erode_are_inverse_on_a_thick_blob():
    m = np.zeros((30, 30), dtype=bool)
    m[10:20, 10:20] = True
    assert S.dilate(m, 1).sum() == 12 * 12
    assert S.erode(m, 1).sum() == 8 * 8
    assert np.array_equal(S.erode(S.dilate(m, 2), 2), m)


def test_erode_treats_outside_the_image_as_background():
    """가장자리에 붙은 덩어리는 침식할 때 밖에서 안 부풀어야 한다."""
    m = np.ones((10, 10), dtype=bool)
    assert S.erode(m, 1).sum() == 8 * 8


def test_opening_removes_specks_closing_fills_pinholes():
    m = np.zeros((30, 30), dtype=bool)
    m[10:20, 10:20] = True
    m[2, 2] = True                       # 점 잡티
    assert not S.opening(m, 1)[2, 2]
    m2 = np.zeros((30, 30), dtype=bool)
    m2[10:20, 10:20] = True
    m2[15, 15] = False                   # 바늘구멍
    assert S.closing(m2, 1)[15, 15]


# --------------------------------------------------------------------------- 연결요소
def test_label_components_counts_and_separates():
    m = np.zeros((20, 20), dtype=bool)
    m[2:6, 2:6] = True
    m[12:18, 12:18] = True
    m[10, 1] = True
    lab, n = S.label_components(m)
    assert n == 3, n
    assert len(set(lab[lab > 0].tolist())) == 3
    assert lab[3, 3] != lab[14, 14]
    # 같은 덩어리 안은 같은 번호
    assert lab[2, 2] == lab[5, 5]


def test_label_components_joins_diagonal_runs_through_shared_columns():
    """행별 런을 잇는 방식이라 계단 모양에서 틀리기 쉽다."""
    m = np.zeros((6, 6), dtype=bool)
    m[1, 1:3] = True
    m[2, 2:4] = True          # 위 런과 열 2 에서 겹친다 → 같은 덩어리
    m[4, 0] = True            # 따로
    lab, n = S.label_components(m)
    assert n == 2, (n, lab)
    assert lab[1, 1] == lab[2, 3]


def test_largest_component_and_keep_ratio():
    m = np.zeros((40, 40), dtype=bool)
    m[2:22, 2:22] = True                 # 400
    m[30:36, 30:36] = True               # 36  (=9%)
    assert S.largest_component(m).sum() == 400
    assert S.largest_component(m, keep_ratio=0.05).sum() == 436
    assert S.largest_component(m, keep_ratio=0.5).sum() == 400


def test_fill_holes_fills_enclosed_only():
    m = np.zeros((30, 30), dtype=bool)
    m[5:25, 5:25] = True
    m[12:16, 12:16] = False              # 안쪽 구멍
    m[0:3, 0:3] = False                  # 바깥(원래 배경)
    f = S.fill_holes(m)
    assert f[13, 13], "안쪽 구멍은 메워야 합니다"
    assert not f[1, 1], "바깥 배경까지 메우면 안 됩니다"


# --------------------------------------------------------------------------- 색 편향
def test_kmeans_finds_a_yellow_leaf_just_as_well_as_a_green_one():
    """**이 파일에서 제일 중요한 시험.** 노란 잎이 마스크에서 빠지면 안 된다."""
    for name, rgb in (("성엽(진초록)", (45, 105, 55)),
                      ("신엽(연두)", (150, 200, 70)),
                      ("노엽(노랑)", (200, 190, 60))):
        img, truth = _scene(rgb)
        m, used = S.segment(img, backend="kmeans")
        assert used == "kmeans"
        assert _iou(m, truth) > 0.9, f"{name}: 마스크 IoU {_iou(m, truth):.2f}"


def _gradient_scene(a, b, size=120, ra=40, rb=24, bg=SOIL, seed=3):
    """긴 축을 따라 색이 a→b 로 변하는 잎.

    실제 노엽은 통째로 노래지지 않고 **가장자리부터 갈변한다.** 색이 고른
    합성 잎으로는 마스크의 색 편향이 안 드러난다 — Otsu 가 잎과 배경 사이
    아무 데나 자르면 되기 때문이다. 잎 안에서 색이 변해야 문턱이 잎을 가른다.
    """
    rng = np.random.default_rng(seed)
    img = np.zeros((size, size, 3), dtype=np.float64)
    img[:, :] = bg
    yy, xx = np.mgrid[0:size, 0:size]
    c = (size - 1) / 2
    ell = ((xx - c) / ra) ** 2 + ((yy - c) / rb) ** 2 <= 1.0
    t = np.clip((xx - (c - ra)) / (2 * ra), 0, 1)
    for i in range(3):
        img[:, :, i] = np.where(ell, a[i] + (b[i] - a[i]) * t, img[:, :, i])
    img += rng.normal(0, 4.0, img.shape)
    return np.clip(img, 0, 255).astype(np.uint8), ell


def test_exg_keeps_pure_yellow_so_do_not_claim_otherwise():
    """처음에 '초록 문턱은 노란 잎을 버린다'고 적었다가 이 시험에 반증당했다.

    노랑은 파랑이 낮아 2G-R-B 가 오히려 높다(노랑 +120, 흙 -8). 색이 고른
    노란 잎이면 exg 로도 깨끗이 갈린다. 문서가 다시 그 틀린 주장으로 돌아가지
    않도록 사실 쪽을 시험으로 박아 둔다.
    """
    img, truth = _scene((200, 190, 60))
    assert _iou(S.segment(img, backend="exg")[0], truth) > 0.95


def test_exg_drops_browned_tissue_and_inflates_the_yellowness_it_measures():
    """**진짜 편향은 갈변 쪽이다.** 부분 갈변한 노엽에서 갈변한 쪽이 잘려 나가,
    남은 픽셀이 더 노래서 b*(노랑축)를 실제보다 높게 잰다 — 노엽 판별에 쓸
    바로 그 축을 왜곡한다.
    """
    img, truth = _gradient_scene((200, 190, 60), (120, 85, 45))   # 노랑 → 갈변
    m_k, _ = S.segment(img, backend="kmeans")
    m_x, _ = S.segment(img, backend="exg")

    iou_k, iou_x = _iou(m_k, truth), _iou(m_x, truth)
    assert iou_k > 0.9, iou_k
    assert iou_x < iou_k - 0.15, (iou_k, iou_x)

    true_b = C.analyze(img, truth)["lab_b_mean"]
    b_k = C.analyze(img, m_k)["lab_b_mean"]
    b_x = C.analyze(img, m_x)["lab_b_mean"]
    assert abs(b_k - true_b) < 2.0, (b_k, true_b)
    assert b_x > true_b + 2.0, f"exg 가 b* 를 부풀려야 합니다: {b_x:.1f} vs 정답 {true_b:.1f}"


def test_kmeans_holds_up_across_the_whole_green_to_brown_range():
    """단계별 대표색 전부에서 마스크가 잎을 잡아야 한다."""
    for name, rgb in (("성엽(진초록)", (45, 105, 55)),
                      ("신엽(연두)", (150, 200, 70)),
                      ("노엽(노랑)", (200, 190, 60)),
                      ("노엽(갈변)", (150, 120, 60))):
        img, truth = _scene(rgb)
        m, used = S.segment(img, backend="kmeans")
        assert used == "kmeans"
        assert _iou(m, truth) > 0.9, f"{name}: IoU {_iou(m, truth):.2f}"


def test_severe_browning_is_hard_for_both_and_we_say_so():
    """정직하게 남겨 두는 한계 — 심하게 갈변하면 kmeans 도 흙과 잘 못 가른다.

    좋아지면(예: rembg 를 깔면) 시험이 알려 주도록 상한도 함께 건다.
    """
    img, truth = _gradient_scene((45, 105, 55), (115, 80, 45))
    iou_k = _iou(S.segment(img, backend="kmeans")[0], truth)
    assert 0.6 < iou_k < 0.95, (
        f"심한 갈변에서 kmeans IoU 가 {iou_k:.2f} 입니다. 0.95 를 넘었다면 "
        f"좋아진 것이니 이 시험과 문서의 한계 서술을 갱신하세요.")


# --------------------------------------------------------------------------- 캐노피 프리셋
def test_canopy_preset_keeps_a_small_satellite_leaf():
    """캐노피는 잎 여러 장이 **떨어져 있는** 것이다. 큰 것만 남기면 새순이 사라진다."""
    size = 160
    img = np.zeros((size, size, 3), dtype=np.uint8)
    img[:, :] = SOIL
    yy, xx = np.mgrid[0:size, 0:size]
    big = ((xx - 55) / 38.0) ** 2 + ((yy - 70) / 26.0) ** 2 <= 1.0
    small = ((xx - 130) / 13.0) ** 2 + ((yy - 125) / 9.0) ** 2 <= 1.0   # 큰 것의 약 12%
    img[big] = (45, 105, 55)
    img[small] = (150, 200, 70)

    leafish, _ = S.segment(img, backend="kmeans", kind="leaf")
    canopyish, _ = S.segment(img, backend="kmeans", kind="canopy")
    # 잎 규칙(keep_ratio 0.25)은 작은 것을 버리고, 캐노피 규칙(0.03)은 남긴다
    assert not leafish[125, 130], "잎 규칙이라면 작은 위성은 버려야 합니다"
    assert canopyish[125, 130], "캐노피 규칙인데 작은 새순이 버려졌습니다"
    assert canopyish.sum() > leafish.sum()


def test_canopy_preset_does_not_fill_soil_between_leaves():
    """고리처럼 둘러선 잎 가운데의 흙을 메우면, 그 흙이 캐노피 색에 섞인다."""
    size = 160
    img = np.zeros((size, size, 3), dtype=np.uint8)
    img[:, :] = SOIL
    yy, xx = np.mgrid[0:size, 0:size]
    c = (size - 1) / 2
    r = np.hypot(xx - c, yy - c)
    ring = (r > 34) & (r < 56)          # 잎이 둘러선 모양, 가운데는 흙
    img[ring] = (45, 105, 55)

    canopy, _ = S.segment(img, backend="kmeans", kind="canopy")
    leaf, _ = S.segment(img, backend="kmeans", kind="leaf")
    assert not canopy[int(c), int(c)], "캐노피 가운데 흙이 메워졌습니다"
    assert leaf[int(c), int(c)], "잎 규칙은 구멍을 메우는 게 맞습니다"

    # 메워졌다면 흙의 붉은기가 섞여 R 이 올라간다
    s_ok = C.analyze(img, canopy)
    s_bad = C.analyze(img, leaf)
    assert s_ok["r_mean"] < s_bad["r_mean"] - 5, (s_ok["r_mean"], s_bad["r_mean"])


def test_segment_never_returns_an_empty_mask():
    """마스크가 비면 색 통계가 통째로 사라진다. 실패해도 박스로 되돌린다."""
    flat = np.full((40, 40, 3), 128, dtype=np.uint8)      # 아무 무늬 없음
    m, used = S.segment(flat, backend="auto")
    assert m.any(), used


def test_backend_box_is_labelled_so_you_can_find_polluted_rows():
    m, used = S.segment(np.zeros((20, 20, 3), dtype=np.uint8), backend="box")
    assert m.all() and used == "box"


def test_mask_is_computed_small_then_resized_to_full_crop():
    img, truth = _scene((45, 105, 55), size=700, ra=200, rb=130)
    m, _ = S.segment(img, backend="kmeans")
    assert m.shape == truth.shape
    assert _iou(m, truth) > 0.9


if __name__ == "__main__":
    ts = [v for k, v in sorted(globals().items())
          if k.startswith("test_") and callable(v)]
    for t in ts:
        t()
        print(f"  ✔ {t.__name__}")
    print(f"\n{len(ts)}개 통과")
