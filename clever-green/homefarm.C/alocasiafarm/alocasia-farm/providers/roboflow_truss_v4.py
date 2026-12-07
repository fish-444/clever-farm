"""토마토 "보이는 꽃 화방 (꽃·봉오리)" — 소유자의 로보플로우 모델 tomato_top_nonboard v4.

runs/261125_truss_v4_api/CONTRACT.md §3 그대로: **사진 전체를 한 번** 보낸다(자르지 않는다).
API 가 880px 로 줄여서 보고, 상자는 보낸 사진의 픽셀 좌표로 돌아온다.

· 세는 것은 truss 클래스뿐이다. v4 의 다른 클래스(잎 등)는 응답에 그대로 두고 세지 않는다.
· v4 는 사진 약 10장으로 학습했고 아직 우리 손 라벨로 채점하지 않았다 → 화면 표기 "v4 (Roboflow, 미채점)".
· 문턱값 TRUSS_V4_CONFIDENCE 는 시연용이고 확정된 값이 아니다.
· 키는 ROBOFLOW_API_KEY(작업 공간 -ndul9) 에서만 읽고, 어디에도 적거나 찍지 않는다.
· 실패하면 예외를 던지지 않고 (None, 이유) 를 돌려준다 — 앱은 "연결 안 됨 — 직접 입력" 으로 간다.
"""

import base64
import os
from typing import List, Optional, Tuple

from . import clean_api_key

KEY_ENV = "ROBOFLOW_API_KEY"
ENDPOINT = os.environ.get("TRUSS_V4_ENDPOINT", "https://serverless.roboflow.com/tomato_top_nonboard/4")
MODEL_NAME = "tomato_top_nonboard"
MODEL_VERSION = "4"
LABEL = "v4 (Roboflow, 미채점)"
COUNT_LABEL = "보이는 꽃 화방 (꽃·봉오리)"
SCOPE_LABEL = "사진 전체 (포기 구분 없음)"
# 시연용 문턱값(미확정). 근거: 트레이 사진 90장에서 v4 가 낸 화방 375개의 신뢰도 중앙값이 0.20 이었다
# (runs/261125_truss_v4_api). 파일럿 손 라벨로 채점한 뒤에 다시 정한다.
CONFIDENCE = float(os.environ.get("TRUSS_V4_CONFIDENCE", "0.20"))
CONFIDENCE_NOTE = "시연용, 미확정"
# 응답은 사진당 300개에서 잘린다 — 낮게 요청해 두고 여기서 거른다.
REQUEST_CONFIDENCE_PERCENT = 5
TIMEOUT_S = float(os.environ.get("TRUSS_V4_TIMEOUT", "60"))

_REACH: dict = {}


def roboflow_reachable(force: bool = False) -> Tuple[bool, str]:
    """로보플로우 서버에 닿는지 **한 번만** 본다(키 없이). 10월에 프록시가 막은 적이 있다(CONNECT 403).

    막혀 있으면 다른 길을 찾지 않는다 — (False, 이유) 를 돌려주고 앱은 대체 표시로 간다.
    """
    if _REACH and not force:
        return _REACH["ok"], _REACH["why"]
    try:
        import requests
        requests.get("https://serverless.roboflow.com/", timeout=8)
        _REACH.update(ok=True, why="")
    except Exception as e:
        _REACH.update(ok=False, why=f"네트워크/프록시 ({type(e).__name__})")
        print(f"[로보플로우] 서버에 닿지 않습니다 — {type(e).__name__}. 단계·화방은 '연결 안 됨' 으로 표시합니다.")
    return _REACH["ok"], _REACH["why"]


class TrussV4Detector:
    name = f"roboflow · {MODEL_NAME}/{MODEL_VERSION}"

    def __init__(self, api_key: str = None):
        self.api_key = api_key if api_key is not None else clean_api_key(os.environ.get(KEY_ENV, ""))[0]
        self.last: dict = {}

    def available(self) -> Tuple[bool, str]:
        if not self.api_key:
            return False, f"키 없음 ({KEY_ENV})"
        return roboflow_reachable()

    def detect_bytes(self, raw: bytes) -> Tuple[Optional[List[dict]], str, Optional[dict]]:
        """사진 파일 그대로 → (화방 상자 목록 또는 None, 실패 이유, 응답 전체 또는 None).

        상자: {"cls": "truss", "conf", "x1","y1","x2","y2", "area", "model_name", "model_version"} — 사진 픽셀.
        """
        ok, why = self.available()
        if not ok:
            self.last = {"connected": False, "reason": why}
            return None, why, None
        try:
            import requests
            resp = requests.post(ENDPOINT, params={"api_key": self.api_key, "confidence": REQUEST_CONFIDENCE_PERCENT},
                                 data=base64.b64encode(raw),
                                 headers={"Content-Type": "application/x-www-form-urlencoded"}, timeout=TIMEOUT_S)
            if resp.status_code != 200:
                raise RuntimeError(f"HTTP {resp.status_code}: {resp.text[:120]}")
            data = resp.json()
        except Exception as e:
            why = f"{type(e).__name__}: {e}"[:160].replace(self.api_key, "<key>")
            self.last = {"connected": False, "reason": why}
            print(f"[화방] 연결 안 됨 — 직접 입력 ({why})")
            return None, why, None

        boxes = []
        for p in data.get("predictions", []):
            if str(p.get("class", "")).lower() != "truss":
                continue                                  # 다른 클래스는 응답에만 남는다
            conf = float(p.get("confidence", 0) or 0)
            if conf < CONFIDENCE:
                continue
            w, h, cx, cy = float(p["width"]), float(p["height"]), float(p["x"]), float(p["y"])
            boxes.append({"cls": "truss", "conf": conf, "x1": cx - w / 2, "y1": cy - h / 2,
                          "x2": cx + w / 2, "y2": cy + h / 2, "area": w * h,
                          "model_name": MODEL_NAME, "model_version": MODEL_VERSION})
        self.last = {"connected": True, "reason": "", "truss": len(boxes),
                     "returned": len(data.get("predictions", []))}
        return boxes, "", data
