# 앱 API — homefarm.D 화면이 부를 주소와 값 (2026-11-25)

앱: `alocasiafarm/alocasia-farm/` (FastAPI). 기본 주소 `http://127.0.0.1:8456`.
요청은 `multipart/form-data`(폼), 응답은 JSON입니다. 오류는 `{"detail": "한국어 문장"}` 과 HTTP 4xx/5xx.
좌표·면적은 **픽셀**이고 색은 **보정하지 않은 값**입니다.

이 문서는 화면이 쓰는 주소를 모두 적되, 3D 온실·배치·원근 보정 쪽은 이름만 적었습니다(기존 앱 그대로, `alocasia-farm/README.md` 참고).

## 1. 실행과 설정

| 스크립트 | 용도 |
|---|---|
| `start_homefarm.bat` / `.sh` | 키 없이 데모 엔진(가짜 상자) |
| `start_homefarm_demo.bat` / `.sh` | 시연: 로컬 v14 + Roboflow 단계 + Roboflow v4 화방 |

| 환경변수 | 뜻 | 기본 |
|---|---|---|
| `FARM_ENGINE` | `phone_analysis` 면 로컬 v14 탐지기. 없으면 앱의 예전 순서(Roboflow → 로컬 .pt → 데모) | 없음 |
| `HOMEFARM_C_ROOT` | homefarm.C 폴더 (`models/registry.json` 을 찾는 곳) | 앱 폴더의 두 단계 위 |
| `ROBOFLOW_API_KEY` | 작업 공간 `-ndul9` 의 키 → 토마토 v4 화방 | 없음 → 화방 직접 입력 |
| `ROBOFLOW_API_KEY_ALOCASIA` | 작업 공간 `s-workspace-br86f` 의 키 → 알로카시아 잎 단계 | 없음 → 단계 구분 없음 |
| `ROBOFLOW_WORKSPACE`, `ROBOFLOW_WORKFLOW_ID` | 단계 탐지기(워크플로) | `s-workspace-br86f`, `find-old-leaf-and-others` |
| `TRUSS_V4_CONFIDENCE` | 화방으로 세는 최소 신뢰도 (**시연용, 미확정**) | `0.20` |
| `FARM_STAGE_JOIN_IOU` | 로컬 잎 상자와 단계 상자를 같은 잎으로 보는 겹침 (**시연용, 미확정**) | `0.3` |
| `CONFIDENCE` | 로컬 탐지기 최소 신뢰도(%) | `25` |
| `FARM_ORGAN` | `on` 이면 잎 쏠림(`leaf_offset`, 잎 마스크 필요)과 소유자 선 사진의 파이프라인 기울기(`pipeline_lean`) (C40 Part D) | `off` |
| `FARM_LEAF_MASK` | `sam` 이면 센 잎마다 SAM 2.1 base+ 마스크(제안) → 잎 자기 편차 v2.1 (C40 Part C). 사진 한 장에 몇 초 더 걸림 | `off` (시연 스크립트는 `sam`) |
| `FARM_DB`, `PHOTO_DIR`, `FARM_SNAPSHOT_DIR` | 기록 위치 | 스크립트가 `app_data/` 로 지정 |
| `HOMEFARM_PORT`, `HOMEFARM_PYTHON` | 포트, 파이썬 | `8456`, `.venvs/homefarm_c` |

키는 환경변수에서만 읽습니다. 파일·로그·응답 어디에도 적히지 않습니다.

## 2. 식물(plant) 한 개의 값

`GET /api/plants` 의 `plants[]`, 그리고 식물을 돌려주는 모든 응답이 이 모양입니다. 없는 칸은 빠져 있거나 `null` 입니다.

### 공통 (기존)

| 칸 | 예 | 뜻 |
|---|---|---|
| `id`, `name`, `pos`, `x`, `z`, `rot` | `"ab12cd34"`, `"프라이덱"`, `"A1"` | 식별자, 이름, 자리(A1–E10)와 3D 좌표, 방향 |
| `updated` | `"2026-11-25 16:20:11"` | 마지막으로 바뀐 때 |
| `thumb` | `"data:image/jpeg;base64,…"` | 상자를 그린 520px 그림 |
| `photo`, `photo_log[]` | `"2026-11/plant_xx.jpg"` | 보관한 원본 (`GET /api/photos/{rel}`) |
| `leaf_count`, `shoot_count`, `mature_count`, `old_count` | `6, 1, 4, 1` | 잎 수와 단계별 수 |
| `size_class`, `top_leaf_size`, `canopy_cm`, `leaf_max_cm`, `overlap_density` | `"중품"` | 크기 등급 등 (알로카시아) |
| `manual` | `true` | 사람이 값을 고쳤음 |
| `note` | `"분갈이 예정"` | 메모 |
| `last_watered`, `water_log[]`, `days_since_watered`, `next_water`, `days_until`, `interval_days`, `basis`, `soil`, `soil_dry` | `"2026-11-25"`, `"2026-12-01"`, `6` | 물주기 기록과 예정일 |
| `growth_log[]` | §2.4 | 날짜별 이력 (`GET /api/plants/{id}/history`) |

### 2.1 이번에 더한 칸 — 작물과 엔진

| 칸 | 값 | 뜻 |
|---|---|---|
| `crop` | `"alocasia"` \| `"tomato"` | 작물. **칸이 없으면 `alocasia`** (예전 기록·예전 백업) |
| `engine` | `"phone_analysis"` \| `"roboflow_truss_v4"` \| `"manual"` \| `"demo"` | 이 값을 낸 엔진 |
| `engine_label` | `"phone_analysis · canopy_detector_v14 v1 + leaf_box_detector_v14 v1"` | 화면에 보일 엔진 이름 |
| `engine_note` | `"cv_only · 같은 기기·같은 장소 사진을 무작위로 나눈 점수"` | 모델을 얼마나 믿을 수 있는지. 점수 숫자는 정확도로 보여 주지 않음 |
| `model_name`, `model_version` | `"canopy_detector_v14+leaf_box_detector_v14"`, `"v1+v1"` | 등록된 모델 이름과 버전 (`models/registry.json`) |
| `analysed_at` | `"2026-11-25 16:20:11"` | 사진을 분석한 때 |
| `prev_scan` | `{"on","at","leaf_count","engine","model_version","colour_box_rgb","truss_count_visible"}` | 새 사진이 덮기 직전의 값 (상태 알림의 "직전 기록") |

### 2.2 알로카시아

| 칸 | 값 | 뜻 |
|---|---|---|
| `stage_source` | `"roboflow"` \| `"none"` | 잎 단계의 출처. `none` 이면 화면에 "단계 구분 없음" |
| `stage_note` | `"단계: Roboflow 7월 모델 (Roboflow 자체 점수만)"` \| `"단계: 연결 안 됨 — 단계 구분 없음"` \| `"단계 구분 없음"` | 그대로 보여 줄 문장 |
| `stage_leaves` | `4` | 단계가 붙은 잎 수 |
| `colour_box_rgb` | `[114.0, 130.5, 61.9]` | 센 잎 상자들의 "상자 안 전경" 평균 색 (sRGB 0–255, 잎마다 같은 무게) |
| `colour_box_leaves`, `colour_box_of` | `6`, `6` | 색을 잰 잎 수 / 센 잎 수 |
| `colour_box_via` | `"leafcolor"` | 색을 잰 방식 |
| `colour_box_label` | `"상자 안 전경 · 보정 안 함"` | 그대로 보여 줄 표기. 승인 마스크 색(`colour_mask_*`)과 같은 칸에 넣지 않음 |
| `colour_first` | `{"rgb","via","on"}` | 이 포기의 첫 색 기록 (`colour_shift` 가 견주는 값) |

| `leaf_deviation` | 아래 표 \| `null` | 잎 자기 편차 v2.1 (C40). `FARM_LEAF_MASK=sam` 이고 마스크·계산이 됐을 때만 값. 안 되면 `null` — 직전 스캔의 값도 지운다 |
| `leaf_deviation_reason` | `""` \| `"꺼짐 (FARM_LEAF_MASK=off)"` \| `"MemoryError: …"` | 값이 없는 이유 |

`leaf_deviation` (개체 사진 분석 때만. 전체 사진 스캔은 만들지 않음):

| 칸 | 뜻 |
|---|---|
| `version`, `params_sha256` | `v2.1`, 매개변수(`config/plant_state.json → leaf_deviation` + 픽셀 규칙)의 sha256 |
| `mask_source`, `weights_sha256`, `label` | `"sam2.1_base_plus · 제안"`, SAM 가중치 sha256, `"잎 자체 색 기준 · 제안 마스크 · 보정 안 함"` |
| `on`, `at` | 분석 날짜·시각 |
| `abnormal_pct`, `shade_pct`, `sheen_pct` | 포기 값: 잰 픽셀 수로 가중 평균한 이상(노랑+갈색+연해짐)·그늘·무늬 비율(%) |
| `leaves_counted`, `leaves_measured`, `measured_px` | 센 잎 수, 잰 잎 수, 잰 픽셀 수 |
| `edge_range`, `centre_range` | 가장자리 `[0, 0.2]`, 안쪽 `[0.5, 1.0]` (가장자리에서 안쪽까지의 거리 비율) |
| `overlap` | `{"rule": "higher_detector_confidence_keeps", "moved_px"}` — 겹친 마스크 픽셀은 신뢰도 높은 잎이 갖는다 (C40 추가 1) |
| `overlay` | 겹쳐 보기 그림의 사진 폴더 상대 경로 → `GET /api/photos/{overlay}` |
| `seconds` | `{"mask","measure","overlay","total"}` |
| `leaves[]` | 잎마다: `n`, `box`, `det_conf`, `sam_score`, `mask_px`, `overlap_moved_px`, `measured`, `fractions_pct`, `abnormal_pct`, `shade_pct`, `yellow_edge_pct`, `yellow_centre_pct`, `abnormal_edge_pct`, `abnormal_centre_pct`, `abnormal_edge_centre_ratio`, `tip_brown_pct`, `tip_yellow_pct`, `tip_method`, `tip_xy`, `base_xy`, `blobs`, `blobs_abnormal` |

잎은 앱이 센 잎 상자 그대로입니다(가운데 포기·`_canopy_owner` 결과). 따로 고르는 규칙은 없습니다.
마스크가 사진 테두리 2 px 안에 닿는 잎(잘린 잎)은 잎 수에는 들어가고 편차 값은 없습니다(`measured: false`, 소유자 답 2026-12-03).

**잎 쏠림과 파이프라인 기울기 (C40 Part D, Q4).** 두 값은 서로 견주거나 한 숫자로 합치지 않습니다.

| 칸 | 값 | 뜻 |
|---|---|---|
| `leaf_offset` | 아래 \| `null` | **잎 쏠림** (기울기가 아님). 센 잎 마스크(제안, 겹침 규칙 뒤, 테두리에 닿은 잎 제외)의 면적 가중 무게중심이 포기 상자 밑변 가운데(`base_xy`, `base_status: inferred`)에서 어느 쪽인가. `leaf_offset_angle_deg`(세로 기준, 0 = 위, + = 화면 오른쪽), `leaf_offset_x_over_box_width`, `leaf_offset_dy_over_box_height`, `leaves[]`(잎마다 같은 값), `status`(`inferred` \| `unresolved`), `reason_code`(`""` \| `no_canopy_box` \| `no_leaf_masks` \| `no_usable_mask`; 값이 없으면 채우지 않고 이유만), `line_source: "none"`, `params_sha256`, `note: "화면 기준 · 촬영 각도에 따라 달라짐 · 제안 마스크"`. `FARM_LEAF_MASK=sam` 일 때만 |
| `leaf_offset_reason` | 문자열 | 값이 없는 이유. `FARM_ORGAN=off` 면 `leaf_offset` 은 `null`, 켜졌는데 잴 수 없으면 `unresolved` 기록(오류 아님) |
| `pipeline_lean` | 아래 \| `null` | `organ_pipeline` 의 잎자루 `lean` 그대로(`angle_from_vertical_deg` 0·0.5·1, `curvature`, `sag`, `length_px`). **올린 파일이 소유자 G1 선이 있는 원본과 같은 파일(sha256)일 때만.** 파이프라인 포기 중 앱의 포기 상자와 IoU ≥ 0.3 인 것의 선만. `status`(`visible_evidence` \| `unresolved`), `line_source: "owner"`, `photo_id`, `params_sha256`(organs.json 의 attach·pipeline·depth·front_back_rule), `seconds` |
| `pipeline_lean_reason` | 문자열 | 값이 없는 이유 (예: "이 사진에 소유자 잎자루 선 없음 (모델 선은 쓰지 않음)") |

잎 수와 포기(canopy)는 항상 로컬 v14 탐지기가 냅니다. Roboflow는 단계 이름만 주고, 로컬 잎 상자와 IoU 0.3 이상 겹칠 때만 붙습니다. `stage_source = none` 이면 `shoot_count`·`old_count` 는 0이고 모든 잎이 `mature_count` 에 들어가 있으니, 화면은 단계별 수 대신 "단계 구분 없음"을 보여 줘야 합니다.
전체 사진 스캔(`POST /api/scan`)은 앱의 기존 경로대로 로컬 탐지기만 씁니다. 스캔으로 만든 포기는 `stage_source = none` 입니다.

### 2.3 토마토

| 칸 | 값 | 뜻 |
|---|---|---|
| `truss_count_visible` | `2` \| `null` | **보이는 꽃 화방 (꽃·봉오리)** 수. 전체 화방 수가 아님. `null` = 아직 값 없음 |
| `truss_count_label` | `"보이는 꽃 화방 (꽃·봉오리)"` | 수 옆에 쓸 이름 |
| `truss_first_seen` | `"2026-11-25"` | 꽃 화방이 처음 보인 날 |
| `truss_source` | `"roboflow_v4"` \| `"manual"` \| `"none"` | 출처 |
| `truss_note` | `"v4 (Roboflow, 미채점)"` \| `"화방: 연결 안 됨 — 직접 입력"` \| `"직접 입력"` | 그대로 보여 줄 문장 |
| `truss_connected`, `truss_reason` | `false`, `"키 없음 (ROBOFLOW_API_KEY)"` | 연결 여부와 이유 |
| `truss_scope` | `"사진 전체 (포기 구분 없음)"` | 세는 범위. 토마토 canopy는 만들지 않음 |
| `truss_confidence`, `truss_confidence_note` | `0.2`, `"시연용, 미확정"` | 세는 최소 신뢰도 |
| `truss_boxes` | `[[x1,y1,x2,y2,conf], …]` | 화방 상자, 사진 픽셀 |
| `v4_class_counts`, `v4_raw` | `{"truss":3,"leaf":173}`, `"v4_raw/2026-11/v4_xx.json"` | v4 응답의 클래스별 수와 응답 파일(사진 폴더 아래). 세는 데는 `truss` 만 씀 |
| `leaf_count`, `leaf_count_source` | `null`, `"not_measured"` \| (옛 기록) `12`, `"manual"` | **C40:** 잎 수는 직접 넣지 않는다 → "측정 안 함". 옛 기록의 `manual` 값은 지우지 않고 "이전 직접 입력값"으로만 보이며 어떤 규칙도 쓰지 않는다. 옛 `manual_pending` 은 다음 사진에서 `not_measured` 로 바뀐다 |
| `stage_manual`, `size_manual` | `"개화기"` | 직접 적는 메모 |
| `water_interval_days` | `2.0` \| 없음 | 직접 넣는 물주기 간격. 없으면 `next_water = null` |
| `size_class`, `stage_note` | `"해당 없음"`, `"단계: 해당 없음"` | 알로카시아 개념이라 토마토에는 해당 없음 |

토마토 사진은 화방 제공자로만 갑니다. 알로카시아 잎 탐지기는 토마토에 쓰지 않습니다.

### 2.4 이력 한 줄 (`growth_log[]`)

기존: `on`(날짜), `src`(`add`·`scan`·`rescan`·`manual`), `canopy_cm`, `leaf_max_cm`, `leaf_count`, `size_class`, `photo`.
더한 것(값이 있을 때만): `engine`, `model_name`, `model_version`, `stage_source`, `truss_count_visible`, `truss_source`, `colour_box_rgb`, `leaf_deviation`(요약: `version`, `params_sha256`, `mask_source`, `on`, `abnormal_pct`, `shade_pct`, `leaves_measured`, `overlay`), 그리고 **`model_changed: true`** — 앞 줄과 엔진이나 모델 버전이 다를 때 붙습니다. 이 표시가 있는 줄은 앞 줄과 그대로 견주지 않습니다.

## 3. 주소

### 3.1 이번에 더한 것

| 방법·주소 | 요청 | 응답 |
|---|---|---|
| `GET /api/engine` | — | §3.2 |
| `GET /api/plants/{id}/status` | — | `{"id","crop","notes":[note,…]}` (§4) |
| `PATCH /api/plants/{id}/manual` | 폼: `truss_count_visible`(정수), `stage_note`, `size_note`, `water_interval_days`(수, 0 = 지움). 토마토 포기만. **`leaf_count` 를 보내면 400** (C40) | 식물 |
| `POST /api/plants` | 폼에 **`crop`** 추가 (`alocasia` 기본 \| `tomato`) | 식물 |

### 3.2 `GET /api/engine` 응답 예

```json
{
  "engine": "phone_analysis",
  "label": "phone_analysis · canopy_detector_v14 v1 + leaf_box_detector_v14 v1",
  "note": "cv_only · 같은 기기·같은 장소 사진을 무작위로 나눈 점수",
  "models": [{"model_name": "canopy_detector_v14", "model_version": "v1", "status": "cv_only", "classes": ["canopy"]},
             {"model_name": "leaf_box_detector_v14", "model_version": "v1", "status": "cv_only", "classes": ["leaf"]}],
  "stage": {"source": "none", "label": "단계: 연결 안 됨 — 단계 구분 없음", "connected": false, "reason": "키 없음 (ROBOFLOW_API_KEY_ALOCASIA)"},
  "truss": {"source": "manual", "connected": false, "label": "화방: 연결 안 됨 — 직접 입력", "reason": "키 없음 (ROBOFLOW_API_KEY)",
            "model_name": "tomato_top_nonboard", "model_version": "4", "count_label": "보이는 꽃 화방 (꽃·봉오리)",
            "scope": "사진 전체 (포기 구분 없음)", "confidence": 0.2, "confidence_note": "시연용, 미확정"},
  "crops": ["alocasia", "tomato"],
  "tomato_manual": ["stage_note", "size_note", "water_interval_days"],
  "tomato_leaf_count": "측정 안 함",
  "settings": {"knobs": [{"key": "CONFIDENCE", "value": 25.0, "source": "default", "changes": "…", "status": "demo, unconfirmed", "unit": "%"}, "…"],
               "leaf_deviation": {"source": "config", "version": "v2.1", "thresholds": {"T_h_red_deg": {"value": 15.0, "status": "proposed"}, "…": {}}}},
  "leaf_mask": {"mode": "sam", "connected": true, "reason": "", "source": "sam2.1_base_plus · 제안", "load_seconds": 1.6,
                "last_seconds": {"mask": 3.15, "measure": 1.53, "overlay": 0.22, "total": 4.91}, "last_leaves": 3},
  "colour": {"fields": "colour_box_*", "label": "상자 안 전경 · 보정 안 함"}
}
```

`engine` 은 `phone_analysis`, `demo`(로컬 가중치를 못 쓸 때, `label` = "데모 (가짜 상자)"), `legacy`(`FARM_ENGINE` 없이 켰을 때) 중 하나입니다.
`settings`, `leaf_mask`, `organ` 은 `FARM_ENGINE=phone_analysis` 일 때만 붙습니다(C40 Part A·C). 표는 `README.md` "앱이 쓰는 설정값".

### 3.3 기존 주소 (그대로)

| 방법·주소 | 요청 | 응답 |
|---|---|---|
| `GET /api/plants` | — | `{"engine": 엔진 이름, "plants": [식물,…]}` |
| `POST /api/plants` | `name`, `file`(사진), `pos`(자리, 선택), `crop` | 식물 |
| `POST /api/plants/{id}/reanalyze` | `file` | 식물 (새 사진으로 갱신, 작물은 그 포기의 것) |
| `POST /api/plants/{id}/rescan` | — | 식물 (보관한 원본을 다시 분석) |
| `PATCH /api/plants/{id}` | `name`, `rot`, `note`, `size_class`, `shoot_count`, `mature_count`, `old_count`, `soil`, `leaf_type` | 식물 |
| `PATCH /api/plants/{id}/move` | `pos` | 식물 |
| `DELETE /api/plants/{id}` | — | `{"ok", "id"}` |
| `POST /api/plants/{id}/water`, `DELETE …/water?day=` | `day`(YYYY-MM-DD, 선택) | 식물 |
| `POST /api/water-all`, `DELETE /api/water-all?day=` | `day` | 요약 |
| `GET /api/water-log?month=YYYY-MM` | — | `{"days":[{"date","count"}], "due":[…]}` |
| `GET /api/plants/{id}/history` | — | `{"id","rows":[이력 줄],"grew_cm","since"}` |
| `GET /api/plants/{id}/photos` | — | `{"id","rows":[{"on","rel","src"}]}` |
| `GET /api/plants/{id}/leaves` | — | 잎 낱개의 나이와 단계 |
| `GET /api/photos/{rel}` | — | 사진 파일 |
| `POST /api/scan` | `file`, `mode`(`keep`·`update`·`replace`) | `{"count","grouped_by","mode","new_leaves","plants":[식물,…]}` |
| `GET /api/scans` | — | 전체 사진 목록 |
| `GET /api/backup` | — | 백업 JSON 파일 |
| `POST /api/restore` | `file`(백업 JSON) | `{"ok","counts","previous_saved_to"}` |
| `GET /api/slots` | — | 자리 목록과 점유 |

그 밖(3D 온실·배치·원근 보정, 이번 시연에서 쓰지 않음): `/api/pots`, `/api/calibration`, `/api/scan-multi`, `/api/environment`, `/api/placement*`, `/api/leaves*`.

## 4. 상태 알림 (`notes[]`)

```json
{"rule": "new_leaf", "level": "info", "text": "새 잎 +1 (11/20 5장 → 11/25 6장)",
 "values": {"gain": 1, "before": 5, "after": 6, "model_changed": false},
 "compared": [{"on": "2026-11-20", "leaf_count": 5}, {"on": "2026-11-25", "leaf_count": 6}],
 "threshold": null, "threshold_status": "null"}
```

| `rule` | 언제 | `level` | 기준값 |
|---|---|---|---|
| `new_leaf` | 잎 수가 직전 기록보다 늘었을 때 (알로카시아) | `info` | 없음 |
| `leaf_count_drop` | 잎 수가 자기 기록의 최대보다 적을 때. 문장에 "가려졌을 수 있음" | `info` | 없음 |
| `first_truss_seen` | 토마토, 꽃 화방이 처음 보인 날이 있을 때 | `info` | 없음 |
| `water_due` | 앱의 기존 예정일이 오늘이거나 지났을 때 | `check` | 기존 계산 그대로 |
| `not_photographed` | 촬영 기록이 있을 때 항상. "마지막 촬영 N일 전" | `info` | `null` (값만) |
| `colour_shift` | 첫 색 기록과 지금 색이 같은 방식으로 재어졌을 때. ΔE(CIE76) | `info` | `null` (값만) |
| `edge_yellowing` | 포기에 `leaf_deviation` 이 있을 때. "잎 N: 가장자리 황화 X% · 안쪽 Y%" (C40) | `info` | `null` (값만) |
| `tip_browning` | 같음. "잎 N: 잎끝 갈변 X%" (잎끝 첫 칸) | `info` | `null` (값만) |
| `deviation_change` | 지금과 직전 기록(`prev_scan.leaf_deviation`)의 마스크 출처·매개변수 sha 가 같을 때. "이상 면적 A% → B% (날짜 → 날짜)" | `info` | `null` (값만) |
| `leaf_offset_value` | 포기에 `leaf_offset` 이 있을 때. `unresolved` 면 "잎 쏠림: 값 없음 — 포기 상자를 찾지 못했습니다 (화분과 포기 전체가 보이게 찍으면 잴 수 있습니다)" 처럼 이유만. `inferred` 면 "잎 쏠림 +12.4° (세로 기준, + = 화면 오른쪽) · 가로 +0.18 포기 상자 폭 · 잎 3장 (화면 기준 · 촬영 각도에 따라 달라짐 · 제안 마스크)" | `info` | `null` (값만) |
| `lean_value` | 포기에 `pipeline_lean` 잎자루 값이 있을 때. "기울기 값 (세로에서 잰 각도) — c01:a1: 밑 8° · 가운데 22° · 끝 47° (잎자루 선 1개 · 소유자 선)" | `info` | `null` (값만) |

- 한 포기의 자기 기록끼리만 견줍니다. 진단이 아니고 점수도 아닙니다.
- `check` 를 내는 규칙은 `water_due` 하나입니다.
- `values.model_changed = true` 이면 견준 두 기록 사이에 탐지 모델이 바뀐 것입니다.

## 5. 나중에 바뀔 것 (설계만)

우리 모델 `tomato_truss` 나 `foliage_box_stage` 가 `models/registry.json` 에 등록되면 같은 제공자 자리에서 Roboflow를 대신합니다. 순서: **등록된 우리 모델 → Roboflow API → 직접 입력.** 화면이 볼 칸(`truss_source`, `stage_source`, `engine`, `model_name`, `model_version`)은 그대로이고 값만 바뀝니다. 아직 만들지 않았습니다.

## 6. 식물장 스캔: 사진 1장 → JSON 1개 (C39 추가, 2026-11-30, homefarm D29용)

homefarm D의 "식물장 스캔" 등록이 부를 진입점입니다. 아직 앱 주소(HTTP)로 열지 않았습니다. 앱과 homefarm.D는 이번에 바꾸지 않았습니다. D는 아래 둘 중 하나로 부릅니다.

```python
from phone_analysis.organ_pipeline import analyze      # homefarm.C 가 PYTHONPATH 에 있어야 함, .venvs/homefarm_c
result = analyze("photo.jpg")                          # dict (JSON으로 바로 저장 가능)
result = analyze("photo.jpg", photo_id="ph0244")       # 소유자 G1 표시가 있는 사진이면 잎자루까지
```

```
C:\Users\sho36\.venvs\homefarm_c\Scripts\python.exe -m phone_analysis.organ_pipeline <사진> [--photo-id ph0244] [--out 결과.json] [--no-leaf-masks]
```

- **시간(이 PC, CPU)**
  - 모델을 이미 불러온 상태면 한 장에 약 26 s 걸립니다(ph0109). 그중 잎 마스크(SAM)가 15 s, 깊이가 4 s입니다.
  - 한 프로세스의 첫 호출은 모델을 불러오느라 약 60 s 걸립니다. 이후 호출은 같은 프로세스에서 캐시를 씁니다.
  - `--no-leaf-masks` 를 쓰면 잎은 상자만 나오고 SAM을 건너뜁니다.
- **좌표·깊이**
  - x, y는 방향을 적용한 원본 사진의 픽셀입니다.
  - 깊이는 상대 역깊이(클수록 가까움)입니다. 단위가 없고 사진끼리 비교할 수 없습니다.
  - x, y와 깊이를 합쳐도 3D 좌표가 아닙니다.
- **설정**: `config/organs.json` 의 `pipeline`, `depth`, `front_back_rule`, `attach`.

### 6.1 응답 (`schema: homefarm-c-organ-scan-1`)

| 칸 | 내용 |
|---|---|
| `photo` | 경로, sha256, `photo_id`, 크기, 색 정보 |
| `models` | 포기·잎 상자 모델(이름·버전·상태 `cv_only`), 잎 마스크 모델(SAM 2.1 base+, 공개·미학습), 깊이 모델(id, revision, 라이선스) |
| `depth` | 값의 뜻, 사진의 깊이 퍼짐(p5–p95), `validation: model_estimate_unvalidated` |
| `plants[]` | `plant_id`(p01…, 왼쪽부터), `box_xyxy`, `confidence`, `status`, `provenance`, `leaf_ids`, `relative_depth`(잎 영역 합의 중앙값 등), `depth_rank_nearest_first`(1 = 가장 가까움) |
| `plant_front_back[]` | 포기 쌍마다 `a`, `b`, `diff_over_spread`, `status`, `in_front` |
| `leaf_blades[]` | `leaf_id`, `plant_id`, `box_xyxy`, `confidence`, `polygons`(사진 px, 없으면 `null`), `relative_depth`, `status`, `provenance`, `validation` |
| `petioles` | 소유자 G1 선이 있는 사진이면 목록, 없으면 `{"status": "not_available", "reason": "needs trained model"}` |
| `attachments` | 잎자루 끝마다(`blade_end`, `base_end`) `status`, `outcome`, `target`, `candidates[]`(근거 성분, `evidence_score` 는 확률 아님, 가설 경로). 없으면 `not_available` |
| `plant_bases` | 소유자 밑동 점 목록 또는 `not_available` |
| `blade_keypoints` | 소유자 잎몸 점 또는 `not_available` |
| `front_back[]` | 겹친 기관 쌍(잎–잎, 잎–잎자루, 잎자루–잎자루)마다 `a`, `b`, `overlap_px`, 둘레 깊이, `diff_over_spread`, `status`, `in_front` |
| `not_available[]` | 아직 할 수 없는 것: 소유자 선 없는 잎자루(G4), 확률 지도 위 최소비용 경로(G4), 실제 크기·3D 위치 |
| `seconds`, `seconds_by_step` | 걸린 시간 |

**`status` 값**

| 값 | 뜻 |
|---|---|
| `visible_evidence` | 사진에 보이는 근거(탐지 상자, 마스크 제안, 소유자 표시) |
| `inferred` | 틈을 건너 이은 가설이나, 20 % 깊이 규칙으로 정한 앞뒤(검증 전) |
| `unresolved` | 근거가 없거나 서로 맞서거나, 깊이 차이가 규칙보다 작음 |
| `not_available` | 학습된 모델이나 소유자 표시가 필요한 단계 |

**앞뒤 규칙(소유자, 2026-11-30)**
- 두 기관(또는 포기)의 이웃 깊이 중앙값 차이가 사진 깊이 퍼짐의 20 % 이상이면 값이 큰 쪽을 `in_front` 로 보고 `inferred` 로 표시합니다.
- 20 % 미만이면 `unresolved` 입니다.
- G3 확인 답을 본 뒤에 정한 값이므로 새 사진으로 확인해야 합니다.

### 6.2 예 (ph0244 실제 출력에서 줄임)

```json
{"schema": "homefarm-c-organ-scan-1",
 "plants": [{"plant_id": "p01", "box_xyxy": [393, 710, 3668, 3024], "confidence": 0.28, "status": "visible_evidence",
             "provenance": "model:canopy_detector_v14@v1", "leaf_ids": ["l002", "l003", "l004", "l005", "l006", "l007"],
             "relative_depth": {"median": 3.58, "native_cells": 53965, "validation": "model_estimate_unvalidated"},
             "depth_rank_nearest_first": 1}],
 "plant_front_back": [{"a": "p01", "b": "p02", "diff_over_spread": 0.123, "status": "unresolved", "in_front": null}],
 "petioles": {"status": "not_available", "reason": "needs trained model"},
 "attachments": {"status": "not_available", "reason": "needs trained model"}}
```

위 `petioles`·`attachments` 는 `photo_id` 없이 불렀을 때의 모양입니다. ph0244는 `photo_id` 를 주면 소유자 선 5개와 연결 10개가 나옵니다.

## 7. 개체 측정: 사진 1장 → 값 1벌 (`POST /api/v1/measure`, 2026-12-07, homefarm D78·D79 W-P P1)

> **2026-12-08 (R1 WP1):** 웹이 부르는 주소는 이제 homefarm.D 분석 서버의 `POST /v1/measure` 입니다.
> - 이 주소(`/api/v1/measure`)는 그대로 남고 같은 결과를 냅니다.
> - 두 주소 모두 공용 코드 `phone_analysis/measure/` 를 부릅니다 (`photo`, `v14`, `service`, `supabase_auth`).
> - 답에 `stage_status` 가 더해졌습니다 (`ok | no_key | network_error | off`, 스위치 `LEAF_STAGE_PROVIDER`).

homefarm.D 웹이 식물 사진을 저장한 뒤 부르는 주소입니다. 이 주소는 **값만 돌려주고 아무것도 저장하지 않습니다**. `farm.db`, `PLANTS`, 사진 폴더, 이력은 그대로입니다. 기록(`observations`)은 D 브라우저가 씁니다(D64).

**요청**
- 머리: `Authorization: Bearer <Supabase access token>`
- 본문(JSON): `{"photo_path": "<user id>/....jpg", "plant_id": "...", "crop": "alocasia" | null}`

**처리 순서**
1. 토큰을 Supabase `GET /auth/v1/user` 로 확인해 사용자 id를 얻습니다. 없거나 틀리면 401.
2. `photo_path` 가 `<사용자 id>/` 로 시작하지 않거나 `..` 를 담으면 403.
3. Storage `photos` 버킷에서 그 사용자의 토큰으로 사진을 받습니다. 20 MB / 5천만 화소까지, EXIF 방향을 폅니다.
4. 엔진이 등록된 v14 경로(`FARM_ENGINE=phone_analysis`)가 아니면 503. Roboflow·데모·`yolov8n.pt` 로 대신하지 않습니다.
5. 앱의 개별 사진 분석(`_analyze_file`: 가운데 포기와 그 잎)을 그대로 돌립니다. 원자료 추출(`raw_extract`)과 기관 단계는 돌리지 않습니다. 잎 마스크가 켜져 있어도 그 값은 응답에 넣지 않습니다.

**응답 200 (`schema: homefarm-c-plant-measure-1`)**

| 칸 | 내용 |
|---|---|
| `plant_id`, `photo` | 요청에서 받은 값 |
| `photo_size` | `{w, h}`, 방향을 편 뒤의 픽셀 |
| `measured_at` | UTC ISO-8601 |
| `engine` | `name: "phone_analysis"`, `model_name`·`model_version`(포기·잎 모델을 `+` 로 이음, 앱 기록과 같은 모양), `canopy`·`leaf` = `"<등록 이름> <버전> (<sha256 앞 8자>)"` |
| `measured` | `leaf_count`, `size_class`, `canopy_cm`, `leaf_max_cm`, `colour_box_rgb`, `colour_box_leaves`, `colour_box_of`, `colour_box_via` — 이름·뜻·단위는 §2.2 와 같습니다 |
| `limits[]` | 알로카시아로만 학습, v14 점수는 cv_only, 값은 제안, 거리 보정 여부(`CAM_HEIGHT_CM`) |

단계별 잎 수(`shoot/mature/old_count`)는 넣지 않습니다(P2).

**오류**

| 코드 | 언제 |
|---|---|
| 401 | 토큰 없음·거절 |
| 403 | 남의 사진 경로, `..` |
| 404 | Storage에 사진 없음 |
| 413 | 20 MB 또는 5천만 화소 초과 |
| 422 | 사진을 읽을 수 없음 |
| 503 | v14 엔진이 아님 / Supabase 설정 없음 / 로그인 확인·Storage 연결 안 됨 |

**설정**(이름만, 값은 비밀 아님): `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `FARM_ALLOWED_ORIGINS`(쉼표 목록, 기본 `http://localhost:3000`).
- Supabase 설정이 없으면 이 주소만 503 이고, `GET /api/engine` 의 `measure` 칸이 이유를 보여 줍니다. 앱의 나머지는 그대로입니다.
- 브라우저 호출(CORS)은 `FARM_ALLOWED_ORIGINS` 의 출처에서 `POST` 만 받습니다. 앱 자체 화면은 같은 출처라 영향이 없습니다.
- 토큰·사진 경로·사진은 로그에 남기지 않습니다.
- 로그인 확인 코드는 `cg_auth.py` 로, homefarm.D `api/supabase_auth.py` 를 옮긴 것입니다. C와 D가 한 프로그램이 되면 합칩니다(D77).
