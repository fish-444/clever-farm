"""탐지 제공자(provider) — 잎을 찾아 주는 쪽을 갈아 끼울 수 있게 분리한 층.

앱의 나머지 코드는 "누가 탐지하는지" 몰라도 되고, 아래 한 가지만 알면 된다:

    detector.detect(image) -> (boxes_px, img_area_px)

`boxes_px` 는 **이미지 픽셀 좌표**의 박스 목록:
    {"cls": 클래스명, "conf": 0~1, "x1","y1","x2","y2": px, "area": px²}

로보플로우를 걷어내고 로컬 모델(HuggingFace·SAM 등)로 바꿀 때도
이 파일에 제공자 하나를 더 붙이면 되고, 위쪽 코드는 건드릴 필요가 없다.

색채 기반 후처리는 detector 자체를 바꾸지 않고 wrapper 로 감싼다. 따라서
Roboflow/로컬 YOLO 어느 쪽을 쓰든 동일하게 RGB·HSV·Lab 기반 잎 단계 보정이
붙는다. **탐지 클래스(cls)는 안 바꾼다** — 색 기반 단계 판정은
stage_advice 로만 남고, 모델과 엇갈리면 stage_disagrees 가 붙는다.
"""

import os

import _c_path  # noqa: F401  (puts homefarm.C on sys.path for phone_analysis.measure)
from typing import List, Protocol, Tuple

from PIL import Image

from phone_analysis.measure.roboflow_common import CONFIDENCE, clean_api_key  # noqa: F401  (moved R1 WP1)


class Detector(Protocol):
    """탐지 제공자가 지켜야 할 최소 약속."""

    name: str

    def detect(self, image: Image.Image) -> Tuple[List[dict], float]:
        """이미지 → (픽셀 좌표 박스 목록, 이미지 면적 px²)"""
        ...


from phone_analysis.measure.colour_post import postprocess_enabled as _postprocess_enabled  # noqa: E402  (R1 WP1)


def _enhance(detector: Detector) -> Detector:
    if not _postprocess_enabled():
        return detector
    try:
        from phone_analysis.measure.colour_post import EnhancedDetector
        return EnhancedDetector(detector)
    except Exception as e:
        # 후처리 모듈이 깨져도 기존 탐지가 멈추면 안 된다. detector 는 그대로 살린다.
        print(f"[색채 후처리 경고] 초기화 실패({e}) → 기존 탐지만 사용")
        return detector


def select() -> Tuple[Detector, Detector]:
    """환경변수를 보고 제공자를 고른다. → (모델1용, 모델2용)

    둘이 같은 객체면 위쪽 코드가 추론을 한 번만 돌려 크레딧을 아낀다.
    우선순위: 로보플로우 워크플로 → 로보플로우 모델 → 로컬 .pt → 데모

    마지막 단계에서 EnhancedDetector 로 감싸 RGB/HSV/Lab 기반 후처리를 붙인다.
    같은 detector 는 wrapper 도 하나만 만들어 호출 횟수가 늘지 않게 한다.
    """
    # homefarm.C: 등록된 로컬 v14 탐지기. 이 설정이 없으면 아래 기존 순서 그대로다.
    if os.environ.get("FARM_ENGINE", "").strip() == "phone_analysis":
        from . import phone_analysis
        return phone_analysis.select(_enhance)

    api_key, key_warnings = clean_api_key(os.environ.get("ROBOFLOW_API_KEY", ""))
    for w in key_warnings:
        print(f"[키 경고] {w}")
    workspace = os.environ.get("ROBOFLOW_WORKSPACE", "")
    workflow_id = os.environ.get("ROBOFLOW_WORKFLOW_ID", "")
    workflow_url = os.environ.get("ROBOFLOW_WORKFLOW_URL", "")
    model_path = os.environ.get("MODEL_PATH", "yolov8n.pt")

    # 앱이 실제로 어떤 키를 들고 있는지 앞 4자리만 찍는다. 키를 고쳤는데도 401 이
    # 계속 날 때, 파일을 고쳤지만 앱이 못 읽고 있는 건지(예: 예제 파일을 고쳤거나
    # 서버를 안 껐다 켬) 아니면 키 자체가 틀린 건지 이 한 줄로 갈린다.
    # 로보플로우 대시보드도 키를 같은 방식(앞 4자리)으로 표시한다.
    if api_key:
        print(f"[키] {api_key[:4]}… ({len(api_key)}자)  ← 로보플로우 대시보드의 "
              f"키 앞자리와 같은지 확인하세요")
    else:
        print("[키] 없음 — farm_env 파일의 ROBOFLOW_API_KEY 가 비어 있습니다. "
              "= 뒤에 Private API Key 를 넣고 서버를 껐다 켜세요.")

    if api_key and (workflow_url or (workspace and workflow_id)):
        from .roboflow_workflow import WorkflowDetector
        base = WorkflowDetector(api_key, workspace, workflow_id, workflow_url)
        one = _enhance(base)
        return one, one                      # 워크플로는 한 번에 다 내주므로 재사용

    if api_key:
        from .roboflow_model import ModelDetector
        default_id = os.environ.get("ROBOFLOW_MODEL_ID", "find-leaf-and-object/1")
        top_id = os.environ.get("ROBOFLOW_MODEL_TOP", default_id)
        stage_id = os.environ.get("ROBOFLOW_MODEL_STAGE", default_id)
        top_base = ModelDetector(api_key, top_id)
        if stage_id == top_id:
            one = _enhance(top_base)
            return one, one
        return _enhance(top_base), _enhance(ModelDetector(api_key, stage_id))

    if os.path.exists(model_path) or os.environ.get("USE_LOCAL"):
        from .local_yolo import LocalYoloDetector
        try:
            base = LocalYoloDetector(model_path)
            one = _enhance(base)
            return one, one
        except Exception as e:
            print(f"[경고] 로컬 모델 로딩 실패({e}) → 데모 모드")

    from .demo import DemoDetector
    base = DemoDetector()
    one = _enhance(base)
    return one, one
