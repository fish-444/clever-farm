# homefarm.D Phase 0 — 설계 제안 (2026-11-25, D11 반영: C 만)

제안이며 결정은 사용자가 합니다. 선택지가 있는 곳은 **추천안을 맨 앞에** 둡니다. 근거는 `00_survey.md` 의 절 번호로 가리킵니다.
기준: 주 지시서 §4 + D5–D10 + **D11 (우선)**. A 표·A 가져오기·A 대응표는 설계하지 않습니다 (D7·D8 보류).

---

## 1. C 의 앱을 D 로 가져오는 방법 (D1, D9)

D9 가 선택지 (a) "복사 후 C 쪽 동결" 을 골랐으므로 절차만 적습니다.

**언제:** "C 의 현재 단계가 완료 보고된 뒤". 조사 결과 C 앱 Phase 1 은 끝났고 (`LOG.md:169`, `C\README.md` 는 아직 "진행 예정"), C 에는 **아직 시작하지 않은 시연 단계 지시서** (`Downloads\CLI_PROMPT_HOMEFARM_C_DEMO_READY_CONNECT_ALL_MODELS_2026-11-25.md`) 가 있습니다. 이 지시서는 남은 앱 Phase 2–5 를 대신하고, 끝에 "C 의 현재 단계가 끝났는지" 보고하라고 합니다 (`00_survey.md` §1). → **추천: 시연 단계 완료 보고 뒤 복사** (질문 1).

**복사 단계 (D Phase 1):**
1. `C\alocasiafarm\alocasia-farm\` → `homefarm.D/app/` 복사. 빼는 것: `farm_env.*`, `farm.db`, `bench_data/`, `__pycache__/` (`C\alocasiafarm\CLAUDE.md` 의 커밋 금지 목록). 시연 단계가 만든 `docs/app_api.md` 는 `homefarm.D/docs/app_api.md` 로 함께.
2. 복사한 파일마다 원본 경로·크기·sha256·복사 시각을 `homefarm.D/app/COPIED_FROM_C.json` 에 기록.
3. 시작 스크립트 `homefarm.D/start_homefarm_d.bat` (+ `.sh`): 값은 **설정 파일** `homefarm.D/config/config.json` 에서 읽음 (D6). `FARM_DB = C:/homefarm_data/homefarm_d.db`, `PHOTO_DIR` (§2), `FARM_SNAPSHOT_DIR = homefarm.D/backups`, `--host 127.0.0.1` 명시, 포트는 C(8456)와 겹치지 않게 (제안 8457). 키는 파일에 안 씀 — 시연처럼 키가 필요하면 C36 방식 그대로 **터미널에서 넣은 값만** 넘기는 `start_homefarm_d_demo.bat` 를 따로 (질문 5).
4. 코드는 **고치지 않고** 테스트 기준선부터 맞춤 (§7).

**C 쪽 동결:** C 의 앱 폴더는 지우지 않고 그대로 둡니다 (C 의 기록·테스트 근거). 복사 뒤에는 C 쪽 앱 코드를 고치지 않습니다. C `README.md` 에 넣을 한 줄 (D Phase 1 에서, 승인 뒤): "앱은 YYYY-MM-DD 에 `homefarm.D/app/` 으로 옮겼습니다. 이 폴더의 앱은 동결본입니다."

**C 의 테스트:** 앱 테스트 (`test_*.py` 루프) 는 D 로 따라와 D 에서 돕니다. `homefarm.C` 의 `pytest` (`phone_analysis` 용, 마지막 141) 는 C 에 남습니다. `phone_analysis` 는 C 에 두고 D 가 부릅니다 (경로는 D 설정 `paths.homefarm_c_root`). 시연 단계가 만드는 `phone_analysis/providers/yolo_box.py` 도 C 쪽에 있으므로 그대로 C 에서 불러 씀.

**진행 중인 C 지시서:** 시연 단계는 C 에서 끝냅니다 (D9 — 복사 전에는 C 앱을 지금 상태로 두고 설계). 그 뒤의 앱 작업은 장소만 `homefarm.D/app/` 으로.

**`C\app_data\`:** 지금은 시험 식물 2개뿐 (`00_survey.md` §4). 시연 뒤 진짜 기록이 있으면 C 앱 `/api/backup` → D 앱 `/api/restore` (이미 있는 기능, 새 코드 없음). 없으면 빈 DB 로 시작 (질문 4). `C\app_data\` 자체는 그대로 둠.

## 2. 사진 위치 (D6 로 DB 위치는 정해짐)

앱이 저장하는 사진 = 올린 폰 사진·오버레이 (지금 `PHOTO_DIR`).

| 안 | 내용 | 장단점 |
|---|---|---|
| **(a) 추천** | 앱이 받는 사진은 `C:/homefarm_data/homefarm_d_photos/` (DB 옆, OneDrive 밖). C 의 기존 사진 (`C\data\phone\*\raw`) 은 **복사하지 않고 경로·sha256 만** | 복사본 없음, 열린 파일 동기화 충돌 없음. 단 OneDrive 밖이라 **동기화 백업이 없음** (JSON 백업은 사진을 담지 않음, `00_survey.md` §3) |
| (b) | 앱 사진을 OneDrive 안 `homefarm.D/app_photos/` | 동기화로 백업됨. 사진은 한 번 쓰고 안 바꾸므로 충돌 위험 낮음. 폴더가 커지면 동기화 부담 |
| (c) | C 의 기존 사진도 `C:/homefarm_data/` 로 복사 | 원본이 두 벌. 비추천 |

`backups/` 규칙: 한 번에 다 쓴 파일만 (임시 이름으로 쓰고 이름 바꾸기). DB 파일·`-journal`·`-wal` 은 절대 두지 않음.

## 3. 무엇이 어디서 원본인가 (D10)

| 데이터 | 원본 | DB |
|---|---|---|
| 식물, 물주기, 메모, 수동 수정, 별칭(§4-1) | **SQLite** | 원본, 백업 때 JSON + CSV |
| `phone_analysis` 를 따로 돌려 나온 표 (`C\data\features\*.csv`) | **C 의 CSV** | 다시 만들 수 있는 가져오기 (`imp_c_*`) |
| **앱이 사진을 올릴 때 계산한 값** (잎 수, 단계, `colour_box_*`, 화방 수 — 시연 단계부터) | 지금 앱은 `state` JSON 에 바로 저장 | 질문 2: (추천) 지금처럼 DB 에 두고 **백업 때마다 `observations.csv` 로 내보냄** — 앱의 저장 경로를 안 바꿈 / 다른 안: 앱이 먼저 CSV 에 쓰고 DB 는 가져오기 — §3-d 에 가장 가깝지만 앱 핵심 저장 코드를 바꿈 |

### 3-1. 백업과 CSV 내보내기 (D10)

- **언제:** ① 화면의 "백업" 버튼 ② 앱을 켤 때 마지막 백업이 24시간보다 오래면 한 번 (제안). 지금 `/api/backup` 은 브라우저 다운로드뿐이라, D 는 서버가 `backups/` 에 직접 쓰는 길을 하나 더함 (기존 다운로드는 그대로).
- **파일:** `homefarm.D/backups/farm-backup-YYYYMMDD-HHMM.json` (지금 형식 그대로) + 같은 이름 폴더에 CSV:

| CSV | 열 | 어디서 |
|---|---|---|
| `plants.csv` | `plant_id, name, crop, note, soil, leaf_type, manual, updated` | `state.plants` (`crop` 은 시연 단계에서 생김) |
| `water_log.csv` | `plant_id, watered_on` | `plants[*].water_log` |
| `observations.csv` | `source, plant_id, on, photo, engine, model_name, model_version, leaf_count, shoot_count, mature_count, old_count, size_class, canopy_cm, leaf_max_cm, stage_source, truss_count_visible, colour_box_*` , `src` (`manual`/분석) | `plants[*].growth_log` (+ 시연 단계 필드) |
| `corrections.csv` | `corrections` 표 전체 (§4) | 새 표 |
| `plant_aliases.csv` | `plant_aliases` 표 전체 (§4-1) | 새 표 |
| `users.csv` (D33, 2026-12-03) | `user_id, provider, provider_user_id, nickname, created_at, last_login_at` | `users` 표 (`docs/30_kakao_login.md` §2-3, §4). 토큰·시크릿은 표에 없음, 환경 변수는 백업 안 함 |

  파생값 (`next_water`, `days_until`, 상태 메모) 은 넣지 않음 (§3-d).

### 3-2. `phone_analysis` 표 가져오기, 다시 만들기

- `homefarm.D/app/importers/import_c_features.py`: `C\data\features\{photo_quality,canopy_features,leaf_features,plant_summary}.csv` 를 **읽기만**.
- 새 것을 아는 방법: `import_log` 의 (경로, sha256). 같으면 건너뜀, 바뀌면 그 파일에서 온 행을 지우고 한 트랜잭션에서 다시 넣음 → 몇 번 돌려도 같은 결과.
- 다시 만들기: `imp_*` 와 `import_log` 만 비우고 다시 가져옴. `state`·`corrections`·`plant_aliases` 는 안 건드림.
- 지금 이 CSV 들은 디스크에 없음 (`00_survey.md` §5) → 예시 CSV 로 시험.

## 4. 스키마 (C 만, DB 하나)

**기존 `state(key, value)` 와 7개 키는 이름·형식을 바꾸지 않습니다.** 새 표만 더합니다.

| 표 | 열 | 채우는 곳 |
|---|---|---|
| `import_log` | `file_path, sha256, bytes, mtime, rows, importer, importer_version, imported_at, status, message` | 가져오기 |
| `imp_c_canopy`, `imp_c_leaf`, `imp_c_plant_summary`, `imp_c_photo_quality` | **`source` (= `'C'`)**, `src_file, src_row` + C CSV 열을 **이름 그대로** (`features.py:59–87`) | `phone_analysis` CSV |
| `plant_aliases` | `plant_id, source, external_id, valid_from, valid_to, note, created_at` | 사람이 화면에서 (§4-1) |
| `corrections` (D10) | `id, target, target_key, field, original_value, corrected_value, corrected_by, corrected_at, note` | 화면의 수정. 원래 값은 원본 표에 그대로 |

상태 메모는 시연 단계의 `status.py` 가 기록에서 그때그때 계산하므로 표를 두지 않음 (파생값).

### 4-1. 식물 ID

- **D 식물 ID = 앱의 기존 식물 ID** (8자리 16진). C 전용 필드(`tom_01` 등)에 묶지 않음.
- `phone_analysis` 의 `plant_id` (`tom_01`…) 는 `plant_aliases` 의 한 행 (`source='C'`, `external_id='tom_01'`) 으로 사람이 이음. 자동 매칭 없음. 지금은 전부 `unknown` 이라 이을 행이 없음 (`00_survey.md` §6). 같은 (source, external_id) 기간이 겹치면 저장 거부.
- 수동 수정: 지금 앱의 PATCH 는 `plants` 의 맨 위 값을 덮어씀 (`00_survey.md` §3). 질문 3: (추천) 기존 필드는 그대로 두고 (C33 "기존 기능 유지", 이력은 `growth_log` 에 남음) **새로 더하는 값부터** `corrections` 로 / 다른 안: 기존 PATCH 도 `corrections` 로 바꿈 (기존 코드 수정).

### 4-2. A 를 나중에 꽂는 방법 (한 문단)

A 단계에서는 표를 **더하기만** 합니다: `imp_a_*` (센서·수위·사진) 에 `source='A'`, 같은 `import_log` 와 같은 다시 만들기 규칙. A 위치 → 식물 연결은 같은 `plant_aliases` 에 `source='A'` 행으로 (또는 D8 의 설정 파일로, 그때 정함). 식물 ID 가 C 필드에 묶여 있지 않고 C 표에 `source` 칸이 있으므로 기존 열 이름은 바뀌지 않습니다.

## 5. 화면 (C 만, 텍스트만)

| 화면 | 읽는 것 |
|---|---|
| 식물 목록 (기존) | `state.plants` |
| 식물 상세 — 시간순: 사진, 값 (엔진·모델 표시), 물주기, 메모, 상태 메모, 수정 표시 | `state.plants`, `corrections`, `imp_c_*` (`plant_aliases` 로 이어진 것), `status.py` |
| `phone_analysis` 표 보기 (세션별 canopy·잎 표) | `imp_c_*` |
| 가져오기 상태 ("가져오기"·"다시 만들기") | `import_log` |
| 백업 (마지막 시각, "백업", 기존 복원) | `backups/` |
| 기존 3D·스캔 화면 | `state` (그대로) |

제어 버튼 없음 (D4).

## 6. 단계 계획 (C 만, 각 단계 뒤 멈추고 보고)

| Phase | 내용 | 기존 코드에서 고치는 파일 |
|---|---|---|
| 1 | 앱을 그대로 D 로 복사, 설정 파일·시작 스크립트 (D6 경로), 테스트 기준선 | 없음 (새 파일만). C `README.md` 한 줄 (승인 시) |
| 2 | D 안에서 `phone_analysis` 연결 확인 + `imp_c_*` 가져오기. C Phase 2 조건 그대로: 사진 방향 먼저, 신뢰 줄 ("같은 기기·같은 장소 사진을 무작위로 나눈 점수"), `yolo_box` 가 `unscored`·공개 모델 거부·sha256 확인, "잠정 프로필". 시연 단계가 C 에서 이미 연결했다면 이 단계는 **D 에서 같은 결과가 나오는지 확인 + 가져오기**만 | `app/main.py` (가져오기 경로), `app/static/index.html` (표 보기) |
| 3 | 백업 때 `backups/` 에 JSON + CSV (§3-1), `corrections`·`plant_aliases` | `app/main.py` (백업 경로 하나 추가, 기존 `/api/backup` 은 그대로) |
| 4 | (따로 지시) homefarm A | — |

## 7. 테스트

- **기준선:** 복사 직후 `test_*.py` 루프가 **C 의 마지막 보고와 같아야** 함 (지금은 465 통과 + 기존 실패 3; 시연 단계 뒤에는 그 보고의 숫자). 다르면 멈추고 보고.
- **규칙 (C 추가 지시 §2.2):** 새 실패가 하나라도 생기면 멈춤. 기존 실패 3개는 고치지 않음.
- 새 테스트:
  - Phase 1: 시작 스크립트가 설정 파일의 DB·사진·백업 경로를 넘김, `127.0.0.1` 에만 묶임, 키가 파일에 없음, DB 가 OneDrive 안에 안 생김.
  - Phase 2: 같은 CSV 두 번 가져오기 = 행 수 같음; CSV 가 바뀌면 그 파일 행만 바뀜; 다시 만들기 후 같음; C 파일 해시가 가져오기 전후로 같음; C 의 시연 단계 테스트가 D 에서도 통과.
  - Phase 3: JSON + CSV 5개 생김, CSV 에 파생값 열 없음, `backups/` 에 DB·journal 파일 없음, 수정 뒤 원래 값 그대로, alias 기간 겹침 거부, 옛 백업 복원 그대로.

## 8. 열린 질문 → 보고서 §5
