"""leafcolor — 탐지 결과를 **보조**하는 색·공간 후처리.

탐지 모델을 대체하지 않는다. 모델이 낸 캐노피/잎 박스를 받아서

    크롭 → 배경 제거 → 이진 마스크 → 마스크 안쪽 픽셀만 색 측정
         → 공간 특징 → 객체 간 비교 → 잎↔캐노피 배정 → 개체별 구조

까지 만들어 준다. 각 단계는 따로 떨어진 모듈이라 하나씩 갈아 끼울 수 있다.

| 모듈 | 하는 일 | 갈아 끼울 때 |
|---|---|---|
| `segment` | 배경 제거 → 이진 마스크 | 백엔드 추가 (rembg/grabcut/kmeans/exg/box) |
| `color` | 마스크 안쪽 픽셀 통계 | 색공간·지수 추가 |
| `features` | 색+공간 특징 한 벌 | 특징 추가 |
| `similarity` | 두 객체 비교 → 점수와 근거 | 가중치·척도 조정 |
| `associate` | 잎 → 캐노피 배정 | 기하/색 비중 조정 |
| `plants` | 개체 구조 + 자리 + 시계열 | 출력 형식 |

## 쓰는 법

```python
from leafcolor import plants

res = plants.analyze_image("scan.jpg", boxes, out_dir="out")
res = plants.attach_positions(res, {"scan__c000": "A5"})
plants.to_json(res, "out/scan.json")
plants.to_csv([res], "out/objects.csv")
plants.append_timeseries("out/timeseries.csv", plants.timeseries_rows(res))
```

명령줄은 `python -m leafcolor.cli 사진.jpg` 다.

## 지켜야 할 두 가지

1. **색은 마스크 안쪽에서만 잰다.** 배경을 검게/희게/투명하게 바꾼 이미지를
   그대로 평균 내지 않는다. `color.valid_pixels()` 가 그 관문이다.
2. **색만으로 판정하지 않는다.** 중복 판정은 겹침·색·모양의 **곱**이라 하나만
   높아서는 안 되고(`similarity.compare`), 잎↔캐노피 배정에서 색은 상한이
   걸린 보너스로만 들어간다(`associate.COLOR_MAX_BONUS`).
"""

from . import associate, boxes, color, features, pipeline, plants, segment, similarity

__all__ = ["associate", "boxes", "color", "features", "pipeline", "plants",
           "segment", "similarity"]

__version__ = "0.1.0"
