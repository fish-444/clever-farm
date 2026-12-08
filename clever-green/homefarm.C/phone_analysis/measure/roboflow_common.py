"""Roboflow helpers shared by the stage provider (moved from alocasia-farm/providers, R1 WP1, 2026-12-08)."""

import base64
import io
import os
from typing import List, Tuple

from PIL import Image


def jpeg_b64(image: Image.Image) -> str:
    buf = io.BytesIO(); image.save(buf, format="JPEG")
    return base64.b64encode(buf.getvalue()).decode()


def boxes_from_predictions(preds: List[dict]) -> List[dict]:
    """로보플로우 predictions(중심 x,y + width,height) → 내부 박스(모서리 좌표).

    좌표 단위는 모두 **이미지 픽셀**이다.
    """
    boxes = []
    for p in preds:
        try:
            w_px, h_px = float(p["width"]), float(p["height"])
            cx_px, cy_px = float(p["x"]), float(p["y"])
        except (KeyError, TypeError, ValueError):
            continue
        boxes.append({"cls": p.get("class") or p.get("class_name") or "leaf",
                      "conf": float(p.get("confidence", 0) or 0),
                      "x1": cx_px - w_px / 2, "y1": cy_px - h_px / 2,
                      "x2": cx_px + w_px / 2, "y2": cy_px + h_px / 2,
                      "area": w_px * h_px})
    return boxes


CONFIDENCE = float(os.environ.get("CONFIDENCE", "25"))        # 0~100


def clean_api_key(raw: str) -> Tuple[str, List[str]]:
    """환경변수로 들어온 키를 다듬고, 사람이 읽을 경고를 함께 돌려준다.

    윈도우 배치 파일에서 키를 넣다가 걸리는 함정이 늘 같다. 파워셸 습관대로
    `set ROBOFLOW_API_KEY="abcd..."` 라고 쓰면 **따옴표까지 키 값이 된다**.
    복사·붙여넣기하면 줄 끝 공백도 자주 딸려온다. 둘 다 401 로만 돌아와서
    키가 죽은 줄 알고 새로 발급받게 되는데, 실제로는 글자 두 개 문제다.
    그래서 조용히 걷어내고, 대신 무엇을 걷어냈는지 알려 준다.
    """
    warnings: List[str] = []
    key = (raw or "").strip()
    if key != (raw or ""):
        warnings.append("키 앞뒤의 공백을 떼고 씁니다. farm_env.bat 에서도 지워 주세요.")
    for q in ('"', "'"):
        if len(key) >= 2 and key.startswith(q) and key.endswith(q):
            key = key[1:-1].strip()
            warnings.append(f"키를 감싼 {q} 를 떼고 씁니다 — 배치 파일에서는 "
                            f"따옴표까지 키 값이 됩니다. farm_env.bat 에서도 지워 주세요.")
    if key.startswith("rf_"):
        warnings.append("rf_ 로 시작하는 키는 공개(publishable) 키라 막힙니다. "
                        "Private API Key 를 넣으세요.")
    if any(c.isspace() for c in key):
        warnings.append("키 중간에 공백이 있습니다 — 붙여넣다 잘린 것 같습니다.")
    return key, warnings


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
