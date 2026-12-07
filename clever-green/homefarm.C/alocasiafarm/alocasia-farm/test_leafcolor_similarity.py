"""겹친 객체가 중복인지 서로 다른 것인지 재는 부분.

실행:  python test_leafcolor_similarity.py

지켜야 할 것: **IoU 하나로 총점이 오르면 안 된다.** 알로카시아는 서로 다른 잎이
실제로 많이 겹치는 작물이라, 겹침만 보고 지우면 멀쩡한 잎이 사라진다.
"""

import numpy as np

from leafcolor import similarity as SIM


def _obj(bbox, rgb, hist_peak=None, aspect=1.5, fill=0.75, solidity=0.8,
         bins=16, image=(1000, 800)):
    """비교에 필요한 최소한만 채운 가짜 객체."""
    r, g, b = rgb
    hist = {c: [0] * bins for c in "rgb"}
    peak = hist_peak if hist_peak is not None else int(g / 256 * bins)
    for c in "rgb":
        hist[c][min(bins - 1, peak)] = 100
    hsv_h = {"h": [0] * bins, "s": [0] * bins, "v": [0] * bins}
    hsv_h["h"][min(bins - 1, peak)] = 100
    hsv_h["s"][bins // 2] = 100
    hsv_h["v"][bins // 2] = 100
    mx, mn = max(rgb), min(rgb)
    hue = 0.0
    if mx > mn:
        if mx == g:
            hue = (60 * ((b - r) / (mx - mn)) + 120) % 360
        elif mx == r:
            hue = (60 * ((g - b) / (mx - mn))) % 360
        else:
            hue = (60 * ((r - g) / (mx - mn)) + 240) % 360
    return {
        "bbox": list(bbox), "image_w": image[0], "image_h": image[1],
        "r_mean": float(r), "g_mean": float(g), "b_mean": float(b),
        "lab_L_mean": float(g / 2.55), "lab_a_mean": float(g - r) * -0.4,
        "lab_b_mean": float(g - b) * 0.5,
        "hsv_h_circmean": hue, "hsv_s_mean": (mx - mn) / max(1, mx),
        "hsv_v_mean": mx / 255.0,
        "hist": hist, "hist_hsv": hsv_h,
        "aspect": aspect, "mask_fill": fill, "mask_solidity": solidity,
    }


GREEN = (45, 105, 55)
YELLOW = (200, 190, 60)


# --------------------------------------------------------------------------- 히스토그램
def test_bhattacharyya_bounds():
    assert np.isclose(SIM.bhattacharyya([1, 0, 0], [1, 0, 0]), 1.0)
    assert np.isclose(SIM.bhattacharyya([1, 0, 0], [0, 0, 1]), 0.0)
    assert 0.4 < SIM.bhattacharyya([2, 1, 0], [1, 2, 0]) < 1.0
    # 개수가 달라도 정규화하므로 같은 분포면 1
    assert np.isclose(SIM.bhattacharyya([2, 2], [50, 50]), 1.0)


def test_bhattacharyya_rejects_mismatched_bin_counts():
    try:
        SIM.bhattacharyya([1, 0], [1, 0, 0])
    except ValueError:
        return
    raise AssertionError("칸 수가 다르면 막아야 합니다 — 조용히 틀린 값이 나옵니다")


def test_empty_histogram_is_neutral_not_zero():
    """픽셀이 하나도 없는 객체가 '완전히 다르다'로 취급되면 안 된다."""
    assert np.isclose(SIM.bhattacharyya([0, 0, 0], [0, 0, 0]), 1.0)


# --------------------------------------------------------------------------- 합치는 방식
def test_high_iou_alone_does_not_make_a_duplicate():
    """**이 파일에서 제일 중요한 시험.**

    거의 같은 자리에 있지만 색이 전혀 다른 두 객체 — 포개진 초록 잎과 노란 잎.
    실제 사진에서 늘 생기는 정상 상황이라, 중복으로 판정되면 안 된다.
    """
    a = _obj((100, 100, 300, 250), GREEN)
    b = _obj((105, 104, 305, 254), YELLOW)
    c = SIM.compare(a, b)
    assert c["spatial"]["iou"] > 0.9, c["spatial"]["iou"]
    assert c["groups"]["overlap"] > 0.85
    assert c["groups"]["appearance"] < 0.5, c["appearance"]
    assert c["duplicate_score"] < 0.75, c["duplicate_score"]
    assert not SIM.decide(c)
    assert "색이 다르다" in c["why"]


def test_same_object_twice_scores_high():
    a = _obj((100, 100, 300, 250), GREEN)
    b = _obj((103, 102, 302, 253), GREEN)
    c = SIM.compare(a, b)
    assert c["duplicate_score"] > 0.85, c
    assert SIM.decide(c)


def test_geometric_mean_is_conjunctive_not_additive():
    """곱이라 하나가 0 에 가까우면 총점이 내려간다. 평균이면 안 내려간다.

    가중평균으로 바꾸면 이 시험이 깨진다 — 그게 바뀌면 안 되는 설계다.
    """
    same_place_same_color = SIM.compare(_obj((0, 0, 200, 200), GREEN),
                                        _obj((2, 2, 202, 202), GREEN))
    same_place_diff_color = SIM.compare(_obj((0, 0, 200, 200), GREEN),
                                        _obj((2, 2, 202, 202), YELLOW))
    far_same_color = SIM.compare(_obj((0, 0, 200, 200), GREEN),
                                 _obj((600, 500, 800, 700), GREEN))
    hi = same_place_same_color["duplicate_score"]
    assert same_place_diff_color["duplicate_score"] < hi * 0.85
    assert far_same_color["duplicate_score"] < hi * 0.5
    # 색만 같고 안 겹치면 decide 가 아예 막는다
    assert not SIM.decide(far_same_color)


def test_no_overlap_is_never_a_duplicate_even_if_identical():
    """같은 포기의 잎끼리는 원래 닮았다. 떨어져 있으면 중복이 아니다."""
    a = _obj((0, 0, 100, 100), GREEN)
    b = _obj((500, 500, 600, 600), GREEN)
    c = SIM.compare(a, b)
    assert c["spatial"]["iou"] == 0.0
    assert not SIM.decide(c, threshold=0.0), "안 겹치면 문턱이 0 이어도 중복이 아니다"


def test_nested_box_is_flagged_as_possible_neighbour():
    """작은 캐노피가 큰 캐노피 안에 들어앉은 경우 — 이웃 포기일 수 있다."""
    big = _obj((0, 0, 400, 400), GREEN)
    small = _obj((50, 50, 150, 150), GREEN)
    c = SIM.compare(big, small)
    assert c["spatial"]["io_min"] > 0.9
    assert c["spatial"]["iou"] < 0.2, "넓이 차 때문에 IoU 는 낮다"
    assert "들어앉았다" in c["why"]


def test_compare_never_decides_on_its_own():
    """compare 는 점수만 낸다. 판정은 decide 가 문턱을 받아서 한다."""
    c = SIM.compare(_obj((0, 0, 100, 100), GREEN), _obj((1, 1, 101, 101), GREEN))
    # 결과에 참/거짓 판정이 들어 있으면 안 된다 — 점수와 근거만이다
    assert not any(isinstance(v, bool) for v in c.values())
    # 판정은 오로지 문턱으로 갈린다. 크기를 가정하지 않고 실제 점수 양옆에서 본다
    score = c["duplicate_score"]
    assert SIM.decide(c, threshold=min(1.0001, score + 0.01)) is False
    assert SIM.decide(c, threshold=max(0.0, score - 0.01)) is True


def test_scores_are_all_in_range():
    a = _obj((0, 0, 100, 100), GREEN)
    b = _obj((30, 30, 140, 150), YELLOW, aspect=3.0, fill=0.3, solidity=0.4)
    c = SIM.compare(a, b)
    for group in ("overlap", "appearance", "shape"):
        for k, v in c[group].items():
            assert 0.0 <= v <= 1.0 + 1e-9, (group, k, v)
    assert 0.0 <= c["duplicate_score"] <= 1.0


def test_pairwise_table_skips_non_overlapping_pairs():
    objs = [_obj((0, 0, 100, 100), GREEN), _obj((5, 5, 105, 105), GREEN),
            _obj((700, 600, 800, 700), GREEN)]
    for i, o in enumerate(objs):
        o["id"] = f"o{i}"
    rows = SIM.pairwise_table(objs, min_iou=0.15)
    assert len(rows) == 1, rows
    assert {rows[0]["a"], rows[0]["b"]} == {"o0", "o1"}


# --------------------------------------------------------------------------- 문턱 고르기
def test_evaluate_finds_a_threshold_and_prefers_precision():
    scores = [0.95, 0.90, 0.88, 0.60, 0.40, 0.30, 0.20]
    labels = [1, 1, 1, 0, 0, 0, 0]
    r = SIM.evaluate(scores, labels)
    assert r["auc"] == 1.0, r["auc"]
    assert r["best_f1"]["f1"] == 1.0
    assert r["safe"] is not None and r["safe"]["precision"] >= 0.98


def test_evaluate_reports_auc_below_one_when_scores_overlap():
    scores = [0.9, 0.5, 0.8, 0.6]
    labels = [1, 1, 0, 0]
    r = SIM.evaluate(scores, labels)
    assert 0.0 <= r["auc"] <= 1.0 and r["auc"] < 1.0


def test_evaluate_needs_both_labels():
    r = SIM.evaluate([0.5, 0.6], [1, 1])
    assert np.isnan(r["auc"]) and "라벨" in r["note"]


if __name__ == "__main__":
    ts = [v for k, v in sorted(globals().items())
          if k.startswith("test_") and callable(v)]
    for t in ts:
        t()
        print(f"  ✔ {t.__name__}")
    print(f"\n{len(ts)}개 통과")
