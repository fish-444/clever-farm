# 잎 단계: 우리 분류기로 바꾸기 — 조사·연결·비교 (2026-12-09, D114 / C55)

지시서: `CLI_PROMPT_CLEVER_GREEN_LEAF_STAGE_LOCAL_CLASSIFIER_REPLACE_ROBOFLOW_2026-12-09.md`.
사실만 적습니다. 판정과 문턱값은 소유자 몫입니다.

## A. 조사 (바꾸기 전)

### A1. `homefarm.C/runs/261203_leaf_stage_v1/` 에 있는 것

| 항목 | 값 | 근거 |
|---|---|---|
| 최종 모델 (175장 전체) | **있음.** `final.pt` 44,785,483 B, 조각 2,715개로 학습 | `C:/homefarm_data/homefarm_c_work/leaf_stage_v1/kaggle/k_train/output/final.pt`, `run_info.json` (`final.train_crops`) |
| sha256 | `d3c2680070a8b7e1fd342e77711a3a4245548acbdc09d49b39ee33229d33811e` (`final_sha256.txt`, `run_info.json`, 다시 계산한 값 모두 같음) | 같은 폴더 |
| 겹(fold)별 가중치 | **없음.** 커널은 겹마다 검증 예측 CSV 만 남기고 가중치는 최종 모델만 저장 | `kaggle_kernel.py:147-154` |
| 망 | torchvision ResNet-18, ImageNet 가중치(IMAGENET1K_V1), 3클래스 머리 | `kaggle_kernel.py:85-89` |
| 클래스 순서 | `leaf, shoot, old` (성엽·새순·노엽) | `kaggle_kernel.py:42`, `final.pt` 안 `classes` |
| 자르기 규칙 | 잎 상자를 가로·세로 10 % 씩 넓힘 → 사진 안으로 자름 → 긴 변 256 px (LANCZOS) → JPEG 92 저장 | `p1_crops.py:23, 46-52` |
| 입력 | 224×224 레터박스 (BILINEAR, 채움 RGB 124,116,104) | `kaggle_kernel.py:58-63` |
| 정규화 | ImageNet 평균 `0.485, 0.456, 0.406`, 표준편차 `0.229, 0.224, 0.225` | `kaggle_kernel.py:66` |
| 학습 설정 | AdamW lr 3e-4, wd 1e-4, cosine, batch 64, 25 epoch, seed 42, 클래스 가중 CE, 마지막 epoch | `kaggle_kernel.py:43-47, 92-115`, `CONTRACT.md` §4 |
| 학습 환경 | Kaggle T4, torch 2.11.0+cu130, torchvision 0.26.0+cu130 | `run_info.json` |
| 예측 코드 | 커널 `predict()` (`kaggle_kernel.py:118-129`), 로컬 `p2_local_extra.py:29-54` | |
| 점수 | 175장 5겹, 사람 상자 기준: macro-F1 0.732 (0.671–0.795). 재현율 새순 0.63 (겹별 0.50–0.86), 노엽 0.61 | `RESULTS.md` |

### A2. 지금 Roboflow 단계가 붙는 방식과 단계 값을 읽는 곳

- `homefarm.C/phone_analysis/measure/v14.py` `StageJoinDetector.detect`: Roboflow 워크플로 상자와 로컬 잎 상자를 IoU 큰 짝부터 1:1 로 맞추고, IoU ≥ 0.3 (`STAGE_JOIN_IOU`) 이면 로컬 상자의 `cls` 를 Roboflow 단계로 바꾸고 `stage_source = "roboflow"`, `stage_iou` 를 붙입니다. 안 맞은 잎은 `leaf`(성엽) 그대로입니다.
- `stage_detector()` 가 `(제공자, stage_status, 이유)` 를 돌려줍니다. `stage_status`: `ok | no_key | network_error | off`.

| 읽는 곳 | 무엇을 읽나 |
|---|---|
| C `phone_analysis/measure/photo.py` `_stage`, `analyze_metrics` | 상자 `cls` → `shoot_count / mature_count / old_count` |
| C `phone_analysis/measure/service.py` `response` | `stage_status` 만 답에 넣음. **`measured` 에는 단계별 잎 수가 없음** (`MEASURED_KEYS`) |
| C 옛 앱 `alocasia-farm/homefarm_ext.py` `annotate_alocasia`, `engine_info` | 상자 `stage_source` → `stage_source`, `stage_leaves`, `stage_note` (옛 앱 화면·이력) |
| C 옛 앱 `providers/phone_analysis.py` `select` | 시작할 때 `stage_detector()` |
| C `model2/raw_extract/extract.py:453-475` | `_stage_detector()`, `stage_source == "roboflow"` 인 잎만 기록 (연구용, 이번에 안 바꿈) |
| D `api/measure_route.py` `Measurer` | `stage_detector()`, `StageJoinDetector`, `join.status` → 답의 `stage_status` |
| D `web/lib/records/measure.ts` | 답의 `stage_status` 를 `observations.measured.stage_status` 에 저장, 기록 탭에 "잎 단계는 꺼 둠 / 연결 안 됨" |

**사실:** D `/v1/measure` 답과 `observations.measured` 에는 새순·성엽·노엽 수가 아직 없습니다 (P2, `docs/90_cd_connection_spec.md`). D 웹에서 이번에 달라지는 것은 `stage_status` 뿐입니다. 단계별 수는 옛 C 앱 화면에서만 보입니다.

### A3. CPU 시간과 메모리 (이 노트북, CPU 12코어 / 16스레드, torch 2.15.0+cpu)

| 항목 | 값 |
|---|---|
| 사진 한 장의 잎 수 (137장) | 가운데값 9, 90 % 23, 최대 39 |
| 한 장 분류 (자르기 + ResNet-18 한 묶음) | 가운데값 0.32 초, 90 % 0.60 초, 최대 0.90 초 (12 MP 사진). 잎 한 장에 약 30 ms |
| 모델 읽기 | 0.15 초 (torch 가 이미 올라온 프로세스), 프로세스당 한 번 |
| 더해지는 메모리 | 읽은 직후 +약 90 MB, 잎 39장 묶음까지 돌린 뒤 +약 190 MB |
| 재지 않은 것 | `/v1/measure` 서버 전체의 시간·메모리, 코어 수가 적은 서버, GPU |

## B. 최종 가중치

- 최종 모델이 있고 설정이 기록돼 있어 **그대로 씁니다.** Kaggle 노트북(`kaggle_leaf_stage_final.ipynb`)은 만들지 않았습니다.
- 복사: `C:/homefarm_data/clever_green_models/leaf_stage_v1/final.pt` (+ `run_info.json`), `manifest.json` 에 `role: leaf_stage` 와 sha256 을 더했습니다 (OneDrive·git 밖, D68 과 같은 자리).
- 학습과 다른 점 하나: 학습 조각은 JPEG(92)로 저장했다가 읽었고, 앱은 그 저장 단계를 건너뜁니다 (`p2_local_extra.py` 도 같음).
- `homefarm.C/models/registry.json`: 소유자 승인(2026-12-09) 뒤 `leaf_stage_classifier_v1` v1 (`cv_only`, `task: classify`) 로 등록했습니다. sha256 은 `v14.py` 에도 고정돼 있고 테스트가 둘이 같은지 봅니다.

## C. 연결 (`LEAF_STAGE_PROVIDER = local | roboflow | off`, 기본 `local`)

- C `phone_analysis/measure/v14.py`: `LocalStageClassifier` (자르기·분류), `StageJoinDetector._classify` (로컬 잎 상자마다 `cls`, `stage_prob`, `stage_source = "local_v1"`; 상자 맞추기 없음), `local_stage_classifier()` (프로세스당 한 번 읽음), `stage_detector()`.
- 가중치가 없거나 sha256 이 다르면: 측정 200, 단계 없음, `stage_status = model_missing`. 분류 중 오류도 같은 값으로 나가고 단계는 지웁니다.
- 답 모양은 그대로입니다. 웹은 `model_missing` 을 기존 "잎 단계는 연결 안 됨" 문구로 보여 줍니다.
- 같은 사진·같은 상자에서 `local` 과 `off` 의 `measured` 값은 같습니다 (`api/tests/test_measure_route.py::test_local_stage_keeps_the_measured_values`).

## D. 비교 — 175장 밖 137장 (사실만)

여기서 Roboflow 는 사람 답이 아닙니다 (C42: 이 묶음에서는 Roboflow 를 답으로 봄). 로컬 상자 = `leaf_box_detector_v14` (앱 설정), 짝 = IoU ≥ 0.3, 1:1.
사진 전체의 상자이고, 앱의 중복 제거·가운데 포기만 남기기 전입니다. 스크립트와 원자료: `homefarm.C/runs/261209_leaf_stage_local_compare/` (`compare.py`, `COMPARE.md`, `compare_boxes.csv`, `compare_photos.csv`).

상자: 로컬 1,618 · Roboflow 1,499 · 짝 1,271 · 로컬만 347 · Roboflow 만 228.

**짝이 맞은 상자: 같은 단계 1,210 / 1,271 (0.952)**

| Roboflow \ 로컬 | 새순 | 성엽 | 노엽 | 합 |
|---|---|---|---|---|
| 새순 | 9 | 8 | 1 | 18 |
| 성엽 | 13 | 1,186 | 33 | 1,232 |
| 노엽 | 0 | 6 | 15 | 21 |

| 단계 | Roboflow 수 | 로컬 수 | 둘 다 | Roboflow 기준 로컬 일치 | 로컬 기준 Roboflow 일치 | 로컬 상자가 없는 Roboflow 상자 |
|---|---|---|---|---|---|---|
| 새순 | 18 | 22 | 9 | 0.50 | 0.41 | 11 |
| 성엽 | 1,232 | 1,200 | 1,186 | 0.96 | 0.99 | 208 |
| 노엽 | 21 | 49 | 15 | 0.71 | 0.31 | 9 |

**새순 따로:** Roboflow 가 새순이라 한 상자 29개 중 11개는 로컬 잎 상자가 없고(탐지기가 놓침), 짝이 맞은 18개 중 로컬도 새순은 9개(0.50)입니다. 175장 5겹에서 사람 답 기준 새순 재현율은 0.50–0.86 이었습니다.

**사진별 단계 수** (`Roboflow 붙임` = 제공자가 `roboflow` 일 때 앱이 보이는 수: 짝 맞은 로컬 상자는 Roboflow 단계, 나머지는 성엽)

| | 새순 | 성엽 | 노엽 |
|---|---|---|---|
| 로컬 분류기 합 | 44 | 1,505 | 69 |
| Roboflow 붙임 합 | 18 | 1,579 | 21 |
| Roboflow 자기 상자 합 | 29 | 1,440 | 30 |
| 사진당 평균 절대 차, 로컬 대 Roboflow 붙임 | 0.29 | 0.69 | 0.42 |
| 수가 다른 사진 (137장 중), 로컬 대 Roboflow 붙임 | 30 | 59 | 39 |
| 사진당 평균 절대 차, 로컬 대 Roboflow 자기 상자 | 0.31 | 2.08 | 0.45 |
| 수가 다른 사진 (137장 중), 로컬 대 Roboflow 자기 상자 | 36 | 110 | 41 |

**`stage_prob` 가 어떤 값보다 낮은 잎** (값은 자리 표시, 고르지 않음)

| 값 | 그보다 낮은 상자 (로컬 1,618 중) | 새순 | 성엽 | 노엽 | 하나라도 있는 사진 | 짝 맞은 것 중 Roboflow 와 같은 단계 |
|---|---|---|---|---|---|---|
| 0.5 | 3 | 0 | 2 | 1 | 3 | 0 / 1 |
| 0.6 | 26 | 6 | 15 | 5 | 23 | 8 / 12 |
| 0.7 | 67 | 12 | 45 | 10 | 43 | 25 / 34 |
| 0.8 | 100 | 15 | 67 | 18 | 60 | 40 / 58 |
| 0.9 | 164 | 21 | 117 | 26 | 75 | 66 / 91 |

## 확인하지 않은 것

- 실제 서버를 띄워 브라우저에서 사진을 올려 보는 확인 (테스트 클라이언트와 실제 가중치로만 확인).
- 137장에 대한 사람 답 (없음). 위 표는 Roboflow 와의 일치일 뿐 정답률이 아닙니다.
- 앱의 중복 제거·가운데 포기 걸러내기를 거친 뒤의 사진별 수.
- JPEG 저장 단계를 건너뛴 것이 결과에 주는 차이.
- 리눅스 서버·작은 서버에서의 시간과 메모리.
