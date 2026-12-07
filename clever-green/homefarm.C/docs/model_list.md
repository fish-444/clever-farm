# 모델 목록 — 무엇이 있고, 어디에 쓰이고, 믿을 만한 정도는 (2026-12-03, 2026-12-05 보탬: 8–9절)

판정은 적지 않았다. "점수"는 그 모델에 대해 지금 있는 숫자뿐이다. 자료 위치는 `docs/data_index.md`, 결정 근거는
`docs/decisions.md`.

**출처 표시**
- **우리 학습**: 소유자 라벨로 우리가 학습한 모델. `models/registry.json` 에 등록되고 sha256 을 확인한다.
- **공개 그대로**: 남이 공개한 가중치를 고치지 않고 쓴다. 결과는 언제나 "제안"이다.
- **외부 API**: Roboflow 등 남의 서버. 키와 네트워크가 있어야 한다. 우리가 점수를 매긴 적이 없다.
- **보조(제안만)**: 라벨 후보를 내는 도구. 결과는 소유자가 확정해야 라벨이 된다.

## 1. 앱이 지금 쓰는 것 (`FARM_ENGINE=phone_analysis`)

| 모델 | 출처 | 하는 일 | 앱 설정 | 점수·상태 | 쓰는 곳 |
|---|---|---|---|---|---|
| `canopy_detector_v14` v1 | 우리 학습 (YOLO11s, v14 사람 라벨 175장, 포기 상자 752개) | 포기(캐노피) 상자 | imgsz 1024, 신뢰도 0.25 (`CONFIDENCE`) | `cv_only`. 5겹 mAP50 0.821 (0.733–0.877), AP50-95 0.482. 사진 단위 무작위 나눔이라 같은 촬영 묶음이 갈린 곳 14곳 → 낙관적일 수 있음. 비스듬·근접 사진에서 상자를 못 냄 (`runs/261203_canopy_check/`) | 포기 고르기(`focus_on_center_canopy`), 잎 쏠림 기준 |
| `leaf_box_detector_v14` v1 | 우리 학습 (같은 175장, 잎 2,715개; 새순·노엽·잎을 한 클래스로 합침) | 잎 상자 → 잎 수 | imgsz 1280, 신뢰도 0.25 | `cv_only`. mAP50 0.880 (0.873–0.885), AP50-95 0.539. 단계는 구분 못 함 | 잎 수, 잎 편차·마스크의 잎 |
| SAM 2.1 hiera base+ | 공개 그대로 (Meta, sha256 은 `config/config.json`) | 상자 안 잎 마스크 | `FARM_LEAF_MASK=sam` (시연 스크립트), 사진 원본 크기 | 제안. 채점 없음 | 잎 자기 편차 v2.1, 잎 쏠림, 편차 지도 |
| Depth Anything V2 Small (HF `depth-anything/Depth-Anything-V2-Small-hf`, 고정 revision) | 공개 그대로 (Apache-2.0) | 상대 깊이 | `FARM_ORGAN=on` + 소유자 선 사진에서만 | 제안. 상대값, 사진끼리 비교 불가 | 파이프라인 기울기(`organ_pipeline`) |
| Roboflow 워크플로 `find-old-leaf-and-others` | 외부 API (작업 공간 `s-workspace-br86f`, 7월 앱 모델) | 잎 단계(새순·노엽·잎) | 키 `ROBOFLOW_API_KEY_ALOCASIA`, 로컬 잎 상자와 IoU ≥ 0.3 이면 단계만 붙임 | 우리 채점 없음. 학습 자료 = 같은 175장인지 모름 (잎 단계 지시문 Phase 0 에서 확인) | 단계별 잎 수 |
| Roboflow `tomato_top_nonboard` v4 | 외부 API (작업 공간 `-ndul9`) | 토마토 꽃 화방 (사진 전체) | 키 `ROBOFLOW_API_KEY`, 신뢰도 0.20 (시연값) | 우리 채점 없음 | 토마토 "보이는 꽃 화방" 수 |

## 2. 앱의 옛 경로 (`FARM_ENGINE` 없음 — 바꾸지 않음)

| 모델 | 출처 | 하는 일 |
|---|---|---|
| Roboflow `find-leaf-and-object/1` (또는 `ROBOFLOW_MODEL_TOP` / `ROBOFLOW_MODEL_STAGE`) | 외부 API | 옛 앱의 모델1(맨 위 잎)·모델2(단계) |
| 로컬 `.pt` (`MODEL_PATH`, 기본 `yolov8n.pt`) | 로컬 YOLO | 키가 없을 때의 대체 |
| 데모 탐지기 | 가짜 상자 | 가중치도 키도 없을 때 |

## 3. 등록됐지만 앱이 안 쓰는 것

| 모델 | 출처 | 상태 | 메모 |
|---|---|---|---|
| `h2_tomato` (M1 YOLO11s-seg + SAM 2.1 tiny 소엽 v5) | 우리 학습 (Tomato 3D 폴더, 트레이·합성 자료) | `unscored` | 폰 사진에서 채점한 적 없음. 토마토 소엽 단위 |

## 4. 등록 안 된 학습 모델 (실험 결과)

| 모델 | 출처 | 위치 | 상태 |
|---|---|---|---|
| G4 잎자루 선 모델 (U-Net 계열, 인코더 torchvision resnet34, +clDice) 2·3차 | 우리 학습 (소유자 G1 선) | `C:/homefarm_data/homefarm_c_work/organ_g4r2/output/final.pt`, `organ_g4r3/output/final.pt` | 등록 안 함. 2차에서 최종 선의 20 %를 모델이 찾음. 앱은 쓰지 않음(C40 Q4: 모델 선 안 씀) |
| G4 교차검증 겹별 가중치 | 같음 | `organ_g4/`, `organ_g4cv2/` (OneDrive 밖) | 숫자는 `runs/261130_organ_g4/`, `runs/261201_organ_g4cv2/` |

## 5. 학습 바탕 가중치 (공개)

| 가중치 | 쓰인 곳 |
|---|---|
| `yolo11s.pt` (Ultralytics COCO) | 포기·잎 상자 탐지기의 시작점 |
| torchvision resnet34 (ImageNet) | G4 잎자루 모델 인코더 |

## 6. 라벨 후보 보조 (제안만)

| 도구 | 하는 일 | 규칙 |
|---|---|---|
| 우리 모델 (`canopy_detector_v14`, 앱 설정 + imgsz 640·0.10) | 포기 v2 라벨 후보 | 상자마다 출처 `v1` / `v1_640` |
| 안티그래비티 (Google Gemini) | 모델이 빠뜨린 포기·화분 상자 후보 (사진 312장, 소유자 승인 2026-12-03) | 출처 `antigravity`. 소유자가 확정해야 라벨 (`runs/261203_canopy_v2/ANTIGRAVITY_BRIEF.md`) |
| SAM 자동 마스크 (Kaggle) | 예전 잎 마스크 초안 | 제안 (`data/labels/foliage_leaf_mask/auto/`) |

## 7. 진행 중·계획

| 모델 | 단계 | 문서 |
|---|---|---|
| 포기 탐지기 v2 (비스듬·옆·근접 + 화분 상자 선택) | R1 라벨 준비 중. R2 계약에서 (i) 포기만 / (ii) 포기+화분 소유자 선택. v1 은 새 겹마다 다시 학습해 나란히 채점 | `runs/261203_canopy_v2/PLAN.md`, C41 |
| 잎 단계 로컬 모델 (사람 라벨 새순·잎·노엽) | 학습 끝(8절). 소유자: 로보플로우를 답으로 | `runs/261203_leaf_stage_v1/` |

## 8. 12-03 이후 학습한 것 (등록 안 함, 앱 기본 아님)

| 모델 | 무엇 | 숫자 (판정 없음) | 위치 |
|---|---|---|---|
| 잎 상자 탐지기 v2 | v1 + 175장 밖 137장(로보플로우 상자를 답으로), 한 클래스 | 175장 사람 상자 AP50-95: v1 다시 학습 0.514 ± 0.072 → v2 0.527 ± 0.066. 137장 로보플로우 상자와 짝 IoU 중앙값 0.705 → 0.767 | `runs/261203_leaf_box_v2/`, 가중치 `C:/homefarm_data/.../leaf_box_v2/.../v2_final.pt` (sha `db8bca65…`) |
| 잎 단계 분류기 (ResNet-18, 잎 조각) | 잎 상자 조각 → 새순·성엽·노엽 | 175장 5겹 macro-F1 0.732 (0.671–0.795), 새순 재현율 0.50–0.86. 같은 175장에서 로보플로우 0.975 (본 적 있을 수 있는 사진) | `runs/261203_leaf_stage_v1/` |
| 잎자루 점 모델 K2 (YOLO11s-pose) | 잎자루 기부·중간·갈림점·잎끝 4점 | 사진 53장 5겹, 점 mAP50 평균 0.36 (0.13–0.56). 기울기 오차·PCK 는 K3 에서 | `runs/261203_petiole_kp/`, 가중치 `C:/homefarm_data/.../petiole_kp/output/out/weights/` (final sha `f4cbb96f…`) |

## 9. 식물장 사진 → 등록 기준으로 본 지금 성적 (C45, 2026-12-04~05)

이 모델들의 목적은 **식물장 사진 한 장 → 온실 등록**이다(소유자 2026-12-04). 식물장 대리 기준(캐노피 ≥ 2) 123장, 사람 잎 2,363.

| 항목 | 지금 (v1 방식, 그 사진을 학습 안 한 겹 예측 + 앱 중복 정리) | 근거 |
|---|---|---|
| 잎을 맞힘 (IoU ≥ 0.5) | 1,872 / 2,363 = 79 % | `runs/261204_leaf_overlap_depth/missed_leaves.json` |
| 놓친 잎 491 | 상자가 두 잎에 걸침 등 293, 못 찾음 194, 앱 정리가 지움 4. 작은 잎 40 %·새순 68 % 놓침 | 같음 |
| 잎 수 오차 합 | 425 (남는 상자 374) | `dup_rule_vs_app.json` |
| 포기 상자 | 붙은 포기를 하나로 묶음(예: IMG_7222). 포기 v2 R1 라벨 대기 | `runs/261204_shelf_register/` |
| 화분 | 소유자 화분 상자 1개뿐 → 화분 ↔ 포기 연결은 아직 못 잼 | `S0_REPORT.md` |

**앱에 들어간 규칙 (C45)**: 잎 마스크 볼록도 < 0.43 → 세되 편차를 재지 않음(켜짐). 중복 상자 규칙 `FARM_LEAF_DUP_RULE`(기본 꺼짐, 효과 작음). 겹친 화소를 깊이로 앞 잎에 주는 `resolve_overlaps_by_depth`(코드만, 앱 미연결). **깊이로 상자 쪼개기는 시험 후 접음**(모든 기준에서 잎 수 오차가 나빠짐, `split_scores_v1/v2.json`).
