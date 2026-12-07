"""최종 산출 구조 — 개체(캐노피) 밑에 잎이 달린 형태, 그리고 자리·시계열 연결.

## 무엇이 나오나

```
{
  "image": "...", "image_w":…, "image_h":…, "at": "2026-09-06 13:20:11",
  "canopies": [ {canopy_id, position_id, bbox, bbox_norm, confidence,
                 mask_path, color_features, spatial, assigned_leaf_ids,
                 leaf_count, leaf_stages:{shoot,mature,old}} ],
  "leaves":   [ {leaf_id, bbox, confidence, stage, mask_path, color_features,
                 assigned_canopy_id, association_score, ambiguous} ],
  "duplicates": [ 겹친 쌍마다 점수와 근거 — 지우지 않고 표시만 한다 ],
  "unassigned_leaf_ids": [...]
}
```

## 왜 중복을 지우지 않고 표시만 하나

지우는 건 되돌릴 수 없고, 이 저장소는 이미 그 실패를 겪었다(캐노피를 겹침으로
정리했다가 화분 9개가 5개로 줄었다). 그래서 이 모듈은 **판단 근거를 붙여 놓기만**
하고, 실제로 지울지는 부르는 쪽이 문턱을 골라서 정한다. 라벨 자료가 쌓이면
`similarity.evaluate()` 로 그 문턱을 고르면 된다.

## 자리(position_id)와 시계열

앱은 이미 A1~E10 자리를 갖고 있고 개체마다 `pos` 가 붙는다. 여기서는 그 자리를
`position_id` 로 그대로 받아 적기만 한다 — 자리를 새로 추정하지 않는다. 같은
자리를 다시 찍으면 `append_timeseries()` 가 한 줄을 덧붙여, 날짜별 캐노피 넓이·
엽색·잎 수 변화를 그대로 따라갈 수 있다.
"""

from __future__ import annotations

import csv
import json
import os
import time
from typing import Dict, List, Optional, Sequence

import numpy as np
from PIL import Image

from . import boxes as boxes_mod
from . import features as feat_mod
from . import segment as segment_mod
from . import similarity as sim_mod
from .associate import associate, group_by_canopy
from .pipeline import save_artifacts

CANOPY_CLASSES = {"canopy"}
# 잎으로도 캐노피로도 안 세는 클래스. main.py 의 NON_LEAF 에서 canopy 만 뺀 것.
NON_PLANT = {"object", "pot", "background", "ruler", "marker", "tag"}


def _kind(cls: str) -> str:
    c = (cls or "").lower().strip()
    if c in CANOPY_CLASSES or "canopy" in c:
        return "canopy"
    if c in NON_PLANT:
        return "other"
    return "leaf"


# --------------------------------------------------------------------------- 객체 하나
def build_object(arr: np.ndarray, box: Dict, obj_id: str, *,
                 out_dir: Optional[str] = None, backend: str = "auto",
                 pad: float = 0.08, edge_erode: int = 1,
                 bins: int = 32, drop_specular: bool = True,
                 white_ref: Optional[Sequence[float]] = None,
                 keep_mask: bool = True) -> Optional[Dict]:
    """박스 하나 → 크롭·마스크·색특징·공간특징이 다 붙은 딕셔너리.

    `_mask` 와 `_crop_origin` 은 밑줄로 시작한다 — JSON 에 안 나가고 계산에만
    쓰는 값이라는 표시다(`strip_private()` 가 걷어낸다). 잎 픽셀이 캐노피 안에
    몇 % 들었는지 재려면 마스크가 이미지 좌표로 필요해서 원점을 같이 들고 다닌다.
    """
    H, W = arr.shape[:2]
    p = boxes_mod.pad_and_clip(box, W, H, pad=pad)
    if p is None:
        return None
    crop = arr[p["cy1"]:p["cy2"], p["cx1"]:p["cx2"]]
    # 캐노피와 잎은 다듬기 규칙이 다르다 — segment.CLEAN_PRESETS 참고
    mask, used = segment_mod.segment(crop, backend=backend, kind=_kind(box.get("cls", "leaf")))

    m_color = segment_mod.erode(mask, edge_erode) if edge_erode else mask
    if not m_color.any():
        m_color = mask

    obj: Dict = {
        "id": obj_id,
        "cls": box.get("cls", "leaf"),
        "kind": _kind(box.get("cls", "leaf")),
        "stage": boxes_mod.stage_of(box.get("cls", "leaf")),
        "confidence": round(float(box.get("conf", 0) or 0), 4),
        "backend": used,
    }
    obj.update(feat_mod.spatial_features(box, W, H))
    obj.update(feat_mod.mask_features(m_color, float(p["crop_w"] * p["crop_h"])))
    obj["color_features"] = feat_mod.color_features(
        crop, m_color, bins=bins, drop_specular=drop_specular, white_ref=white_ref)
    # 비교 함수들이 평평한 키를 기대하므로 색 특징을 위로도 올려 둔다.
    # 히스토그램은 키가 겹칠 일이 없어 그대로 쓴다.
    obj.update({k: v for k, v in obj["color_features"].items()})

    if keep_mask:
        obj["_mask"] = m_color
        obj["_crop_origin"] = (p["cx1"], p["cy1"])
    obj["crop_box"] = [p["cx1"], p["cy1"], p["cx2"], p["cy2"]]

    if out_dir:
        paths = save_artifacts(out_dir, obj_id, crop, mask)
        obj.update({f"path_{k}": v for k, v in paths.items()})
    return obj


def strip_private(obj: Dict) -> Dict:
    """JSON 으로 나갈 수 없는(또는 나가면 안 되는) 값을 뺀다."""
    return {k: v for k, v in obj.items() if not k.startswith("_")}


# --------------------------------------------------------------------------- 사진 한 장
def analyze_image(image_path: str, box_list: List[Dict], *,
                  out_dir: Optional[str] = None,
                  positions: Optional[Dict[int, str]] = None,
                  dup_min_iou: float = 0.15,
                  **kw) -> Dict:
    """사진 한 장 → 캐노피·잎·배정·중복후보가 든 결과 하나.

    positions 는 {캐노피 index: "A5"} 형태다. 앱이 이미 정한 자리를 받아 적기만
    한다 — 여기서 자리를 추정하지 않는다.
    """
    img = Image.open(image_path).convert("RGB")
    arr = np.array(img)
    H, W = arr.shape[:2]
    stem = os.path.splitext(os.path.basename(image_path))[0]
    safe_stem = boxes_mod.safe_name(stem)

    canopies: List[Dict] = []
    leaves: List[Dict] = []
    for i, b in enumerate(box_list):
        kind = _kind(b.get("cls", "leaf"))
        if kind == "other":
            continue
        n = len(canopies) if kind == "canopy" else len(leaves)
        oid = f"{safe_stem}__{'c' if kind == 'canopy' else 'l'}{n:03d}"
        o = build_object(arr, b, oid, out_dir=out_dir, **kw)
        if o is None:
            continue
        o["src_index"] = i
        (canopies if kind == "canopy" else leaves).append(o)

    # --- 잎 → 캐노피 ---
    assigns = associate(leaves, canopies)
    for lf, a in zip(leaves, assigns):
        ci = a["canopy_index"]
        lf["assigned_canopy_id"] = canopies[ci]["id"] if ci is not None else None
        lf["association_score"] = a["score"]
        lf["association_ambiguous"] = a["ambiguous"]
        lf["association_why"] = a["why"]
        lf["association_runner_up"] = (canopies[a["runner_up"]]["id"]
                                       if a["runner_up"] is not None else None)
        lf["association_margin"] = a["margin"]

    by_canopy = group_by_canopy(assigns, len(canopies))
    for ci, c in enumerate(canopies):
        ids = [leaves[li]["id"] for li in by_canopy.get(ci, [])]
        c["assigned_leaf_ids"] = ids
        c["leaf_count"] = len(ids)
        stages = {"shoot": 0, "mature": 0, "old": 0}
        for li in by_canopy.get(ci, []):
            s = leaves[li].get("stage", "mature")
            if s in stages:
                stages[s] += 1
        c["leaf_stages"] = stages
        c["position_id"] = (positions or {}).get(ci)

    # --- 중복 후보 (지우지 않고 표시만) ---
    dups: List[Dict] = []
    for group in (canopies, leaves):
        dups.extend(sim_mod.pairwise_table(group, min_iou=dup_min_iou))

    return {
        "image": image_path, "image_w": W, "image_h": H,
        "at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "canopies": canopies, "leaves": leaves,
        "assignments": assigns, "duplicates": dups,
        "unassigned_leaf_ids": [leaves[li]["id"] for li in by_canopy.get(-1, [])],
    }


# --------------------------------------------------------------------------- 자리
def attach_positions(result: Dict, mapping: Dict[str, str]) -> Dict:
    """{canopy_id: "A5"} 를 결과에 적어 넣는다. 잎에도 같은 자리를 물려준다."""
    by_id = {c["id"]: c for c in result["canopies"]}
    for cid, pos in mapping.items():
        if cid in by_id:
            by_id[cid]["position_id"] = pos
    for lf in result["leaves"]:
        cid = lf.get("assigned_canopy_id")
        lf["position_id"] = by_id[cid].get("position_id") if cid in by_id else None
    return result


# --------------------------------------------------------------------------- 저장
_COLOR_FOR_CSV = ("r_mean", "g_mean", "b_mean", "r_median", "g_median", "b_median",
                  "r_std", "g_std", "b_std", "r_over_g", "g_over_r", "g_over_b",
                  "exg_mean", "exg_norm_mean",
                  "hsv_h_circmean", "hsv_s_mean", "hsv_v_mean",
                  "hsv_h_median", "hsv_s_median", "hsv_v_median",
                  "lab_L_mean", "lab_a_mean", "lab_b_mean",
                  "lab_L_median", "lab_a_median", "lab_b_median",
                  "lab_cab_mean", "n_pixels", "mask_coverage")


def to_json(result: Dict, path: str) -> None:
    """마스크 배열만 빼고 통째로 JSON. 마스크는 PNG 로 따로 저장돼 있다."""
    out = dict(result)
    out["canopies"] = [strip_private(c) for c in result["canopies"]]
    out["leaves"] = [strip_private(l) for l in result["leaves"]]
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1, default=_json_safe)


def _json_safe(o):
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return float(o)
    if isinstance(o, np.ndarray):
        return o.tolist()
    if isinstance(o, (np.bool_,)):
        return bool(o)
    return str(o)


def to_csv(results: Sequence[Dict], path: str) -> None:
    """객체 한 줄씩. 캐노피와 잎을 한 표에 담고 kind 로 가른다.

    히스토그램은 안 넣는다 — 칸이 수백 개가 되어 표를 못 읽는다. 필요하면
    JSON 에서 꺼내 쓴다.
    """
    cols = (["image", "at", "kind", "id", "cls", "stage", "confidence",
             "position_id", "backend",
             "bbox_x1", "bbox_y1", "bbox_x2", "bbox_y2",
             "bbox_x1n", "bbox_y1n", "bbox_x2n", "bbox_y2n",
             "bbox_w", "bbox_h", "bbox_area", "bbox_area_norm",
             "center_x", "center_y", "center_x_norm", "center_y_norm",
             "aspect", "mask_area_px", "mask_fill", "mask_solidity",
             "assigned_canopy_id", "association_score", "association_ambiguous",
             "leaf_count", "leaf_shoot", "leaf_mature", "leaf_old",
             "max_iou", "nearest_dist"]
            + list(_COLOR_FOR_CSV))

    rows = []
    for res in results:
        allobj = res["canopies"] + res["leaves"]
        boxes_only = [{"x1": o["bbox"][0], "y1": o["bbox"][1],
                       "x2": o["bbox"][2], "y2": o["bbox"][3]} for o in allobj]
        for k, o in enumerate(allobj):
            nb = feat_mod.neighbor_features(boxes_only[k], boxes_only,
                                            res["image_w"], res["image_h"])
            st = o.get("leaf_stages") or {}
            r = {
                "image": res["image"], "at": res["at"], "kind": o["kind"],
                "id": o["id"], "cls": o["cls"], "stage": o.get("stage"),
                "confidence": o["confidence"], "position_id": o.get("position_id"),
                "backend": o.get("backend"),
                "bbox_x1": o["bbox"][0], "bbox_y1": o["bbox"][1],
                "bbox_x2": o["bbox"][2], "bbox_y2": o["bbox"][3],
                "bbox_x1n": o["bbox_norm"][0], "bbox_y1n": o["bbox_norm"][1],
                "bbox_x2n": o["bbox_norm"][2], "bbox_y2n": o["bbox_norm"][3],
                "bbox_w": o["bbox_w"], "bbox_h": o["bbox_h"],
                "bbox_area": o["bbox_area"], "bbox_area_norm": o["bbox_area_norm"],
                "center_x": o["center_x"], "center_y": o["center_y"],
                "center_x_norm": o["center_x_norm"], "center_y_norm": o["center_y_norm"],
                "aspect": o["aspect"], "mask_area_px": o.get("mask_area_px"),
                "mask_fill": o.get("mask_fill"), "mask_solidity": o.get("mask_solidity"),
                "assigned_canopy_id": o.get("assigned_canopy_id"),
                "association_score": o.get("association_score"),
                "association_ambiguous": o.get("association_ambiguous"),
                "leaf_count": o.get("leaf_count"),
                "leaf_shoot": st.get("shoot"), "leaf_mature": st.get("mature"),
                "leaf_old": st.get("old"),
                "max_iou": nb["max_iou"], "nearest_dist": nb["nearest_dist"],
            }
            for c in _COLOR_FOR_CSV:
                v = o.get(c)
                r[c] = round(v, 4) if isinstance(v, float) and np.isfinite(v) else v
            rows.append(r)

    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)


def duplicates_csv(results: Sequence[Dict], path: str) -> None:
    """중복 후보 쌍. 사람이 라벨을 달아 similarity.evaluate() 에 넣으라고 낸다."""
    rows = []
    for res in results:
        for d in res["duplicates"]:
            rows.append({"image": res["image"], **d, "label": ""})
    if not rows:
        return
    cols: List[str] = []
    for r in rows:
        for k in r:
            if k not in cols:
                cols.append(k)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)


# --------------------------------------------------------------------------- 시계열
TIMESERIES_COLS = ["position_id", "date", "at", "image", "canopy_id",
                   "canopy_area_px", "canopy_area_norm", "leaf_count",
                   "leaf_shoot", "leaf_mature", "leaf_old",
                   "r_mean", "g_mean", "b_mean", "exg_norm_mean",
                   "hsv_h_circmean", "hsv_s_mean", "hsv_v_mean",
                   "lab_L_mean", "lab_a_mean", "lab_b_mean", "n_pixels"]


def timeseries_rows(result: Dict) -> List[Dict]:
    """자리가 붙은 캐노피마다 시계열 한 줄."""
    rows = []
    for c in result["canopies"]:
        if not c.get("position_id"):
            continue
        st = c.get("leaf_stages") or {}
        row = {"position_id": c["position_id"],
               "date": result["at"][:10], "at": result["at"],
               "image": result["image"], "canopy_id": c["id"],
               "canopy_area_px": c.get("mask_area_px"),
               "canopy_area_norm": c.get("bbox_area_norm"),
               "leaf_count": c.get("leaf_count"),
               "leaf_shoot": st.get("shoot"), "leaf_mature": st.get("mature"),
               "leaf_old": st.get("old")}
        for k in ("r_mean", "g_mean", "b_mean", "exg_norm_mean",
                  "hsv_h_circmean", "hsv_s_mean", "hsv_v_mean",
                  "lab_L_mean", "lab_a_mean", "lab_b_mean", "n_pixels"):
            v = c.get(k)
            row[k] = round(v, 4) if isinstance(v, float) and np.isfinite(v) else v
        rows.append(row)
    return rows


def append_timeseries(path: str, rows: Sequence[Dict]) -> int:
    """시계열 CSV 에 덧붙인다. 같은 (자리, 날짜)는 마지막 것으로 갈아 끼운다.

    하루에 여러 번 찍었다고 줄이 여러 개가 되면 추이를 못 읽는다 —
    main.py 의 `_record_growth` 가 하루 한 줄만 남기는 것과 같은 이유다.
    """
    if not rows:
        return 0
    old: List[Dict] = []
    if os.path.exists(path):
        with open(path, encoding="utf-8-sig", newline="") as f:
            old = list(csv.DictReader(f))
    key = {(r["position_id"], r["date"]) for r in rows}
    merged = [r for r in old if (r.get("position_id"), r.get("date")) not in key]
    merged.extend({k: r.get(k, "") for k in TIMESERIES_COLS} for r in rows)
    merged.sort(key=lambda r: (str(r.get("position_id")), str(r.get("date"))))
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=TIMESERIES_COLS, extrasaction="ignore")
        w.writeheader()
        for r in merged:
            w.writerow(r)
    return len(rows)
