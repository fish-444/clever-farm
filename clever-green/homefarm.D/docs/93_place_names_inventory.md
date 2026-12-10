# 장소 이름 (선반 / 창가) — Part A 조사와 Part B 데이터 모델 (2026-12-09)

지시서: `CLI_PROMPT_CLEVER_GREEN_PLACE_NAMES_SHELF_WINDOW_COUNT_CHECK_BEFORE_CLASSIFY_UI_DB_2026-12-09.md`.
소유자 선택(2026-12-09): **온실 = 장소.** 새 `places` 테이블 대신 지금의 온실 행(`workbenches`)에 종류(kind)를 더한다.
작업은 별도 작업 폴더(`wp-place-names`, git worktree)에서 한다. 같은 시각 화분 수 작업(`wp-scan-pot-count`)이 진행 중이기 때문이다.

## A1. 식물의 자리를 담는 곳

| 곳 | 열 | 정의 |
|---|---|---|
| `workbenches` (앱의 "온실") | `name`, `width_cm`, `depth_cm`, `light_type`(창가·인공광·둘 다), `pots` jsonb(옛 앱 화분 좌표), `calib` | `supabase/migrations/20261204073657_core_schema.sql:55` |
| `workbenches` | `grid_rows`, `grid_slots`, `scan_version` | `20261204094106_shelf_scan_state.sql:6` |
| `plants` | `workbench_id`(not null, 복합 FK), `pos`·`x`·`z`·`rot`(옛 앱 격자, 쓰지 않음) | `core_schema.sql:74` |
| `plants` | `place_row`, `place_slot` ("줄-칸") | `shelf_scan_state.sql:13` |
| `scans` 기록의 항목 | `row`, `slot`, `moved_from` (스캔 스냅숏 JSON) | `web/lib/scan/contract.ts`, `logic.ts:149` |

개발 DB(2026-12-09 읽기만): 온실 1개(사용자 1명), 식물 7개(모두 active, 모두 줄-칸 있음), 이름 겹침 0, `light_type` 은 인공광뿐.

## A2. 쓰는 곳과 읽는 곳

| 하는 일 | 파일:줄 |
|---|---|
| 온실 만들기 (줄 수·칸 수 입력) | `web/components/scan/demo-banner.tsx:156` → `supabase-store.ts:192` |
| 온실 읽기 (grid_rows/slots) | `web/lib/scan/supabase-store.ts:25`, `:127` |
| 식물 읽기·쓰기 (place_row/slot) | `supabase-store.ts:49`, `:86`; DB 함수 `save_shelf_state`(`shelf_scan_state.sql:116`) |
| 스캔 결과로 자리 정하기·옮기기·빈 칸 처리 | `web/lib/scan/logic.ts:113`(placePlant), `:165`, `:183`, `:303`, `:323`, `:382`, `:392`(setPlantPlace) |
| 스캔 결과 화면 (칸 표시, "칸 이동", 끝 칸 확인) | `web/components/scan/scan-result.tsx:66`, `:105`, `:109`, `:269` |
| 항목·식물 수정 시트의 칸 고르기 (`PlaceGrid`) | `web/components/scan/sheets.tsx:142`, `:181`–`:219`, `:268`; `parts.tsx:104` |
| 사진 위 상자 이름 ("3번 · 2-4") | `web/components/scan/parts.tsx:75`, `:94` |
| 식물 목록·3D | `web/components/scan/greenhouse-view.tsx:110`(줄-칸 → x,z), `:189`(줄-칸 순 정렬), `:203` |
| 분석 탭 식물 고르기 | `web/components/scan/analysis-tab.tsx` |
| 기록 탭 (온실별 거르기, `workbench_id`) | `web/lib/records/supabase-records.ts` |
| 보관·되살리기 (자리가 차 있으면 자리 비움) | `supabase/migrations/20261206030753_recoverable_delete.sql:146` |
| 내 데이터 내려받기 / 되살리기 | `web/lib/account/export-data.ts:13` (행 전체), `20261206054131_import_my_data_column_defaults.sql` (없는 열은 기본값) |
| 스캔 서버 (상자 중심 → 줄-칸, 격자 신뢰) | `api/scan_engine.py:12`, `:18`, 요청 `grid: {rows, slots}` `:74` |
| devmap | `devmap/build_map.py` (scan 계약 필드) |

## A3. 3D 가 자리를 쓰는 방법

`greenhouse-view.tsx:110` 에서 줄-칸을 온실 폭·깊이로 나눈 격자의 x, z 로 바꾼다(줄 1 = 앞, 칸 1 = 왼쪽). 그리기에 필요한 것은 식물마다 `x`, `z`, 모양(`lookOf(crop)`), 크기(`canopy_cm`, 5 cm 최소 규칙)뿐이다. 자리 없는 식물은 3D 에 없다("자리 미정 n개는 3D 에 없어요").

## A4. 지금 스캔 결과 순서와 새 순서

지금: 사진 → `/v1/scan` (상자 + 줄-칸 + 작물 제안을 한 번에) → 결과 화면(항목마다 자동/확인 필요, 칸 이동, 빠진 식물) → 항목별 확인·수정(칸 고르기 포함) → 저장(`save_shelf_state`).

새 순서(소유자 §0.1): 사진 + 화분 수(선택) → 포기 찾기 → **수 확인**(입력했고 다를 때만) → 분류 제안 → 사용자 확인 → 고른 장소에 한 번에 등록. 수 확인 단계는 `wp-scan-pot-count`(아직 합쳐지지 않음)의 몫이고, 이 작업에서는 그 브랜치가 끝난 뒤 이어 붙인다.

**열린 문제:** 지금 스캔 로직은 다시 찍은 사진의 상자를 **같은 칸의 기존 식물**과 맞춰 갱신·이동·빠짐을 판단한다(`logic.ts`). 칸을 없애면 이 맞춤 기준이 사라진다. 소유자 결정이 필요하다(보고서 질문).

## B. 데이터 모델 (2026-12-09 소유자 yes, 개발 DB 적용)

파일: `supabase/migrations/20261209092140_place_kind.sql` (적용 버전 이름과 맞춤). 적용 뒤 개발 DB: 장소 1개(`shelf`), 식물 7개 그대로.

```sql
alter table public.workbenches
  add column kind        text not null default 'shelf' check (kind in ('shelf', 'window')),
  add column archived_at timestamptz;

create unique index workbenches_name_per_user
  on public.workbenches (user_id, lower(regexp_replace(name, '\s', '', 'g')))
  where archived_at is null;
```

- 왜 새 테이블이 아닌가: 지금 온실 행이 이미 "이름 있는 한 곳"이고, 모든 식물이 `workbench_id`(not null)로 거기에 속한다. 장소 = 온실로 두면 데이터 옮기기가 없고(식물 7개 그대로), 기록·사진·스캔의 연결도 그대로다. "장소 미정" 식물은 생기지 않는다.
- 기존 행: 온실 1개 → `kind = 'shelf'`, 식물 7개 → 그 장소 그대로. 전후 수 같음, 못 옮긴 식물 0.
- 옛 열(`place_row`, `place_slot`, `grid_rows`, `grid_slots`, `pos`, `x`, `z`)은 남기고 앱이 더 이상 쓰지 않는다(읽기는 가능).
- RLS: 새 정책 없음. 지금 `workbenches` 와 `plants` 의 `own_rows` 정책(ALL, authenticated, `user_id = (select auth.uid())`)이 새 열에도 그대로 적용된다.
- 이름 규칙: 보관 안 한 장소끼리 대소문자·공백 무시하고 한 사용자 안에서 하나. 개발 DB 겹침 0.
- 주의: "파일에서 되살리기"로 이미 있는 이름의 다른 장소를 들여오면 그 장소 행이 건너뛰어지고, 그 장소의 식물은 연결이 없어 되살리기가 실패한다. 되살리기 쪽 처리(이름 뒤에 번호 붙이기 등)는 소유자 결정 뒤에 한다.

## C. 화면 (1차, 2026-12-09)

끝난 것: 장소 시트(목록·새 장소·이름/종류 바꾸기·보관, 같은 이름과 식물 있는 장소 보관 막기), 홈의 장소 목록(아이콘), 장소 화면 윗줄, 창가 = 3D 없이 목록. 저장소: `updateGreenhouse`(fixture·Supabase), 규칙 `web/lib/scan/place.ts` 의 `checkPlace`(테스트 `place.test.ts`).
새 장소의 빛과 숨은 스캔 격자는 제안값: 선반 → 인공광, 창가 → 창가, 격자 3 × 5 (스캔 서버가 아직 격자를 요구).
남은 것(다시 찍을 때 기준 결정 뒤): 스캔 흐름에서 칸 단계 빼기와 "어디에 둘까요?", 식물 수정 시트의 장소 바꾸기(기록 행의 `workbench_id` 도 함께 옮길지 결정 필요), 3D 자동 배치(저장 좌표 없이 등록 순서), 창가 3D 모양, 계약·devmap·`90_cd_connection_spec.md`.
스크린샷(휴대폰 크기): `C:/homefarm_data/homefarm_d_work/place_names_261209/01_place_list.png` … `07_window_card_list.png`.
