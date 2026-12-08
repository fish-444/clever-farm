"""homefarm.C 의 등록된 v14 상자 탐지기를 이 앱의 탐지기로 붙인다 (FARM_ENGINE=phone_analysis).

탐지기와 단계 연결 코드는 homefarm.C/phone_analysis/measure/v14.py 로 옮겼다 (R1 WP1, 2026-12-08).
여기에는 이 앱만 쓰는 것(엔진 고르기, 데모로 내려가기, ENGINE_INFO)만 남는다.
"""

import os

import _c_path  # noqa: F401
from phone_analysis.measure import v14 as _v14
from phone_analysis.measure.v14 import *  # noqa: F401,F403
from phone_analysis.measure.v14 import (LocalV14Detector, SCORE_NOTE, StageJoinDetector,  # noqa: F401
                                        _iou, _stage_detector, stage_detector)

# 화면과 기록이 읽는 현재 엔진 정보. select() 가 채운다.
ENGINE_INFO: dict = {}


def homefarm_root() -> str:
    """homefarm.C 폴더. HOMEFARM_C_ROOT 가 없으면 이 앱 폴더에서 두 단계 위."""
    return _c_path.ROOT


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

    stage, status, why = stage_detector()
    join = StageJoinDetector(local, stage, why, status)
    ENGINE_INFO.update({"engine": "phone_analysis", "label": local.name, "models": local.model_info,
                        "note": f"cv_only · {SCORE_NOTE}", "stage": join})
    print(f"[엔진] {local.name} (cv_only · {SCORE_NOTE})")
    print("[단계] " + (f"로보플로우 7월 모델 ({stage.name})" if stage is not None
                      else f"연결 안 됨 — 단계 구분 없음 ({why})"))
    return enhance(local), enhance(join)
