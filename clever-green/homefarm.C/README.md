# homefarm.C — 폰 사진 식물 기록·관리

폰으로 찍은 사진으로 **식물마다 기록(로그)을 쌓고, 간단한 상태를 알려 주고, 관리(물주기·메모)를 돕는 프로그램**입니다.
7월에 만든 알로카시아 팜(`alocasia-farm`)을 고쳐서 만들고, 어제 만든 분석 코드(`phone_analysis/`)를 거기에 연결합니다. 토마토와 알로카시아를 다룹니다.

- **로그**: 사진을 올리면 포기를 찾아 잎 수, 보이는 화방 수(토마토), 잎 색 값을 날짜별로 남깁니다. 틀린 값은 직접 고칠 수 있고, 고친 값은 표시됩니다.
- **간단한 상태 분석**: 같은 포기의 이전 기록과 비교해 달라진 점(새 잎, 색 변화, 물 준 지 며칠)을 측정값과 함께 알려 줍니다. 병해 진단은 하지 않습니다.
- **식물 관리**: 물 준 날 기록, 다음 물주기 예정일, 메모.

> **목표 변경 (2026-11-24, 결정 C32).** 이전 목표는 "사진 한 장에서 포기별로 잎 색과 화방을 수치(CSV)로 남기는 것"이었습니다.
> 그때 만든 분석 코드(`phone_analysis/`)는 지우지 않고 이 프로그램의 분석 부분으로 그대로 씁니다.
> **방식 (결정 C33).** 앱은 새로 만들지 않고 `alocasiafarm/alocasia-farm/`(2026-11-24에 GitHub에서 받은 사본)을 고칩니다. 기존 기능은 지우지 않습니다.
> `data/` 의 사진·라벨·표는 수정하지 않습니다. 앱이 새로 만드는 기록은 `data/` 밖 별도 폴더에 둡니다.

그대로인 것: 보정은 없습니다. **면적은 픽셀, 색은 보정하지 않은 값**입니다.
공개 모델(SAM, YOLO COCO)의 출력은 사람이 확인할 라벨 **제안**으로만 쓰고, 결과는 우리 라벨로 학습한 모델이나 사람이 넣은 값에서만 나옵니다.

## 진행 상태

| 구분 | 내용 | 상태 |
|---|---|---|
| 앱 (`alocasiafarm/alocasia-farm/`) | 기존 기능 유지 + `phone_analysis` 연결 + 토마토 + 상태 알림 | Phase 0 완료(2026-11-24), **Phase 1 진행 예정** (지시서: `CLI_PROMPT_HOMEFARM_C_GOAL_CHANGE_LOG_STATUS_CARE_APP_2026-11-24` rev 2 + `CLI_ADDENDUM_HOMEFARM_C_APP_PHASE0_DECISIONS_GO_PHASE1_2026-11-24`) |
| 분석 코드 | 아래 "이전 목표의 다섯 단계"에서 만든 것 | 유지. 앱에서 불러 씀 |

아래 절들(설치, 사진 넣기, 라벨 만들기, 잎 색 표 등)은 분석 코드의 사용법이며 지금도 유효합니다.

### 이전 목표의 다섯 단계 (기록으로 남김)

| 단계 | 내용 | 상태 |
|---|---|---|
| 1 | 폴더, 설정, 참고 저장소 복제, 사진 ingest, 촬영 안내 | 완료 (2026-11-23) |
| 2 | 라벨 제안, 가운데 포기 규칙, 오버레이, 라벨 페이지, 분할 제안 | 코드 완료 (2026-11-23) |
| 3 | 잎 색 특징과 CSV 표, 폰 사진에서 H2 확인 | 코드 완료 (2026-11-23) |
| 4 | 세 모델의 계약(CONTRACT)과 Kaggle 커널 | 앱에 필요한 만큼만. 나머지는 보류 |
| 5 | held-out 평가 1회, 모델 등록부, 한 줄 실행 | 앱으로 대체 |

## 설치

```
pip install -r requirements.txt
```

## 사진 넣기

```
python -m phone_analysis.new_session --config config/config.json
```
→ `data/phone/<session_id>/raw/` 에 원본 사진을 넣고 `photos.csv` 를 채운 뒤

```
python -m phone_analysis.ingest --config config/config.json --session <session_id>
```

명령마다 JSON 한 줄을 출력합니다. 종료 코드: 0 정상, 1 사진 없음·열리지 않음, 4 설정이나 `photos.csv` 오류.

ingest가 하는 일은 이것뿐입니다: `photos.csv` 필수 칸 확인, 새 품종을 `config.json` 의 `cultivars` 에 저장(같은 품종에 다른 그룹이면 멈춤), 사진 크기와 EXIF를 `photos_meta.json` 에 기록. `raw/` 는 건드리지 않습니다.

## 라벨 만들기 (Step 2)

```
python -m phone_analysis.propose       --config config/config.json --task <task> --source <세션 또는 export>
python -m phone_analysis.label_page    --config config/config.json --task <task>
   → data/labels/<task>/page/index.html 을 Chrome/Edge로 열고 human 폴더를 연결해 라벨
python -m phone_analysis.export_labels --config config/config.json --task <task>
python -m phone_analysis.split         --config config/config.json
```

`<task>`: `tomato_boxes`(화방·캐노피 박스), `tomato_leaf_check`(H2 소엽 마스크 확인), `foliage_leaf_mask`(알로카시아 잎 마스크).
자세한 순서는 `docs/labelling.md`, 분할과 기준 제안은 `docs/split_proposal.md` 에 있습니다.

## 예전 알로카시아 사진 넣기 (포기를 모르는 사진)

```
(원본을 data/phone/alocasia_2026-07_08/raw/ 에 넣은 뒤)
python -m phone_analysis.fill_photos_csv --config config/config.json --session alocasia_2026-07_08 --crop foliage --plant-id unknown
python -m phone_analysis.ingest          --config config/config.json --session alocasia_2026-07_08
python -m phone_analysis.kaggle_sam_auto --config config/config.json --source alocasia_2026-07_08
   → runs/<pack_id>/README_KO.md 의 순서대로 Kaggle에 올려 실행하고 output/ 을 내려받음
python -m phone_analysis.propose    --config config/config.json --task foliage_leaf_mask --source alocasia_2026-07_08 --masks-from runs/<pack_id>/output
python -m phone_analysis.label_page --config config/config.json --task foliage_leaf_mask
```

`plant_id = unknown` 인 사진은 학습 전용이고, 그룹은 라벨 페이지에서 지정합니다.
Roboflow `canopy seg` 의 포기 윤곽은 `python -m phone_analysis.locate_crops --config config/config.json --export canopy-seg_v1 --session alocasia_2026-07_08` 로 원본 사진에서 위치를 찾아 `data/roboflow/canopy_boxes.json` 에 둡니다. `propose` 가 그 상자를 canopy 제안으로 넣습니다(`docs/roboflow_exports.md`).

## 토마토 트레이 사진 넣기

```
(JPG 90장을 data/phone/tomato_tray_2026-10/raw/ 에 넣은 뒤)
python -m phone_analysis.fill_photos_csv --config config/config.json --session tomato_tray_2026-10 --crop tomato --plant-id unknown ^
  --phone-model unknown --source-tag cropped_square_copy --name-regex "^(?P<series>S\d+)_(?P<date>\d{8})_(?P<time>\d{4})_(?P<tray_pos>\d)_IMG_\d+$"
python -m phone_analysis.ingest     --config config/config.json --session tomato_tray_2026-10
python -m phone_analysis.propose    --config config/config.json --task tomato_boxes --source tomato_tray_2026-10
python -m phone_analysis.label_page --config config/config.json --task tomato_boxes
```

파일 이름에서 날짜·시각과 자리 번호(`tray_pos`)를 읽습니다. 자리 번호 1·2·3, 4·5·6, 7·8·9는 각각 한 트레이를 겹쳐 찍은 세 장이라, 채점은 **트레이 묶음 3겹 교차검증**으로 합니다(`docs/split_proposal.md`). 따로 떼어 두는 held-out 세트는 없습니다.

## 분석 범위 (사진 분류별, 추가 지시 A4)

분석 범위는 두 가지입니다. `all_canopies` 는 사진에서 찾은 canopy마다 따로 분석하고, `centre_only` 는 사진 가운데 포기만 분석합니다. 어느 쪽을 쓸지는 이 순서로 정합니다.

1. 명령의 `--mode` (`propose`, `export_labels`, `features`)
2. `config.json` 의 `analysis.dev_override` — 개발 중에는 `all_canopies` (모든 분류에 적용). 배포할 때 `null` 로 바꿉니다.
3. `analysis.mode_by_class` — 사진 분류(`photos.csv` 의 `photo_class`)별: 개별 사진(`tomato_individual`, `foliage_individual`)은 `centre_only`, 전체 사진(`tomato_whole`, `foliage_whole`)은 `all_canopies`.
4. 분류가 비어 있는 사진은 `centre_only`.

잎이 어느 canopy 것인지는 두 범위에서 같은 규칙으로 정합니다. 그래서 `centre_only` 결과는 `all_canopies` 결과에서 `is_centre = true` 인 행과 같습니다.

`photo_class` 는 사진 분류 결과(`data/sorted/manifest.csv`)에서 가져옵니다. 이미 값이 있는 칸은 바꾸지 않습니다.

```
python -m phone_analysis.catch_up --config config/config.json --session <session_id>
```

`foliage_whole` 사진은 **스냅숏**입니다(A5). 사진 한 장씩 따로 분석하고, `plant_id` 가 없으며, 날짜 간 변화 값을 내지 않습니다(이유 `snapshot_no_plant_id`).

## 잎 색 표 만들기 (Step 3)

```
python -m phone_analysis.features --config config/config.json --session <session_id> --masks human
python -m phone_analysis.features --config config/config.json --session <session_id> --masks h2_tomato
python -m phone_analysis.h2_check --config config/config.json
```

- `--masks human`: 라벨 페이지에서 승인한 마스크. `--masks <모델 이름>`: `models/registry.json` 에 버전과 함께 등록된 모델의 제안.
- 결과는 `data/features/photo_quality.csv`(사진 품질, 기록만), `canopy_features.csv`(사진의 canopy마다 한 줄), `leaf_features.csv`, `plant_summary.csv`(`plant_id` 가 있는 포기만). 실행마다 `runs/<run_id>/CONTRACT.md` 에 쓴 값이 먼저 적힙니다.
- **두 갈래**: 숫자는 전부 `data/work/<session>/srgb/` 의 sRGB PNG(방향 적용, 색 프로파일만 sRGB로 변환)에서 읽습니다. 모델에는 밝기를 고른 사본을 줄 수 있지만(`segcopy`, 기본 꺼짐) 그 사본에서는 아무 숫자도 읽지 않습니다.
- 알로카시아의 그룹(무늬종/비무늬종)은 **canopy마다** 라벨 페이지에서 정한 값을 씁니다. 그룹이 없는 canopy는 canopy 줄만 나오고(`group_unknown`) 잎 줄은 없습니다.
- 모든 표의 줄에는 그 수준의 ID가 들어 있습니다(COMMON §3): 사진 수준은 `photo_class`, `phone_make`, `phone_model`, canopy·잎 수준은 여기에 `plant_id`, `canopy_id`, `is_centre`, `tray_id`, `tray_group`.
- 아직 없는 것: canopy 마스크(canopy는 상자로만 다룹니다), `truss_count_visible`(화방 검출기가 있어야 함), `area_ratio_first`·`g_rel_diff_first`(정의를 여쭤봐야 함). `docs/decisions.md` 에 적었습니다.
- 색은 보정하지 않은 값(`colour_level = uncorrected`)이고 모양은 픽셀입니다. 모든 숫자는 추정값입니다.
- `h2_check` 는 `tomato_leaf_check` 답의 비율을 필터 전후로 냅니다. 게이트가 확정되지 않았으면 판정 없이 비율만 냅니다.

## 기준물 없는 색·밝기 보정 (C38)

```
python -m phone_analysis.correct --config config/config.json --session <session_id> [--photo <photo_id> ...]
```

- 세 번째 이미지 갈래입니다. 사진 자체에서 조명을 **추정**해 화이트밸런스와 노출을 맞춘 PNG와 `<photo>.correction.json` 을 `paths.correction_work_root`(OneDrive 밖) 아래에 만듭니다. `colour_level = corrected_reference_free_v1` 이며 참값이나 교정된 색이 아닙니다.
- 보정하지 않은 sRGB 이미지와 기존 표·런은 바뀌지 않습니다. 다른 도구는 `correct.load(session, photo, source="corrected")` 로 요청할 때만 보정 이미지를 읽습니다.
- `--session manifest` 는 `data/sorted/manifest.csv` 의 사진(`photo_id` = `file_id`)입니다. `--photo` 가 없으면 세션 전체를 만듭니다(12MP 한 장에 PNG 두 개, 약 25 MB).
- 값은 `config.json` 의 `correction` 과 `runs/<run_id>/CONTRACT.md` 에 먼저 적힙니다. 값을 바꾸려면 새 `run_id` 입니다. 검증은 `python -m phone_analysis.correct_validate <survey|synthetic|board|features|sheet>`, 형식은 `docs/data_formats.md`.

## 잎자루·밑동 표시와 골격 (C39, G1)

```
python -m phone_analysis.organs sample   # 처음 한 번: CONTRACT.md + 항목 31개
python -m phone_analysis.organs page     # 페이지 만들기 (C:/homefarm_data/homefarm_c_work/organ_page/index.html)
C:\Users\sho36\.venvs\homefarm_c\Scripts\python.exe -m phone_analysis.organs sam     # 저장된 선을 따라 SAM 제안
C:\Users\sho36\.venvs\homefarm_c\Scripts\python.exe -m phone_analysis.organs graph   # 골격과 그래프
```

- 표시 방법: `docs/organ_labelling.md`. 페이지는 Chrome·Edge에서 열고 `data/labels` 폴더를 연결합니다.
- 학습된 모델은 아직 없습니다. 축 기관 마스크는 소유자가 그린 선이나 소유자가 받은 SAM 제안입니다.
- `sam`, `graph` 와 골격 테스트는 skan이 있는 `.venvs/homefarm_c` 로 돌립니다.

## 깊이 (C39, G2)

```
C:\Users\sho36\.venvs\homefarm_c\Scripts\python.exe -m phone_analysis.organ_depth run      # 잎자루가 잘 보이는 50장, 한 장씩(끝난 사진은 건너뜀)
C:\Users\sho36\.venvs\homefarm_c\Scripts\python.exe -m phone_analysis.organ_depth sample   # 소유자 선을 따라 깊이 표본
C:\Users\sho36\.venvs\homefarm_c\Scripts\python.exe -m phone_analysis.organ_depth sheet    # 사진·깊이 미리보기 묶음
```

- Depth Anything V2 Small(Apache-2.0)의 **상대 역깊이**입니다. 클수록 가깝습니다.
- 단위가 없고, 사진끼리 비교할 수 없습니다.
- 모든 값은 검증 전 모델 추정입니다. 형식은 `docs/data_formats.md` 에 있습니다.

## 연결·앞뒤 가설과 확인 페이지 (C39, G3)

```
C:\Users\sho36\.venvs\homefarm_c\Scripts\python.exe -m phone_analysis.organ_attach run     # 연결 가설, 겹친 곳 깊이 값, 기울기 자료 (입력이 같으면 다시 계산하지 않음)
C:\Users\sho36\.venvs\homefarm_c\Scripts\python.exe -m phone_analysis.organ_attach page    # 확인 페이지 (C:/homefarm_data/homefarm_c_work/organ_check/index.html)
C:\Users\sho36\.venvs\homefarm_c\Scripts\python.exe -m phone_analysis.organ_attach score   # 소유자 답과 비교 (숫자만)
```

- 학습된 부분은 없습니다. 연결은 모두 근거 성분이 붙은 가설입니다. 앞뒤는 값만 있고 판정은 없습니다.
- 확인 페이지 사용법은 `docs/organ_labelling.md` 에 있습니다.

## 사진 1장 → JSON 1개 (식물장 스캔, homefarm D29용)

```
C:\Users\sho36\.venvs\homefarm_c\Scripts\python.exe -m phone_analysis.organ_pipeline <사진> [--photo-id ph0244] [--out 결과.json]
```

- 포기, 잎, 깊이 순서, 앞뒤를 내보냅니다. 잎자루는 소유자 표시가 있을 때만 나오고, 없으면 `not_available: needs trained model` 입니다.
- 형식은 `docs/app_api.md` §6에 있습니다.

## 잎자루 모델 학습 준비 (C39, G4)

```
C:\Users\sho36\.venvs\homefarm_c\Scripts\python.exe -m phone_analysis.organ_g4 prepare            # 묶음, 데이터셋 폴더, 커널 폴더
C:\Users\sho36\.venvs\homefarm_c\Scripts\python.exe -m phone_analysis.organ_g4 collect <출력 폴더>  # 학습 뒤 숫자만 runs/ 로
```

- 실행 순서는 `runs/261130_organ_g4/HOW_TO_RUN.md` 에 있습니다. 학습은 소유자가 시작합니다.

## 이 PC에서 SAM 돌리기

`propose` 의 `foliage_leaf_mask`(SAM 2.1)와 `tomato_leaf_check`(H2)는 torch, torchvision, sam2, ultralytics가 필요합니다. 기본 파이썬에는 torchvision과 ultralytics가 없어서, OneDrive 밖에 따로 만든 환경으로 돌립니다.

```
C:\Users\sho36\.venvs\homefarm_c\Scripts\python.exe -m phone_analysis.propose --config config/config.json --task foliage_leaf_mask --source <...>
```

- 이 환경은 기본 파이썬의 패키지를 그대로 보고(`--system-site-packages`), torchvision과 ultralytics만 더 들어 있습니다. 지우려면 `C:\Users\sho36\.venvs\homefarm_c` 폴더를 지우면 됩니다.
- sam2 코드는 Tomato 3D 폴더에 이미 있는 것을 읽기만 합니다(`config.json` 의 `providers.sam.repository`).
- 공개 SAM 2.1 base+ 가중치는 `models/sam2.1_hiera_base_plus.pt` 에 있습니다(git 제외). H2 가중치 두 개는 Tomato 3D 폴더의 것을 그대로 가리킵니다.
- 나머지 명령(`label_page`, `export_labels`, `split`, `ingest`, 테스트)은 기본 파이썬으로 됩니다.

## 앱 실행

앱은 `alocasiafarm/alocasia-farm/` 에 있고, 기록은 `app_data/`(farm.db, photos/)에 남습니다. 주소는 두 스크립트 모두 `http://127.0.0.1:8456` 입니다(`HOMEFARM_PORT` 로 바꿈).

| 스크립트 | 엔진 | 키 |
|---|---|---|
| `start_homefarm.bat` / `.sh` | 데모(가짜 상자). 화면과 기록 기능만 볼 때 | 쓰지 않음 |
| `start_homefarm_demo.bat` / `.sh` | **시연용.** 알로카시아 = 이 PC의 v14 탐지기(포기·잎 수) + Roboflow 7월 모델(잎 단계), 토마토 = Roboflow `tomato_top_nonboard` v4(보이는 꽃 화방) | 터미널에서 먼저 지정 |

시연용 키는 파일에 적지 않고, 스크립트를 실행할 창에서 먼저 지정합니다.

```
set ROBOFLOW_API_KEY=...            (작업 공간 -ndul9, 토마토 v4)
set ROBOFLOW_API_KEY_ALOCASIA=...   (작업 공간 s-workspace-br86f, 7월 모델)
alocasiafarm\alocasia-farm\start_homefarm_demo.bat
```

- 키가 없거나 네트워크가 안 되면 그 값만 "연결 안 됨"으로 나오고(단계 구분 없음, 화방 직접 입력) 나머지는 그대로 돕니다.
- 첫 사진 분석은 모델을 불러오느라 1분쯤 걸립니다.
- 시연 순서는 `docs/demo_checklist.md`, 화면이 부르는 주소와 값은 `docs/app_api.md` 에 있습니다.
- 토마토 잎 수는 직접 넣지 않습니다(C40). 자동으로 셀 수 있을 때까지 "측정 안 함"이고, 예전에 넣은 값은 "이전 직접 입력값"으로만 보입니다.

### 앱이 쓰는 설정값 (C40 Part A)

새 설정 화면은 없습니다. 시연 엔진(`FARM_ENGINE=phone_analysis`)으로 켜면 `GET /api/engine` 의 `settings` 에 지금 쓰는 값과 출처(`env` = 환경변수 또는 `farm_env` 파일, `default` = 코드 기본값, `config` = 설정 파일)가 나옵니다. 바꾸려면 실행 창에서 `set 이름=값` 을 한 뒤 앱을 다시 켭니다.

| 설정 | 정하는 곳 | 기본값 | 바꾸면 달라지는 것 | 확정 |
|---|---|---|---|---|
| `CONFIDENCE` | 환경변수 | 25 (%) | v14 포기·잎 상자 탐지의 최소 신뢰도. 낮추면 잎을 더 많이 잡음 | 아님 (시연값) |
| `FARM_CANOPY_MODEL` / `FARM_LEAF_MODEL` | 환경변수 | `canopy_detector_v14` / `leaf_box_detector_v14` | 쓸 등록 모델 이름 (`models/registry.json`) | — |
| `FARM_STAGE_JOIN_IOU` | 환경변수 | 0.3 | 로컬 잎 상자와 Roboflow 단계 상자를 같은 잎으로 볼 겹침 | 아님 (시연값) |
| `TRUSS_V4_CONFIDENCE` | 환경변수 | 0.20 | 토마토 화방 v4 를 셀 최소 신뢰도 | 아님 (시연값) |
| `LEAF_SMALL_CM` / `LEAF_LARGE_CM` | 환경변수 | 8 / 16 cm | 포기 폭을 못 잡았을 때 가장 큰 잎 길이로 소·중·대품 | 아님 |
| `CANOPY_SMALL_CM` / `CANOPY_LARGE_CM` | 환경변수 | 12 / 22 cm | 포기 폭으로 소·중·대품 | 아님 |
| `WATER_DRY_DAYS` | 환경변수 | 3 일 | 물 준 뒤 이 일수를 넘기면 마름 위험 표시 | 아님 |
| `WATER_FALLBACK_DAYS` | 환경변수 | `WATER_DRY_DAYS` 와 같음 | 프로필도 기록도 없을 때의 물주기 간격 | 아님 |
| `WATER_PROFILE` | 환경변수 | `water_profile.json` (없음 → 잠정 프로필: 기본 5일, 달마다 3–8일) | 달별 물주기 간격 | 아님 (잠정) |
| `FARM_ORGAN` | 환경변수 | `off` | `on` 이면 "잎 쏠림"(잎 마스크 무게중심, `FARM_LEAF_MASK=sam` 필요)과, 소유자 잎자루 선이 있는 원본 사진에서만 파이프라인 기울기 값 | — |
| `FARM_LEAF_MASK` | 환경변수 | `off` (시연 스크립트는 `sam`) | `sam` 이면 센 잎마다 SAM 2.1 마스크(제안)를 만들어 잎 자기 편차를 잼. 사진 한 장에 몇 초 더 | — |
| 잎 자기 편차 `leaf_deviation` | `config/plant_state.json` | v2.1: T_L 10, T_a 8, T_b 8, 노랑 색상각 3°, T_c 8, 빨강 색상각 15° | 노랑·갈색·연해짐·무늬/광택·그늘 분류. 상태 알림은 값만 보여 줌 | 아님 (`proposed`) |

`start_homefarm_demo.bat` 은 `FARM_LEAF_MASK=sam`(창에서 따로 정하지 않았을 때) 말고는 위 값을 지정하지 않습니다. 앱은 켤 때 앱 폴더의 `farm_env.bat` 에서 환경에 없는 값을 읽어 오므로, 그 파일에 적힌 값이 있으면 그것이 쓰입니다(출처 `env`, `via: farm_env 파일`).

## 테스트

```
python -m pytest -q
```

앱 테스트는 앱 폴더에서 따로 돌립니다: `cd alocasiafarm/alocasia-farm` 뒤 `python -m pytest -q -p no:cacheprovider`.

## 알려진 문제

- 앱에서 잎 마스크(SAM)를 먼저 불러오면 깊이 모델(transformers)이 SAM 전용 runtime 폴더의 `tqdm` 을 읽다 `OSError 22` 로 멈춘다. `providers/organ.py::_load_pipeline` 이 깊이 모델을 불러오는 동안만 그 폴더를 경로에서 빼고 `tqdm` 을 다시 읽는 임시 우회(`shortcut:`)를 쓴다. sam2 를 가상환경에 설치하면 지운다.

## 문서

- `docs/phone_capture.md` — 촬영 안내, `photos.csv` 채우는 법
- `docs/labelling.md` — 라벨 작업 순서와 페이지 사용법
- `docs/split_proposal.md` — 교차검증 겹과 기준 제안 (소유자 확정 전)
- `docs/results.md` — 결과 기록과, 비교하지 않는 것
- `docs/ref_alocasia_farm.md` — 참고 저장소에서 읽은 위치
- `docs/roboflow_exports.md` — Roboflow에서 받은 것과 못 받은 것
- `docs/data_formats.md` — 폴더와 파일 형식
- `docs/decisions.md` — 결정 기록 (C1–)
- `docs/app_api.md` — 앱의 JSON 주소와 값 (homefarm.D 화면이 부를 것)
- `docs/demo_checklist.md` — 시연 순서와 값의 출처·한계
- `docs/truss_labelling_rules.md` — 화방 라벨 규칙

## 폴더

```
phone_analysis/   코드 (ingest, propose, centre_plant, overlay, label_page, export_labels, split, providers/ …)
config/           config.json, config.example.json, config.schema.json
docs/  tests/
data/             사진과 결과 (git 제외)
models/           registry.json (모델 파일 *.pt 는 git 제외)
runs/             실행 폴더와 CONTRACT.md (git 제외)
_ref/             참고용 복제본, 읽기 전용 (git 제외)
alocasiafarm/     앱. alocasia-farm 사본, 여기를 고칩니다 (alocasia-farm/, light-sim/)
app_data/         앱 기록 (farm.db, photos/) — 앱을 처음 켤 때 생김
```
