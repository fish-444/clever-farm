# R1 방향 정리 — 모델 세션 인계 (2026-12-08)

보낸 곳: homefarm.D 세션 (R1 지시서 `CLI_PROMPT_CLEVER_GREEN_APP_DIRECTION_MODEL_CODE_REALIGN_R1_2026-12-08.md`).
근거: D `docs/decisions.md` D95–D98, C `docs/decisions.md` C53.

## 1. 모델 작업에 걸리는 결정 (소유자)

- 흐름 둘: **W-S 식물장 사진 = 등록만**, **W-P 한 식물 사진 = 분석 (`observations` 에 씀)**. 만나는 곳은 두 군데뿐 — 종류·모양이 측정 모델을 고르고, 잰 폭이 3D 크기를 정함.
- 모델 출력은 **제안**. 문턱값·판정은 소유자. 새 숫자가 필요하면 기존 값이나 이름 붙인 자리표시자를 쓰고 보고.
- 앱에 이미 있는 모델 4개로 충분 (Q1). W-P 먼저 (Q2). 무거운 분석은 뒤에서만, 기본 꺼짐 (Q5).
- **plant finder (O11)**: (c) 스위치 뒤, 기본 v14. 스위치는 아직 안 만듦. plant finder 상자는 **찾기·자리 배정에만**, 크기는 W-P v14 canopy 에서만 (6.7).
- **잎 마스크 다듬기 (O12)**: 지금은 (a) 붙이지 않음 (Kaggle 에서만). **사람 잎 마스크 20장 뒤** (c) 뒤에서 돌려 '제안'으로 저장.
- 사람 답 순서 (Q7): ① 잎 마스크 20장 → ② Roboflow 단계 확인 → ③ 다른 작물.
- 라이선스 (Q6): `licence`·`commercial_ok` 기록만. 사용은 비상업. 판정 안 함 — 라이선스 글이 허용할 때만 `yes`, 나머지 `unknown`. (`docs/model_list.md` §11, devmap 노드)
- Roboflow 교체 없음 (Q4). 잎 단계 제공자는 스위치로.

## 2. 동결 (`lane: research_frozen`)

petiole K2/G4, Depth Anything, DINOv2, h2_tomato, leaf box detector v2, 로컬 잎 단계 분류기 학습, R1 라벨을 넘는 canopy v2.
이 일들은 새로 시작하지 않음. 이미 있는 파일은 그대로 둠.

## 3. 코드 자리가 바뀐 것 (C 커밋 `eb8256f`, 브랜치 `wp-r1-realign`)

- 측정 경로 공용 패키지: `phone_analysis/measure/`
  - `photo.py` (`analyze_photo`, `detect_boxes`, `box_colour`, `PhotoError`), `v14.py` (`LocalV14Detector`, `StageJoinDetector`, `stage_detector()`), `service.py` (답 형식·`MeasureError`), `supabase_auth.py` (옛 `cg_auth`), `colour_post.py` (옛 `analysis/vision_postprocess`), `leafcolor/*`, `roboflow_common.py`·`roboflow_workflow.py`·`roboflow_model.py`
- 옛 이름은 한 줄 별칭 (`sys.modules[__name__] = 새 모듈`)으로 남아 있어 옛 import 는 그대로 동작. alocasia-farm 은 `_c_path.py` 로 C 루트를 `sys.path` 에 넣음 (`HOMEFARM_C_ROOT` 로 바꿀 수 있음).
- `mask_refine`·`raw_extract` 가 쓰는 이름은 어댑터(`providers/phone_analysis.py`)와 `main.py` 를 거쳐 그대로 닿음. mask_refine 테스트 6개 통과.
- 측정 코드를 고칠 때는 `phone_analysis/measure/` 를 고칠 것. 옛 파일(별칭)에 코드를 넣지 말 것.
- `models/registry.json` 은 바뀌지 않음.

## 4. D 쪽 (참고)

- 측정 주소가 D 서버 `POST /v1/measure` 로 옮겨감 (같은 형식·로그인). D 는 `HOMEFARM_C_PATH` 로 위 패키지를 불러옴 (복사 없음). 사진 8장으로 옮기기 전·후·D 값이 같음을 확인.
- `LEAF_STAGE_PROVIDER = roboflow | off` (`local` 은 자리만). 답에 `stage_status = ok | no_key | network_error | off`. 단계 때문에 5xx 를 내지 않음.

## 5. GitHub

`fish-444/clever-farm` `main` 에 `81230dd` 로 올림 (`sync_clever_farm.ps1`). 이 스크립트는 작업 폴더를 그대로 복사하므로, **C 의 아직 커밋 안 된 파일도 같이 올라감**: C50–C52, `model_list.md` §11, `model1/data_plan`, `model1/plant_finder_261208`, `model1/shape_suggest`, `model2/mask_refine`. 데이터·가중치·키는 빠짐 (스크립트 검사 통과).
로컬 `wp-r1-realign` 브랜치는 아직 C `main` 에 합치지 않음.
