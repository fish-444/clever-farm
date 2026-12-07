"""leafcolor 를 붙인 뒤에도 main.py 가 예전처럼 도는지, 그리고 뭐가 나아졌는지.

실행:  python test_leafcolor_integration.py

여기서 지키는 약속:
· leafcolor 가 없거나 이미지가 없으면 **예전 동작 그대로** 간다.
· 새 색 조건은 중복 제거를 **더 보수적으로만** 만든다 — 더 지우게 하지 않는다.
"""

import pathlib

import numpy as np
from PIL import Image

import main

SOIL = (96, 68, 48)
GREEN = (45, 105, 55)
YELLOW = (200, 190, 60)


def _box(x1, y1, x2, y2, cls="leaf", conf=0.9):
    return {"cls": cls, "conf": conf, "x1": float(x1), "y1": float(y1),
            "x2": float(x2), "y2": float(y2),
            "area": float((x2 - x1) * (y2 - y1))}


def _scene(leaves, size=(400, 300), bg=SOIL, seed=1):
    """leaves = [(x1,y1,x2,y2,rgb), ...] → 흙 배경 위에 타원 잎들."""
    w, h = size
    rng = np.random.default_rng(seed)
    img = np.zeros((h, w, 3), dtype=np.float64)
    img[:, :] = bg
    yy, xx = np.mgrid[0:h, 0:w]
    for x1, y1, x2, y2, rgb in leaves:
        cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
        ra, rb = (x2 - x1) / 2, (y2 - y1) / 2
        ell = ((xx - cx) / ra) ** 2 + ((yy - cy) / rb) ** 2 <= 1.0
        img[ell] = rgb
    img += rng.normal(0, 3.0, img.shape)
    return Image.fromarray(np.clip(img, 0, 255).astype(np.uint8), "RGB")


# --------------------------------------------------------------------------- 되돌아가기
def test_without_an_image_dedupe_behaves_exactly_as_before():
    """이미지가 없으면 색을 못 재므로 IoU 만으로 판단 — 예전과 같아야 한다."""
    a = _box(0, 0, 100, 100, conf=0.9)
    b = _box(3, 3, 103, 103, conf=0.5)          # 거의 같은 자리
    out = main.dedupe_leaves([a, b])
    assert len(out) == 1 and out[0] is a, out


def test_nothing_dropped_returns_the_same_list_object():
    """예전 계약 — 지운 게 없으면 순서를 흐트러뜨리지 않고 그대로 돌려준다."""
    boxes = [_box(0, 0, 50, 50), _box(200, 200, 250, 250)]
    assert main.dedupe_leaves(boxes) is boxes
    assert main.dedupe_leaves(boxes, _scene([])) is boxes


def test_canopy_and_pot_boxes_are_never_touched():
    boxes = [_box(0, 0, 300, 300, cls="canopy"),
             _box(2, 2, 302, 302, cls="canopy"),
             _box(0, 0, 40, 40, cls="pot")]
    assert main.dedupe_leaves(boxes) is boxes


def test_a_single_leaf_is_returned_untouched():
    boxes = [_box(0, 0, 50, 50)]
    assert main.dedupe_leaves(boxes) is boxes


# --------------------------------------------------------------------------- 색 게이트
def test_overlapping_leaves_of_different_colour_are_both_kept():
    """**이 파일에서 제일 중요한 시험.**

    포개진 초록 잎과 노란 잎. IoU 만 보면 중복으로 지워지는데, 알로카시아에서는
    이게 정상 상황이라 둘 다 남아야 한다.
    """
    if not main.LEAFCOLOR:
        return                                   # 색을 못 재면 이 시험은 의미가 없다
    img = _scene([(40, 40, 200, 160, GREEN), (60, 55, 220, 175, YELLOW)])
    a = _box(40, 40, 200, 160, conf=0.9)
    b = _box(60, 55, 220, 175, conf=0.7)
    assert main._iou(a, b) >= main.LEAF_DUP_IOU, main._iou(a, b)

    assert len(main.dedupe_leaves([a, b])) == 1, "이미지 없이는 예전처럼 하나만 남는다"
    kept = main.dedupe_leaves([a, b], img)
    assert len(kept) == 2, "색이 다른데 지웠습니다"


def test_colour_is_measured_on_each_box_exclusive_region():
    """포개진 두 잎은 서로의 크롭을 오염시킨다 — 겹친 부분을 빼고 재야 한다.

    이걸 안 하면 초록 잎 박스를 재도 위에 얹힌 노란 잎 색이 나온다.
    실제 값: 전체 마스크 (171,174,59) vs 겹침 제외 (45,105,54).
    """
    if not main.LEAFCOLOR:
        return
    img = _scene([(40, 40, 200, 160, GREEN), (60, 55, 220, 175, YELLOW)])
    a = _box(40, 40, 200, 160)
    b = _box(60, 55, 220, 175)

    whole = main._masked_leaf_color(img, a)["color"]
    only_a = main._masked_leaf_color(img, a, exclude=b)["color"]
    assert whole["r_mean"] > 120, "전체로 재면 노란 잎에 오염돼야 정상입니다"
    assert abs(only_a["r_mean"] - GREEN[0]) < 8, only_a["r_mean"]
    assert abs(only_a["g_mean"] - GREEN[1]) < 8, only_a["g_mean"]
    assert only_a["n_pixels"] >= main.LEAF_EXCLUSIVE_MIN_PX


def test_the_exclusive_guard_is_a_pixel_count_not_a_fraction():
    """비율로 두면 조건이 거꾸로 걸린다 — 많이 겹칠수록 남는 비율이 작아지는데,
    그 경우가 바로 이 보정이 필요한 경우다. 실제로 10.8% 라 버려졌었다."""
    if not main.LEAFCOLOR:
        return
    assert isinstance(main.LEAF_EXCLUSIVE_MIN_PX, int)
    assert main.LEAF_EXCLUSIVE_MIN_PX <= 400, "너무 크면 겹친 경우에 다시 못 쓴다"


def test_two_overlapping_leaves_of_the_same_colour_still_merge_and_we_say_so():
    """정직하게 남겨 두는 한계 — 색이 같으면 색으로는 못 가른다.

    색은 보조 신호지 해결책이 아니다. 이런 쌍을 가르려면 잎 단위 마스크를
    내는 모델(instance segmentation)이 필요하다.
    """
    if not main.LEAFCOLOR:
        return
    img = _scene([(40, 40, 200, 160, GREEN), (60, 55, 220, 175, GREEN)])
    kept = main.dedupe_leaves([_box(40, 40, 200, 160, conf=0.9),
                               _box(60, 55, 220, 175, conf=0.7)], img)
    assert len(kept) == 1, "지금 구현의 한계입니다 — 좋아졌다면 이 시험을 갱신하세요"


def test_the_same_leaf_detected_twice_is_still_deduped():
    """색 조건을 넣었다고 진짜 중복까지 살려 두면 안 된다."""
    if not main.LEAFCOLOR:
        return
    img = _scene([(40, 40, 200, 160, GREEN)])
    a = _box(40, 40, 200, 160, conf=0.9)
    b = _box(44, 43, 204, 163, conf=0.6)        # 같은 잎을 두 모델이 각각 잡음
    kept = main.dedupe_leaves([a, b], img)
    assert len(kept) == 1 and kept[0] is a, kept


def test_the_colour_gate_can_only_keep_more_never_fewer():
    """새 조건이 예전보다 더 지우는 일이 없어야 한다 — 안전 방향을 못박아 둔다."""
    if not main.LEAFCOLOR:
        return
    cases = [
        [(40, 40, 200, 160, GREEN), (60, 55, 220, 175, YELLOW)],
        [(40, 40, 200, 160, GREEN), (44, 43, 204, 163, GREEN)],
        [(20, 20, 120, 100, YELLOW), (150, 150, 250, 230, GREEN)],
    ]
    for leaves in cases:
        img = _scene(leaves)
        boxes = [_box(*L[:4], conf=0.9 - i * 0.1) for i, L in enumerate(leaves)]
        old = len(main.dedupe_leaves(boxes))
        new = len(main.dedupe_leaves(boxes, img))
        assert new >= old, (leaves, old, new)


# --------------------------------------------------------------------------- 특징
def test_leaf_features_measures_colour_inside_the_mask():
    """마스크로 재면 흙이 안 섞인다. 예전 방식과 나란히 비교한다."""
    if not main.LEAFCOLOR:
        return
    # 잎이 박스 안에서 비스듬히 눕도록 좁고 긴 타원을 쓴다 — 박스 가운데 60%
    # 에도 배경이 들어오는 실제 상황이다.
    img = _scene([(60, 60, 300, 140, GREEN)])
    box = _box(60, 60, 300, 140)

    f = main.leaf_features(img, box)
    assert f["has_color"] and f.get("masked") is True
    assert "color" in f and f["color"]["n_pixels"] > 100

    # 마스크로 잰 평균은 칠한 색과 가까워야 한다
    st = f["color"]
    assert abs(st["r_mean"] - GREEN[0]) < 8, st["r_mean"]
    assert abs(st["g_mean"] - GREEN[1]) < 8, st["g_mean"]
    assert abs(st["b_mean"] - GREEN[2]) < 8, st["b_mean"]


def test_hue_is_returned_on_the_same_0_255_scale_the_old_code_used():
    """shape_similarity() 는 h 를 0~255 로 보고 `min(dh, 256-dh)` 를 쓴다.
    여기서 도(0~360)를 넣으면 색상 거리가 조용히 틀린다."""
    if not main.LEAFCOLOR:
        return
    img = _scene([(60, 60, 300, 200, GREEN)])
    f = main.leaf_features(img, _box(60, 60, 300, 200))
    assert 0.0 <= f["h"] <= 255.0, f["h"]
    assert 0.0 <= f["s"] <= 255.0 and 0.0 <= f["v"] <= 255.0
    # 초록은 PIL HSV 로 대략 60~110 사이다
    assert 55 < f["h"] < 115, f["h"]


def test_shape_similarity_still_works_with_masked_features():
    """반환 키가 같으므로 아래쪽 코드는 안 바뀌어야 한다."""
    if not main.LEAFCOLOR:
        return
    img = _scene([(40, 40, 180, 130, GREEN), (220, 40, 360, 130, GREEN),
                  (40, 170, 180, 260, YELLOW)])
    g1 = main.leaf_features(img, _box(40, 40, 180, 130))
    g2 = main.leaf_features(img, _box(220, 40, 360, 130))
    y1 = main.leaf_features(img, _box(40, 170, 180, 260))
    assert main.shape_similarity(g1, g2) > main.shape_similarity(g1, y1)


def test_leaf_features_falls_back_when_the_box_is_degenerate():
    f = main.leaf_features(_scene([]), _box(10, 10, 10, 10))
    assert f["has_color"] is False and f["aspect"] == 1.0


def test_leaf_features_without_an_image_is_shape_only():
    f = main.leaf_features(None, _box(0, 0, 100, 50))
    assert f["has_color"] is False and "color" not in f
    assert np.isclose(f["aspect"], 2.0)


# --------------------------------------------------------------------------- 두 구현 합치기
def test_colour_advice_never_overwrites_the_detector_class():
    """**합치면서 제일 중요하게 고친 것.**

    analysis 의 enrich_boxes 가 b["cls"] = final 로 탐지 클래스를 색 기반
    재분류로 덮어쓰고 있었다. 그러면 잎 단계 계수가 모델이 아니라 색으로
    정해지고, 조명이 바뀌면 같은 잎이 날마다 다른 단계로 잡혀 시계열이 흔들린다.
    자문(stage_advice)으로만 남긴다.
    """
    try:
        from analysis import vision_postprocess as V
    except ImportError:
        return
    # 노란 잎인데 라벨은 성엽 — 색 판정은 old 라고 할 것이다
    img = Image.fromarray(np.full((200, 300, 3), YELLOW, dtype=np.uint8), "RGB")
    out = V.enrich_boxes(img, [_box(20, 20, 280, 180, cls="mature leaf")])[0]

    assert out["cls"] == "mature leaf", "탐지 클래스를 덮어썼습니다"
    assert out["raw_detector_class"] == "mature leaf"
    assert out.get("stage_advice") == "old", out.get("stage_advice")
    assert out.get("stage_disagrees") is True
    assert "final_stage" not in out, "옛 필드 이름이 남아 있습니다"


def test_the_two_dedupe_thresholds_no_longer_share_a_name():
    """같은 환경변수 이름에 눈금이 다르면 한쪽 값이 다른 쪽을 조용히 망친다."""
    try:
        from analysis import vision_postprocess as V
    except ImportError:
        return
    src = pathlib.Path(V.__file__).read_text(encoding="utf-8")
    assert "LEAF_DUP_HIST_SIM" in src
    assert '"LEAF_DUP_COLOR_SIM"' not in src, "이름 충돌이 되살아났습니다"


def test_centre_distance_gate_keeps_side_by_side_leaves():
    """겹치고 색도 같아도, 중심이 멀면 같은 잎을 두 번 잡은 게 아니다."""
    if not main.LEAFCOLOR:
        return
    img = _scene([(40, 40, 240, 140, GREEN), (150, 40, 350, 140, GREEN)])
    a = _box(40, 40, 240, 140, conf=0.9)
    b = _box(150, 40, 350, 140, conf=0.7)
    span = (min(a["area"], b["area"])) ** 0.5
    frac = ((150 + 350) / 2 - (40 + 240) / 2) / span
    assert frac > main.LEAF_DUP_CENTER_FRAC, frac
    assert len(main.dedupe_leaves([a, b], img)) == 2


def test_the_numpy_free_path_still_measures_inside_a_mask():
    """numpy 가 없어도 흙이 안 섞여야 한다 — 예전 대체 경로는 섞였다."""
    try:
        from analysis import vision_postprocess as V
    except ImportError:
        return
    img = _scene([(60, 60, 300, 140, GREEN)])
    got = main._pil_leaf_color(img, _box(60, 60, 300, 140))
    assert got and got["via"] == "analysis" and got["trust"] is True
    r, g, b = got["pil"]["mean_rgb"]
    assert abs(r - GREEN[0]) < 20 and abs(g - GREEN[1]) < 20, (r, g, b)
    # 흙(96,68,48)이 섞였다면 R 이 G 를 넘본다
    assert g > r + 30, (r, g, b)


def test_untrusted_fallback_mask_never_deletes_a_leaf():
    """대체 마스크로 잰 색은 못 믿는다 — 그걸 근거로 지우면 안 된다."""
    a = {"pil": {"hist_hsv": [1.0] * 24}, "trust": False, "has_color": True}
    b = {"pil": {"hist_hsv": [1.0] * 24}, "trust": False, "has_color": True}
    assert main._color_similarity(a, b) == 1.0


if __name__ == "__main__":
    ts = [v for k, v in sorted(globals().items())
          if k.startswith("test_") and callable(v)]
    for t in ts:
        t()
        print(f"  ✔ {t.__name__}")
    print(f"\n{len(ts)}개 통과"
          + ("" if main.LEAFCOLOR else "  (leafcolor 없이 — 색 시험은 건너뜀)"))
