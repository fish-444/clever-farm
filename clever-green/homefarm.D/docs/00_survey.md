# homefarm.D Phase 0 — 조사 (2026-11-25, D11 반영: C 만)

읽기만 했습니다. A·C·`data/`·`docs/` 의 파일은 하나도 바꾸지 않았습니다. `farm.db` 는 OneDrive 밖 임시 폴더로 복사해 그 사본의 스키마만 읽었습니다.
경로 약어: `A\` = `홈팜\homefarm.A\`, `C\` = `홈팜\homefarm.C\`, `APP\` = `C\alocasiafarm\alocasia-farm\`.

## 0. 시작 절차에서 확인한 것

| 항목 | 결과 |
|---|---|
| `공통규약.md`, `현황.md`, `handoff/LOG.md` 마지막 5줄 | 읽음 (`현황.md` 는 2026-09-11 이후 갱신 없음 — A·C·D 내용 없음) |
| `A\CLAUDE.md` (`@AGENTS.md`), `A\AGENTS.md` | 읽음 |
| `C\CLAUDE.md`, `C\AGENTS.md` | **없음.** 하위에 `C\alocasiafarm\CLAUDE.md` 하나 (main 브랜치 작업, 테스트 루프 + `bench_real.py`, `farm_env.*`·`farm.db`·`bench_data/` 커밋 금지). `C\_ref\non-competitive\CLAUDE.md` 는 같은 내용 |
| 지시서와 다른 점 | ① 지시서의 A 촬영 시각 09:30·17:30 ≠ A 설정 `capture.times = 12:00,15:00,18:00,21:00` (부록). ② "잠정 프로필" 은 C 문서·코드와 C 앱 지시서 rev 2·추가 지시에는 없고, C 의 새 지시서 `Downloads\CLI_PROMPT_HOMEFARM_C_DEMO_READY_CONNECT_ALL_MODELS_2026-11-25.md:22,72` 에 있음 (알로카시아 물주기 예정일 옆 표시). ③ 공통규약은 결정을 `docs/90_결정기록.md` 에 쓰라고 하지만 지시서는 `homefarm.D/docs/decisions.md` — A·C 와 같은 방식이라 지시서를 따름 |

---

## C (앱 + 분석)

### 1. C 앱 단계 상태

| 단계 | 상태 | 근거 |
|---|---|---|
| Phase 0 | 완료 (2026-11-24) | `handoff/LOG.md:168`, `C\docs\decisions.md:333` (C34) |
| Phase 1 | **완료 (2026-11-24 ~23:55), LOG 에만 기록** | `handoff/LOG.md:169`. `C\README.md:22` 는 아직 "Phase 1 진행 예정" (README 수정 시각 11-24 22:28, 갱신 안 됨). `decisions.md` 에는 Phase 1 항목 없음 (문서는 Phase 5 에서) |
| Phase 2 (phone_analysis 연결) | 열림, 시작 안 함. 추가 지시 §3 에서 "원칙상 승인", 사용자 지시 대기 | `providers/phone_analysis.py`·`status.py` 없음; `colour_box`·`stage_source`·`FARM_ENGINE` 은 코드에 없음 (`test_homefarm_start.py:83,144,155` 의 "없다" 확인만) |
| Phase 3–5 | 열림 | 같음 |
| **C 시연 단계 (새 지시서)** | **아직 시작 안 함.** `Downloads\CLI_PROMPT_HOMEFARM_C_DEMO_READY_CONNECT_ALL_MODELS_2026-11-25.md` (11-25 15:53) 가 "남은 앱 Phase 2–5 를 지금은 대신한다". 로컬 v14 검출기 + 7월 Roboflow 단계 모델 + 토마토 v4 화방 API + `status.py` + EXIF 방향 + D 를 위한 `docs/app_api.md`. 끝에 "C 의 현재 단계가 끝났는지" 보고하라고 적힘 (D9 복사 시점) | 파일 시각; C 앱에 `status.py`·`docs/app_api.md` 없음 |

반쯤 고친 파일: **없음.** 받은 시각(11-24 21:50) 이후 바뀐 파일은 Phase 1 의 5개뿐 (`farm_env.bat` 22:54, `main.py` 23:43, `start_homefarm.sh` 23:43, `start_homefarm.bat` 23:44, `test_homefarm_start.py` 23:44). C 와 앱 폴더 모두 git 저장소가 아님.

### 2. alocasia-farm 앱

| 항목 | 값 |
|---|---|
| 진입점 | `APP\main.py` FastAPI `app` (`main.py:213`) |
| 시작 | `APP\start_homefarm.bat` (또는 `.sh`) → `"%HOMEFARM_PYTHON%" -m uvicorn main:app --port %PORT%`. 파이썬 기본값 `%USERPROFILE%\.venvs\homefarm_c\Scripts\python.exe` |
| 포트 | 8456 (`HOMEFARM_PORT` 로 바꿈). 원래 `start.bat` 은 8123/8234/8345 |
| 시작 스크립트가 넣는 환경변수 | `HOMEFARM_C_ROOT`, `FARM_DB=%APP_DATA%\farm.db`, `PHOTO_DIR=%APP_DATA%\photos`, `FARM_SNAPSHOT_DIR=%APP_DATA%`, `ROBOFLOW_API_KEY=` (비움), `PYTHONDONTWRITEBYTECODE=1`, 선택 `FARM_NOBROWSER` |
| main.py 가 읽는 것 | `FARM_DB` (`:266`, 기본 `farm.db`), `PHOTO_DIR` (`:279`), `FARM_SNAPSHOT_DIR` (`:2533`, Phase 1 item 4, 없으면 실행 폴더), 조정값 `SCAN_KEEP`·`PHOTO_KEEP`·`WATER_DRY_DAYS`·`CANOPY_*`·`LEAF_*` 등 |
| 엔진 | `APP\providers\__init__.py:90–126`: `ROBOFLOW_*`, `MODEL_PATH`, `USE_LOCAL`, `ENABLE_COLOR_POSTPROCESS`, `CONFIDENCE`. `FARM_ENGINE` 없음. 키 없으면 데모 엔진 |
| 정적 파일 | `APP\static\index.html`, `three.min.js`, `OrbitControls.js` (`/static`, `main.py:3142`; `/` → index.html `:1726`) |
| 테스트 | 앱 폴더에서 `for f in test_*.py; do python "$f"; done` (venv 파이썬). 마지막 보고 (`LOG.md:169`): 기준 461 중 458 통과 + 기존 실패 3 (leafcolor_associate 12.39; leafcolor_integration ×2, R mean 199.4) → Phase 1 뒤 **465 통과 + 같은 3 실패**. `C\` 의 `pytest -q` 는 마지막 보고 141 통과 (`LOG.md:175`) |

### 3. DB (코드 기준)

표는 **하나**: `CREATE TABLE IF NOT EXISTS state(key TEXT PRIMARY KEY, value TEXT)` (`main.py:285`). 값은 JSON 덩어리, 쓰기 `save_state` (`:289–306`), 읽기 `load_state` (`:309–328`). 키 7개:

| 키 | 모양 | 필드 (측정 / 수동 / 파생) |
|---|---|---|
| `plants` | dict id(8자리 16진)→객체 | **측정** (`analyze_top`/`analyze_metrics` `:1503–1576`): `top_leaf_size`, `top_leaf_pct`, `size_class`, `leaf_max_cm`, `canopy_cm`, `leaf_count`, `shoot_count`, `mature_count`, `old_count`, `overlap_count`, `overlap_density`, `empty`, `thumb`. **수동**: `name`, `note`(메모), `soil`, `leaf_type`, `rot`, `pos`/`x`/`z`, `water_log`(날짜), `manual`. PATCH `/api/plants/{pid}` (`:2754–2833`) 로 크기·단계 수를 고치면 `manual=True` + `growth_log` 에 `src:"manual"` 행. **파생**: `last_watered`, `days_since_watered`, `next_water`, `days_until`, `interval_days`, `basis`, `own_interval_days`, `soil_dry` (`_augment_water` `:2352`), `leaf_ids`, `ambiguous_ids`, `new_leaf_ids`, `gone_leaf_ids`, `new_leaves`, `leaf_log`, `growth_log` (`:2324–2347`), `photo_log[{on,rel,src}]`, `photo`, `updated` |
| `leaves` | dict `lf_xxxxxxxx`→객체 (`:1446–1460`) | 측정: `stage`, `centroid_uv`, `conf`, `bbox_px`, `mask_id`. 파생: `long_side_cm`, `pot_slot`, `ambiguous`, `assign{}`, `first_seen`, `last_seen`, `seen`, `stage_since`, `scan_id`, `plant_id`. 수동: `manual` (잎 옮김 `:3108`). 색 저장 없음 |
| `pots` | list `{i,u,v,slot}` | 수동 (`:1793`) |
| `leaf_fixes` | list `{u,v,pot_slot}` | 수동 (`:3113`) |
| `env` | `{lights:[{side,x,y,z,power,angle}]}` | 수동 |
| `scans` | list `{id,at,rel,plants,kind}` | 시스템 (`:1665`) |
| `calib` | `{corners,at,w_cm,d_cm}` | 수동 (`:2610`) |

주의: PATCH 수정은 `plants` 의 맨 위 값(`size_class` 등)을 **덮어씁니다.** 측정 이력은 `growth_log` 에 남지만, "원래 값을 그대로 두고 고친 값은 따로" (D10) 와는 다릅니다.

백업: GET `/api/backup` → 브라우저 다운로드 `farm-backup-YYYYMMDD-HHMM.json` `{kind:"alocasia-farm-backup", version:1, at, counts, note, state:{7키}}`. **사진은 안 들어감** (`:2498–2560`). 복원: POST `/api/restore` (파일), 이전 상태를 `<FARM_SNAPSHOT_DIR>/farm-backup-이전.json` 에 남기고 7키 교체 (`:2516–2571`). 다른 가져오기는 없음 (C34 #7: 만들지 않음).

### 4. `C\app_data\`

| 파일 | 크기 |
|---|---|
| `baseline_data_manifest.json` | 817,964 B |
| `farm.db` | 45,056 B |
| `farm-backup-이전.json` | 13,113 B (Phase 1 복원 확인 때 생김) |
| `photos\2026-11\plant_46af49ac.jpg`, `photos\2026-11\scan_c72c4e0c.jpg` | 각 22,262 B |

사본 스키마 = 코드와 같음 (`state` + `sqlite_autoindex_state_1`). 내용: `plants` 2개 (시험용 "시험 포기" 89ed912f, a650a51e), `scans` 1개, 나머지 비어 있음. → **실제 기록은 아직 없음.**

### 5. 앱 ↔ `phone_analysis`

- **아직 연결 안 됨.** 앱 `.py` 어디에도 `phone_analysis` 없음.
- 보여 줄 출력 (`C\config\config.json:8–18`, 열은 `C\phone_analysis\features.py:59–87`, 통계 키 `colour.py:34–38`): `data/features/photo_quality.csv`, `canopy_features.csv`, `leaf_features.csv`, `plant_summary.csv`, `truss_log.csv` (설정에만 있고 쓰는 코드 없음).
  - canopy: ID 열 + `kept, canopy_group, group_source, leaf_model, mask_source, model_name, model_version, model_status, colour_level, analysis_mode, box_*, leaf_count, truss_count_visible, (색 통계), area_ratio_first, leaf_count_diff_first, dE_first/prev_uncorrected, change_reason, flags, value_status, run_id`
  - plant_summary: `L/a/b/C/h_med, leaf_count(_keep), manual, phone_model, light, dE_*, first_session, …`
- **디스크에 지금 있는 것: 없음.** `C\data\features\` 에는 `h2_check.json` (1,395 B) 뿐.
- 색: C34 #4 대로 앱은 `colour_box_*` ("상자 안 전경 · 보정 안 함") 만, 마스크 색은 CSV 나 `colour_mask_*` 별도 칸.

### 6. C 의 ID (`C\docs\data_formats.md`, `features.py:59–60`)

| ID | 정의 · 예 |
|---|---|
| `session_id` | 폴더 이름: `alocasia_2026-07_08`, `tomato_tray_2026-10` |
| `photo_id` | `raw/` 의 파일 이름: `IMG_7063.HEIC`, `S01_20261019_0242_1_IMG_8829.jpg` (잘라낸 것 `ph0001`) |
| `plant_id` | `tom_01…`, `alo_01…`, 또는 `unknown` (C13). **지금 모든 행이 `unknown`** |
| `canopy_id` | 제안에서는 `o001…` (`propose.py:153,176`), 잘라낸 것 `ph0001_c01` |
| `is_centre` | 참/거짓, 사진 가운데 포기인가 |
| `photo_class` | `tomato_individual`, `tomato_whole`, `foliage_individual`, `foliage_whole` (`data_formats.md:143`) |
| `tray_id` / `tray_group` | 1–9 (파일 이름 끝 번호 = `tray_pos`) / 1–3 (`data_formats.md:146–147`) |
| 앱 쪽 | 식물 8자리 16진 (`89ed912f`), 잎 `lf_xxxxxxxx`, 스캔 `sc_xxxxxxxx`, 칸 이름 `C3` |

**앱 식물 ID 와 `phone_analysis` 의 `plant_id` 는 서로 이어져 있지 않습니다.**

---

## A — 건너뜀 (D11)

주 지시서 §3 의 7–9 (A 조사) 와 10 (A↔C 연결) 은 D11 로 건너뜁니다. A 는 나중 단계에서 따로 지시를 받아 조사합니다.

**밝혀 둘 것:** D11 파일(15:52)이 생기기 전에 A 를 이미 읽기만 했습니다 (아무것도 바꾸지 않음). 그 결과는 A 단계에서 **다시 확인할 참고**로 아래 부록에 몇 줄만 남깁니다. 이 Phase 의 설계에는 쓰지 않았습니다.

---

## 11. OneDrive (C 파일만)

| 파일 | 위치 | 위험 |
|---|---|---|
| `C\app_data\farm.db` (45 KB) | **OneDrive 안** | 앱이 켜져 있는 동안 동기화가 열린 SQLite 를 건드리면 충돌 사본·손상 가능. D 는 D6 로 해결 (`C:/homefarm_data/homefarm_d.db`) |
| `C\runs\261125_optuna_dashboard\training_runs.db` (225 KB) | OneDrive 안 | 같은 위험, D 와는 무관 |
| `C\app_data\photos\` (44 KB, 2장) | OneDrive 안 | 낮음 |
| `C\data\phone\…\raw` (100 MB/62장, 286 MB/90장), `C\data\crops` (3.24 GB/2,034), `C\data\sorted` (33 MB/865) | OneDrive 안 | 읽기만 하면 낮음. 용량이 큼 (`data\` 4.81 GB, `runs\` 1.73 GB, `models\` 0.75 GB) |

---

## 부록 — D11 이전에 읽은 A (참고, A 단계에서 다시 확인)

- 이 PC 에 A 의 실제 데이터 없음: `C:/homefarm_data` 없음, `A\data\*` 는 `.gitkeep` 만, A 에 SQLite·웹 코드 없음.
- A 의 베드 위치에는 이름이 없음 (좌표 mm), `pot_id` 는 스캔마다 다시 매김 (`A\scan\pots.py:93–95`), `plant_id` 없음.
- 촬영 시각: 설정은 `12:00,15:00,18:00,21:00`, 지시서의 09:30·17:30 과 다르고 A `docs/decisions.md:41–42` 에 열린 항목으로 적혀 있음.
- 수위 단위 mm (`water_level.csv`), 센서 `sensor.csv` (°C, %RH, `aht_upper`/`aht_lower`), 시각은 `+09:00` 같은 오프셋 포함.
- A 의 D2/D3 (`A\docs\decisions.md:313–314`) 는 Pi→PC 데이터 이동과 분석 장소만 정함; PC 로컬 화면을 막는 문구는 없음 ("dashboards … out of scope" 는 A 1단계 범위, `:9`).
