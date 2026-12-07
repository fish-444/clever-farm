"""homefarm.C 의 등록된 v14 상자 탐지기를 이 앱의 탐지기로 붙인다 (FARM_ENGINE=phone_analysis).

    LocalV14Detector      canopy_detector_v14 + leaf_box_detector_v14 를 함께 돌려 한 목록으로 낸다
    StageJoinDetector     위 결과의 잎 상자에, 단계 탐지기(7월 로보플로우 모델)가 낸 단계를 붙인다

앱의 약속은 그대로다:  detect(image) -> (boxes_px, img_area_px), 좌표는 사진 픽셀.
상자마다 model_name / model_version 이 붙고, 잎 상자에는 stage_source 가 붙는다
(roboflow = 단계 탐지기가 답했고 그 상자와 겹침, none = 단계 구분 없음).

· 잎 수와 포기(canopy)는 **항상 로컬 v14 탐지기**가 낸다. 로보플로우는 단계 이름만 준다.
· 로보플로우가 안 되면(키 없음·네트워크·오류) 잎은 그대로 세고 단계만 비운다. 앱은 멈추지 않는다.
· 무거운 것(torch, ultralytics, phone_analysis)은 여기서만, 필요할 때만 불러온다.
· 키는 환경변수에서만 읽고, 어디에도 적지 않는다.
"""

import os
import sys
from typing import List, Tuple

from PIL import Image

from . import CONFIDENCE, clean_api_key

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

# 화면과 기록이 읽는 현재 엔진 정보. select() 가 채운다.
ENGINE_INFO: dict = {}


def homefarm_root() -> str:
    """homefarm.C 폴더. HOMEFARM_C_ROOT 가 없으면 이 앱 폴더에서 두 단계 위."""
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.environ.get("HOMEFARM_C_ROOT") or os.path.abspath(os.path.join(here, "..", ".."))


def _yolo_box():
    root = homefarm_root()
    if root not in sys.path:
        sys.path.append(root)
    from phone_analysis.providers.yolo_box import YoloBox
    return YoloBox


def _box_rules():
    root = homefarm_root()
    if root not in sys.path:
        sys.path.append(root)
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

    def __init__(self, local, stage=None, unavailable: str = ""):
        self.local = local
        self.stage = stage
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
            print(f"[단계] 연결 안 됨 — 단계 구분 없음 ({why})")
            return boxes, area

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


def _stage_detector():
    """(단계 탐지기 또는 None, 못 쓰는 이유)."""
    key, _ = clean_api_key(os.environ.get(STAGE_KEY_ENV, ""))
    if not key:
        return None, f"키 없음 ({STAGE_KEY_ENV})"
    from .roboflow_truss_v4 import roboflow_reachable
    ok, why = roboflow_reachable()
    if not ok:
        return None, why
    if STAGE_MODEL_ID:
        from .roboflow_model import ModelDetector
        return ModelDetector(key, STAGE_MODEL_ID), ""
    from .roboflow_workflow import WorkflowDetector
    return WorkflowDetector(key, STAGE_WORKSPACE, STAGE_WORKFLOW), ""


def select(enhance) -> tuple:
    """FARM_ENGINE=phone_analysis 일 때의 (모델1용, 모델2용).

    모델1 = 로컬 v14 (포기·잎 수), 모델2 = 같은 로컬 결과에 로보플로우 단계를 붙인 것.
    로컬 가중치를 못 쓰면 기존 데모 엔진으로 내려가고, 이름에 그렇게 적는다.
    """
    ENGINE_INFO.clear()
    try:
        local = LocalV14Detector()
    except Exception as e:
        print(f"[엔진] 로컬 v14 탐지기를 쓸 수 없습니다({e}) → 데모 (가짜 상자)")
        from .demo import DemoDetector
        demo = DemoDetector()
        demo.name = "데모 (가짜 상자)"
        ENGINE_INFO.update({"engine": "demo", "label": demo.name, "models": [],
                            "note": "로컬 가중치를 쓸 수 없어 가짜 상자를 냅니다", "stage": None})
        one = enhance(demo)
        return one, one

    stage, why = _stage_detector()
    join = StageJoinDetector(local, stage, why)
    ENGINE_INFO.update({"engine": "phone_analysis", "label": local.name, "models": local.model_info,
                        "note": f"cv_only · {SCORE_NOTE}", "stage": join})
    print(f"[엔진] {local.name} (cv_only · {SCORE_NOTE})")
    print("[단계] " + (f"로보플로우 7월 모델 ({stage.name})" if stage is not None
                      else f"연결 안 됨 — 단계 구분 없음 ({why})"))
    return enhance(local), enhance(join)
