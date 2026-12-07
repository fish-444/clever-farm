"""탐지 결과(BBox)를 읽어 크롭할 수 있는 형태로 맞춘다.

받는 형식은 네 가지다. 하나로 통일하지 않은 건, 이미 있는 자료를 그대로 넣을 수
있어야 하기 때문이다 — 자료를 옮겨 적게 만들면 옮겨 적다가 틀린다.

| 형식 | 생김새 | 어디서 나오나 |
|---|---|---|
| `boxes`   | `{"boxes": [{"cls","conf","x1","y1","x2","y2"}]}` | `capture_boxes.py` / `bench_data/*.json` |
| `predictions` | `{"predictions": [{"x","y","width","height","class","confidence"}]}` | 로보플로우 API 응답 그대로 |
| 리스트    | 위 둘 중 아무거나의 배열만 | 손으로 만든 것 |
| YOLO txt  | `cls cx cy w h` (0~1 정규화) | 라벨링 툴 내보내기 |

좌표는 안에서 전부 **픽셀 모서리 좌표(x1,y1,x2,y2)** 로 바꾼다. 로보플로우는
중심+크기라 그대로 쓰면 박스가 왼쪽 위로 절반 밀린다 — 실제로 흔한 실수다.
"""

from __future__ import annotations

import json
import os
import re
from typing import Dict, List, Optional, Sequence, Tuple

# 클래스 이름 → 잎 단계. alocasia-farm/main.py 의 _stage() 와 같은 규칙이다.
# 두 곳에 있는 게 마음에 걸리지만, 이 도구는 앱 없이도 돌아야 해서 복사해 두고
# 규칙이 갈라지지 않도록 테스트로 묶어 둔다(test_boxes.py).
CANOPY_CLASSES = {"canopy"}


def stage_of(cls: str) -> str:
    """클래스 이름 → shoot(새순) / mature(성엽) / old(노엽) / canopy."""
    c = (cls or "").lower().replace(" ", "").replace("_", "").replace("-", "")
    if c in CANOPY_CLASSES or "canopy" in c:
        return "canopy"
    if "shoot" in c or "newleaf" in c or c.startswith("new"):
        return "shoot"
    if "old" in c or "senes" in c:
        return "old"
    return "mature"


_SAFE = re.compile(r"[^0-9A-Za-z가-힣._-]+")


def safe_name(s: str) -> str:
    """파일 이름으로 써도 되는 형태로. 한글은 남긴다."""
    s = _SAFE.sub("-", str(s)).strip("-")
    return s or "x"


# --------------------------------------------------------------------------- 읽기
def _from_corner(d: dict) -> Optional[dict]:
    try:
        x1, y1, x2, y2 = (float(d["x1"]), float(d["y1"]),
                          float(d["x2"]), float(d["y2"]))
    except (KeyError, TypeError, ValueError):
        return None
    return {"cls": str(d.get("cls") or d.get("class") or "leaf"),
            "conf": float(d.get("conf", d.get("confidence", 0)) or 0),
            "x1": min(x1, x2), "y1": min(y1, y2),
            "x2": max(x1, x2), "y2": max(y1, y2)}


def _from_center(d: dict) -> Optional[dict]:
    try:
        cx, cy = float(d["x"]), float(d["y"])
        w, h = float(d["width"]), float(d["height"])
    except (KeyError, TypeError, ValueError):
        return None
    return {"cls": str(d.get("class") or d.get("class_name") or d.get("cls") or "leaf"),
            "conf": float(d.get("confidence", d.get("conf", 0)) or 0),
            "x1": cx - w / 2, "y1": cy - h / 2,
            "x2": cx + w / 2, "y2": cy + h / 2}


def parse_boxes(data) -> List[dict]:
    """JSON 에서 읽은 것 → 모서리 좌표 박스 목록."""
    if isinstance(data, dict):
        for key in ("boxes", "predictions", "detections", "objects"):
            if isinstance(data.get(key), list):
                data = data[key]
                break
        else:
            data = [data]
    if not isinstance(data, list):
        raise ValueError("박스 목록을 못 찾았습니다 — boxes/predictions 키나 배열이어야 합니다")

    out = []
    for d in data:
        if not isinstance(d, dict):
            continue
        b = _from_corner(d) or _from_center(d)
        if b is None:
            continue
        if b["x2"] <= b["x1"] or b["y2"] <= b["y1"]:
            continue                        # 넓이 0 인 박스는 버린다
        b["stage"] = stage_of(b["cls"])
        out.append(b)
    return out


def parse_yolo_txt(text: str, width: int, height: int,
                   names: Optional[Sequence[str]] = None) -> List[dict]:
    """YOLO 라벨(`cls cx cy w h`, 0~1) → 픽셀 모서리 박스.

    정규화 좌표라 이미지 크기를 반드시 줘야 한다. 크기를 안 주고 쓰면 박스가
    이미지 왼쪽 위 1픽셀 안에 몰린다.
    """
    out = []
    for line in text.splitlines():
        parts = line.split()
        if len(parts) < 5:
            continue
        try:
            ci = int(float(parts[0]))
            cx, cy, w, h = (float(parts[1]) * width, float(parts[2]) * height,
                            float(parts[3]) * width, float(parts[4]) * height)
        except ValueError:
            continue
        cls = names[ci] if names and 0 <= ci < len(names) else str(ci)
        conf = float(parts[5]) if len(parts) > 5 else 1.0
        out.append({"cls": cls, "conf": conf, "stage": stage_of(cls),
                    "x1": cx - w / 2, "y1": cy - h / 2,
                    "x2": cx + w / 2, "y2": cy + h / 2})
    return out


def load_boxes(path: str, width: Optional[int] = None,
               height: Optional[int] = None,
               names: Optional[Sequence[str]] = None) -> List[dict]:
    """파일에서 박스를 읽는다. `.txt` 는 YOLO 로, 나머지는 JSON 으로 본다."""
    if path.lower().endswith(".txt"):
        if not width or not height:
            raise ValueError("YOLO txt 는 정규화 좌표라 이미지 크기가 필요합니다")
        with open(path, encoding="utf-8") as f:
            return parse_yolo_txt(f.read(), width, height, names)
    with open(path, encoding="utf-8") as f:
        return parse_boxes(json.load(f))


# --------------------------------------------------------------------------- 다듬기
def pad_and_clip(box: dict, width: int, height: int,
                 pad: float = 0.08, min_size: int = 8) -> Optional[dict]:
    """박스를 조금 넓히고 이미지 안으로 자른다.

    **왜 넓히는가.** 배경 제거는 '박스 귀퉁이는 배경'이라는 가정으로 앞/뒤 색을
    배운다. 박스가 잎에 딱 붙어 있으면 귀퉁이에도 잎이 걸려 배경 씨앗이
    오염된다. 조금 넓혀서 확실한 배경을 넣어 준다.

    넓힌 만큼은 마스크가 알아서 걷어내므로 색 통계에는 안 들어간다 — 넓히는 게
    통계를 배경 쪽으로 끌지 않는다.
    """
    w = box["x2"] - box["x1"]
    h = box["y2"] - box["y1"]
    px, py = w * pad, h * pad
    x1 = max(0, int(round(box["x1"] - px)))
    y1 = max(0, int(round(box["y1"] - py)))
    x2 = min(width, int(round(box["x2"] + px)))
    y2 = min(height, int(round(box["y2"] + py)))
    if x2 - x1 < min_size or y2 - y1 < min_size:
        return None                         # 너무 작으면 색 통계가 의미 없다
    out = dict(box)
    out.update({"cx1": x1, "cy1": y1, "cx2": x2, "cy2": y2,
                "crop_w": x2 - x1, "crop_h": y2 - y1})
    return out


def box_key(image_stem: str, index: int, box: dict) -> str:
    """원본·크롭·컷아웃·마스크를 서로 잇는 이름.

    `사진이름__003_old` 처럼 생겼다. 앞의 사진 이름으로 원본을 찾고, 번호로 어느
    박스인지 찾고, 뒤의 단계로 눈으로 훑을 수 있다. 이 문자열 하나가 네 파일과
    CSV 한 줄을 전부 가리킨다.
    """
    return f"{safe_name(image_stem)}__{index:03d}_{safe_name(box.get('stage', 'x'))}"


def prepare(boxes: List[dict], width: int, height: int, *,
            pad: float = 0.08, min_size: int = 8,
            classes: Optional[Sequence[str]] = None,
            min_conf: float = 0.0,
            drop_canopy: bool = False) -> List[dict]:
    """거를 것 거르고 크롭 좌표까지 붙여서 돌려준다. 순서는 입력 그대로 유지한다.

    번호(index)를 **거르기 전 순서**로 매기면 설정을 바꿀 때마다 같은 잎의
    파일 이름이 달라진다. 그래서 거른 뒤에 매긴다 — 대신 원래 몇 번째였는지도
    `src_index` 로 남겨서 탐지 결과와 맞춰 볼 수 있게 한다.
    """
    want = {c.lower() for c in classes} if classes else None
    out = []
    for i, b in enumerate(boxes):
        if b.get("conf", 0) < min_conf:
            continue
        if drop_canopy and b.get("stage") == "canopy":
            continue
        if want and b.get("cls", "").lower() not in want and b.get("stage", "") not in want:
            continue
        p = pad_and_clip(b, width, height, pad=pad, min_size=min_size)
        if p is None:
            continue
        p["src_index"] = i
        p["index"] = len(out)
        out.append(p)
    return out
