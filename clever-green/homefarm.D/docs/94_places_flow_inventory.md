# 장소 흐름 조사 (2026-12-09, 지시서 "places scan where move 3D autolayout")

브랜치 `wp-places-flow` (`wp-place-names` 위). §0 의 "장소 = workbench" 는 맞음: 멈출 이유 없음.

## A1. 칸·장소 필드를 쓰고 읽는 곳

| 필드 | 쓰는 곳 | 읽는 곳 |
|---|---|---|
| `plants.place_row/place_slot` | `save_shelf_state` (`supabase/migrations/20261207104941_crop_group_shape.sql`, 웹이 보낸 값 그대로) ← `web/lib/scan/supabase-store.ts:89-90` | `supabase-store.ts:52-53` → `Plant.row/slot` |
| `Plant.row/slot` (웹) | `logic.ts` `bind`·`placePlant`(자리 바꾸기)·`resolveMissing`·`restorePlant`("자리 미정")·`setPlantPlace`; 수정 시트 칸 필드 `sheets.tsx:181-219,268-273`; 칸 고르기 `parts.tsx:104-130` | 3D 위치 `greenhouse-view.tsx:115-140`, 목록 정렬 `greenhouse-view.tsx:205`, 분석 탭 `analysis-tab.tsx:27,38`, 사진 위 번호 `parts.tsx:75,94`, 확인 시트 `sheets.tsx:20,133,260` |
| `workbenches.grid_rows/grid_slots` | 새 장소 3×5 고정 `place-sheet.tsx:15` → `supabase-store.ts:195` | `supabase-store.ts:26-27` → `gridOf` `backend-repository.ts:79` → 스캔 요청 `grid` |
| `grid` (스캔 요청) | `backend-repository.ts:55,79` | API `api/scan_engine.py:75-83,97-160` (칸 나누기·짝짓기·`grid_trusted`) |
| `plants.pos/x/z/rot` | 옛 데이터·가져오기(`import_my_data`)만 | 새 웹은 안 읽음 |
| `workbench_id` | 식물·스캔·기록(`care_logs`, `day_comments`, `photos`) | 기록 탭 장소 거르기 `web/lib/records/supabase-records.ts:194,212-215` |

## A2. 다시 찍을 때 칸 짝짓기(D68 ④)에 기대는 것

- API `scan_engine.py:141-160`: 같은 칸 → `same_plant`, 빈 칸 → `new_plant`, 겹치면 `ambiguous`, 칸에 식물 있는데 상자 없음 → `missing_now`, `grid_trusted`.
- 웹 `logic.ts` `proposedTarget`(API `match` 사용), `applyScan` 이 `missing_now` → `rec.missing` → 결과 화면 "이번에 안 보임"(`scan-result.tsx`)과 `resolveMissing`(그대로/옮김/없어짐 → 보관).
- 되돌리기: `snapshot` 은 식물 전체를 되돌림(칸 포함) — 칸이 없어도 그대로 동작.
- `corrections`: `place` 필드 기록(`placePlant`) — 새 흐름에선 안 생김.
- DB: `scans.missing` 열.

## A3. 장소 만들기·고치기 화면

`components/scan/place-sheet.tsx`(D102·D103): 이름 + 선반/창가. `light_type` 은 종류에서 정함(선반 → 인공광, 창가 → 창가, 제안값), 칸 3×5 숨김. 폭·깊이는 화면에 없음(null).

## A4. 3D 위치와 크기

`greenhouse-view.tsx:115-140`: 칸(row, slot)을 `width_cm × depth_cm` 판 위 격자로 바꿔 놓음. 칸 없는 식물은 3D 에 안 그림(목록만). 크기는 마지막 측정 `canopy_cm`(D84, 최소값 지금 규칙). 모양은 `shape_key` 프리셋.

## B. DB (2026-12-09 소유자 yes, 개발 DB 적용)

`supabase/migrations/20261209130050_workbench_kind_and_place_flow.sql` (적용 버전 이름). 적용 뒤: 장소 1·식물 7 그대로, `placed_at`·`photos_per_scan` 값 있는 행 0. 시험: `rls_two_users` 48/48, `shelf_state_two_users` 18/18, `move_plants_two_users` 10/10 PASS, 남은 시험 사용자 0.
- `workbenches.kind`: 이미 있음(20261209092140). 개발 DB에 `light_type='창가'` 행 0개 → 바꿀 행 없음.
- `workbenches.photos_per_scan integer null (>= 1)`.
- `plants.placed_at timestamptz null` (제안: 옮긴 시각, 3D 순서 = `coalesce(placed_at, created_at)`).
- `move_plants(uuid[], uuid)`: 내 것·활성·보관 안 한 장소만, 칸 지움, 두 장소 `scan_version` +1, 권한은 `save_shelf_state` 와 같음(authenticated 만).
- `save_shelf_state`: **안 바꿈.** 웹이 새 식물엔 null, 옛 식물엔 읽은 값을 보내면 아무것도 다시 쓰이지 않음.
- 기록(`care_logs` 등)의 `workbench_id` 는 옮겨도 그대로(지시서 "records unchanged") → 장소별 기록 탭에서 옮긴 식물의 옛 기록은 옛 장소에 남음.
- 시험: `supabase/tests/move_plants_two_users.sql` M01–M10. 개발 DB 에서 마이그레이션 + 시험을 한 트랜잭션으로 돌리고 되돌림: 10/10 PASS, 장소 1·식물 7 그대로, 새 열·함수 남지 않음.
