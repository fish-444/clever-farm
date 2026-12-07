"""상태 알림 규칙 테스트 (status.py — 의존성 없음)

실행:  python test_status.py

규칙마다 '낼 때' 와 '안 낼 때' 를 지어낸 기록으로 확인한다. 알림은 한 포기의 자기 기록끼리만
견주고, 병·결핍·해충·건강 같은 말을 쓰지 않는다.
"""

from datetime import date

import status

TODAY = date(2026, 11, 25)
FORBIDDEN = ("병", "결핍", "해충", "건강", "disease", "deficien", "pest", "healthy", "unhealthy")


def _rules(plant):
    return {n["rule"]: n for n in status.notes(plant, TODAY)}


def _alocasia(**over):
    p = {"crop": "alocasia", "analysed_at": "2026-11-25 10:00:00", "leaf_count": 6, "engine": "phone_analysis",
         "model_version": "v1+v1",
         "prev_scan": {"on": "2026-11-20", "leaf_count": 5, "engine": "phone_analysis", "model_version": "v1+v1"},
         "growth_log": [{"on": "2026-11-25", "leaf_count": 6}]}
    p.update(over)
    return p


def test_new_leaf_fires_with_its_numbers_and_the_two_records():
    n = _rules(_alocasia())["new_leaf"]
    assert n["level"] == "info" and n["threshold"] is None and n["threshold_status"] == "null"
    assert n["text"] == "새 잎 +1 (11/20 5장 → 11/25 6장)", n["text"]
    assert n["values"] == {"gain": 1, "before": 5, "after": 6, "model_changed": False}
    assert [r["on"] for r in n["compared"]] == ["2026-11-20", "2026-11-25"]


def test_new_leaf_is_silent_without_an_earlier_record_or_without_a_gain():
    assert "new_leaf" not in _rules(_alocasia(prev_scan=None, growth_log=[{"on": "2026-11-25", "leaf_count": 6}]))
    assert "new_leaf" not in _rules(_alocasia(leaf_count=5))
    assert "new_leaf" not in _rules(_alocasia(leaf_count=None))
    assert "new_leaf" not in _rules({"crop": "tomato", "leaf_count": 9, "prev_scan": {"on": "2026-11-20", "leaf_count": 5}})


def test_new_leaf_from_the_scan_history_when_there_is_no_previous_analysis():
    p = {"growth_log": [{"on": "2026-11-18", "leaf_count": 4}, {"on": "2026-11-24", "leaf_count": 6}]}
    assert _rules(p)["new_leaf"]["values"]["gain"] == 2


def test_a_model_change_between_the_two_records_is_said():
    n = _rules(_alocasia(model_version="v2+v1"))["new_leaf"]
    assert n["values"]["model_changed"] is True and "모델이 바뀌었습니다" in n["text"]


def test_leaf_count_drop_says_it_may_be_hidden_and_never_that_leaves_were_lost():
    p = _alocasia(leaf_count=4, growth_log=[{"on": "2026-11-10", "leaf_count": 7}, {"on": "2026-11-25", "leaf_count": 4}])
    n = _rules(p)["leaf_count_drop"]
    assert n["level"] == "info" and "가려졌을 수 있음" in n["text"]
    assert n["values"]["max"] == 7 and n["values"]["now"] == 4
    assert "11/10 7장" in n["text"] and "11/25 4장" in n["text"]
    assert "leaf_count_drop" not in _rules(_alocasia())                       # 늘었으면 조용하다
    assert "leaf_count_drop" not in _rules(_alocasia(leaf_count=5))           # 같아도 조용하다


def test_first_truss_seen_is_for_tomato_only():
    p = {"crop": "tomato", "truss_first_seen": "2026-11-23", "truss_count_visible": 2, "truss_source": "roboflow_v4"}
    n = _rules(p)["first_truss_seen"]
    assert n["level"] == "info" and "11/23" in n["text"] and "보이는 꽃 화방 (꽃·봉오리) 2개" in n["text"]
    assert "first_truss_seen" not in _rules({"crop": "tomato", "truss_count_visible": 0})
    assert "first_truss_seen" not in _rules({"crop": "alocasia", "truss_first_seen": "2026-11-23"})


def test_water_due_reads_the_apps_own_values_and_is_the_only_check():
    p = _alocasia(next_water="2026-11-24", days_until=-1, interval_days=4, basis="잠정 프로필 · 기본값 4일")
    n = _rules(p)["water_due"]
    assert n["level"] == "check" and "1일 지남" in n["text"] and "잠정 프로필" in n["text"]
    assert "오늘" in _rules(_alocasia(next_water="2026-11-25", days_until=0))["water_due"]["text"]
    assert "water_due" not in _rules(_alocasia(next_water="2026-11-27", days_until=2))
    assert "water_due" not in _rules(_alocasia(next_water=None, days_until=None))     # 토마토: 간격 없음
    assert [n["rule"] for n in status.notes(p, TODAY) if n["level"] == "check"] == ["water_due"]


def test_not_photographed_shows_a_value_and_no_verdict():
    n = _rules(_alocasia(analysed_at="2026-11-15 09:00:00"))["not_photographed"]
    assert n["level"] == "info" and n["threshold"] is None and n["text"].startswith("마지막 촬영 10일 전")
    assert "not_photographed" not in _rules({"leaf_count": 3})                # 촬영 기록이 없으면 조용하다
    from_album = _rules({"photo_log": [{"on": "2026-11-22 08:00:00", "rel": "x.jpg"}]})["not_photographed"]
    assert from_album["values"]["days"] == 3


def test_colour_shift_is_a_value_only_and_needs_the_same_colour_path():
    p = _alocasia(colour_box_rgb=[100.0, 140.0, 60.0], colour_box_via="leafcolor",
                  colour_first={"rgb": [80.0, 130.0, 60.0], "via": "leafcolor", "on": "2026-11-20"})
    n = _rules(p)["colour_shift"]
    assert n["level"] == "info" and n["threshold"] is None
    assert n["values"]["delta_e"] > 0 and "상자 안 전경 · 보정 안 함" in n["text"] and "11/20" in n["text"]
    other = dict(p, colour_first={"rgb": [80.0, 130.0, 60.0], "via": "analysis", "on": "2026-11-20"})
    assert "colour_shift" not in _rules(other)                                # 다른 방식으로 잰 색
    assert "colour_shift" not in _rules(_alocasia(colour_box_rgb=[100.0, 140.0, 60.0]))   # 첫 기록이 없다
    first = _alocasia(colour_box_rgb=[80.0, 130.0, 60.0], colour_box_via="leafcolor",
                      colour_first={"rgb": [80.0, 130.0, 60.0], "via": "leafcolor", "on": "2026-11-25"})
    assert "colour_shift" not in _rules(first)                                # 첫 기록 자신과는 견주지 않는다


def test_delta_e_is_zero_for_the_same_colour_and_known_for_black_and_white():
    assert status.delta_e([10, 200, 30], [10, 200, 30]) == 0
    assert abs(status.delta_e([0, 0, 0], [255, 255, 255]) - 100.0) < 0.1


def test_no_note_uses_a_diagnosis_word_and_every_note_names_its_rule():
    plants = [_alocasia(), _alocasia(leaf_count=2, next_water="2026-11-20", days_until=-5, basis="잠정 프로필 · 기본값 4일",
                                     colour_box_rgb=[150.0, 150.0, 60.0], colour_box_via="leafcolor",
                                     colour_first={"rgb": [60.0, 130.0, 60.0], "via": "leafcolor", "on": "2026-11-01"}),
              {"crop": "tomato", "truss_first_seen": "2026-11-23", "truss_count_visible": 4, "analysed_at": "2026-11-23 10:00:00"},
              _with_deviation(), _with_organs()]
    seen = set()
    for p in plants:
        for n in status.notes(p, TODAY):
            seen.add(n["rule"])
            assert n["rule"] in status.RULES and n["level"] in ("info", "check")
            assert not any(w in n["text"] for w in FORBIDDEN), n["text"]
            assert any(ch.isdigit() for ch in n["text"]), n["text"]           # 숫자를 함께 보여 준다
    assert seen == set(status.RULES), set(status.RULES) - seen


# ── 잎 자기 편차 v2.1 (C40) ─────────────────────────────────────────────────
SAM = "sam2.1_base_plus · 제안"


def _dev(abnormal, on="2026-11-25", source=SAM, sha="abc"):
    return {"version": "v2.1", "params_sha256": sha, "mask_source": source, "on": on, "abnormal_pct": abnormal,
            "edge_range": [0.0, 0.2], "centre_range": [0.5, 1.0],
            "leaves": [{"n": 1, "yellow_edge_pct": 35.1, "yellow_centre_pct": 18.4, "tip_brown_pct": 0.6, "abnormal_pct": abnormal},
                       {"n": 2, "yellow_edge_pct": 6.8, "yellow_centre_pct": 2.8, "tip_brown_pct": 78.5, "abnormal_pct": 8.5}]}


def _with_deviation(prev=None, **over):
    p = _alocasia(leaf_deviation=_dev(27.5))
    p["prev_scan"] = dict(p["prev_scan"], leaf_deviation=prev if prev is not None else _dev(20.0, on="2026-11-20"))
    p.update(over)
    return p


def test_edge_yellowing_shows_each_leaf_edge_and_inside_values_only():
    n = _rules(_with_deviation())["edge_yellowing"]
    assert n["level"] == "info" and n["threshold"] is None and n["threshold_status"] == "null"
    assert n["text"].startswith("잎 1: 가장자리 황화 35.1% · 안쪽 18.4% / 잎 2: 가장자리 황화 6.8% · 안쪽 2.8%")
    assert "잎 자체 색 기준 · 제안 마스크 · 보정 안 함" in n["text"]
    assert n["values"]["leaves"][0]["yellow_edge_pct"] == 35.1 and n["values"]["mask_source"] == SAM


def test_tip_browning_shows_the_tip_bin_brown_values_only():
    n = _rules(_with_deviation())["tip_browning"]
    assert "잎 2: 잎끝 갈변 78.5%" in n["text"] and n["threshold"] is None and n["level"] == "info"


def test_deviation_change_compares_with_the_previous_record_of_the_same_mask_and_rules():
    n = _rules(_with_deviation())["deviation_change"]
    assert n["text"].startswith("이상 면적 20.0% → 27.5% (11/20 → 11/25)")
    assert n["values"]["change_pct_points"] == 7.5 and n["threshold"] is None
    assert [c["abnormal_pct"] for c in n["compared"]] == [20.0, 27.5]


def test_deviation_change_is_silent_for_a_different_mask_source_or_rule_set_or_no_previous():
    assert "deviation_change" not in _rules(_with_deviation(prev=_dev(20.0, on="2026-11-20", source="box")))
    assert "deviation_change" not in _rules(_with_deviation(prev=_dev(20.0, on="2026-11-20", sha="other")))
    p = _with_deviation()
    p["prev_scan"].pop("leaf_deviation")
    assert "deviation_change" not in _rules(p)


def test_no_deviation_record_means_no_deviation_notes():
    rules = _rules(_alocasia())
    assert not {"edge_yellowing", "tip_browning", "deviation_change"} & set(rules)


# ── 잎 쏠림(c) · 파이프라인 기울기(a) (C40 Part D) ─────────────────────────
def _with_organs(**over):
    p = _alocasia(
        leaf_offset={"status": "inferred", "label": "잎 쏠림", "leaf_offset_angle_deg": 12.4, "leaf_offset_x_over_box_width": 0.183,
                     "leaf_offset_dy_over_box_height": -0.61, "leaves_used": 3, "base_xy": [800.0, 2000.0],
                     "method": "leaf_offset_v1", "params_sha256": "s1", "line_source": "none", "mask_source": SAM},
        pipeline_lean={"status": "visible_evidence", "line_source": "owner", "photo_id": "ph0244", "params_sha256": "s2",
                       "petioles": [{"organ_id": "c01:a1", "organ": "petiole",
                                     "lean": {"angle_from_vertical_deg": {"0": 8.2, "0.5": 21.7, "1": 47.0},
                                              "sag": {"px": 35.0}, "curvature": {"total_turning_deg": 40.1}}}]})
    p.update(over)
    return p


def test_leaf_offset_is_shown_as_leaf_offset_not_as_a_lean():
    n = _rules(_with_organs())["leaf_offset_value"]
    assert n["level"] == "info" and n["threshold"] is None
    assert n["text"].startswith("잎 쏠림 +12.4° (세로 기준, + = 화면 오른쪽) · 가로 +0.18 포기 상자 폭 · 잎 3장")
    assert "화면 기준 · 촬영 각도에 따라 달라짐 · 제안 마스크" in n["text"] and "기울" not in n["text"]
    assert n["values"]["line_source"] == "none"


def test_lean_value_shows_the_pipeline_angles_of_owner_lines_only():
    n = _rules(_with_organs())["lean_value"]
    assert n["text"] == "기울기 값 (세로에서 잰 각도) — c01:a1: 밑 8° · 가운데 22° · 끝 47° (잎자루 선 1개 · 소유자 선)"
    assert n["threshold"] is None and n["values"]["line_source"] == "owner"
    assert "기울었" not in n["text"]


def test_an_unresolved_leaf_offset_says_why_and_shows_no_value():
    p = _with_organs(leaf_offset={"status": "unresolved", "reason_code": "no_canopy_box", "reason": "포기(캐노피) 상자 없음"},
                     pipeline_lean={"status": "unresolved", "petioles": []})
    rules = _rules(p)
    n = rules["leaf_offset_value"]
    assert n["text"] == "잎 쏠림: 값 없음 — 포기 상자를 찾지 못했습니다 (화분과 포기 전체가 보이게 찍으면 잴 수 있습니다)"
    assert n["level"] == "info" and n["threshold"] is None and n["values"]["reason_code"] == "no_canopy_box"
    assert "°" not in n["text"] and "lean_value" not in rules
    n = _rules(_with_organs(leaf_offset={"status": "unresolved", "reason_code": "no_leaf_masks"}))["leaf_offset_value"]
    assert "FARM_LEAF_MASK=sam" in n["text"]
    assert not {"leaf_offset_value", "lean_value"} & set(_rules(_alocasia(leaf_offset=None, pipeline_lean=None)))


def test_status_has_no_dependency_outside_the_standard_library():
    import ast
    import os
    tree = ast.parse(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "status.py"), encoding="utf-8").read())
    names = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    names |= {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert names <= {"datetime", "typing"}, names


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for t in tests:
        t()
        print(f"  ✔ {t.__name__}")
    print(f"\n{len(tests)}개 통과")
