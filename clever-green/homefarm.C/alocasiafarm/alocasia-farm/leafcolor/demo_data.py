"""진짜 사진 없이 파이프라인을 돌려 볼 수 있게 만드는 가짜 자료.

    python demo_data.py --out demo

`demo/scan01.jpg` 와 `demo/scan01.json`(박스)이 나온다. 그대로

    python main.py demo/scan01.jpg --out demo_out

를 돌리면 전체 흐름을 볼 수 있다.

**정답을 알고 만든다는 게 요점이다.** 잎마다 넣은 색을 `demo/scan01_truth.json`
에 적어 두므로, 측정값이 그 색과 얼마나 다른지 재면 파이프라인이 배경에 오염
됐는지 바로 알 수 있다. test_pipeline.py 가 이걸 쓴다.

배경은 일부러 **흙색(붉은 갈색)** 으로 깐다. 배경이 초록이면 마스크가 새도
티가 안 나서, 배경 오염을 못 잡는 시험이 된다.
"""

from __future__ import annotations

import argparse
import json
import os
from typing import Dict, List, Tuple

import numpy as np
from PIL import Image

# 단계별 대표 색 (RGB). 실제 알로카시아를 눈대중한 값이라 정확할 필요는 없고,
# **서로 충분히 다르고 배경과도 다르면** 시험 목적을 다한다.
STAGE_COLORS: Dict[str, Tuple[int, int, int]] = {
    "shoot": (150, 200, 70),      # 새순 — 연두, 밝고 노랑기
    "mature": (45, 105, 55),      # 성엽 — 진초록
    "old": (200, 190, 60),        # 노엽 — 노랑
}
STAGE_CLASS = {"shoot": "shoot", "mature": "mature leaf", "old": "old leaf"}

SOIL = (96, 68, 48)               # 흙 — 붉은 갈색. 잎과 확실히 다르다
POT = (205, 202, 196)             # 화분 테두리 — 밝은 회색


def _noise(rng, shape, amp):
    return rng.normal(0.0, amp, shape)


def make_scene(width: int = 900, height: int = 640, seed: int = 7
               ) -> Tuple[np.ndarray, List[dict], List[dict]]:
    """(이미지, 박스 목록, 정답 목록)."""
    rng = np.random.default_rng(seed)
    img = np.zeros((height, width, 3), dtype=np.float64)

    # --- 배경: 흙 + 얼룩 ---
    img[:, :] = SOIL
    img += _noise(rng, (height, width, 3), 9.0)
    # 큼직한 얼룩 몇 개 (마른 흙 / 젖은 흙)
    for _ in range(14):
        cy, cx = rng.integers(0, height), rng.integers(0, width)
        r = rng.integers(30, 90)
        yy, xx = np.mgrid[0:height, 0:width]
        d = ((yy - cy) ** 2 + (xx - cx) ** 2) < r * r
        img[d] += rng.uniform(-22, 22, 3)

    # --- 화분 테두리 몇 개 (밝은 회색 = 잎과 헷갈릴 수 있는 배경) ---
    for cx, cy, r in ((110, 540, 55), (760, 560, 60)):
        yy, xx = np.mgrid[0:height, 0:width]
        d2 = (yy - cy) ** 2 + (xx - cx) ** 2
        ring = (d2 < r * r) & (d2 > (r - 9) ** 2)
        img[ring] = POT

    # --- 잎들 ---
    # (단계, cx, cy, 긴반지름, 짧은반지름, 각도, 이 잎이 속한 포기 번호)
    # 포기 0 과 1 은 일부러 가까이 둬서 캐노피가 서로 겹치게 한다 — 겹친 캐노피를
    # 중복으로 오인하는지 시험해야 하기 때문이다.
    layout = [
        ("mature", 170, 150, 78, 52, 20, 0),
        ("mature", 300, 200, 85, 55, -15, 0),
        ("shoot", 120, 300, 42, 28, 60, 0),
        ("mature", 470, 190, 90, 58, 8, 1),
        ("old", 600, 165, 72, 48, 35, 1),
        ("shoot", 430, 330, 46, 30, -40, 1),
        ("old", 720, 350, 68, 45, -25, 2),
        ("old", 700, 500, 70, 47, 12, 2),
        ("mature", 800, 420, 60, 40, -8, 2),
    ]
    boxes: List[dict] = []
    truth: List[dict] = []
    yy, xx = np.mgrid[0:height, 0:width]

    per_plant = {}
    for stage, cx, cy, ra, rb, deg, plant in layout:
        th = np.deg2rad(deg)
        dx, dy = xx - cx, yy - cy
        u = dx * np.cos(th) + dy * np.sin(th)
        v = -dx * np.sin(th) + dy * np.cos(th)
        ell = (u / ra) ** 2 + (v / rb) ** 2 <= 1.0
        if not ell.any():
            continue

        base = np.array(STAGE_COLORS[stage], dtype=np.float64)
        # 잎 안쪽 밝기 변화 — 가장자리가 약간 어둡다
        shade = 1.0 - 0.18 * np.clip((u / ra) ** 2 + (v / rb) ** 2, 0, 1)
        for c in range(3):
            img[:, :, c] = np.where(ell, base[c] * shade, img[:, :, c])
        img[ell] += _noise(rng, (int(ell.sum()), 3), 5.0)

        # 잎맥 — 밝은 선. 마스크에 구멍을 내는 원인이라 일부러 넣는다
        vein = ell & (np.abs(v) < 1.6)
        img[vein] = np.clip(img[vein] * 1.28, 0, 255)

        # 반사 한 점 — 흰색에 가깝다. 이게 평균에 섞이면 안 된다
        sp = ell & (((u + ra * 0.35) ** 2 + (v - rb * 0.3) ** 2) < 5.5 ** 2)
        img[sp] = 253.0

        x1, x2 = float(xx[ell].min()), float(xx[ell].max())
        y1, y2 = float(yy[ell].min()), float(yy[ell].max())
        boxes.append({"cls": STAGE_CLASS[stage], "conf": round(float(rng.uniform(0.6, 0.95)), 3),
                      "x1": x1, "y1": y1, "x2": x2, "y2": y2,
                      "area": (x2 - x1) * (y2 - y1)})
        per_plant.setdefault(plant, []).append((x1, y1, x2, y2))
        # 정답 색은 **잎맥·반사를 뺀** 본체 픽셀의 평균이다. 파이프라인도 그것들을
        # 빼도록 만들어 놨으니 같은 것을 비교하게 된다.
        body = ell & ~vein & ~sp
        truth.append({"stage": stage, "cls": STAGE_CLASS[stage], "plant": plant,
                      "n": int(body.sum()),
                      "rgb": [float(img[body][:, c].mean()) for c in range(3)]})

    # 캐노피 — 그 포기 잎 전체를 감싸는 박스. 실제 모델이 내는 것과 같은 역할이다.
    for plant in sorted(per_plant):
        xs = per_plant[plant]
        cx1 = min(b[0] for b in xs) - 6
        cy1 = min(b[1] for b in xs) - 6
        cx2 = max(b[2] for b in xs) + 6
        cy2 = max(b[3] for b in xs) + 6
        boxes.append({"cls": "canopy", "conf": round(float(rng.uniform(0.7, 0.95)), 3),
                      "x1": max(0.0, cx1), "y1": max(0.0, cy1),
                      "x2": min(float(width), cx2), "y2": min(float(height), cy2),
                      "area": (cx2 - cx1) * (cy2 - cy1), "plant": plant})

    return np.clip(img, 0, 255).astype(np.uint8), boxes, truth


def write(out_dir: str, name: str = "scan01", seed: int = 7,
          quality: int = 96) -> Tuple[str, str]:
    """사진·박스·정답을 파일로. (사진 경로, 박스 경로)."""
    os.makedirs(out_dir, exist_ok=True)
    img, boxes, truth = make_scene(seed=seed)
    ip = os.path.join(out_dir, f"{name}.jpg")
    # JPEG 압축을 일부러 거친다 — 실제 사진에는 압축 잡음이 있고, 그 잡음에도
    # 파이프라인이 버티는지 봐야 한다. 대신 품질을 높게 둬 색이 크게 안 밀리게 한다.
    Image.fromarray(img, "RGB").save(ip, quality=quality)

    bp = os.path.join(out_dir, f"{name}.json")
    with open(bp, "w", encoding="utf-8") as f:
        json.dump({"name": name, "detector": "demo_data",
                   "image_area": float(img.shape[0] * img.shape[1]),
                   "boxes": boxes}, f, ensure_ascii=False, indent=1)

    tp = os.path.join(out_dir, f"{name}_truth.json")
    with open(tp, "w", encoding="utf-8") as f:
        json.dump({"note": "잎마다 실제로 칠한 색(잎맥·반사 제외). 측정값과 비교용.",
                   "background_rgb": list(SOIL), "leaves": truth},
                  f, ensure_ascii=False, indent=1)
    return ip, bp


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="시험용 가짜 사진과 박스 만들기")
    ap.add_argument("--out", default="demo", help="저장 폴더 (기본: demo)")
    ap.add_argument("--name", default="scan01")
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()
    ip, bp = write(a.out, a.name, a.seed)
    print(f"  {ip}\n  {bp}\n  {os.path.join(a.out, a.name + '_truth.json')}")
    print(f"\n이제:  python main.py {ip} --out {a.out}_out")
