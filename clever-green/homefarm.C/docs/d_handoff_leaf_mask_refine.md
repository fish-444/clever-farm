# D 에게 — 잎 마스크 박스 안 다듬기 + dense CRF (model2, 2026-12-08)

homefarm.D 가 개체별 측정(W-P)을 붙일 때 읽을 요약이다. D 쪽 `docs/90_cd_connection_spec.md` 의 **B3 (잎 마스크)·B5 (원시 추출)**, 단계 **P3·P5** 에 해당한다.
코드 커밋: homefarm.C `11d4c44`. 근거: C49 (`docs/decisions.md`), `model2/runs/261207_inbox_refine/REPORT.md` §9.

## 1. 무엇인가

SAM 2.1 잎 마스크를 YOLO v14 잎 상자 **안에서만** 다듬는다. 학습은 없다.

```
v14 잎 상자 → SAM 상자 프롬프트(1) → 다른 상자 중심을 음성 점으로(2) → 불확실 띠 점 4개로 다시(3)
  → dense CRF P1 (색+위치, 다른 잎의 확신 영역은 고정 배경)
  → 100 px 이하 구멍 메움(4) → 기존 score 겹침 규칙(5) → 잎마다 bool 마스크
```

- 마스크는 상자 밖으로 나가지 않는다. 열기·침식은 쓰지 않으므로 잎자루가 남는다.
- 값은 모두 **제안**이다. 출처는 `yolo_v14 + sam2.1 + SimpleCRF` 로 남는다.

## 2. 소유자 결정 (2026-12-08)

| 항목 | 결정 |
|---|---|
| 쓰는 곳 | **개체 상태분석 흐름(`model2/raw_extract`)의 잎 마스크 분리에서만**. 식물장 스캔(W-S), C 앱 `phone_analysis`, model1 은 쓰지 않는다 |
| 설정 | 1+2+3 (neg = centres, band 0.3–0.7, k 4) + CRF P1 + 4, 겹침 score |
| 기본값 | **일단 Kaggle 에서만 on** (`KAGGLE_KERNEL_RUN_TYPE` 이 있으면). 이 PC 와 앞으로의 서버는 off. `FARM_MASK_REFINE=off\|inbox` 를 직접 주면 그 값을 따른다 |
| 서버(D)에 붙이기 | 아직 정하지 않았다. 붙일 때 다시 정한다 |

**뜻:** 지금 D 의 핸드폰 사용자에게는 영향이 없다. D 서버(`/v1/scan`)는 v14 상자만 쓰고, SAM 이나 model2 를 부르지 않는다.

## 3. 부르는 법 (C 코드)

| 진입점 | 입력 | 출력 |
|---|---|---|
| `model2/raw_extract/extract.py` `refined_masks(predictor, rgb, leaves)` | SAM2ImagePredictor, RGB uint8 H×W×3 (원본 크기), 잎 상자 `[{x1,y1,x2,y2}]` (사진 px) | `[(bool H×W 마스크, 1단계 SAM 점수)]`. 상자 순서 그대로. 겹침 규칙은 부르는 쪽이 적용한다 |
| `model2/mask_refine/refine.py` `refine_masks(predictor, rgb, boxes, scores, steps="1234", ..., crf=(10,80,13,3,3,5), guard_prob=0.7)` | 위와 같음 + 상자 점수 | 겹침까지 끝난 `[bool H×W]` |
| `refine.crf_masks(rgb, probs, bnds, param, guard_prob)` | 상자 crop 의 SAM 확률, `box_bounds` | CRF 마스크 |

- 설정은 `model2/mask_refine/refine_config.json` 의 `model2_default` 와 `crf` 에 있다. 코드에 숫자를 넣지 않았다.
- 자가검사: `python -m pytest model2/mask_refine/test_refine.py` (6개 통과).

**raw_extract 기록에 남는 것** (`model2/CONTRACT.md`):
- `switches.mask_refine`: `inbox` 또는 `off`
- `switches.mask_refine_setting`: 설정 설명 문자열
- 잎마다 `mask_quality`: `sam_score` (1단계 점수), `solidity`, `overlap_px_moved`, …
- 마스크: `masks.npz` (잎 상자 crop, bit-packed)

## 4. 필요한 것

| 무엇 | 내용 |
|---|---|
| SAM 2.1 base+ | Apache-2.0, 체크포인트 sha256 `a2345aed…` (`sam2.1_hiera_base_plus.pt`) |
| SimpleCRF | BSD-3-Clause. **PyPI 판은 쓰지 않는다**(cp312 wheel 만 있음). `pip install "git+https://github.com/HiLab-git/SimpleCRF.git@134ecd12aa93d8ddb33398fbcfb0966e0ecce4d8"`. 리눅스(gcc)에서는 빌드된다(Kaggle, Python 3.13 확인). **Windows + Python 3.13 은 C++ Build Tools 가 없으면 안 된다** (이 PC). 없으면 raw_extract 는 조용히 넘어가지 않고 오류를 낸다 |
| 시간 (Kaggle T4) | CRF 때문에 사진당 약 +1.4 s (가장 나쁠 때 2.9 s). SAM 1–3 단계는 +0.04 s. **CPU 서버 시간·메모리는 재지 않았다** |

## 5. 품질 (대리 지표, 사람 마스크 없음)

49장, 잎 상자 351개, 1+2+3+4 기준. CRF 를 넣기 전과 넣은 뒤(P1)를 비교했다:

| 지표 | 전 | 후 |
|---|---|---|
| 단계 5 전 겹침 | 7.5 % | 0.02 % |
| leak | 0.354 | 0.310 |
| solidity 중앙값 | 0.675 | 0.784 |
| 빈 마스크 | 0 | 17 |
| matched | 0.760 | 0.731 |

- 대가로 잎이 통째로 빠지는 경우가 있다(검토 이미지 `check_crf_03`).
- 큰 상자 안에서 화분이나 흙을 채우는 경우도 있다.
- 진짜 IoU 는 사람 마스크(`mask_todo`, 20장)가 생긴 뒤에 잴 수 있다.

## 6. D 가 정하거나 할 일 (붙일 때)

1. **어디서 돌리나:** R1 결정 O12 (D95–D98, C53, `handoff_r1_realign_2026-12-08.md`): 지금은 (a) 앱에 붙이지 않고 Kaggle 에서만 돌린다. 소유자 사람 잎 마스크 20장이 생긴 뒤 (c)로 바꾼다. (c)는 뒤에서 돌려 결과를 '제안'으로 저장하는 방식이다. 그때 함께 정할 것은 서버 사양(SAM + CRF 의 CPU 시간·메모리를 먼저 잰다)과 SimpleCRF 설치(리눅스 서버면 위 pip 한 줄)다.
2. **결과를 받는 표:** 잎 낱개는 `leaves` (B5), 식물별 값은 `observations` (B3). 값마다 "제안" 표시와 `mask_refine_setting` 을 같이 저장한다.
3. **연결 방식:** D78·D79 는 M3 (C 측정 주소를 D 가 HTTP 로 부름) 이다. 무거운 마스크 분석을 그 주소의 즉시 답으로 할지, 뒤에서(Kaggle·배치) 돌릴지는 아직 정하지 않았다.
