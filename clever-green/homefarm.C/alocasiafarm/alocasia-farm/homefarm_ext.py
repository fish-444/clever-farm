"""homefarm.C 가 이 앱에 더하는 것들 — main.py 에는 이 모듈을 부르는 줄만 넣는다.

    · 작물(crop): alocasia(기본) / tomato
    · 토마토: 사진 전체를 로보플로우 v4 에 보내 "보이는 꽃 화방 (꽃·봉오리)" 을 센다
    · 알로카시아: 어떤 엔진·모델이 잰 값인지, 단계가 어디서 왔는지, 상자 안 전경 색(colour_box_*)
    · 상태 알림(status.py) 읽기, 토마토 직접 입력, 엔진 정보 엔드포인트

FARM_ENGINE 을 주지 않고 알로카시아만 쓰면 이 모듈은 아무 값도 더하지 않는다 — 예전 동작 그대로다.
그룹화 규칙(_canopy_owner, focus_on_center_canopy, 중복 처리)은 건드리지 않는다.
"""

import base64
import io
import json
import math
import os
import time
import uuid
from datetime import date, timedelta

from fastapi import Form, HTTPException
from PIL import Image, ImageDraw, ImageOps

import providers as _providers
import status
import watering as _watering
from providers import leaf_mask as _lm
from providers import organ as _org
from providers import phone_analysis as _pa
from providers import raw_extract as _raw
from providers import roboflow_truss_v4 as _truss

CROPS = ("alocasia", "tomato")
COLOUR_LABEL = "상자 안 전경 · 보정 안 함"
STAGE_ROBOFLOW = "단계: Roboflow 7월 모델 (Roboflow 자체 점수만)"
STAGE_OFFLINE = "단계: 연결 안 됨 — 단계 구분 없음"
STAGE_NONE = "단계 구분 없음"
TRUSS_OFFLINE = "화방: 연결 안 됨 — 직접 입력"
TOMATO_NA = "해당 없음"
# 토마토 잎 수는 직접 넣지 않는다(C40 Q5). 자동으로 세기 전까지 '측정 안 함'.
TOMATO_LEAF_NOT_MEASURED = "측정 안 함"
TOMATO_LEAF_REFUSED = "토마토 잎 수는 직접 넣지 않습니다 — 자동으로 셀 수 있을 때까지 '측정 안 함' 으로 둡니다."
TRUSS_COLOR = (255, 70, 200)
# 이력 한 줄에 더 남기는 값. 값이 있는 것만 붙인다(예전 기록·예전 엔진의 줄은 그대로다).
GROWTH_EXTRA = ("engine", "model_name", "model_version", "stage_source", "truss_count_visible",
                "truss_source", "colour_box_rgb")

_main = None            # register() 가 채운다 — main 모듈


def active() -> bool:
    """homefarm 엔진으로 켰는가. 아니면 알로카시아 기록에 아무것도 더하지 않는다."""
    return os.environ.get("FARM_ENGINE", "").strip() == "phone_analysis"


def crop_of(value) -> str:
    """식물(dict) 또는 폼 값 → 작물. 없거나 모르는 값은 alocasia (옛 기록·옛 백업이 그대로 읽힌다)."""
    if isinstance(value, dict):
        value = value.get("crop")
    return value if isinstance(value, str) and value in CROPS else "alocasia"


def _now() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


# ── 지금 쓰는 설정값 (C40 Part A) ──────────────────────────────────────────
UNCONFIRMED = "demo, unconfirmed"


def _source(key: str) -> dict:
    """값이 어디서 왔나: farm_env 파일 / 이 창의 환경변수 / 코드 기본값. 값 자체는 부르는 쪽이 넣는다."""
    if key in (getattr(_main, "ENV_FILE_KEYS", None) or ()):
        return {"source": "env", "via": "farm_env 파일"}
    return {"source": "env"} if key in os.environ else {"source": "default"}


def _knob(key, value, what, status_=None, unit=None) -> dict:
    row = {"key": key, "value": value, **_source(key), "changes": what}
    if status_:
        row["status"] = status_
    if unit:
        row["unit"] = unit
    return row


def leaf_deviation_params() -> dict:
    """config/plant_state.json 의 leaf_deviation 블록(앱이 Part B 에서 쓰는 값). 못 읽으면 이유만."""
    path = os.path.join(_pa.homefarm_root(), "config", "plant_state.json")
    try:
        with open(path, encoding="utf-8") as f:
            block = json.load(f)["leaf_deviation"]
    except (OSError, KeyError, ValueError) as e:
        return {"source": "config", "error": f"읽을 수 없음 ({type(e).__name__})"}
    return {"source": "config", "file": "config/plant_state.json → leaf_deviation", "version": block.get("version"),
            "status": block.get("status"),
            "thresholds": {k: {"value": v.get("value"), "status": v.get("status"), "use": v.get("use")}
                           for k, v in (block.get("thresholds") or {}).items()},
            "yellow_hue_deg": block.get("yellow_hue_deg"), "red_hue_deg": block.get("red_hue_deg"),
            "edge_range": block.get("edge_range"), "centre_range": block.get("centre_range"),
            "blob_min_px": block.get("blob_min_px")}


def settings_info() -> dict:
    m = _main
    return {
        "note": "지금 앱이 쓰는 값. 출처 env = 환경변수(또는 farm_env 파일), default = 코드 기본값, config = 설정 파일",
        "knobs": [
            _knob("CONFIDENCE", _providers.CONFIDENCE, "v14 상자 탐지기의 최소 신뢰도 (낮을수록 잎을 더 많이 잡음)", UNCONFIRMED, "%"),
            _knob("FARM_CANOPY_MODEL", _pa.CANOPY_MODEL, "포기(캐노피) 상자 모델 이름 (registry)"),
            _knob("FARM_LEAF_MODEL", _pa.LEAF_MODEL, "잎 상자 모델 이름 (registry)"),
            _knob("FARM_STAGE_JOIN_IOU", _pa.STAGE_JOIN_IOU, "로컬 잎 상자와 로보플로우 단계 상자를 같은 잎으로 볼 겹침", UNCONFIRMED),
            _knob("TRUSS_V4_CONFIDENCE", _truss.CONFIDENCE, "토마토 화방 v4 를 셀 최소 신뢰도", UNCONFIRMED),
            _knob("LEAF_SMALL_CM", getattr(m, "LEAF_SMALL_CM", None), "가장 큰 잎 긴 변이 이 값 이하 → 소품 (캐노피를 못 잡았을 때)", UNCONFIRMED, "cm"),
            _knob("LEAF_LARGE_CM", getattr(m, "LEAF_LARGE_CM", None), "가장 큰 잎 긴 변이 이 값 초과 → 대품", UNCONFIRMED, "cm"),
            _knob("CANOPY_SMALL_CM", getattr(m, "CANOPY_SMALL_CM", None), "포기 폭이 이 값 이하 → 소품", UNCONFIRMED, "cm"),
            _knob("CANOPY_LARGE_CM", getattr(m, "CANOPY_LARGE_CM", None), "포기 폭이 이 값 초과 → 대품", UNCONFIRMED, "cm"),
            _knob("WATER_DRY_DAYS", getattr(m, "WATER_DRY_DAYS", None), "물 준 뒤 이 일수를 넘기면 마름 위험", UNCONFIRMED, "일"),
            _knob("WATER_FALLBACK_DAYS", _watering.FALLBACK_DAYS, "프로필도 기록도 없을 때의 물주기 간격", UNCONFIRMED, "일"),
            {**_knob("WATER_PROFILE", _watering.PROFILE_PATH, "달별 물주기 간격 파일", UNCONFIRMED),
             "file_found": os.path.exists(_watering.PROFILE_PATH), "in_use": (_watering.PROFILE or {}).get("source")},
            _knob(_org.MODE_ENV, _org.mode(), "잎 쏠림(잎 마스크 무게중심) + 소유자 선 사진의 파이프라인 기울기. off 면 둘 다 내지 않음"),
            _knob(_lm.MODE_ENV, _lm.mode(), "잎 마스크(SAM 2.1 · 제안) → 잎 자기 편차 값. off 면 편차 값을 내지 않음"),
            _knob(_raw.MODE_ENV, _raw.mode(), "알로카시아 사진의 원시 값 추출(model2/raw_extract)을 뒤에서 돌리고 기록 경로를 식물에 남김. off 면 아무것도 하지 않음"),
            _knob(_raw.TIER_ENV, _raw.tier(), "원시 값 추출 단계: core / extended(배열·임베딩 포함)"),
            _knob(_raw.DIR_ENV, _raw.out_root(), "원시 값 추출 결과를 두는 폴더"),
        ],
        "leaf_deviation": leaf_deviation_params(),
    }


# ── 엔진 정보 ───────────────────────────────────────────────────────────────
def engine_info() -> dict:
    info = _pa.ENGINE_INFO
    truss = _truss.TrussV4Detector()
    truss_ok, truss_why = truss.available() if active() else (bool(truss.api_key), "")
    out = {"crops": list(CROPS),
           "truss": {"source": "roboflow_v4" if truss_ok else "manual", "connected": truss_ok,
                     "label": _truss.LABEL if truss_ok else TRUSS_OFFLINE, "reason": truss_why,
                     "model_name": _truss.MODEL_NAME, "model_version": _truss.MODEL_VERSION,
                     "count_label": _truss.COUNT_LABEL, "scope": _truss.SCOPE_LABEL,
                     "confidence": _truss.CONFIDENCE, "confidence_note": _truss.CONFIDENCE_NOTE},
           "tomato_manual": ["stage_note", "size_note", "water_interval_days"],
           "tomato_leaf_count": TOMATO_LEAF_NOT_MEASURED,
           "colour": {"fields": "colour_box_*", "label": COLOUR_LABEL}}
    if active():
        out["settings"] = settings_info()
        out["leaf_mask"] = {k: v for k, v in _lm.STATE.items() if k != "failed"}
        out["organ"] = {**_org.STATE, "mode": _org.mode(), "leaf_offset": {"label": _org.OFFSET_LABEL, "note": _org.OFFSET_NOTE,
                        "needs": "FARM_LEAF_MASK=sam"}, "pipeline_lean": "소유자 잎자루 선이 있는 원본 사진(같은 파일)에서만"}
    if not info:
        out.update({"engine": "legacy", "label": getattr(_main, "ENGINE_LABEL", ""), "models": [],
                    "note": "", "stage": {"source": "detector", "label": ""}})
        return out
    join = info.get("stage")
    last = getattr(join, "last", None) or {}
    has_stage = getattr(join, "stage", None) is not None
    out.update({"engine": info["engine"], "label": info["label"], "models": info["models"], "note": info["note"],
                "stage": {"source": "roboflow" if has_stage else "none",
                          "label": STAGE_ROBOFLOW if has_stage else STAGE_OFFLINE,
                          "connected": bool(last.get("connected")) if has_stage else False,
                          "reason": last.get("reason", ""), "last": last}})
    return out


# ── 알로카시아: 분석 결과에 출처와 색을 붙인다 ─────────────────────────────
def _leaf_rgb(colour: dict):
    """_masked_leaf_color 의 결과 → (r, g, b) 또는 None."""
    st = colour.get("color") or {}
    if all(isinstance(st.get(k), (int, float)) and not math.isnan(st[k]) for k in ("r_mean", "g_mean", "b_mean")):
        return st["r_mean"], st["g_mean"], st["b_mean"]
    rgb = (colour.get("pil") or {}).get("mean_rgb")
    return tuple(rgb) if rgb else None


def box_colour(image, boxes, box_to_px: float) -> dict:
    """센 잎 상자들의 '상자 안 전경' 평균 색. 잎마다 같은 무게로 평균한다. 못 재면 빈 dict."""
    leaves = [b for b in boxes if b["cls"].lower() not in _main.NON_LEAF]
    found, via = [], set()
    for b in leaves:
        c = _main._masked_leaf_color(image, b, box_to_px)
        rgb = _leaf_rgb(c) if c else None
        if rgb:
            found.append(rgb)
            via.add(c.get("via"))
    if not found:
        return {}
    mean = [round(sum(v[i] for v in found) / len(found), 1) for i in range(3)]
    return {"colour_box_rgb": mean, "colour_box_leaves": len(found), "colour_box_of": len(leaves),
            "colour_box_via": "+".join(sorted(v for v in via if v)), "colour_box_label": COLOUR_LABEL}


def annotate_alocasia(metrics: dict, image, boxes_stage, img_area: float) -> None:
    """_analyze_file 끝에서 부른다. homefarm 엔진이 아니면 아무것도 안 한다."""
    if not active():
        return
    info = _pa.ENGINE_INFO
    metrics["analysed_at"] = _now()
    metrics["engine"] = info.get("engine", "legacy")
    metrics["engine_label"] = info.get("label", "")
    metrics["engine_note"] = info.get("note", "")
    models = info.get("models") or []
    metrics["model_name"] = "+".join(m["model_name"] for m in models) or None
    metrics["model_version"] = "+".join(m["model_version"] for m in models) or None
    leaves = [b for b in boxes_stage if b["cls"].lower() not in _main.NON_LEAF]
    staged = sum(1 for b in leaves if b.get("stage_source") == "roboflow")
    join = info.get("stage")
    connected = bool((getattr(join, "last", None) or {}).get("connected"))
    metrics["stage_source"] = "roboflow" if staged else "none"
    metrics["stage_leaves"] = staged
    metrics["stage_note"] = (STAGE_ROBOFLOW if staged else (STAGE_NONE if connected else STAGE_OFFLINE))
    det_w = math.sqrt(img_area * (image.width / image.height)) if img_area else image.width
    box_to_px = (image.width / det_w) if det_w else 1.0
    metrics.update(box_colour(image, boxes_stage, box_to_px))
    dev = leaf_deviation_scan(image, boxes_stage, box_to_px, metrics["analysed_at"])
    masks = dev.pop("_masks", None)
    metrics.update(dev)
    canopy = max((b for b in boxes_stage if b["cls"].lower() == "canopy"), key=lambda b: b.get("conf") or 0, default=None)
    canopy_px = [canopy[k] * box_to_px for k in ("x1", "y1", "x2", "y2")] if canopy else None
    metrics.update(organ_offset(masks, canopy_px, why=dev.get("leaf_deviation_reason", "")))
    metrics["_canopy_px"] = canopy_px                     # analyze() reads it for the pipeline lean, then drops it


# ── 알로카시아: 잎 쏠림(c)과 파이프라인 기울기(a) (C40 Part D, Q4) ─────────────
def organ_offset(masks, canopy_px, why: str = "") -> dict:
    """Q4 (c) "잎 쏠림" from the leaf masks just made. Never raises."""
    if _org.mode() != "on":
        return {"leaf_offset": None, "leaf_offset_reason": f"꺼짐 ({_org.MODE_ENV}=off)"}
    if masks is None:                                    # masks off or failed: no error, unresolved with its own reason
        reason = "잎 마스크 없음 — " + (why or "FARM_LEAF_MASK=sam 필요")
        return {"leaf_offset": _org.unresolved("no_leaf_masks", reason), "leaf_offset_reason": reason}
    try:
        rec = _org.leaf_offset(masks, canopy_px)
        return {"leaf_offset": rec, "leaf_offset_reason": rec.get("reason", "")}
    except Exception as e:
        return {"leaf_offset": None, "leaf_offset_reason": f"{type(e).__name__}: {str(e)[:160]}"}


def organ_lean(raw: bytes, canopy_px) -> dict:
    """Q4 (a) the organ_pipeline lean, only for a photo with owner petiole lines. Never raises."""
    if _org.mode() != "on":
        return {"pipeline_lean": None, "pipeline_lean_reason": f"꺼짐 ({_org.MODE_ENV}=off)"}
    try:
        return _org.pipeline_lean(raw, canopy_px)
    except Exception as e:
        return {"pipeline_lean": None, "pipeline_lean_reason": f"{type(e).__name__}: {str(e)[:160]}"}


# ── 알로카시아: 잎 자기 편차 v2.1 (C40 Part C) ──────────────────────────────
# 잎 = 이 사진에서 센 잎 상자(focus_on_center_canopy → _canopy_owner 가 이미 고른 것). 새 규칙을 만들지 않는다.
DEV_COLOURS = {"yellow": (242, 206, 91), "brown": (185, 138, 100), "pale": (143, 203, 234),
               "shade_or_dark": (154, 166, 191), "normal": (220, 235, 211)}
DEV_NAMES = {"normal": "정상", "yellow": "노랗게 변함", "brown": "갈색", "pale": "연해짐",
             "pattern_or_sheen": "무늬·반사(제외)", "shade_or_dark": "그늘·어두움(제외)"}
OVERLAY_SIDE = 1280
# A leaf whose mask comes this close to the photo border is cut off by the frame: it is still counted, but gets no
# deviation values (owner, 2026-12-03, Phase 2 answer 2-나).
EDGE_TOUCH_PX = 2
EDGE_REASON = "사진 가장자리에 닿은 잎 (잘린 잎) — 편차 값 없음"
# C45: a mask that follows only a leaf edge or covers two leaves (low solidity) — the leaf is counted, not measured
MASK_DOUBT_REASON = "마스크 의심 — 편차 값 없음"


def _touches_edge(mask, px: int = EDGE_TOUCH_PX) -> bool:
    return bool(mask[:px].any() or mask[-px:].any() or mask[:, :px].any() or mask[:, -px:].any())


def _pct(v):
    return round(100 * v, 2) if isinstance(v, (int, float)) else None


def _leaf_summary(n: int, box, conf, score, moved: int, r: dict) -> dict:
    row = {"n": n, "box": [round(v) for v in box], "det_conf": round(float(conf), 3),
           "sam_score": round(score, 3) if score is not None else None, "mask_px": r.get("mask_px"),
           "overlap_moved_px": moved, "measured": bool(r.get("measured"))}
    if not r.get("measured"):
        row["reason"] = r.get("reason", "")
        return row
    ec, tb, fr = r["edge_centre"], r["tip_base"], r["fractions"]
    row.update({"measured_px": r["measured_px"], "fractions_pct": {k: _pct(v) for k, v in fr.items()},
                "abnormal_pct": _pct(r["abnormal"]), "shade_pct": _pct(fr.get("shade_or_dark")),
                "yellow_edge_pct": _pct(ec["yellow_edge"]), "yellow_centre_pct": _pct(ec["yellow_centre"]),
                "abnormal_edge_pct": _pct(ec["abnormal_edge"]), "abnormal_centre_pct": _pct(ec["abnormal_centre"]),
                "abnormal_edge_centre_ratio": ec["abnormal_ratio"],
                "tip_brown_pct": _pct(tb["brown_tip_bin"]), "tip_yellow_pct": _pct(tb["yellow_tip_bin"]),
                "tip_method": tb["tip"].get("method"), "tip_xy": tb["tip"].get("tip_xy"),
                "base_xy": tb["tip"].get("base_xy"),
                "blobs": {k: r["blobs"][k]["count"] for k in ("yellow", "brown", "pale")},
                "blobs_abnormal": r["blobs_abnormal"]})
    return row


def _font(size: int):
    from PIL import ImageFont
    for path in ("C:/Windows/Fonts/malgun.ttf", "/System/Library/Fonts/AppleSDGothicNeo.ttc",
                 "/usr/share/fonts/truetype/nanum/NanumGothic.ttf"):
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _deviation_overlay(image, leaves: list, classes: tuple) -> Image.Image:
    """Class tints on the photo (pattern_or_sheen hatched grey), leaf numbers, tip dots, and a legend band."""
    import cv2
    import numpy as np
    s = min(1.0, OVERLAY_SIDE / max(image.size))
    small = image.resize((max(1, round(image.width * s)), max(1, round(image.height * s))), Image.LANCZOS)
    base = np.asarray(small, np.float32)
    grey = base.mean(axis=2, keepdims=True)
    out = 0.55 * base + 0.45 * grey                       # quieter photo so the tints read
    cmap = np.full(base.shape[:2], -1, np.int16)
    outline = np.zeros(base.shape[:2], np.uint8)
    for lf in leaves:
        maps = lf.get("_maps")
        if not maps:
            continue
        x0, y0 = maps["origin_xy"]
        cm = maps["class_map"]
        k = s / maps["scale"]
        w, h = max(1, round(cm.shape[1] * k)), max(1, round(cm.shape[0] * k))
        cm_s = cv2.resize(cm.astype(np.int16), (w, h), interpolation=cv2.INTER_NEAREST)
        mk_s = cv2.resize(maps["mask"].astype(np.uint8), (w, h), interpolation=cv2.INTER_NEAREST)
        ox, oy = round(x0 * s), round(y0 * s)
        h2, w2 = min(h, cmap.shape[0] - oy), min(w, cmap.shape[1] - ox)
        region = cmap[oy:oy + h2, ox:ox + w2]
        put = cm_s[:h2, :w2] >= 0
        region[put] = cm_s[:h2, :w2][put]
        edge = cv2.morphologyEx(mk_s[:h2, :w2], cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8))
        outline[oy:oy + h2, ox:ox + w2] |= edge
    yy, xx = np.mgrid[:cmap.shape[0], :cmap.shape[1]]
    for code, name in enumerate(classes):
        sel = cmap == code
        if name == "pattern_or_sheen":
            hatch = sel & (((xx + yy) // 4) % 3 == 0)
            out[hatch] = (150, 150, 150)
            continue
        col = np.array(DEV_COLOURS[name], np.float32)
        a = 0.25 if name == "normal" else 0.65
        out[sel] = (1 - a) * out[sel] + a * col
    out[outline > 0] = (255, 255, 255)
    pic = Image.fromarray(np.clip(out, 0, 255).astype(np.uint8))
    d = ImageDraw.Draw(pic)
    f = _font(max(14, pic.width // 45))
    for lf in leaves:
        row = lf["row"]
        x1, y1 = row["box"][0] * s, row["box"][1] * s
        d.text((x1 + 4, y1 + 4), f"잎 {row['n']}", fill=(255, 255, 255), font=f, stroke_width=2, stroke_fill=(0, 0, 0))
        if row.get("tip_xy"):
            tx, ty = row["tip_xy"][0] * s, row["tip_xy"][1] * s
            d.ellipse([tx - 6, ty - 6, tx + 6, ty + 6], fill=(220, 40, 40), outline=(255, 255, 255), width=2)
    # legend band under the photo
    fl = _font(max(13, pic.width // 60))
    band_h = fl.size * 3 + 24 if hasattr(fl, "size") else 70
    canvas = Image.new("RGB", (pic.width, pic.height + band_h), (250, 250, 248))
    canvas.paste(pic, (0, 0))
    d = ImageDraw.Draw(canvas)
    x, y = 10, pic.height + 8
    for name in ("normal", "yellow", "brown", "pale", "shade_or_dark", "pattern_or_sheen"):
        sw = (150, 150, 150) if name == "pattern_or_sheen" else DEV_COLOURS[name]
        d.rectangle([x, y + 2, x + fl.size, y + 2 + fl.size], fill=sw, outline=(80, 80, 80))
        label = DEV_NAMES[name]
        d.text((x + fl.size + 5, y), label, fill=(30, 30, 30), font=fl)
        x += fl.size + 5 + int(d.textlength(label, font=fl)) + 18
        if x > canvas.width - 160:
            x, y = 10, y + fl.size + 6
    d.text((10, pic.height + band_h - fl.size - 8),
           f"● 잎끝(자동) · {status.DEVIATION_LABEL} · {_lm.MASK_SOURCE}", fill=(90, 90, 90), font=fl)
    return canvas


def _save_overlay(pic) -> str:
    photo_dir = _main.get_photo_dir() if _main else ""
    if not photo_dir:
        return ""
    rel = os.path.join("deviation", time.strftime("%Y-%m"), f"dev_{uuid.uuid4().hex[:10]}.jpg")
    try:
        os.makedirs(os.path.dirname(os.path.join(photo_dir, rel)), exist_ok=True)
        pic.save(os.path.join(photo_dir, rel), format="JPEG", quality=85)
    except OSError:
        return ""
    return rel.replace(os.sep, "/")


def leaf_deviation_scan(image, boxes, box_to_px: float, analysed_at: str) -> dict:
    """Counted leaf boxes → SAM masks (proposals) → overlap rule → leaf_deviation.measure per leaf.

    -> {"leaf_deviation": summary or None, "leaf_deviation_reason": ""}. Never raises: any failure leaves the
    values out (None) and records why. None also replaces an older scan's values, so nothing stale is shown.
    """
    leaf_mask = _lm
    t0 = time.time()
    leaves = [b for b in boxes if b["cls"].lower() not in _main.NON_LEAF]
    masker, why = leaf_mask.get()
    if masker is None:
        return {"leaf_deviation": None, "leaf_deviation_reason": why}
    if not leaves:
        return {"leaf_deviation": None, "leaf_deviation_reason": "센 잎 없음"}
    try:
        import numpy as np
        root = _pa.homefarm_root()
        if root not in __import__("sys").path:
            __import__("sys").path.append(root)
        from phone_analysis import leaf_deviation as ld
        params = ld.load_params()
        min_solidity = float((params.get("mask_min_solidity") or {}).get("value", 0.0))
        rgb = np.asarray(image.convert("RGB"))
        px = [[b[k] * box_to_px for k in ("x1", "y1", "x2", "y2")] for b in leaves]
        found = masker.masks(rgb, px)
        t_mask = time.time()
        masks, moved = ld.resolve_overlaps([m for m, _ in found], [b.get("conf") or 0 for b in leaves])
        used_masks = []
        rows, measured_px, weighted = [], 0, {"abnormal": 0.0, "shade_or_dark": 0.0, "pattern_or_sheen": 0.0}
        for i, (b, box, (_, score), mask) in enumerate(zip(leaves, px, found, masks), start=1):
            solidity = ld.mask_solidity(mask) if mask is not None else None
            if mask is not None and _touches_edge(mask):
                r = {"mask_px": int(mask.sum()), "measured": False, "reason": EDGE_REASON}
            elif solidity is not None and solidity < min_solidity:
                r = {"mask_px": int(mask.sum()), "measured": False, "mask_solidity": round(solidity, 3),
                     "reason": f"{MASK_DOUBT_REASON} (볼록도 {solidity:.2f} < {min_solidity:.2f})"}
            else:
                r = ld.measure(rgb, mask, params, return_maps=True)
            used_masks.append((i, mask, r.get("reason", "") if r.get("reason") == EDGE_REASON else ""))
            row = _leaf_summary(i, box, b.get("conf") or 0, score, moved[i - 1], r)
            rows.append({"row": row, "_maps": r.get("_maps")})
            if r.get("measured"):
                n = r["measured_px"]
                measured_px += n
                weighted["abnormal"] += r["abnormal"] * n
                for k in ("shade_or_dark", "pattern_or_sheen"):
                    weighted[k] += r["fractions"][k] * n
        t_measure = time.time()
        rel = ""
        try:
            rel = _save_overlay(_deviation_overlay(image, rows, ld.CLASSES))
        except Exception as e:                            # the picture is optional; the values are kept
            print(f"[잎 편차] 겹쳐 보기 그림 실패 ({type(e).__name__}: {e})")
        t_end = time.time()
    except Exception as e:                                # out of memory, bad mask, config missing …
        why = f"{type(e).__name__}: {str(e)[:160]}"
        leaf_mask.STATE.update({"last_error": why})
        print(f"[잎 편차] 값 없음 ({why})")
        return {"leaf_deviation": None, "leaf_deviation_reason": why}
    seconds = {"mask": round(t_mask - t0, 2), "measure": round(t_measure - t_mask, 2),
               "overlay": round(t_end - t_measure, 2), "total": round(t_end - t0, 2)}
    leaf_mask.STATE.update({"last_seconds": seconds, "last_leaves": len(leaves), "last_error": ""})
    summary = {"version": params.get("version"), "params_sha256": ld.params_sha256(params),
               "mask_source": leaf_mask.MASK_SOURCE, "weights_sha256": getattr(masker, "weights_sha256", None),
               "label": status.DEVIATION_LABEL, "on": analysed_at[:10], "at": analysed_at,
               "leaves_counted": len(leaves), "leaves_measured": sum(1 for r in rows if r["row"]["measured"]),
               "measured_px": measured_px,
               "abnormal_pct": _pct(weighted["abnormal"] / measured_px) if measured_px else None,
               "shade_pct": _pct(weighted["shade_or_dark"] / measured_px) if measured_px else None,
               "sheen_pct": _pct(weighted["pattern_or_sheen"] / measured_px) if measured_px else None,
               "weighting": "measured pixels", "edge_range": list(params["edge_range"]),
               "centre_range": list(params["centre_range"]),
               "overlap": {"rule": params.get("overlap"), "moved_px": sum(moved)},
               "edge_rule": f"mask within {EDGE_TOUCH_PX} px of the photo border -> not measured (still counted)",
               "overlay": rel, "seconds": seconds, "leaves": [r["row"] for r in rows]}
    return {"leaf_deviation": summary, "leaf_deviation_reason": "", "_masks": used_masks}


# ── 토마토: 사진 전체 → v4 → 보이는 꽃 화방 ────────────────────────────────
def _upright(raw: bytes):
    """(똑바로 세운 사진, 로보플로우에 보낼 바이트). EXIF 회전이 없으면 받은 파일 그대로 보낸다."""
    try:
        opened = Image.open(io.BytesIO(raw))
        turned = (opened.getexif().get(274) or 1) != 1
        image = ImageOps.exif_transpose(opened).convert("RGB")
    except Exception:
        raise HTTPException(400, "이미지를 읽을 수 없어요.")
    if not turned:
        return image, raw
    buf = io.BytesIO()
    image.save(buf, format="JPEG", quality=95)       # 상자 좌표가 화면에 보이는 방향과 맞도록
    return image, buf.getvalue()


def _thumb(image, boxes, size: int = 520) -> str:
    out = image.copy()
    out.thumbnail((size, size))
    scale = out.width / image.width if image.width else 1.0
    d = ImageDraw.Draw(out, "RGBA")
    for b in boxes:
        d.rectangle([b["x1"] * scale, b["y1"] * scale, b["x2"] * scale, b["y2"] * scale],
                    outline=TRUSS_COLOR + (255,), width=3)
    buf = io.BytesIO()
    out.save(buf, format="JPEG", quality=80)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def _keep_raw_response(data: dict) -> str:
    """v4 응답 전체(다른 클래스 포함)를 사진 폴더 옆에 남긴다. 세는 데는 쓰지 않는다."""
    photo_dir = _main.get_photo_dir()
    if not photo_dir or not data:
        return ""
    rel = os.path.join("v4_raw", time.strftime("%Y-%m"), f"v4_{uuid.uuid4().hex[:8]}.json")
    try:
        os.makedirs(os.path.dirname(os.path.join(photo_dir, rel)), exist_ok=True)
        with open(os.path.join(photo_dir, rel), "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
    except OSError:
        return ""
    return rel.replace(os.sep, "/")


def analyze_tomato(raw: bytes, plant: dict = None) -> dict:
    """토마토 사진 한 장 → 기록할 값. 알로카시아 잎 탐지기는 부르지 않는다."""
    image, to_send = _upright(raw)
    boxes, why, data = _truss.TrussV4Detector().detect_bytes(to_send)
    old = plant or {}
    m = {"analysed_at": _now(), "truss_scope": _truss.SCOPE_LABEL, "truss_count_label": _truss.COUNT_LABEL,
         # 알로카시아의 단계·cm 등급은 토마토에 해당 없음. 3D 는 기존 화분 모양으로만 그린다.
         "size_class": TOMATO_NA, "top_leaf_size": "중엽", "top_leaf_pct": None,
         "shoot_count": None, "mature_count": None, "old_count": None,
         "overlap_count": 0, "overlap_density": 0, "leaf_max_cm": None, "canopy_cm": None,
         "stage_source": "n/a", "stage_note": f"단계: {TOMATO_NA}"}
    if old.get("leaf_count_source") != "manual":       # 예전에 직접 넣은 잎 수는 지우지 않는다(이전 직접 입력값)
        m.update({"leaf_count": None, "leaf_count_source": "not_measured", "empty": True})
    if boxes is None:
        m.update({"engine": "manual", "engine_label": TRUSS_OFFLINE, "truss_connected": False,
                  "truss_note": TRUSS_OFFLINE, "truss_reason": why, "model_name": None, "model_version": None,
                  "thumb": _thumb(image, [])})
        if old.get("truss_source") != "manual":
            m.update({"truss_count_visible": None, "truss_source": "none"})
        return m
    # 응답이 다른 크기의 좌표를 쓰면 사진 픽셀로 맞춘다
    reported = (data or {}).get("image") or {}
    sx = image.width / float(reported.get("width") or image.width)
    sy = image.height / float(reported.get("height") or image.height)
    for b in boxes:
        b.update(x1=b["x1"] * sx, x2=b["x2"] * sx, y1=b["y1"] * sy, y2=b["y2"] * sy)
    counts = {}
    for p in (data or {}).get("predictions", []):
        counts[p.get("class")] = counts.get(p.get("class"), 0) + 1
    n = len(boxes)
    m.update({"engine": "roboflow_truss_v4", "engine_label": _truss.LABEL,
              "model_name": _truss.MODEL_NAME, "model_version": _truss.MODEL_VERSION,
              "truss_connected": True, "truss_source": "roboflow_v4", "truss_note": _truss.LABEL,
              "truss_reason": "", "truss_count_visible": n,
              "truss_confidence": _truss.CONFIDENCE, "truss_confidence_note": _truss.CONFIDENCE_NOTE,
              "truss_boxes": [[round(b[k], 1) for k in ("x1", "y1", "x2", "y2")] + [round(b["conf"], 3)] for b in boxes],
              "v4_class_counts": counts, "v4_raw": _keep_raw_response(data),
              "thumb": _thumb(image, boxes)})
    first = old.get("truss_first_seen")
    if n > 0 and not first:
        first = date.today().isoformat()
    m["truss_first_seen"] = first
    return m


# ── main.py 가 부르는 자리 ──────────────────────────────────────────────────
def _snapshot(plant: dict) -> dict:
    """새 분석이 덮기 전의 값 — 상태 알림이 '직전 기록' 으로 쓴다."""
    stamp = plant.get("analysed_at") or plant.get("updated") or ""
    return {"on": stamp[:10], "at": stamp, "leaf_count": plant.get("leaf_count"),
            "engine": plant.get("engine"), "model_version": plant.get("model_version"),
            "colour_box_rgb": plant.get("colour_box_rgb"), "colour_box_via": plant.get("colour_box_via"),
            "truss_count_visible": plant.get("truss_count_visible"),
            "leaf_deviation": deviation_brief(plant.get("leaf_deviation"))}


def deviation_brief(d):
    """The part of a leaf_deviation record that the next scan compares with (deviation_change) and the growth log keeps."""
    if not isinstance(d, dict):
        return None
    return {k: d.get(k) for k in ("version", "params_sha256", "mask_source", "on", "abnormal_pct", "shade_pct",
                                  "leaves_measured", "overlay")}


def analyze(raw: bytes, crop, analyze_alocasia, plant: dict = None) -> dict:
    """사진 → 기록할 값. 작물에 따라 갈린다: 토마토는 화방 제공자로만, 알로카시아는 기존 경로로."""
    crop = crop_of(plant) if plant is not None else crop_of(crop)
    tomato = crop == "tomato"
    metrics = analyze_tomato(raw, plant) if tomato else analyze_alocasia(raw)
    canopy_px = metrics.pop("_canopy_px", None)
    if not tomato and _raw.mode() == "on":
        metrics["raw_extract"] = _raw.submit(raw)        # background job; the plant keeps only the paths (C47)
    if not (tomato or active()):
        return metrics                                   # 예전 동작 그대로
    if not tomato:
        metrics.update(organ_lean(raw, canopy_px))
    metrics["_from_photo"] = True                        # 이력 줄을 쓸 때 한 번 읽고 지운다 (extend_growth_row)
    if plant is not None and (plant.get("analysed_at") or plant.get("leaf_count") is not None):
        metrics["prev_scan"] = _snapshot(plant)
    first = (plant or {}).get("colour_first")
    if not first and metrics.get("colour_box_rgb"):
        first = {"rgb": metrics["colour_box_rgb"], "via": metrics.get("colour_box_via"),
                 "on": metrics["analysed_at"][:10]}
    if first:
        metrics["colour_first"] = first
    return metrics


def crop_field(crop) -> dict:
    """새 식물에 넣을 작물 칸. 예전 방식(엔진 설정 없음 + 알로카시아)이면 아무 칸도 더하지 않는다."""
    crop = crop_of(crop)
    return {"crop": crop} if (crop == "tomato" or active()) else {}


def after_add(plant: dict) -> None:
    """add_plant 에서 등록 직후에 부른다 — 첫 사진도 이력에 한 줄 남긴다(homefarm 기록만)."""
    if plant.get("crop"):
        _main._record_growth(plant, src="add")


def extend_growth_row(plant: dict, log: list) -> None:
    """_record_growth 끝에서 부른다. 이력 줄에 엔진·모델·화방 수를 붙이고, 모델이 바뀐 줄에 표시한다."""
    if not log:
        return
    row = log[-1]
    from_photo = plant.pop("_from_photo", False)        # analyze() 가 방금 잰 값인가 (개체 사진)
    if active() and row.get("src") == "scan" and not from_photo and crop_of(plant) != "tomato":
        # 전체 사진 스캔은 앱의 기존 경로대로 모델1(로컬 탐지기)만 쓴다 — 단계는 붙지 않는다.
        info = _pa.ENGINE_INFO
        models = info.get("models") or []
        plant.update({"crop": "alocasia", "engine": info.get("engine", "legacy"), "engine_label": info.get("label", ""),
                      "engine_note": info.get("note", ""), "analysed_at": _now(),
                      "model_name": "+".join(m["model_name"] for m in models) or None,
                      "model_version": "+".join(m["model_version"] for m in models) or None,
                      "stage_source": "none", "stage_note": STAGE_NONE + " (전체 사진 스캔)"})
    if not plant.get("engine"):
        return
    for key in GROWTH_EXTRA:
        if plant.get(key) is not None:
            row[key] = plant[key]
    brief = deviation_brief(plant.get("leaf_deviation"))
    if brief:
        row["leaf_deviation"] = brief
    if len(log) >= 2:
        before = log[-2]
        if any(before.get(k) and row.get(k) and before.get(k) != row.get(k) for k in ("engine", "model_version")):
            row["model_changed"] = True                 # 이 줄부터는 앞 줄과 그대로 견주지 않는다


def adjust_water(p: dict) -> None:
    """_augment_water 끝에서 부른다.

    토마토에는 달별 물주기 프로필이 없다(프로필은 알로카시아 자료). 간격을 직접 넣기 전에는 예정일을
    내지 않는다 — 토마토 간격을 지어내지 않는다. 알로카시아 예정일에는 '잠정 프로필' 이라고 적는다.
    """
    if crop_of(p) != "tomato":
        if active() and p.get("basis") and "잠정 프로필" not in p["basis"]:
            p["basis"] = "잠정 프로필 · " + p["basis"]
        return
    interval = p.get("water_interval_days")
    last = p.get("last_watered")
    p.update({"next_water": None, "days_until": None, "interval_days": interval, "soil_dry": False,
              "basis": "토마토 — 물주기 간격을 넣기 전에는 예정일을 내지 않습니다"})
    if not isinstance(interval, (int, float)) or interval <= 0 or not last:
        return
    try:
        nxt = date.fromisoformat(last) + timedelta(days=round(interval))
    except ValueError:
        return
    left = (nxt - date.today()).days
    p.update({"next_water": nxt.isoformat(), "days_until": left, "soil_dry": left < 0,
              "basis": f"직접 넣은 간격 {interval:g}일"})


# ── 엔드포인트 ──────────────────────────────────────────────────────────────
def plant_status(pid: str) -> dict:
    if pid not in _main.PLANTS:
        raise HTTPException(404, "없는 식물")
    p = _main.PLANTS[pid]
    _main._augment_water(p)                              # 물주기 값은 앱의 기존 계산 그대로
    return {"id": pid, "crop": crop_of(p), "notes": status.notes(p)}


def manual_entry(pid: str, leaf_count=None, stage_note=None, size_note=None,
                 truss_count_visible=None, water_interval_days=None) -> dict:
    """토마토의 직접 입력: 단계·크기 메모, 화방 수(모델이 안 될 때), 물주기 간격. 잎 수는 받지 않는다(C40 Q5)."""
    if pid not in _main.PLANTS:
        raise HTTPException(404, "없는 식물")
    p = _main.PLANTS[pid]
    if crop_of(p) != "tomato":
        raise HTTPException(400, "직접 입력 칸은 토마토 포기용이에요. 알로카시아는 기존 수정 기능을 쓰세요.")
    if leaf_count is not None:
        raise HTTPException(400, TOMATO_LEAF_REFUSED)
    touched = False
    if isinstance(truss_count_visible, int) and not isinstance(truss_count_visible, bool):
        if truss_count_visible < 0:
            raise HTTPException(400, "화방 수는 0보다 작을 수 없어요.")
        p.update({"truss_count_visible": truss_count_visible, "truss_source": "manual",
                  "truss_note": "직접 입력"})
        if truss_count_visible > 0 and not p.get("truss_first_seen"):
            p["truss_first_seen"] = date.today().isoformat()
        touched = True
    for key, val in (("stage_manual", stage_note), ("size_manual", size_note)):
        if isinstance(val, str):
            p[key] = val.strip()
            touched = True
    if isinstance(water_interval_days, (int, float)) and not isinstance(water_interval_days, bool):
        if water_interval_days < 0:
            raise HTTPException(400, "간격은 0보다 작을 수 없어요.")
        p["water_interval_days"] = float(water_interval_days) or None      # 0 = 간격 지움
    if touched:
        p["manual"] = True
        p["updated"] = _now()
        _main._record_growth(p, src="manual")
    _main._augment_water(p)
    _main.save_state()
    return p


def refuse_tomato_leaf_counts(plant: dict, *counts) -> None:
    """update_plant 에서 부른다 — 토마토에 잎 수(새순·성엽·노엽)를 손으로 넣는 길도 막는다. 알로카시아는 그대로."""
    if crop_of(plant) == "tomato" and any(isinstance(c, (int, float)) and not isinstance(c, bool) for c in counts):
        raise HTTPException(400, TOMATO_LEAF_REFUSED)


def register(app, main_module) -> None:
    """main.py 맨 끝에서 한 번 부른다 — 새 엔드포인트를 붙인다. 기존 엔드포인트는 그대로다."""
    global _main
    _main = main_module

    @app.get("/api/engine")
    def get_engine():
        return engine_info()

    @app.get("/api/plants/{pid}/status")
    def get_status(pid: str):
        return plant_status(pid)

    @app.patch("/api/plants/{pid}/manual")
    async def patch_manual(pid: str, leaf_count: int = Form(None), stage_note: str = Form(None),
                           size_note: str = Form(None), truss_count_visible: int = Form(None),
                           water_interval_days: float = Form(None)):
        return manual_entry(pid, leaf_count, stage_note, size_note, truss_count_visible, water_interval_days)
