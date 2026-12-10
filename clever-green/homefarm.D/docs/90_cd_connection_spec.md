# C ↔ D 연결 프로그램 사양 초안 (W1c, 2026-12-07)

근거 지도: `devmap/` (W0, D76). 줄 번호는 `devmap/workflow.json`, 끊김 id 는 `devmap/gaps.csv` 의 `id` 칸.
이 문서는 **사양만** 적는다. 코드·모델·서버는 바꾸거나 돌리지 않았다. 어느 끊김을 먼저 닫을지, 어떤 연결 방식을
쓸지는 소유자가 정한다 (아래 §5). 숫자 임계값은 정하지 않았다.

## 1. 지금 상태 (지도에서 확인한 사실)

| 항목 | 사실 | 근거 |
|---|---|---|
| D → C 실행 연결 | **없음.** HTTP·import·subprocess·파일 어느 것도 없음 | `devmap/workflow.json` 엣지 중 D→C `data` 0개 |
| 가중치 | D 스캔 서버는 C 의 포기·잎 v14 **복사본**을 씀. sha256 이 C 등록부와 같음 | 엣지 `c.model.canopy_v14 → d.model.canopy_v14_copy` (copy) |
| 코드 이식 | 물주기 규칙만 TS 로 옮김. 시험이 C 원본과 비교 | 엣지 `c.code.watering_py → d.code.watering_ts` (port) |
| 계획만 있는 연결 | C `organ_pipeline.analyze` 가 "D29 식물장 스캔용" 이라고 적혀 있으나 D 는 부르지 않음 | `config/organs.json:187`, `api/scan_stub.py:3` (문서뿐, unverified) |
| D 앱 경로 | 사진 → Storage → `/v1/scan` (v14 두 개) → `build_scan` → 브라우저 `applyScan` → `save_shelf_state` | `devmap` lane `app` 29개 |
| D 서버 원칙 | 답만 하고 DB 에 쓰지 않음 (D64). 비밀 키 없음 (`60_scan_server_deploy.md` §1) | |

## 1-b. 소유자 방향 (2026-12-07, D77)

- **C 와 D 는 나중에 한 프로그램으로 합친다.**
- **식물장 스캔과 개체별 측정은 서로 다른 워크플로(다른 모델 묶음)로 간다.**

| 워크플로 | 하는 일 | 지금 쓰는 모델 (지도 기준) | 지금 있는 곳 |
|---|---|---|---|
| **W-S 식물장 스캔** | 선반 사진 1장 → 포기 찾기·자리·같은 식물 맞추기 → 등록 | 포기 v14, 잎 v14 (잎 수) | D `/v1/scan` (lane app) |
| **W-P 개체별 측정** | 식물 1포기 사진 → 잎·단계·마스크·편차·기관·깊이·화방 등 값 | v14 + SAM 2.1, Depth V2, Roboflow 단계·화방, (model2) K2·G4·DINOv2 | C 앱 `/api/plants`·reanalyze·rescan, model2 (D 에서는 unreached) |

§3 의 끊김을 이 둘로 나누면: **W-S** = B1 (작물), B7, B9, B10 / **W-P** = B2, B3, B4, B5, B6, B11 / 공통 = B8.
§2 의 M1–M3 은 이제 "합치기 전까지 두 워크플로를 어떻게 잇느냐" 의 선택이다 (두 워크플로가 같은 방식일 필요는 없음).

## 2. 연결 방식 후보 (구조 — 소유자 선택)

| | 방식 | 좋은 점 | 대가 |
|---|---|---|---|
| **M1** | **복사 유지 + 동기 검사.** 지금처럼 C 의 가중치·규칙을 D 로 복사하고, 복사본이 C 와 같은지 시험이 확인 | 서버가 가볍게 유지 (약 0.3–0.8 GB, 키 없음). 배포 준비(D68) 그대로 | C 의 새 기능(마스크·깊이·단계)마다 D 로 다시 옮겨야 함. 두 벌 |
| **M2** | **D 서버가 C 코드를 import.** `api/scan_engine.py` 가 `phone_analysis`·`providers` 를 직접 부름 | 한 벌의 코드. C 의 기능을 스위치로 켜면 D 에서도 됨 | D 서버에 C 의존성 전부(SAM·transformers 등) + C 폴더 배포. SAM·깊이를 켜면 메모리 큼 (raw_extract 는 사진당 약 3 GB 를 씀: `providers/raw_extract.py:41` 주석) |
| **M3** | **C 가 따로 분석 서버를 두고 D 가 HTTP 로 부름.** C 쪽에 D 계약(`contract.ts`) 모양의 주소를 새로 만듦 | 경계가 분명. C 를 따로 키우고 따로 배포 | 서버 둘. D 계약 필드 12개를 C 가 새로 만들어야 함 (§3 B7). Roboflow 를 쓰면 키가 그 서버에 필요 |

어느 방식이든 **D64 (서버는 DB 에 안 씀)** 를 지킬지, 바꿀지도 함께 정해야 한다.

## 3. 끊김 → 작업 후보 (순서 없음)

각 줄의 "닫는다는 것" 은 사양이고, 숫자·판정은 소유자 몫이다. 크기는 대략 (S 하루 안 / M 며칠 / L 그 이상).

| # | 끊김 (gaps.csv id) | 지금 | 닫는다는 것 | 막는 것·질문 | 크기 |
|---|---|---|---|---|---|
| B1 | 작물 판별 — `d.field.crop_type`, `d.field.crop_prob`, `c.model.bioclip2` | D 는 늘 `other` / `null`. BioCLIP 2 는 Kaggle 노트북에서만, "등록에 쓰지 않음" (`model1/data_plan/USE_DECISION.md`) | 항목마다 `crop_type`·`crop_prob` 를 모델이 채움 | 작물 모델이 아직 없음 (model1 은 자료 계획 단계). 비상업 전용 결정 (USE_DECISION 2026-12-06) 과 앱 공개의 관계 | L |
| B2 | 잎 단계 — `c.field.stage_leaves`, `c.field.stage_source`, `c.ext.roboflow_stage`, `c.model.leaf_stage_local` | 2026-12-09 (D114): 공용 측정 코드가 로컬 분류기로 단계를 붙임 (기본). Roboflow 는 옵션. D 답·화면에는 단계별 수가 아직 없음 | D 항목에 새순·성엽·노엽 수 | Roboflow 이면 서버에 키 필요 (지금 D 서버는 키 없음 원칙). 로컬 분류기면 등록·채점 먼저 | M |
| B3 | 잎 마스크·자기 편차 — `c.model.sam21_base_plus`, `d.table.observations` (쓰는 곳 없음) | C 앱에서 `FARM_LEAF_MASK=sam` 일 때만. D 에 받을 표(`observations`)는 있으나 쓰는 코드 없음 | 스캔 뒤 식물별 측정값을 `observations` 에 시계열로 | SAM 은 323 MB·느림 → 스캔 즉시 vs 뒤에서. D64 와 충돌하는지. C 인계(2026-12-08): 잎 상자 안 다듬기 + dense CRF 는 model2 raw_extract 에서만, Kaggle 에서만 on(`homefarm.C/docs/d_handoff_leaf_mask_refine.md`, O12) | L |
| B4 | 기관·깊이 (D29 계획) — `c.code.organ_pipeline -> d.code.scan_route` (unverified), `c.model.depth_v2_small` | 문서에만 있는 연결 | `homefarm-c-organ-scan-1` JSON 을 D 가 받음 | 값이 모두 "제안·미검증" 표시. 화면에 무엇을 보일지 정해야 함 | L |
| B5 | 원시 추출 — `c.field.raw_extract`, `d.table.leaves` (쓰는 곳 없음), K2·G4·DINOv2 | model2 에서만, C 앱은 경로만 남김 | 잎 낱개 기록을 D `leaves` 표에 | 미등록 가중치 K2·G4 를 그대로 쓸지 (등록 먼저?). 사진당 약 3 GB | L |
| B6 | 토마토 화방 — `c.field.truss_count_visible`, `c.field.truss_source`, `c.ext.roboflow_truss_v4` | C 앱에서 토마토일 때만 | D 토마토 식물에 화방 수 | B1 (작물을 알아야 토마토 경로로 감). 키 필요 | M |
| B7 | D 계약 필드를 C 가 안 만듦 — `d.field.grid_trusted`, `missing_now`, `candidate_plant_ids`, `confidence_parts`, `registration_status` 등 12개 | D `build_scan` 이 만듦 | **M3 일 때만** 필요: C 서버가 같은 필드를 냄. M1·M2 면 D 가 계속 만듦 | 방식 선택에 달림 | M |
| B8 | 쓰는 곳 없는 D 표 — `leaves`, `observations`, `analysis_inputs`, `stock_items` | 표만 있음 | B3·B5 가 앞의 둘을 채움. 뒤의 둘은 연결과 무관 (손 입력용) | 뒤의 둘은 이 작업 범위인지 | S–M |
| B9 | 가중치 동기 — copy 엣지 | sha 가 지금은 같음. 확인은 사람 몫 | C 등록부와 D `manifest.json` 의 sha 가 다르면 시험이 실패 | M1 이면 필수, M2·M3 면 불필요 | S |
| B10 | 문서·코드 불일치 — `d.field.crop_prob` (doc_vs_code) | D68 글은 "탐지 신뢰도", 코드·계약은 `null` | 결정기록 글을 고치거나 코드를 고침 | 어느 쪽이 맞는지 | S |
| B11 | C 필드 중 D 가 안 읽는 나머지 — `analysed_at`, `model_name`, `model_version`, `engine_label`, `colour_*`, `prev_scan` | | 필요한 것만 계약에 추가 | 화면에 쓸지 | S |

연결과 무관해 후보에서 뺀 것: C 의 옛 탐지 경로 (Roboflow 옛 모델, `yolov8n.pt`, 데모), H2 토마토 소엽 (폰 사진 미채점),
잎 상자 v2 (문서만), fold `best.pt` 10개 (등록부에 없음).

## 4. 의존 관계

```
B1 작물 ──► B6 토마토 화방
B3 마스크 ─┐
B5 원시추출 ┴─► B8 leaves / observations 표 채우기
방식 M3 ──► B7
방식 M1 ──► B9
B10, B11 : 독립
```

## 4-b. 개체별 측정(W-P) 먼저 — 초안 (소유자 2026-12-07 "개체별 측정 먼저")

### 지금 D 에 이미 있는 것 (코드 확인)

| 무엇 | 위치 | 상태 |
|---|---|---|
| 식물 사진 올리기 | `web/lib/records/supabase-records.ts:428` `addPhoto` → Storage + `photos` 행 (`kind: "plant"`) | 있음. `analysis_status` 는 기본 `none` (분석을 부르지 않음) |
| 측정값 받을 표 | `observations` (`core_schema.sql:155`): `plant_id, on_date, src ('analyze' 허용), engine, model_name, model_version, measured jsonb, photo_id`. 덧붙이기만 됨 (D10) | 표만 있음, 쓰는 코드 없음 (gaps `d.table.observations`) |
| 잎 낱개 표 | `leaves` (`data jsonb`) | 표만 있음 (gaps `d.table.leaves`) |
| 값 이름 초안 | `docs/10_design.md:57` `observations.csv` 칸: `leaf_count, shoot_count, mature_count, old_count, size_class, canopy_cm, leaf_max_cm, stage_source, truss_count_visible, colour_box_*` | C 앱 필드 이름과 같음 |

### W-P 경로 초안

```
식물 사진 (기록 화면) → photos 행 kind=plant, analysis_status=pending
  → 측정 요청 (photo_path, plant_id, crop)          ← D 서버 POST /v1/measure (R1 WP1)
  → C 측정 코드 (homefarm_ext.analyze 경로: v14 → [단계] → [SAM 편차] → [기관·깊이] / 토마토는 화방)
  → 답: measured {…} + engine/model_name/model_version + 값마다 출처·"제안" 표시
  → observations 행 1개 (src=analyze, photo_id) , photos.analysis_status=done
  → [선택] 잎 낱개 → leaves 행
```

### 측정 주소의 새 자리 (R1 WP1·WP3, 2026-12-08)

- **주소: D 분석 서버 `POST /v1/measure`** (`/v1/scan` 옆, `api/scan_engine.py` `build_app`). 요청·답은 C `docs/app_api.md` §7 과 같고, 답에 `stage_status` 하나가 더 붙습니다.
- 분석 코드는 복사하지 않았습니다. C 의 공용 패키지 `homefarm.C/phone_analysis/measure/` 를 `HOMEFARM_C_PATH` 하나로 불러옵니다 (없으면 옆 폴더 `../homefarm.C`).
  - `photo.py`: 사진 1장 → 값 (옛 `main._analyze_file` 경로)
  - `v14.py`: v14 탐지기 둘 + 잎 단계 연결
  - `service.py`: 요청·답 규칙
  - `colour_post.py`, `leafcolor/`: 색
  - `roboflow_*.py`: 단계 제공자
  - `supabase_auth.py`: 옛 `cg_auth`
- D 서버는 alocasia-farm, `farm.db`, 사진 폴더, `FARM_ENGINE` 을 읽지 않습니다.
- 가중치는 C `models/registry.json` 에서 sha256 을 확인하고 읽습니다. D68 과 같은 검사이고, 출처는 C 등록부입니다. C 경로와 값이 같아야 하기 때문입니다.
- 웹은 그대로 `NEXT_PUBLIC_MEASURE_URL` 을 씁니다. 값을 D 서버 주소(:8457)로 바꾸고, 경로는 `/v1/measure` 로 바꿨습니다.
- 옛 C 주소 `:8456/api/v1/measure` 도 그대로 동작합니다. 같은 공용 코드를 부릅니다. 이번에는 지우지 않았습니다.
- 값이 같다는 증거: 같은 사진 8장을 세 번 쟀고 값이 모두 같았습니다 (`api/tests/test_measure_parity.py`).
  1. 옮기기 전 C 주소 (`fixtures/measure_golden_before.json`)
  2. 옮긴 뒤 C 주소
  3. D 주소
- 잎 단계 스위치 `LEAF_STAGE_PROVIDER = local (기본) | roboflow | off` (2026-12-09, D114. 그 전에는 `roboflow` 가 기본이고 `local` 은 자리만 있었음).
  - `local` = 우리 잎 단계 분류기 (C `phone_analysis/measure/v14.py` `LocalStageClassifier`, 가중치 `CG_MODELS_DIR/leaf_stage_v1/final.pt`). 키·인터넷이 필요 없습니다.
  - 가중치 없음(해시 다름 포함)·키 없음·네트워크 실패·off 일 때도 측정은 200 으로 돌아옵니다.
  - 이때 `stage_status` 는 `model_missing | no_key | network_error | off` 입니다.
  - `/v1/measure` 답에는 아직 단계별 잎 수가 없습니다 (`measured` 는 P1 값만, P2 는 아래 표). 단계는 서버 안에서만 붙고 답에는 `stage_status` 만 나갑니다.
  - 기록 탭은 다른 값과 함께 "잎 단계는 연결 안 됨 / 꺼 둠" 한 줄을 보여 줍니다.

### 단계 나누기 (각 단계가 끝나면 gaps.csv 의 해당 줄이 사라짐)

| 단계 | 넣는 값 | 쓰는 모델 | 닫히는 끊김 | 필요한 결정 |
|---|---|---|---|---|
| P1 | 잎 수, 포기·잎 크기, `colour_box_*` | v14 둘 (이미 D 서버에 있음) | B11 일부, B8 (`observations`) | Q1-P, Q3 |
| P2 | 단계별 잎 수 (`shoot/mature/old_count`, `stage_source`) | Roboflow 단계 또는 로컬 분류기 | B2 | Q4 (키), 로컬 분류기 등록 여부 |
| P3 | 잎 자기 편차 (마스크) | SAM 2.1 base+ (+ 박스 안 다듬기·dense CRF) | B3 | 서버 메모리·시간 (SAM 323 MB). CRF 사진당 약 +1.4 s(T4, 최악 2.9 s), CPU 미측정. SimpleCRF 는 git 고정 커밋을 빌드해야 함(리눅스 가능, 이 PC 불가) |
| P4 | 토마토 화방 수 | Roboflow 화방 v4 | B6 | Q4. 작물은 식물에 이미 적힌 `plants.crop` 사용 (B1 없이도 됨) |
| P5 | 기관·깊이, 원시 추출 → `leaves` | Depth V2, K2, G4, DINOv2 | B4, B5 | 미등록 가중치 K2·G4 처리, 사진당 약 3 GB |

P4 는 식물장 스캔과 달리 사용자가 이미 고른 작물을 쓰므로 작물 판별(B1)을 기다리지 않는다.

### W-P 에서 정할 것

| # | 질문 | 선택지 |
|---|---|---|
| Q1-P | 측정 요청을 어디서 받나 | **정함 (D78): (b) C 앱에 측정 주소를 더하고 D 가 HTTP 로 부름 (M3)** |
| Q1-P1 | 사진을 C 가 어떻게 받나 — **정함 (D79): (ii) Storage 에서 사용자 토큰으로** | (i) 브라우저가 사진 바이트를 C 로 보냄 (multipart) / (ii) C 가 Storage 에서 사용자 토큰으로 읽음 (D `scan_engine.py` 의 `storage_fetcher` 와 같은 방식) |
| Q1-P2 | C 앱의 접근 제한 — **정함 (D79): (i) 토큰 확인 + 허용 주소 목록** | 지금 C 앱 `main.py` 에는 로그인 확인도 CORS 설정도 없음 (grep 확인). (i) Supabase 토큰 확인 + 허용 주소 목록 추가 / (ii) 노트북 로컬(127.0.0.1)에서만 쓰는 동안은 그대로 |
| Q1-P3 | 측정 주소가 C 의 `farm.db` 를 바꾸나 — **정함 (D79): (i) 바꾸지 않음** | (i) 바꾸지 않음: 값만 답함 (D 가 저장) / (ii) C 쪽에도 기록 |
| Q2-P | 첫 단계 | **정함 (D78, 소유자 2026-12-07): P1 만** — 잎 수·포기·잎 크기·`colour_box_*`, 모델은 v14 둘. Q4(Roboflow 키)는 P1 에 필요 없음 |
| Q3 | 저장을 누가 하나 (D64) — **정함 (D79): 브라우저 (D64 유지)** | 브라우저가 답을 받아 `observations` 에 씀 (D64 유지) / 서버가 씀 |
| Q4 | Roboflow 키를 서버에 둘지 | 둔다 / 안 둔다 (P2·P4 는 로컬 모델이 생길 때까지 빈 값) |

## 5. 소유자가 정할 것

| # | 질문 | 선택지 |
|---|---|---|
| Q1 | 연결 방식 | M1 복사+검사 / M2 import / M3 C 분석 서버 |
| Q2 | 먼저 닫을 끊김 (하나 또는 몇 개) | B1 – B11 |
| Q3 | D64 "서버는 DB 에 안 씀" 유지? | 유지 (브라우저가 저장) / 무거운 분석(B3·B5)만 서버가 뒤에서 저장 |
| Q4 | 분석 서버에 Roboflow 키를 둘지 (B2·B6) | 둔다 / 안 둔다 (로컬 모델이 생길 때까지 해당 값 없음) |
| Q5 | B10 의 맞는 쪽 | 글 고침 / 코드 고침 |

## 6. 정해진 뒤 할 일 (W1c 다음 단계)

고른 끊김마다: ① 계약 변경안 (`contract.ts`·`docs/shelf_scan_contract_draft.md` 필드, 단위) ② 영향 받는 파일 목록 (지도의 노드)
③ 통과 기준 (시험 이름) 을 적은 작업 지시서 1개. `devmap/build_map.py` 에 새 엣지 앵커를 넣어, 닫히면 `gaps.csv` 에서 그 줄이 사라지는 것으로 확인.

## 장소 흐름 (2026-12-09, D105–D109)

W-S(식물장 사진) 순서가 바뀜:
1. 장소 고르기 "어디에 둘까요?" — 지금 장소가 기본, 바꾸면 그 장소의 스캔 화면으로.
2. 사진 → `/v1/scan` 요청: `shelf_id`, `photo_path`, `plants`, `scan_index`. **`grid` 는 보내지 않음**(D106). 서버는 칸을 나누지 않고 짝짓지 않음: 모든 상자 `match = new_plant`, `missing_now = []`, `grid_trusted = true`. 가장자리 상자는 `needs_check`.
3. 확인 → `save_shelf_state`(바뀌지 않음). 새 식물 `place_row`·`place_slot` = null.
4. "같은 장소에 사진 더 추가"로 2번부터 되풀이, "끝내기"에서 `workbenches.photos_per_scan` = 이번에 찍은 사진 수.
5. 화분 수 확인(D101)은 `wp-scan-pot-count` 를 합친 뒤 이 순서의 2와 3 사이에 들어감.

식물 옮기기: `move_plants(p_plant_ids uuid[], p_to_workbench uuid) → {moved, from}`(D107). 3D 위치는 저장하지 않고 화면에서 계산(D108).

## 등록 전용 출시 흐름 — W-S (2026-12-09, D110·D111)

```
로그인(카카오) → 장소 고르기("어디에 둘까요?")
 → 사진(+ 화분 수) → 웹이 긴 변 2048 px JPEG 로 줄여 올림
 → POST /v1/scan            finder(SCAN_FINDER, 기본 plant_finder — D116) → items[], found_count, count_status, engine.finder
 → 수 확인(D99, 표시만)
 → POST /v1/scan/{scan_id}/shapes   {photo_path, items:[{item_id, box}]} → items:[{item_id, shape_top3:[{shape, score}], shape_auto}], shape_model, shape_status
 → 확인(종류는 늘 확인, 모양 제안은 미리 골라짐) → save_shelf_state(바뀌지 않음, 새 식물은 칸 null)
 → 장소별 목록 + 3D 자동 배치(D108) → "같은 장소에 사진 더 추가" / "끝내기"(photos_per_scan)
```

- 새 필드: 스캔 항목 `shape_top3`·`shape_auto`, 스캔 `shape_model`·`shape_status`(웹이 붙여 `scans.result` jsonb 에 저장, 표 변경 없음), `engine.finder`.
- 모양 단계가 읽는 파일 (D118): `CG_MODELS_DIR/manifest.json` 의 role `shape_probe`(머리, 파일 하나)와 role `shape_embed`(BioCLIP 2, `dir` + `files`). 둘 다 있고 sha256 이 맞아야 `shape_status` 가 `ok`, 아니면 `model_missing`. 내려받지 않음.
- C 와 나누는 코드: `phone_analysis/shape_suggest.py`. `homefarm.C/docs/app_api.md` 의 계약 필드는 바뀌지 않음.
- 등록 전용 출시에서 쓰지 않는 것: `/v1/measure`, SAM, Roboflow 잎 단계, `LEAF_STAGE_PROVIDER`.
- **사진마다 찾기 모델 (D113):** `/v1/scan` 요청에 `plant_kind = foliage | other`(선택). 지금은 둘 다 plant finder (D115). 웹은 이 필드를 보내지 않음(D116), 없으면 `SCAN_FINDER`.
