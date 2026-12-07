"""상태 알림 — 한 포기의 **자기 기록끼리만** 견줘서 내는 짧은 문장.

진단도 점수도 아니다. 알림마다 규칙 이름, 쓴 숫자, 견준 두 기록을 함께 준다.
다른 포기와는 견주지 않는다. 기준값이 정해지지 않은 규칙(threshold None)은 값만 보여 주고
'확인(check)' 을 내지 않는다. 병·결핍·해충·건강 같은 말은 어떤 규칙도 쓰지 않는다.

외부 의존성 없음(watering.py / placement.py 와 같은 방식).

    notes(plant, today=None) -> [note, ...]
    note = {"rule", "level": "info"|"check", "text", "values", "compared", "threshold", "threshold_status"}

규칙 (결정 C34 #10):
    new_leaf           잎 수가 직전 기록보다 늘었다                       info, 기준값 없음
    leaf_count_drop    잎 수가 자기 기록의 최대보다 적다 ("가려졌을 수 있음") info, 기준값 없음
    first_truss_seen   토마토: 꽃 화방이 처음 보인 날                      info, 기준값 없음
    water_due          앱의 기존 예정일 계산(watering.recommend) 결과 그대로  check
    not_photographed   마지막 촬영 뒤 며칠                                 값만 (기준값 None)
    colour_shift       첫 기록과의 색 차이 ΔE                              값만 (기준값 None)

규칙 (결정 C40, 잎 자기 편차 v2.1 — 포기에 저장된 `leaf_deviation` 만 읽는다):
    edge_yellowing     잎마다 가장자리(0–0.2)·안쪽(0.5–1) 노랑 쪽 비율        값만 (기준값 None)
    tip_browning       잎마다 잎끝 첫 칸의 갈색 쪽 비율                       값만 (기준값 None)
    deviation_change   이상 면적, 직전 기록 → 지금. 마스크 출처와 매개변수 sha 가 같을 때만   값만 (기준값 None)

규칙 (결정 C40 Part D, Q4 — 두 값은 서로 견주거나 합치지 않는다):
    leaf_offset_value  "잎 쏠림": 잎 마스크 무게중심이 포기 상자 밑 가운데에서 어느 쪽인가 (기울기가 아님)  값만 (기준값 None)
    lean_value         organ_pipeline 의 잎자루 기울기 값, 소유자 선이 있는 사진에서만      값만 (기준값 None)
"""

from datetime import date
from typing import List, Optional

RULES = ("new_leaf", "leaf_count_drop", "first_truss_seen", "water_due", "not_photographed", "colour_shift",
         "edge_yellowing", "tip_browning", "deviation_change", "leaf_offset_value", "lean_value")
COLOUR_LABEL = "상자 안 전경 · 보정 안 함"
TRUSS_LABEL = "보이는 꽃 화방 (꽃·봉오리)"
DEVIATION_LABEL = "잎 자체 색 기준 · 제안 마스크 · 보정 안 함"
OFFSET_NOTE = "화면 기준 · 촬영 각도에 따라 달라짐 · 제안 마스크"


def _day(stamp) -> Optional[date]:
    """'2026-11-25' 또는 '2026-11-25 10:19:00' → date. 못 읽으면 None."""
    if not isinstance(stamp, str) or len(stamp) < 10:
        return None
    try:
        return date.fromisoformat(stamp[:10])
    except ValueError:
        return None


def _md(stamp) -> str:
    d = _day(stamp)
    return f"{d.month}/{d.day}" if d else "?"


def _note(rule: str, level: str, text: str, values: dict, compared=None, threshold=None,
          threshold_status: str = "null") -> dict:
    return {"rule": rule, "level": level, "text": text, "values": values, "compared": compared,
            "threshold": threshold, "threshold_status": threshold_status}


def _current(plant: dict) -> dict:
    """지금 값으로 만든 기록 한 줄."""
    return {"on": (plant.get("analysed_at") or plant.get("updated") or "")[:10],
            "leaf_count": plant.get("leaf_count"), "engine": plant.get("engine"),
            "model_version": plant.get("model_version"), "colour_box_rgb": plant.get("colour_box_rgb"),
            "colour_box_via": plant.get("colour_box_via")}


def _records(plant: dict) -> List[dict]:
    """이 포기의 기록을 오래된 것부터. 직전 분석(prev_scan)이 있으면 그것과 지금 값을 맨 끝에 둔다."""
    rows = [r for r in (plant.get("growth_log") or []) if isinstance(r, dict)]
    prev = plant.get("prev_scan")
    if isinstance(prev, dict):
        return rows[:-1] + [prev, _current(plant)] if rows else [prev, _current(plant)]
    return rows


def _model_changed(a: dict, b: dict) -> bool:
    keys = ("engine", "model_version")
    return any(a.get(k) and b.get(k) and a.get(k) != b.get(k) for k in keys)


# ── sRGB → CIE L*a*b* (D65). 색 차이를 하나의 숫자로 내려고 쓴다. ──────────────
def _lab(rgb) -> tuple:
    def lin(c):
        c = c / 255.0
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (lin(float(v)) for v in rgb[:3])
    x = (0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.95047
    y = 0.2126 * r + 0.7152 * g + 0.0722 * b
    z = (0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.08883

    def f(t):
        return t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116

    fx, fy, fz = f(x), f(y), f(z)
    return 116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)


def delta_e(rgb_a, rgb_b) -> float:
    """두 sRGB 색의 CIE76 ΔE*ab."""
    a, b = _lab(rgb_a), _lab(rgb_b)
    return sum((p - q) ** 2 for p, q in zip(a, b)) ** 0.5


# ── 규칙 ────────────────────────────────────────────────────────────────────
def new_leaf(plant: dict) -> Optional[dict]:
    if plant.get("crop") == "tomato":
        return None                                   # 토마토 잎 수는 직접 입력이라 자동 비교하지 않는다
    rows = [r for r in _records(plant) if isinstance(r.get("leaf_count"), (int, float))]
    if len(rows) < 2:
        return None
    a, b = rows[-2], rows[-1]
    gain = int(b["leaf_count"] - a["leaf_count"])
    if gain <= 0:
        return None
    text = f"새 잎 +{gain} ({_md(a.get('on'))} {int(a['leaf_count'])}장 → {_md(b.get('on'))} {int(b['leaf_count'])}장)"
    changed = _model_changed(a, b)
    if changed:
        text += " · 그 사이 탐지 모델이 바뀌었습니다"
    return _note("new_leaf", "info", text,
                 {"gain": gain, "before": a["leaf_count"], "after": b["leaf_count"], "model_changed": changed}, [a, b])


def leaf_count_drop(plant: dict) -> Optional[dict]:
    if plant.get("crop") == "tomato":
        return None
    rows = [r for r in _records(plant) if isinstance(r.get("leaf_count"), (int, float))]
    if len(rows) < 2:
        return None
    now = rows[-1]
    top = max(rows[:-1], key=lambda r: r["leaf_count"])
    if now["leaf_count"] >= top["leaf_count"]:
        return None
    text = (f"잎 수가 이전 최대보다 적게 세어졌습니다 ({_md(top.get('on'))} {int(top['leaf_count'])}장 → "
            f"{_md(now.get('on'))} {int(now['leaf_count'])}장) — 가려졌을 수 있음")
    return _note("leaf_count_drop", "info", text,
                 {"max": top["leaf_count"], "now": now["leaf_count"], "model_changed": _model_changed(top, now)}, [top, now])


def first_truss_seen(plant: dict) -> Optional[dict]:
    if plant.get("crop") != "tomato" or not plant.get("truss_first_seen"):
        return None
    n = plant.get("truss_count_visible")
    text = f"꽃 화방이 처음 보인 날 {_md(plant['truss_first_seen'])}"
    if isinstance(n, (int, float)):
        text += f" · 지금 {TRUSS_LABEL} {int(n)}개"
    return _note("first_truss_seen", "info", text,
                 {"truss_first_seen": plant["truss_first_seen"], "truss_count_visible": n,
                  "truss_source": plant.get("truss_source")})


def water_due(plant: dict) -> Optional[dict]:
    """앱이 이미 계산해 포기에 얹어 둔 값(next_water, days_until)을 읽기만 한다 — 다시 계산하지 않는다."""
    nxt, left = plant.get("next_water"), plant.get("days_until")
    if not nxt or not isinstance(left, (int, float)) or left > 0:
        return None
    when = "오늘" if left == 0 else f"{int(-left)}일 지남"
    text = f"물 줄 날입니다 — 예정일 {_md(nxt)} ({when})"
    if plant.get("basis"):
        text += f" · {plant['basis']}"
    return _note("water_due", "check", text,
                 {"next_water": nxt, "days_until": left, "interval_days": plant.get("interval_days"),
                  "basis": plant.get("basis")}, threshold=0, threshold_status="confirmed")


def not_photographed(plant: dict, today: date) -> Optional[dict]:
    last = _day(plant.get("analysed_at")) or _day(((plant.get("photo_log") or [{}])[-1]).get("on"))
    if last is None:
        return None
    days = (today - last).days
    return _note("not_photographed", "info", f"마지막 촬영 {days}일 전 ({_md(last.isoformat())})",
                 {"days": days, "last": last.isoformat()})


def colour_shift(plant: dict) -> Optional[dict]:
    first, now = plant.get("colour_first"), plant.get("colour_box_rgb")
    if not isinstance(first, dict) or not first.get("rgb") or not now:
        return None
    if first.get("via") != plant.get("colour_box_via"):
        return None                                   # 다른 방식으로 잰 색끼리는 견주지 않는다
    if first.get("on") == (plant.get("analysed_at") or "")[:10] and first.get("rgb") == now:
        return None                                   # 첫 기록 자신
    de = round(delta_e(first["rgb"], now), 1)
    text = f"잎 색 차이 ΔE {de} (첫 기록 {_md(first.get('on'))} 대비 · {COLOUR_LABEL})"
    return _note("colour_shift", "info", text, {"delta_e": de, "first": first, "now": now})


def _deviation(plant: dict):
    d = plant.get("leaf_deviation")
    return d if isinstance(d, dict) and isinstance(d.get("leaves"), list) else None


def _pct(v) -> str:
    return f"{v:.1f}%" if isinstance(v, (int, float)) else "–"


def edge_yellowing(plant: dict) -> Optional[dict]:
    d = _deviation(plant)
    leaves = [l for l in (d or {}).get("leaves", []) if isinstance(l.get("yellow_edge_pct"), (int, float))]
    if not leaves:
        return None
    parts = [f"잎 {l.get('n')}: 가장자리 황화 {_pct(l['yellow_edge_pct'])} · 안쪽 {_pct(l.get('yellow_centre_pct'))}" for l in leaves]
    return _note("edge_yellowing", "info", " / ".join(parts) + f" ({DEVIATION_LABEL})",
                 {"leaves": [{k: l.get(k) for k in ("n", "yellow_edge_pct", "yellow_centre_pct")} for l in leaves],
                  "edge_range": d.get("edge_range"), "centre_range": d.get("centre_range"),
                  "version": d.get("version"), "params_sha256": d.get("params_sha256"), "mask_source": d.get("mask_source")})


def tip_browning(plant: dict) -> Optional[dict]:
    d = _deviation(plant)
    leaves = [l for l in (d or {}).get("leaves", []) if isinstance(l.get("tip_brown_pct"), (int, float))]
    if not leaves:
        return None
    parts = [f"잎 {l.get('n')}: 잎끝 갈변 {_pct(l['tip_brown_pct'])}" for l in leaves]
    return _note("tip_browning", "info", " / ".join(parts) + f" ({DEVIATION_LABEL})",
                 {"leaves": [{k: l.get(k) for k in ("n", "tip_brown_pct", "tip_method")} for l in leaves],
                  "version": d.get("version"), "params_sha256": d.get("params_sha256"), "mask_source": d.get("mask_source")})


def deviation_change(plant: dict) -> Optional[dict]:
    """지금과 직전 기록의 이상 면적. 같은 마스크 출처·같은 매개변수(sha)로 잰 두 기록만 견준다."""
    now = _deviation(plant)
    prev = (plant.get("prev_scan") or {}).get("leaf_deviation") if isinstance(plant.get("prev_scan"), dict) else None
    if not now or not isinstance(prev, dict):
        return None
    if not isinstance(now.get("abnormal_pct"), (int, float)) or not isinstance(prev.get("abnormal_pct"), (int, float)):
        return None
    if prev.get("mask_source") != now.get("mask_source") or prev.get("params_sha256") != now.get("params_sha256"):
        return None                                   # 다른 마스크·다른 규칙으로 잰 값끼리는 견주지 않는다
    a, b = prev["abnormal_pct"], now["abnormal_pct"]
    text = (f"이상 면적 {_pct(a)} → {_pct(b)} ({_md(prev.get('on'))} → {_md(now.get('on'))}) ({DEVIATION_LABEL})")
    return _note("deviation_change", "info", text,
                 {"before": a, "after": b, "change_pct_points": round(b - a, 2), "mask_source": now.get("mask_source"),
                  "params_sha256": now.get("params_sha256")},
                 [{"on": prev.get("on"), "abnormal_pct": a}, {"on": now.get("on"), "abnormal_pct": b}])


def _signed(v, unit="", digits=1) -> str:
    return f"{v:+.{digits}f}{unit}" if isinstance(v, (int, float)) else "–"


OFFSET_MISSING = {
    "no_canopy_box": "포기 상자를 찾지 못했습니다 (화분과 포기 전체가 보이게 찍으면 잴 수 있습니다)",
    "no_leaf_masks": "잎 마스크가 꺼져 있거나 만들지 못했습니다 (FARM_LEAF_MASK=sam 일 때 잽니다)",
    "no_usable_mask": "쓸 수 있는 잎 마스크가 없습니다 (사진 가장자리에 잘린 잎은 쓰지 않습니다)",
}


def leaf_offset_value(plant: dict) -> Optional[dict]:
    """잎 쏠림 (Q4 c). 기울기(lean)라고 부르지 않는다. 값이 없으면 이유만 보인다 (C40 Phase 3 답 다)."""
    d = plant.get("leaf_offset")
    if not isinstance(d, dict):
        return None
    if d.get("status") != "inferred":
        code = d.get("reason_code") or ""
        why = OFFSET_MISSING.get(code) or d.get("reason") or "이유 기록 없음"
        return _note("leaf_offset_value", "info", f"잎 쏠림: 값 없음 — {why}",
                     {"status": d.get("status"), "reason_code": code, "reason": d.get("reason")})
    text = (f"잎 쏠림 {_signed(d.get('leaf_offset_angle_deg'), '°')} (세로 기준, + = 화면 오른쪽) · "
            f"가로 {_signed(d.get('leaf_offset_x_over_box_width'), digits=2)} 포기 상자 폭 · 잎 {d.get('leaves_used')}장 ({OFFSET_NOTE})")
    return _note("leaf_offset_value", "info", text,
                 {k: d.get(k) for k in ("leaf_offset_angle_deg", "leaf_offset_x_over_box_width", "leaf_offset_dy_over_box_height",
                                        "leaves_used", "base_xy", "method", "params_sha256", "line_source", "mask_source")})


def _deg(v) -> str:
    return f"{v:.0f}°" if isinstance(v, (int, float)) else "–"


def lean_value(plant: dict) -> Optional[dict]:
    """organ_pipeline 의 잎자루 기울기 값 (Q4 a). 소유자 선이 있는 사진에서만. 판정 문장은 쓰지 않는다."""
    d = plant.get("pipeline_lean")
    rows = [p for p in (d or {}).get("petioles", []) if isinstance((p.get("lean") or {}).get("angle_from_vertical_deg"), dict)]
    if not rows:
        return None
    parts = []
    for p in rows:
        a = p["lean"]["angle_from_vertical_deg"]
        parts.append(f"{p['organ_id']}: 밑 {_deg(a.get('0'))} · 가운데 {_deg(a.get('0.5'))} · 끝 {_deg(a.get('1'))}")
    text = f"기울기 값 (세로에서 잰 각도) — " + " / ".join(parts) + f" (잎자루 선 {len(rows)}개 · 소유자 선)"
    return _note("lean_value", "info", text,
                 {"petioles": [{"organ_id": p["organ_id"], "angle_from_vertical_deg": p["lean"]["angle_from_vertical_deg"],
                                "sag": p["lean"].get("sag"), "curvature": p["lean"].get("curvature")} for p in rows],
                  "line_source": d.get("line_source"), "photo_id": d.get("photo_id"), "params_sha256": d.get("params_sha256")})


def notes(plant: dict, today: date = None) -> List[dict]:
    """이 포기의 상태 알림 목록. 해당 없는 규칙은 빠진다."""
    today = today or date.today()
    found = [new_leaf(plant), leaf_count_drop(plant), first_truss_seen(plant), water_due(plant),
             not_photographed(plant, today), colour_shift(plant), edge_yellowing(plant), tip_browning(plant),
             deviation_change(plant), leaf_offset_value(plant), lean_value(plant)]
    return [n for n in found if n]
