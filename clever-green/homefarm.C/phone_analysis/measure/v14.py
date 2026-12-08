"""The registered v14 box detectors for one plant photo, and the leaf-stage provider (shared, R1 WP1, 2026-12-08).

Moved from alocasia-farm/providers/phone_analysis.py so the old app and the D analysis server run one copy.

    LocalV14Detector      canopy_detector_v14 + leaf_box_detector_v14, one box list
    StageJoinDetector     adds the stage name from the stage provider to the local leaf boxes
    stage_detector()      -> (provider or None, stage_status, reason)

Contract: detect(image) -> (boxes_px, img_area_px). Leaf count and canopy always come from the local v14
detectors; the stage provider only names stages. Any stage failure leaves the stage out and never stops the count.

LEAF_STAGE_PROVIDER = roboflow (default) | off. `local` is reserved and not implemented (treated as off).
stage_status: ok | no_key | network_error | off. Keys are read from env only and never written or logged.
"""

import os
from typing import List, Optional, Tuple

from PIL import Image

from .roboflow_common import CONFIDENCE, clean_api_key, roboflow_reachable

CANOPY_MODEL = os.environ.get("FARM_CANOPY_MODEL", "canopy_detector_v14")
LEAF_MODEL = os.environ.get("FARM_LEAF_MODEL", "leaf_box_detector_v14")
# 단계 탐지기(7월 앱이 쓰던 로보플로우 워크플로)와 그 키
STAGE_KEY_ENV = "ROBOFLOW_API_KEY_ALOCASIA"
STAGE_WORKSPACE = os.environ.get("ROBOFLOW_WORKSPACE", "s-workspace-br86f")
STAGE_WORKFLOW = os.environ.get("ROBOFLOW_WORKFLOW_ID", "find-old-leaf-and-others")
STAGE_MODEL_ID = os.environ.get("ROBOFLOW_STAGE_MODEL_ID", "")      # 워크플로 대신 모델 엔드포인트를 쓸 때만
# 로컬 잎 상자와 단계 탐지기 상자가 이만큼 겹치면 같은 잎으로 본다. 출처 없는 값(시연용, 미확정).
STAGE_JOIN_IOU = float(os.environ.get("FARM_STAGE_JOIN_IOU", "0.3"))
# C45 (2026-12-04): drop the weaker of two leaf boxes on one leaf. Default OFF: on top of main.dedupe_leaves it
# changed the 175-image leaf count error only 510 -> 502 (24 images better, 17 worse; runs/261204_leaf_overlap_depth/
# dup_rule_vs_app.json). FARM_LEAF_DUP_RULE=on turns it on.
DUP_RULE_ON = os.environ.get("FARM_LEAF_DUP_RULE", "off").strip().lower() == "on"
NOT_A_LEAF = {"object", "pot", "canopy", "background", "ruler", "marker", "tag", "weed", "grass"}
SCORE_NOTE = "같은 기기·같은 장소 사진을 무작위로 나눈 점수"

def _yolo_box():
    from phone_analysis.providers.yolo_box import YoloBox
    return YoloBox


def _box_rules():
    from phone_analysis import box_rules
    return box_rules


def _iou(a: dict, b: dict) -> float:
    w = min(a["x2"], b["x2"]) - max(a["x1"], b["x1"])
    h = min(a["y2"], b["y2"]) - max(a["y1"], b["y1"])
    if w <= 0 or h <= 0:
        return 0.0
    inter = w * h
    union = (a["x2"] - a["x1"]) * (a["y2"] - a["y1"]) + (b["x2"] - b["x1"]) * (b["y2"] - b["y1"]) - inter
    return inter / union if union > 0 else 0.0


class LocalV14Detector:
    """등록된 canopy·leaf 상자 탐지기 둘을 함께 돌린다. 등록·sha256 확인은 만들 때 한다."""

    def __init__(self, models=None):
        if models is None:
            YoloBox = _yolo_box()
            models = [YoloBox(CANOPY_MODEL, CONFIDENCE / 100.0), YoloBox(LEAF_MODEL, CONFIDENCE / 100.0)]
        self.models = models
        self.model_info = [{"model_name": m.name, "model_version": m.version,
                            "status": m.info.get("status"), "classes": m.info.get("classes")} for m in models]
        self.name = "phone_analysis · " + " + ".join(f"{m.name} {m.version}" for m in models)
        self._last = (None, None)            # (사진 객체, 결과) — 같은 사진을 두 번 추론하지 않는다
        self.last_dropped = []               # 마지막 사진에서 중복 규칙으로 뺀 잎 상자 (C45)

    def detect(self, image: Image.Image) -> Tuple[List[dict], float]:
        if self._last[0] is not image:
            boxes, self.last_dropped = [], []
            for m in self.models:
                found = m.detect(image)["boxes"]
                if m.name == LEAF_MODEL and DUP_RULE_ON:
                    # C45: one leaf as two boxes (IoU 0.5–0.7, the weaker < 0.4) -> keep the stronger one
                    found, dropped = _box_rules().drop_weak_duplicates(found)
                    self.last_dropped += dropped
                boxes += found
            self._last = (image, boxes)
        # 부르는 쪽이 상자를 고쳐도 보관본이 안 바뀌게 복사해서 준다
        return [dict(b, stage_source="none") for b in self._last[1]], float(image.width * image.height)


class StageJoinDetector:
    """로컬 탐지기의 잎 상자에 단계 탐지기의 단계 이름을 붙인다. 잎 수는 로컬 것 그대로다."""

    def __init__(self, local, stage=None, unavailable: str = "", status: str = ""):
        self.local = local
        self.stage = stage
        self.status = status or ("ok" if stage is not None else "off")    # updated after each photo
        self.name = local.name + (" | 단계: " + stage.name if stage is not None else " | 단계 구분 없음")
        self.last = {"stage_source": "none", "connected": False,
                     "reason": unavailable or ("" if stage is not None else "단계 탐지기 없음")}
        self._key = getattr(stage, "api_key", "") or ""

    def detect(self, image: Image.Image) -> Tuple[List[dict], float]:
        boxes, area = self.local.detect(image)
        if self.stage is None:
            return boxes, area
        try:
            stage_boxes, stage_area = self.stage.detect(image)
        except Exception as e:                       # 키·네트워크·서버 오류 — 잎은 그대로 센다
            why = str(getattr(e, "detail", "") or e)[:160]
            if self._key:
                why = why.replace(self._key, "<key>")
            self.last = {"stage_source": "none", "connected": False, "reason": why}
            self.status = "network_error"
            print(f"[단계] 연결 안 됨 — 단계 구분 없음 ({why})")
            return boxes, area

        self.status = "ok"
        # 단계 탐지기의 좌표계가 사진과 다를 수 있다(워크플로 리사이즈) — 사진 픽셀로 맞춘다
        scale = (area / stage_area) ** 0.5 if stage_area else 1.0
        staged = [{**s, "x1": s["x1"] * scale, "y1": s["y1"] * scale, "x2": s["x2"] * scale, "y2": s["y2"] * scale}
                  for s in stage_boxes if str(s.get("cls", "")).lower() not in NOT_A_LEAF]
        leaves = [b for b in boxes if str(b["cls"]).lower() not in NOT_A_LEAF]
        matched = 0
        used = set()
        # 겹침이 큰 짝부터 하나씩 — 단계 상자 하나는 잎 하나에만 쓴다
        pairs = sorted(((_iou(b, s), i, j) for i, b in enumerate(leaves) for j, s in enumerate(staged)), reverse=True)
        taken = set()
        for iou, i, j in pairs:
            if iou < STAGE_JOIN_IOU:
                break
            if i in taken or j in used:
                continue
            taken.add(i); used.add(j)
            leaves[i]["cls"] = staged[j]["cls"]
            leaves[i]["stage_source"] = "roboflow"
            leaves[i]["stage_iou"] = round(iou, 3)
            matched += 1
        self.last = {"stage_source": "roboflow" if matched else "none", "connected": True,
                     "matched": matched, "local_leaves": len(leaves), "stage_leaves": len(staged),
                     "join_iou": STAGE_JOIN_IOU, "reason": "" if matched else "겹치는 단계 상자 없음"}
        return boxes, area


PROVIDER_ENV = "LEAF_STAGE_PROVIDER"
PROVIDERS = ("roboflow", "off")            # "local" is reserved, not implemented


def stage_provider() -> str:
    """roboflow (default) or off. Any other value, "local" included, is off."""
    value = os.environ.get(PROVIDER_ENV, "roboflow").strip().lower() or "roboflow"
    return value if value in PROVIDERS else "off"


def stage_detector() -> Tuple[Optional[object], str, str]:
    """(stage provider or None, stage_status, reason). stage_status: ok | no_key | network_error | off."""
    if stage_provider() == "off":
        return None, "off", f"{PROVIDER_ENV}={os.environ.get(PROVIDER_ENV, '').strip() or 'off'}"
    key, _ = clean_api_key(os.environ.get(STAGE_KEY_ENV, ""))
    if not key:
        return None, "no_key", f"키 없음 ({STAGE_KEY_ENV})"
    ok, why = roboflow_reachable()
    if not ok:
        return None, "network_error", why
    if STAGE_MODEL_ID:
        from .roboflow_model import ModelDetector
        return ModelDetector(key, STAGE_MODEL_ID), "ok", ""
    from .roboflow_workflow import WorkflowDetector
    return WorkflowDetector(key, STAGE_WORKSPACE, STAGE_WORKFLOW), "ok", ""


def _stage_detector():
    """(stage provider or None, reason): the old app's call."""
    det, _, why = stage_detector()
    return det, why
