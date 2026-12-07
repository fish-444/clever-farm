"""Organ values for the app (decision C40 Part D, owner Q4 answer). Switch: FARM_ORGAN=on|off (default off).

Two separate values. They are never compared with each other or merged into one number.

    leaf_offset     (Q4 c) "잎 쏠림": where the leaf masks sit relative to the bottom centre of the plant's canopy box,
                    in the image plane. Needs the leaf masks of FARM_LEAF_MASK=sam (proposals). It is **not** a lean:
                    it changes with the camera angle and uses no petiole.
    pipeline_lean   (Q4 a) the lean values of phone_analysis.organ_pipeline, exactly as it defines them, only for a photo
                    whose owner G1 petiole lines exist. The app recognises such a photo when the uploaded file is
                    byte-identical to the original (sha256). Depth: Depth Anything V2 Small (organ_pipeline's backend).

Model-drawn petiole lines (Q4 b) are not used. torch / transformers are imported only inside organ_pipeline, only for
an owner-line photo. Failures never stop a scan: the value is None and the reason is kept.
"""

import hashlib
import json
import math
import os
import sys
import time

from .phone_analysis import homefarm_root

MODE_ENV = "FARM_ORGAN"
OFFSET_LABEL = "잎 쏠림"
OFFSET_NOTE = "화면 기준 · 촬영 각도에 따라 달라짐 · 제안 마스크"
OFFSET_METHOD = {"name": "leaf_offset_v1",
                 "base": "bottom centre of the plant's canopy box (inferred, not a seen plant base)",
                 "leaves": "the counted leaves' SAM masks after the overlap rule; masks touching the photo border left out",
                 "weights": "mask area", "angle": "atan2(dx, -dy) in degrees: 0 = straight up from the base, + = towards +x"}
LEAN_SOURCE = "owner"
PLANT_MATCH_IOU = 0.3
STATE: dict = {}
_INDEX: dict = {}           # sha256 of an owner-line original -> {"photo_id", "path"}
_ANALYZE = None             # tests put a fake organ_pipeline.analyze here


def mode() -> str:
    return "on" if os.environ.get(MODE_ENV, "off").strip().lower() == "on" else "off"


def reset() -> None:
    global _ANALYZE
    STATE.clear()
    STATE.update({"mode": mode(), "owner_photos_indexed": None, "pipeline_loaded": False, "reason": "",
                  "last_offset_seconds": None, "last_pipeline_seconds": None})
    _INDEX.clear()
    _ANALYZE = None


reset()


def offset_sha() -> str:
    return hashlib.sha256(json.dumps(OFFSET_METHOD, sort_keys=True).encode()).hexdigest()


def unresolved(reason_code: str, reason: str) -> dict:
    """A leaf_offset record with no value (C40 Phase 3 answer 다: say why, never fill in)."""
    return {"label": OFFSET_LABEL, "note": OFFSET_NOTE, "method": OFFSET_METHOD["name"], "params_sha256": offset_sha(),
            "line_source": "none", "mask_source": None, "status": "unresolved", "reason_code": reason_code,
            "reason": reason, "leaves": []}


def leaf_offset(masks: list, canopy_box) -> dict:
    """masks: [(n, bool mask or None, reason)] in photo pixels; canopy_box: [x1, y1, x2, y2] photo pixels or None."""
    import numpy as np
    t0 = time.time()
    out = {"label": OFFSET_LABEL, "note": OFFSET_NOTE, "method": OFFSET_METHOD["name"], "params_sha256": offset_sha(),
           "line_source": "none", "mask_source": "sam2.1_base_plus · 제안"}
    if not canopy_box:
        return {**out, "status": "unresolved", "reason_code": "no_canopy_box", "reason": "포기(캐노피) 상자 없음 — 기준점 없음",
                "leaves": []}
    x1, y1, x2, y2 = canopy_box
    bx, by, bw = (x1 + x2) / 2.0, float(y2), max(1.0, x2 - x1)
    rows, sx, sy, sa = [], 0.0, 0.0, 0
    for n, m, why in masks:
        if m is None or why:
            rows.append({"n": n, "used": False, "reason": why or "마스크 없음"})
            continue
        ys, xs = np.nonzero(m)
        if not len(xs):
            rows.append({"n": n, "used": False, "reason": "빈 마스크"})
            continue
        cx, cy, a = float(xs.mean()), float(ys.mean()), int(len(xs))
        dx, dy = cx - bx, cy - by
        rows.append({"n": n, "used": True, "centroid_xy": [round(cx, 1), round(cy, 1)], "area_px": a,
                     "leaf_offset_dx_px": round(dx, 1), "leaf_offset_dy_px": round(dy, 1),
                     "leaf_offset_angle_deg": round(math.degrees(math.atan2(dx, -dy)), 1),
                     "leaf_offset_x_over_box_width": round(dx / bw, 3)})
        sx, sy, sa = sx + cx * a, sy + cy * a, sa + a
    base = {"base_xy": [round(bx, 1), round(by, 1)], "base_status": "inferred", "canopy_box": [round(v) for v in canopy_box]}
    if not sa:
        return {**out, **base, "status": "unresolved", "reason_code": "no_usable_mask", "reason": "쓸 수 있는 잎 마스크 없음",
                "leaves": rows}
    cx, cy = sx / sa, sy / sa
    dx, dy = cx - bx, cy - by
    STATE["last_offset_seconds"] = round(time.time() - t0, 3)
    return {**out, **base, "status": "inferred", "reason_code": "", "reason": "", "leaves_used": sum(r["used"] for r in rows),
            "centroid_xy": [round(cx, 1), round(cy, 1)],
            "leaf_offset_angle_deg": round(math.degrees(math.atan2(dx, -dy)), 1),
            "leaf_offset_x_over_box_width": round(dx / bw, 3),
            "leaf_offset_dy_over_box_height": round(dy / max(1.0, y2 - y1), 3), "leaves": rows}


# ---------------------------------------------------------------- (a) organ_pipeline lean, owner-line photos only
def _repo():
    root = homefarm_root()
    if root not in sys.path:
        sys.path.append(root)
    return root


def _sha(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def owner_photo_index() -> dict:
    """{sha256 of the original file: {"photo_id", "path"}} for every photo with owner G1 petiole lines. Built once."""
    if STATE.get("owner_photos_indexed") is not None:
        return _INDEX
    _repo()
    import csv
    from phone_analysis import common, organs
    cfg = organs.load()
    ids = {a["photo_id"] for a in organs.read_answers(cfg).values() if a.get("status") == "labelled" and a.get("axial")}
    with open(common.REPO_ROOT / cfg["sources"]["manifest_csv"], encoding="utf-8-sig", newline="") as f:
        manifest = {r["file_id"]: r["path"] for r in csv.DictReader(f)}
    for pid in sorted(ids):
        path = manifest.get(pid)
        if path and os.path.isfile(path):
            _INDEX[_sha(path)] = {"photo_id": pid, "path": path}
    STATE["owner_photos_indexed"] = len(_INDEX)
    STATE["owner_photos_with_lines"] = len(ids)
    return _INDEX


def _iou(a, b) -> float:
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    inter = w * h
    return inter / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter)


def pipeline_lean(raw: bytes, canopy_box) -> dict:
    """-> {"pipeline_lean": record or None, "pipeline_lean_reason": str}. Runs organ_pipeline only for owner-line photos."""
    global _ANALYZE
    t0 = time.time()
    try:
        hit = owner_photo_index().get(hashlib.sha256(raw).hexdigest())
    except Exception as e:
        return {"pipeline_lean": None, "pipeline_lean_reason": f"소유자 선 목록을 읽을 수 없음 ({type(e).__name__}: {str(e)[:120]})"}
    if not hit:
        return {"pipeline_lean": None, "pipeline_lean_reason": "이 사진에 소유자 잎자루 선 없음 (모델 선은 쓰지 않음)"}
    try:
        if _ANALYZE is None:
            _ANALYZE = _load_pipeline()
        result = _ANALYZE(hit["path"], photo_id=hit["photo_id"])
        STATE["pipeline_loaded"] = True
    except Exception as e:                           # weights, depth model, memory …
        why = f"{type(e).__name__}: {str(e)[:160]}"
        STATE["reason"] = why
        return {"pipeline_lean": None, "pipeline_lean_reason": why}
    petioles = result.get("petioles") if isinstance(result.get("petioles"), list) else []
    plants = result.get("plants") or []
    match = None
    if canopy_box and plants:
        best = max(plants, key=lambda p: _iou(p["box_xyxy"], canopy_box))
        match = best if _iou(best["box_xyxy"], canopy_box) >= PLANT_MATCH_IOU else None
    seconds = round(time.time() - t0, 1)
    STATE["last_pipeline_seconds"] = seconds
    base = {"photo_id": hit["photo_id"], "line_source": LEAN_SOURCE, "tool": result.get("tool"),
            "params_sha256": _organs_sha(), "seconds": seconds,
            "note": "pipeline lean, image plane; angle_from_vertical_deg 0 = up, + = towards +x"}
    if match is None:
        return {"pipeline_lean": {**base, "status": "unresolved", "petioles": [],
                                  "reason": "앱의 포기와 맞는 파이프라인 포기 없음"},
                "pipeline_lean_reason": ""}
    own = [p for p in petioles if p.get("plant_id") == match["plant_id"]]
    rows = [{"organ_id": p["organ_id"], "organ": p.get("organ"), "status": p.get("status"),
             "provenance": p.get("provenance"), "lean": p.get("lean")} for p in own]
    return {"pipeline_lean": {**base, "status": "visible_evidence" if rows else "unresolved",
                              "pipeline_plant_id": match["plant_id"], "petioles": rows,
                              "reason": "" if rows else "이 포기에 소유자 잎자루 선 없음"},
            "pipeline_lean_reason": ""}


def _load_pipeline():
    """Import organ_pipeline and build its depth backend (Depth Anything V2 Small) first.

    The leaf-mask SAM puts its vendored `runtime` folder on sys.path and sam2 imports that folder's tqdm; transformers
    then fails to read tqdm/auto.py from it (OSError 22 on this PC; organ_pipeline notes the same load-order problem).
    So while the depth backend loads, the SAM folders are taken off sys.path and the cached tqdm modules are dropped,
    then sys.path is put back. sam2 keeps the tqdm objects it already holds.
    """
    t0 = time.time()
    _repo()
    from phone_analysis import common, organ_pipeline, organs
    from phone_analysis.providers import depth as backends
    sam = common.load(common.REPO_ROOT / "config" / "config.json")["providers"]["sam"]
    sam_dirs = {os.path.normcase(os.path.abspath(str(common.repo_path(sam[k])))) for k in ("repository", "runtime") if sam.get(k)}
    saved = list(sys.path)
    # shortcut: works around one PC's vendored SAM folders (Tomato 3D build/sam_trial_20260919/runtime ships its own
    # tqdm that transformers cannot read there). Limit: only tqdm is dropped; another shared package in that runtime
    # would fail the same way. Revisit when sam2 is installed into the venv (no vendored runtime on sys.path) — then
    # delete this block.
    sys.path[:] = [p for p in sys.path if os.path.normcase(os.path.abspath(p or ".")) not in sam_dirs]
    try:
        stale = [k for k, m in sys.modules.items() if (k == "tqdm" or k.startswith("tqdm."))
                 and any(os.path.normcase(str(getattr(m, "__file__", "") or "")).startswith(d) for d in sam_dirs)]
        for k in stale:
            del sys.modules[k]
        if "depth" not in organ_pipeline._CACHE:
            dc = organs.load()["depth"]
            organ_pipeline._CACHE["depth"] = backends.make(dc["model"], dc["threads"])
    finally:
        sys.path[:] = saved
    STATE["pipeline_load_seconds"] = round(time.time() - t0, 1)
    return organ_pipeline.analyze


def _organs_sha() -> str:
    """sha256 of the config/organs.json parts the pipeline lean depends on (attach incl. lean_positions, pipeline, depth)."""
    try:
        from phone_analysis import organs
        cfg = organs.load()
        keep = {k: cfg.get(k) for k in ("attach", "pipeline", "depth", "front_back_rule")}
        return hashlib.sha256(json.dumps(keep, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    except Exception:
        return ""
