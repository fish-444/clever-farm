"""잎 → 캐노피 배정, 그리고 사진 한 장 전체 흐름.

실행:  python test_leafcolor_associate.py

지켜야 할 것: **색만으로 캐노피를 정하면 안 된다.** 같은 품종이 나란히 있으면
색이 거의 같아서, 색에 큰 몫을 주면 옆 포기 잎을 서로 바꿔 붙인다. 잎 수가
틀리는 것으로 끝나지 않고 시계열까지 오염된다(어제 A5 잎이던 게 오늘 A6 잎이 된다).
"""

import csv
import json
import os
import tempfile

import numpy as np

from leafcolor import associate as A
from leafcolor import demo_data
from leafcolor import plants as P

GREEN = (45, 105, 55)
YELLOW = (200, 190, 60)


def _o(bbox, rgb=GREEN, bins=8):
    hist = {c: [0] * bins for c in "rgb"}
    hist["r"][min(bins - 1, int(rgb[0] / 256 * bins))] = 100
    hist["g"][min(bins - 1, int(rgb[1] / 256 * bins))] = 100
    hist["b"][min(bins - 1, int(rgb[2] / 256 * bins))] = 100
    hsv = {"h": [0] * bins, "s": [0] * bins, "v": [0] * bins}
    hsv["h"][2 if rgb == GREEN else 1] = 100
    return {"bbox": list(bbox),
            "r_mean": float(rgb[0]), "g_mean": float(rgb[1]), "b_mean": float(rgb[2]),
            "lab_L_mean": rgb[1] / 2.55, "lab_a_mean": -20.0 if rgb == GREEN else -8.0,
            "lab_b_mean": 20.0 if rgb == GREEN else 58.0,
            "hsv_h_circmean": 130.0 if rgb == GREEN else 56.0,
            "hsv_s_mean": 0.5, "hsv_v_mean": rgb[1] / 255.0,
            "hist": hist, "hist_hsv": hsv}


# --------------------------------------------------------------------------- 기하 우선
def test_color_cannot_override_geometry():
    """**이 파일에서 제일 중요한 시험.**

    잎은 캐노피 B 안에 들어 있고, 색은 멀리 있는 캐노피 A 와 똑같다.
    색을 따라가면 A 로, 기하를 따라가면 B 로 간다 — B 여야 한다.
    """
    can_a = _o((0, 0, 200, 200), YELLOW)          # 멀리, 같은 색
    can_b = _o((600, 600, 800, 800), GREEN)       # 잎을 품고 있음, 다른 색
    leaf = _o((650, 650, 750, 750), YELLOW)

    res = A.associate([leaf], [can_a, can_b])[0]
    assert res["canopy_index"] == 1, res
    # 색 점수는 A 쪽이 높지만 총점은 B 가 이긴다
    sa = A.association_scores(leaf, can_a)
    sb = A.association_scores(leaf, can_b)
    assert sa["color"] > sb["color"], (sa["color"], sb["color"])
    assert sb["score"] > sa["score"]


def test_color_bonus_is_capped_so_it_can_never_win_alone():
    """상한이 구조적 보장이다. 이 값을 올리면 위 시험이 깨지도록 되어 있다."""
    assert A.COLOR_MAX_BONUS <= 0.2, "색 보너스가 커지면 기하를 이길 수 있습니다"
    far = _o((0, 0, 100, 100), GREEN)
    leaf = _o((900, 900, 950, 950), GREEN)
    s = A.association_scores(leaf, far)
    # 기하가 0 이면 총점은 색 보너스 상한을 못 넘는다
    assert s["geometry"] == 0.0
    assert s["score"] <= A.COLOR_MAX_BONUS + 1e-9, s


def test_color_breaks_a_tie_between_equally_plausible_canopies():
    """기하가 비슷하면 그때는 색이 저울을 기울여도 된다 — 그게 색의 쓸모다."""
    left = _o((0, 0, 200, 200), GREEN)
    right = _o((190, 0, 390, 200), YELLOW)
    leaf = _o((180, 80, 210, 120), YELLOW)        # 두 캐노피 경계에 걸침
    scores = {i: A.association_scores(leaf, c)["score"]
              for i, c in enumerate((left, right))}
    assert scores[1] > scores[0], scores


# --------------------------------------------------------------------------- 규칙
def test_leaf_inside_a_canopy_beats_a_closer_canopy_outside():
    """중심을 품은 캐노피가 있으면 그 안에서만 고른다 — main.py 와 같은 규칙."""
    holds = _o((0, 0, 300, 300))
    near = _o((305, 100, 405, 200))               # 더 가깝지만 안 품음
    leaf = _o((120, 120, 180, 180))
    assert A.associate([leaf], [holds, near])[0]["canopy_index"] == 0


def test_nested_canopy_wins_over_the_outer_one():
    """작은 포기가 큰 포기 박스 안에 들어앉으면 **안쪽이 임자**다."""
    outer = _o((0, 0, 500, 500))
    inner = _o((100, 100, 250, 250))
    leaf = _o((150, 150, 200, 200))
    assert A.nested_map([outer, inner]) == {0: [1]}
    assert A.associate([leaf], [outer, inner])[0]["canopy_index"] == 1


def test_leaf_just_outside_the_border_is_recovered():
    """캐노피 박스가 잎 끝을 아슬아슬하게 자르는 일이 잦다."""
    can = _o((0, 0, 200, 200))
    leaf = _o((195, 90, 245, 130))                # 중심이 살짝 밖
    r = A.associate([leaf], [can])[0]
    assert r["canopy_index"] == 0
    assert "되찾음" in r["why"] or "안" in r["why"]


def test_a_leaf_between_two_canopies_is_flagged_ambiguous():
    """1·2등 점수 차가 작으면 사람이 봐야 한다."""
    a = _o((0, 0, 200, 200))
    b = _o((196, 0, 396, 200))
    leaf = _o((188, 90, 208, 110))
    r = A.associate([leaf], [a, b])[0]
    assert r["margin"] is not None
    assert r["ambiguous"] or r["margin"] < 0.15, r


def test_no_canopies_returns_unassigned_not_a_crash():
    r = A.associate([_o((0, 0, 10, 10))], [])[0]
    assert r["canopy_index"] is None and "캐노피가 없" in r["why"]


def test_mask_coverage_beats_box_coverage_for_a_tilted_leaf():
    """잎 박스는 사각형이라 비스듬한 잎이면 귀퉁이가 캐노피 밖으로 나간다.
    실제 잎 픽셀은 안에 있는데 박스로 재면 '반쯤 밖'으로 보인다."""
    canopy_box = [0, 0, 100, 100]
    # 박스는 (60,60)~(140,140) 로 절반이 밖이지만, 잎 픽셀은 왼쪽 위에만 있다
    m = np.zeros((80, 80), dtype=bool)
    m[:20, :20] = True
    leaf = _o((60, 60, 140, 140))
    leaf["_mask"] = m
    leaf["_crop_origin"] = (60, 60)
    assert A.box_coverage(leaf["bbox"], canopy_box) < 0.3
    assert A.mask_coverage(leaf, canopy_box) == 1.0
    assert A.association_scores(leaf, canopy_box and canopy_box and
                                {"bbox": canopy_box, **{k: v for k, v in _o(canopy_box).items()
                                                        if k != "bbox"}})["coverage_used"] == 1.0


# --------------------------------------------------------------------------- 전체 흐름
def test_end_to_end_on_demo_scene_assigns_every_leaf_to_the_right_plant():
    """정답을 아는 합성 사진으로 파이프라인 전체를 확인한다."""
    with tempfile.TemporaryDirectory() as d:
        ip, bp = demo_data.write(d)
        with open(bp, encoding="utf-8") as f:
            boxes = json.load(f)["boxes"]
        with open(os.path.join(d, "scan01_truth.json"), encoding="utf-8") as f:
            truth = json.load(f)["leaves"]

        out = os.path.join(d, "out")
        res = P.analyze_image(ip, boxes, out_dir=out)

        assert len(res["canopies"]) == 3, len(res["canopies"])
        assert len(res["leaves"]) == 9, len(res["leaves"])
        assert not res["unassigned_leaf_ids"], res["unassigned_leaf_ids"]

        for leaf, t in zip(res["leaves"], truth):
            want = f"scan01__c{t['plant']:03d}"
            assert leaf["assigned_canopy_id"] == want, (leaf["id"], leaf["assigned_canopy_id"], want)

        for c in res["canopies"]:
            assert c["leaf_count"] == 3, (c["id"], c["leaf_count"])

        # 네 산출물이 같은 키로 대응하는지
        for o in res["canopies"] + res["leaves"]:
            for sub in ("crops", "cutout", "mask", "overlay"):
                assert os.path.exists(os.path.join(out, sub, f"{o['id']}.png")), (sub, o["id"])


def test_measured_colour_matches_the_paint_we_used():
    """배경이 흙색인데도 측정값이 칠한 색과 맞아야 한다."""
    with tempfile.TemporaryDirectory() as d:
        ip, bp = demo_data.write(d)
        with open(bp, encoding="utf-8") as f:
            boxes = json.load(f)["boxes"]
        with open(os.path.join(d, "scan01_truth.json"), encoding="utf-8") as f:
            truth = json.load(f)["leaves"]
        res = P.analyze_image(ip, boxes)
        for leaf, t in zip(res["leaves"], truth):
            got = [leaf["r_mean"], leaf["g_mean"], leaf["b_mean"]]
            err = max(abs(a - b) for a, b in zip(got, t["rgb"]))
            assert err < 12, (leaf["id"], got, t["rgb"], err)


def test_json_and_csv_round_trip_without_numpy_leaking():
    with tempfile.TemporaryDirectory() as d:
        ip, bp = demo_data.write(d)
        with open(bp, encoding="utf-8") as f:
            boxes = json.load(f)["boxes"]
        res = P.analyze_image(ip, boxes)
        res = P.attach_positions(res, {"scan01__c000": "A5", "scan01__c001": "B3"})

        jp, cp = os.path.join(d, "r.json"), os.path.join(d, "r.csv")
        P.to_json(res, jp)
        P.to_csv([res], cp)

        back = json.load(open(jp, encoding="utf-8"))
        # 문자열로 찾으면 안 된다 — 정상 키인 n_mask_pixels 에도 '_mask' 가 들어 있다.
        # 밑줄로 시작하는 키가 하나도 없어야 한다는 게 진짜 규칙이다.
        for o in back["canopies"] + back["leaves"]:
            leaked = [k for k in o if k.startswith("_")]
            assert not leaked, f"{o['id']} 에 내부 키가 샜습니다: {leaked}"
        assert back["canopies"][0]["position_id"] == "A5"
        # 잎도 캐노피의 자리를 물려받는다
        a5_leaves = [l for l in back["leaves"] if l.get("position_id") == "A5"]
        assert len(a5_leaves) == 3, len(a5_leaves)

        rows = list(csv.DictReader(open(cp, encoding="utf-8-sig")))
        assert len(rows) == 12                     # 캐노피 3 + 잎 9
        assert {r["kind"] for r in rows} == {"canopy", "leaf"}
        assert all(r["bbox_x1n"] for r in rows), "정규화 좌표가 비어 있습니다"


def test_timeseries_appends_and_keeps_one_row_per_position_per_day():
    with tempfile.TemporaryDirectory() as d:
        ip, bp = demo_data.write(d)
        with open(bp, encoding="utf-8") as f:
            boxes = json.load(f)["boxes"]
        res = P.analyze_image(ip, boxes)
        P.attach_positions(res, {"scan01__c000": "A5"})

        ts = os.path.join(d, "ts.csv")
        assert P.append_timeseries(ts, P.timeseries_rows(res)) == 1
        # 같은 날 다시 찍으면 줄이 늘지 않고 갱신된다
        P.append_timeseries(ts, P.timeseries_rows(res))
        rows = list(csv.DictReader(open(ts, encoding="utf-8-sig")))
        assert len(rows) == 1, rows
        assert rows[0]["position_id"] == "A5"
        assert rows[0]["leaf_count"] == "3"
        assert float(rows[0]["lab_b_mean"])

        # 다른 날짜는 줄이 늘어난다
        r2 = P.timeseries_rows(res)
        r2[0]["date"] = "2026-09-13"
        P.append_timeseries(ts, r2)
        assert len(list(csv.DictReader(open(ts, encoding="utf-8-sig")))) == 2


if __name__ == "__main__":
    ts = [v for k, v in sorted(globals().items())
          if k.startswith("test_") and callable(v)]
    for t in ts:
        t()
        print(f"  ✔ {t.__name__}")
    print(f"\n{len(ts)}개 통과")
