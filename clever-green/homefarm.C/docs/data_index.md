# 자료 색인 — 무엇이 어디에 있나 (2026-12-02)

원본은 옮기거나 지우지 않았다. 이 문서는 지도일 뿐이다. 파일 형식은 `docs/data_formats.md`, 결정의 근거는 `docs/decisions.md` 를 본다.
크기·개수는 2026-12-02 에 잰 값이다.

**종류 표시**
- **원본**: 사진·내보낸 데이터셋. 절대 고치지 않는다.
- **사람 답**: 소유자가 표시한 것. 라벨의 근거.
- **제안**: 모델이 낸 것(SAM, 탐지기, G4). 사람 답이 아니다.
- **파생**: 원본과 답에서 코드로 계산한 값. 다시 만들 수 있다.
- **작업 파일**: 중간 산출물. 다시 만들 수 있다. 기준값이 아니다.

## 1. `data/` (4.6 GB, 5,827개, OneDrive)

### 사진 원본 `data/phone/`

| 폴더 | 종류 | 내용 |
|---|---|---|
| `alocasia_2026-07_08/` | 원본 | 알로카시아 사진 62장 (`raw/`, `photos.csv`, `photos_meta.json`) |
| `tomato_tray_2026-10/` | 원본 + 제안 | 토마토 트레이 사진 90장, `proposals/` (Roboflow v4 등) |
| `alocasia_2026-12-02/` | 원본 | 한 포기 사진 3장 (`raw/` 만, `photos.csv` 없음). 잎 편차 v2 에 씀 |

### 사진 분류 `data/sorted/`

| 파일 | 종류 | 내용 |
|---|---|---|
| `manifest.csv` | 파생 + 사람 답 | 사진 862장 목록. `file_id`(ph0001…)가 다른 곳의 사진 id. 분류: 토마토 개체 450 · 알로카시아/관엽 전체 267 · 토마토 전체 90 · 미분류 37 · 기타 15 · 동영상 제외 3. 출처: 폰 내보내기 316, 차루코 보드 계열 448, 토마토 트레이 90 등 |
| `human/labels.json` | 사람 답 | 사진 분류 답 |
| `previews/` | 작업 파일 | 미리보기 860장 |

### Roboflow 내보내기 `data/roboflow/` (원본)

| 폴더 | 내용 |
|---|---|
| `find_old_leaf_v14_coco/` | 잎 단계 v14 COCO 내보내기. v14 탐지기의 학습 자료 |
| `canopy-seg_v1/` | 캐노피 분할 v1 |

### 사람 답 `data/labels/`

| 폴더 | 내용 | 관련 결정 |
|---|---|---|
| `foliage_canopy_group/human/foliage_canopy_group_answers.json` | 캐노피 묶음 답 | |
| `plant_mask/human/plant_mask_answers.json` | 식물 마스크 승인·수정·버림 | C37 |
| `plant_state/human/plant_state_answers.json` | 보이는 상태(갈변·황화 등) 답 | C37 |
| `alocasia_organs/human/` (86개) | 기관(잎자루 선·밑동 점) G1·G4 차수 답 | C39 |
| `alocasia_organs_check/human/` (25개) | 기관 연결 확인 답 | C39 G3 |
| `foliage_leaf_mask/` | `auto/`(271, 제안), `export/`(7) — `human/` 은 비어 있음 | |
| `foliage_canopy_boxes/auto/` | 제안 4개 (사람 답 없음) | |
| `tomato_boxes/` | 페이지만 있고 답 없음 | |
| `split_proposal.json` | 학습·검증 나누기 제안 | |

### 모델 제안 `data/proposals/`

| 폴더 | 내용 |
|---|---|
| `foliage_box_v1/` | v14 상자, 잎 인스턴스 v1·v2, 비교 그림 |
| `plant_mask_leafunion_v1/` (677) | 잎 마스크를 합친 식물 마스크 제안 (C37) |
| `alocasia_organs_sam_v1/` | 주인님 선을 따라 낸 SAM 마스크 제안 (G1) |
| `organ_axial_g4r2_v1/`, `organ_axial_g4r3_v1/` | G4 모델의 잎자루 선 제안, 2차·3차 |

### 그 밖

| 폴더 | 종류 | 내용 |
|---|---|---|
| `data/crops/foliage_canopy_v1/` (3.1 GB, PNG 1,016장 + `crops.csv`) | 작업 파일 | 캐노피 조각. `crop_id` = `ph0001_c01` 꼴 |
| `data/features/` | 파생 | `plant_state*.csv`(포기·잎 색 값), `photo_correction.csv`, `h2_check.json` |

## 2. `runs/` (실행 기록, 읽기 전용)

| 폴더 | 무엇 | 크기 |
|---|---|---|
| `261123_foliage_leafseg_auto_draft` | 관엽 잎 분할 자동 초안, 상자 모델 보고(밤샘 실행) | 1.6 GB |
| `261123_sam_auto_alocasia_2026-07_08` | SAM 자동 마스크 Kaggle 묶음 | 39 MB |
| `261123_step3_cleanup_trial` | 마스크 정리·픽셀 제외 기준 시험 | |
| `261125_optuna_dashboard` | 하이퍼파라미터 탐색 기록 | |
| `261125_truss_v4_api` | 토마토 화방 v4 API 계약 | |
| `261126_plant_state` | 식물 마스크·상태 S1/S2 | 68 MB |
| `261128_correction_rf_v1`, `261129_correction_rf_v2` | 기준 없는 색·밝기 보정 | |
| `261129_organ_g0` … `261201_organ_g4r3` | 기관 G0–G4(샘플, 페이지, 깊이, 연결, 잎자루 학습·차수) | |
| `261202_alocasia_adhoc` | 사진 3장 즉석 분석(계약 없음) | |
| `261202_leaf_deviation_v2` | 잎 자기 편차 v2, 발표 그림 F1–F6 | 4.4 MB |

## 3. `models/` (가중치, git 제외)

| 항목 | 상태 | 크기 |
|---|---|---|
| `canopy_detector_v14/v0.1_human_v14/` (final + 5 folds) | registry `cv_only` | 202 MB |
| `leaf_box_detector_v14/v0.1_human_v14/` (final + 5 folds) | registry `cv_only` | 203 MB |
| `sam2.1_hiera_base_plus.pt` | 공개·미조정, sha256 은 `config.json` 에 | 309 MB |
| `registry.json` | 위 둘 + `h2_tomato`(unscored, Tomato 3D 폴더의 가중치를 가리킴) | |

등록되지 않은 가중치: G4 잎자루 모델 `C:/homefarm_data/homefarm_c_work/organ_g4r3/output/final.pt`(그리고 g4r2, fold 들). Depth Anything V2 Small 은 HF 캐시(`~/.cache/huggingface/hub`)에 있다.

## 4. OneDrive 밖 `C:/homefarm_data/homefarm_c_work/` (작업 파일)

| 폴더 | 크기 | 내용 |
|---|---|---|
| `manifest/` | 2.0 GB | 보정 작업 PNG (sRGB·보정본, 원본에서 다시 만듦) |
| `organ_g4/` | 1.2 GB | G4 교차검증 출력(fold 별 baseline·cldice `last.pt`, smoke 출력) |
| `organ_g4cv2/` | 469 MB | G4 재교차검증 출력 |
| `organ_g4r2/`, `organ_g4r3/` | 94·95 MB | 차수별 최종 모델 `final.pt` 와 추론 출력 |
| `organ_depth_v1/` | 132 MB | 깊이 지도 |
| `organ_page*`, `organ_check`, `organ_g3` | 작음 | 라벨·확인 페이지(다시 만들 수 있음). 페이지 답은 `data/labels/` 로 간다 |

## 5. Kaggle 비공개 데이터셋

`dolgfish/hfc-organs-g4-261130`, `dolgfish/hfc-organs-g4-train-261130`, `dolgfish/hfc-organs-g4cv2-261201`(labels.json 만). 그 밖의 묶음은 `docs/decisions.md` C38·C39 와 각 `runs/*/CONTRACT.md` 에 적혀 있다.

## 6. 앱 기록 `app_data/` (908 KB)

`farm.db`(식물 기록), `farm-backup-이전.json`(복원 직전 상태), `photos/2026-11/`(앱이 남긴 사진), `baseline_data_manifest.json`. `start_homefarm*.bat` 가 이 폴더를 쓴다.

## 7. `_ref/` (3 MB, 읽기 전용)

`non-competitive/` — 참고 자료.

## 다시 정리할 만한 곳 (지우지 않았다. 고를 것)

1. `C:/homefarm_data/.../organ_g4/` 의 fold·smoke 가중치(1.2 GB): 결과는 `runs/261130_organ_g4/` 에 숫자로 남아 있다.
2. `data/crops/foliage_canopy_v1/` (3.1 GB, OneDrive 동기화): 원본에서 다시 만들 수 있다. OneDrive 밖으로 옮기는 안.
3. `data/labels/foliage_leaf_mask/human/` 가 비어 있다. 답이 다른 곳(`plant_mask`)으로 옮겨 간 것인지 확인이 필요하다.
4. `data/phone/alocasia_2026-12-02/` 에 `photos.csv` 가 없다. 다른 세션과 같은 꼴로 만들지.
