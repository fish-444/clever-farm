# 식물장 스캔 — 실제 백엔드 연결 제안 (2026-12-04)

> **2026-12-09, D106–D109:** `grid`·칸(줄×칸) 나누기·칸으로 같은 식물 짝짓기는 더 이상 쓰지 않음(deprecated). 웹은 `grid` 를 보내지 않고, 서버는 `grid` 가 없으면 모든 상자를 새 식물로 냄. `place_row`·`place_slot`·`grid_rows`·`grid_slots` 열은 남김(읽기만). 3D 는 등록 순서 자동 배치(D108). 아래 칸 관련 내용은 옛 기록.

지시서: `prompts/CLI_PROMPT_CLEVER_GREEN_WEB_SHELF_SCAN_BACKEND_INTEGRATION_2026-12-04.md` 의 **1단계 (제안만)**.
**아무것도 만들지 않았고 마이그레이션도 쓰지 않았습니다.** 소유자 답 (§6) 을 받은 뒤 2단계로 갑니다.

> **2026-12-05 상태:** 소유자 답 = §6 의 일곱 질문 모두 **추천대로** → 결정 **D64**. 2–4단계를 만들었고 5단계 (화면 걸어 보기) 는 일부만 했습니다.
> - 적용한 마이그레이션: `supabase/migrations/20261204094106_shelf_scan_state.sql`. §3 의 초안과 다른 점은 열 이름뿐입니다 — `rows`·`slots` → `grid_rows`·`grid_slots`, `row`·`slot` → `place_row`·`place_slot` (SQL 예약어와 겹쳐서). `save_shelf_state` 는 온실 여러 개의 버전을 한 번에 받아 "옮겼어요 → 다른 온실" 도 한 트랜잭션으로 처리합니다 (§7 에서 미뤘던 점).
> - `logic.ts` 는 **한 줄도 고치지 않았습니다.** id 는 저장 직전에 UUID 로 바꿉니다 (`assignIds`, §2 끝에서 말한 "인자 하나 추가" 대신).
> - 확인: SQL 2인 시험 18항목, 화면 쪽 테스트 34, 서버 쪽 25, 빌드 통과. 브라우저 (로그인): 온실 만들기 → 예시 사진 스캔 → 결과가 가짜 데이터 때와 같게 나오고 저장됨.
> - **아직 안 한 것:** 실제 사진 올리기 (줄이기·위치 정보 빼기 포함), 확인 필요·수정 시트, 재스캔, 되돌리기, 새로고침 뒤 같은 상태인지를 로그인 상태로 걸어 보기. 처음의 23항목 RLS 시험 다시 돌리기. §4-3 의 질문은 C 에 아직 전달되지 않았습니다.

읽은 것: `docs/decisions.md` (D1–D63), `docs/shelf_scan_contract_draft.md`, `docs/40_clever_green_gap_plan.md` §7·§16,
`supabase/migrations/` 2개, `supabase/README.md`, `api/supabase_auth.py`, `web/lib/scan/` (`repository.ts`, `contract.ts`,
`logic.ts`, `fixture-repository.ts`), `web/README.md`.

---

## 1. 한눈에

| 질문 | 추천 |
|---|---|
| 규칙 (`logic.ts`) 을 어디서 돌리나 | **브라우저에서 지금 코드 그대로**, 저장만 **DB 함수 하나로 한 번에** (§2) |
| 스키마 | 표는 새로 만들지 않음. 기존 표 4개에 열 추가 (§3) |
| 분석 서버 | C 의 서버가 생길 때까지 `homefarm.D/api/` 에 **가짜 응답 서버** (FastAPI, 토큰 확인 포함) (§4) |
| 화면 | 바꾸지 않음. 단 **빈 DB 에는 온실이 없어서** "온실 추가" 화면 하나가 필요 (§6 질문 4) |

---

## 2. 규칙을 어디서 돌릴까

화면의 규칙은 전부 `web/lib/scan/logic.ts` (438줄, 상태를 받아 새 상태를 돌려주는 함수들, 테스트 15개) 에 있습니다.
지시서는 "규칙을 다시 만들지 말 것" 을 요구합니다.

| 안 | 내용 | 장단점 |
|---|---|---|
| **(a) 추천** 브라우저 + 저장용 DB 함수 1개 | 새 저장소 구현이 ① 그 온실의 상태를 읽고 ② `logic.ts` 의 함수를 **그대로** 부르고 ③ 바뀐 것 (식물들, 스캔 1건, 조작 기록) 을 **DB 함수 하나** (`save_shelf_state`) 로 한 번에 저장. 함수는 한 트랜잭션이라 "일부만 저장" 이 없음. 온실마다 버전 번호를 두어, 다른 기기에서 먼저 바뀌었으면 저장을 거부하고 다시 읽음 | 규칙 코드와 테스트를 그대로 씀. 노트북이 꺼져 있어도 수정·되돌리기가 됨 (기록은 분석 서버 없이 저장 — D42). 새 서버 계층 없음. 단점: 규칙의 정확성은 화면 코드에 달림 — 다만 RLS 때문에 **자기 기록만** 건드릴 수 있어 남의 기록에는 영향 없음 |
| (b) Next.js 서버에서 같은 `logic.ts` 실행 | 화면 → Next.js 서버 → Supabase | 규칙이 서버에 있어 화면을 고쳐도 저장 규칙이 지켜짐. 요청마다 한 단계 더 거치고, 한 번에 저장하려면 결국 (a) 의 DB 함수가 필요. 지금 얻는 것이 적음 — 나중에 (a) 에서 옮기기 쉬움 |
| (c) 규칙을 DB 함수 (SQL) 로 다시 작성 | 조작마다 함수 하나 | 438줄을 다른 언어로 다시 씀 = 규칙이 두 벌. 지시서의 "다시 만들지 말 것" 과 어긋남. 비추천 |
| (d) 분석 서버 (FastAPI) 에서 | 파이썬으로 옮김 | 규칙이 두 벌 + **노트북이 꺼지면 식물 수정도 안 됨.** 비추천 |

`logic.ts` 는 규칙을 바꾸지 않되 **한 곳만 손봐야 합니다**: 새 식물·스캔·기록의 id 를 지금은 글자 이어 붙이기로 만듭니다
(`pl-<스캔>-<항목>`, `a1`…). DB 의 id 는 UUID 라서, id 만드는 방법을 바깥에서 넣을 수 있게 인자 하나를 더합니다
(기본값은 지금 방식 그대로 → 가짜 데이터 화면·테스트·화면 사진은 변하지 않음).

---

## 3. 스키마 — 화면이 쓰는데 지금 표에 없는 것

**새 표 없음.** 아래 SQL 은 초안이며 답을 받기 전에는 파일로 만들지도, 적용하지도 않습니다.

| 화면이 쓰는 것 | 지금 | 제안 (가장 작은 변경) | 왜 |
|---|---|---|---|
| 온실 격자 (줄 × 칸) | `workbenches` 에 없음 | `workbenches.rows`, `workbenches.slots` (정수, 1–20) | 화면의 칸 격자·3D·자리 표시가 씀. 숫자 두 개라 jsonb 에 숨길 이유가 없음 |
| 동시 수정 막기 | 없음 | `workbenches.scan_version` (정수, 저장할 때마다 +1) | §2 (a) 의 "다른 기기에서 먼저 바뀜" 확인 |
| 식물 자리 줄·칸 | `plants.pos` (글자), `x`, `z` | `plants.row`, `plants.slot` (정수, 비어 있을 수 있음 = "자리 미정"). `pos`·`x`·`z` 는 **그대로 둠** | 옛 A1–E10 자리와의 관계 (N1) 가 아직 열려 있어 섞지 않음 |
| 보관 (D58) | 없음 | `plants.status` (`active` / `archived`, 기본 `active`), `plants.archived_at`, `plants.archived_reason` | "없어졌어요" = 지우지 않고 보관 |
| 품종 이름 (D59) | 없음 | `plants.cultivar_name` (글자) | 소유자가 적는 값 |
| 누가 등록했나 | `plants.manual` (참/거짓) | `plants.registered_by` (`auto` / `owner`, 기본 `owner`), `plants.created_by_scan` (스캔 id, 스캔이 지워지면 비움) | "자동 등록" 표시와 되돌리기에 필요 |
| 작물이 아직 없음 ("종류 확인 필요") | `plants.crop` 은 **비울 수 없고 기본값 `alocasia`** | `plants.crop` 을 비울 수 있게, 기본값 제거 | 지금 그대로면 작물을 모르는 식물이 조용히 알로카시아가 됨 |
| 스캔 항목별 상태 (표시·연결된 식물·옮긴 자리) | `scans.result` (jsonb) 하나 | `scans.result` = **C 의 답 그대로**, `scans.items_state` (jsonb) = D 의 항목별 상태, `scans.missing` (jsonb) = "이번에 안 보임" 의 선택 | 항목은 항상 스캔과 함께 읽고 쓰므로 표를 따로 두면 조인만 늘어남. C 의 답과 소유자가 고친 상태를 섞지 않음 |
| 되돌리기 (D61) | 없음 | `scans.snapshot` (jsonb, 스캔 직전 그 온실의 식물들), `scans.undone_at` | `logic.ts` 가 이미 이 방식. 기록을 거꾸로 재생하는 방식은 규칙을 새로 써야 함 |
| 소유자 조작 기록 (계약 §4-4) | `corrections` (`target`, `target_key`, `field`, `original_value`, `corrected_value`, 읽기·더하기만) | `corrections` 를 **그대로 쓰고** 열 3개 추가: `scan_id`, `item_id` (글자), `plant_id` | 모양이 거의 같고 이미 "고치기·지우기 불가" 표. `target` 에는 `scan_item` / `plant` / `scan` 을 적음. 세 열에는 외래 키를 걸지 않음 — 식물·스캔이 없어져도 기록은 남아야 함 (계정을 지우면 함께 삭제) |
| 스캔 사진 | `photos` (`kind = 'scan'`, `scan_id`, `analysis_status`) + 버킷 경로 | **그대로** | 이미 맞음 |

```sql
-- 초안 (적용하지 않음)
alter table public.workbenches
  add column rows integer check (rows between 1 and 20),
  add column slots integer check (slots between 1 and 20),
  add column scan_version integer not null default 0;

alter table public.plants
  add column "row" integer check ("row" >= 1),
  add column slot integer check (slot >= 1),
  add column status text not null default 'active' check (status in ('active', 'archived')),
  add column archived_at timestamptz,
  add column archived_reason text,
  add column cultivar_name text,
  add column registered_by text not null default 'owner' check (registered_by in ('auto', 'owner')),
  add column created_by_scan uuid,
  alter column crop drop not null,
  alter column crop drop default,
  add foreign key (created_by_scan, user_id) references public.scans (id, user_id) on delete set null (created_by_scan);

alter table public.scans
  add column items_state jsonb not null default '[]'::jsonb,
  add column missing jsonb not null default '[]'::jsonb,
  add column snapshot jsonb,
  add column undone_at timestamptz;

alter table public.corrections
  add column scan_id uuid,
  add column item_id text,
  add column plant_id uuid;

-- save_shelf_state(workbench_id, expected_version, plants jsonb, scan jsonb, actions jsonb) returns integer
--   한 트랜잭션: 버전 확인 -> 식물 upsert -> 스캔 upsert -> corrections insert -> 버전 +1.
--   security invoker (RLS 가 그대로 적용됨), search_path 고정. 식물은 지우지 않음 (D58).
```

- RLS 는 새 열에 따로 필요 없습니다 (행 단위 정책이 이미 있음). `save_shelf_state` 는 호출한 사람의 권한으로 돌아 RLS 를 그대로 받습니다.
- `supabase/tests/rls_two_users.sql` 에 더할 것: B 가 A 의 온실로 `save_shelf_state` 를 부르면 거부, A 의 스캔 `snapshot`·`items_state` 를 B 가 못 읽음, 보관한 식물도 남에게 안 보임, 옛 버전 번호로 저장하면 거부, `corrections` 의 새 열도 고치기·지우기 불가.
- **넣지 않기로 한 것:** "한 칸에 살아 있는 식물 하나" 를 DB 제약으로 강제하는 것. 화면의 "자리 바꾸기" (D62) 는 두 식물을 한 번에 바꾸는데, 이 제약은 그 순간을 막습니다. 지금은 규칙 (`logic.ts`) 이 지키고, N1 이 정해지면 다시 봅니다.

---

## 4. 분석 서버 (C) 와 그 전의 가짜 서버

### 4-1. 흐름

```
사진 고름 → ① Storage 에 올림 + photos 행 (analysis_status = pending)
          → ② 분석 서버 POST /v1/scan  (Authorization: Bearer <Supabase 토큰>; 온실 id, 사진 경로, 그 온실의 살아 있는 식물들)
          → ③ 답 (계약 §1 의 Scan) 을 화면이 logic.ts 로 적용 → save_shelf_state 로 한 번에 저장 (photos → done)
②가 실패하면: "분석 서버에 연결할 수 없어요 — 기록은 저장됩니다" + "분석 다시 시도" (사진은 ①에서 이미 저장됨, photos → failed)
```

- 분석 서버는 **답만 돌려주고 DB 에 쓰지 않습니다.** 쓰는 곳이 한 군데 (화면 → DB 함수) 라 규칙이 한 벌로 남습니다. (계획 §3-3 의 "분석 서버가 결과를 직접 씀" 과 다른 점 — 스캔에 한해서.)
- 토큰 확인은 `api/supabase_auth.py` 의 `make_require_user` 그대로.

### 4-2. C 가 생길 때까지: 가짜 응답 서버

`homefarm.D/api/scan_stub.py` (FastAPI): `/v1/scan` 이 가짜 데이터의 `scan-001` (그 온실의 첫 스캔) 또는 `scan-002` (두 번째부터) 를 돌려줍니다.
가짜 데이터의 식물 id 는 진짜 DB 의 id 와 다르므로, 받은 "살아 있는 식물들" 의 자리 (줄·칸) 로 맞춰 바꿔서 돌려줍니다.
이렇게 하면 올리기 → 스캔 행 → 항목 → 소유자 조작 → 되돌리기 전체가 Supabase 위에서 돕니다.
실행은 지금 앱과 같은 파이썬 (`.venvs\homefarm_c`) — 새 패키지 없음. C 의 폴더는 건드리지 않습니다.

### 4-3. C 에 물을 것 (계약 초안 §4 에서)

| # | 질문 |
|---|---|
| 1 | 온실 1개 = 선반 1개로 보고 `shelf_id` 에 온실 id 를 보냅니다. 괜찮은가요? 선반의 줄 × 칸 수는 D 가 정해 보냅니다 — C 가 사진에서 추정해 돌려줄 계획이 있나요? |
| 2 | `row` 1 = 앞줄, `slot` 1 = 왼쪽으로 가정했습니다 (S0 Q2). 확정 값은? |
| 3 | 보관한 (`archived`) 식물은 후보와 `missing_now` 에서 빼 주세요. D 는 살아 있는 식물만 입력으로 보냅니다 |
| 4 | 입력 모양: `[{plant_id, row, slot, crop}]` 이면 되나요? 더 필요한 것 (예: 지난 사진) 이 있나요? |
| 5 | `match: ambiguous` 일 때 후보를 `candidate_plant_ids` (가까운 순) 로 받고 싶습니다 |
| 6 | 세운 사진의 크기 `photo_size {w, h}` 를 답에 넣어 주세요 (상자를 그릴 때 필요) |
| 7 | `association: pot_without_canopy` 이면 `canopy_box: null` 인가요? |
| 8 | `crop_type: other` 는 C 가 `auto` 로 보내도 D 는 항상 묻습니다. 문제 없나요? |
| 9 | 소유자 조작 기록을 어떤 모양으로 가져가나요? (지금: 고친 칸 하나당 한 줄 — `scan_id, item_id, plant_id, field, old, new, at`) |
| 10 | 한 장 분석에 걸리는 시간과, 요청을 기다리는 방식인지 "접수 → 나중에 결과" 방식인지 |
| 11 | 사진을 어떻게 받나요? (Storage 경로 + 사용자 토큰으로 직접 읽기 / 화면이 파일을 보내기) |

이 표는 C 쪽 작업에 전달할 질문 목록입니다. `homefarm.C` 는 고치지 않았습니다.

---

## 5. 만들 것 (답을 받은 뒤)

| 단계 | 내용 | 확인 |
|---|---|---|
| 2 | 마이그레이션 1개 (§3) + `save_shelf_state` + RLS 시험 확장 | 2인 시험 전부 통과, 보안 점검 0건 |
| 3 | `web/lib/scan/supabase-repository.ts` (같은 인터페이스). 로그인하면 이것, 개발용 입구 (D63) 에서만 가짜 데이터. `logic.ts` 에 id 만드는 인자 하나 | `npm test` (기존 26개 + 새 것), lint, 타입 검사, 빌드 |
| 4 | `api/scan_stub.py` + 테스트 | 토큰 없으면 401, 첫 스캔·재스캔 답 |
| 5 | 로그인한 상태로 화면을 처음부터 끝까지 걸어 보고 `docs/ui_screens/web/` 와 비교 | 사진 올리기 → 결과 → 확인 필요 → 수정 → 재스캔 → 되돌리기, 새로고침·다른 브라우저에서 같은 상태 |

---

## 6. 소유자가 정할 것

| # | 질문 | 선택지 (추천이 앞) |
|---|---|---|
| 1 | 규칙을 어디서 돌리나 (§2) | (a) 브라우저 + 저장용 DB 함수 1개 / (b) Next.js 서버 |
| 2 | 스키마 변경 (§3) | 표대로 (새 표 없음, 열 추가) / 스캔 항목을 따로 표로 / 조작 기록을 새 표로 |
| 3 | `plants.crop` 을 비울 수 있게 바꾸기 | 바꿈 ("종류 확인 필요" 를 그대로 저장) / 그대로 두고 모르는 작물은 `other` 라는 값으로 저장 |
| 4 | **빈 DB 에는 온실이 없습니다** (가짜 데이터는 온실 2개가 미리 있음). 스캔 화면에 들어가려면 온실을 만들어야 함 | (a) 이번에 "온실 추가" 화면을 최소로 만듦 (이름, 빛, 줄 수, 칸 수 — 계획의 순서 1 일부) / (b) 처음 로그인하면 "내 온실" 하나를 자동으로 만듦 (3줄 × 5칸) / (c) 둘 다 |
| 5 | 새 온실의 줄 × 칸 기본값 | 3 × 5 (가짜 데이터와 같음) / 5 × 10 (옛 앱의 50칸과 같음) — N1 과 이어짐 |
| 6 | 가짜 분석 서버 위치 (§4-2) | `homefarm.D/api/` 의 FastAPI (노트북에서 켬 — "서버 꺼짐" 화면도 실제로 시험됨) / Next.js 안의 가짜 응답 (노트북 없이 됨, 대신 실제 경로와 다름) |
| 7 | 되돌리기 24시간 (D61) | 아직 "제안" 입니다. 그대로 확정할지 |

N1 (옛 60 × 40·50칸과 줄·칸의 관계) 은 이 작업에서 정하지 않아도 됩니다 — 옛 열 (`pos`, `x`, `z`) 을 그대로 두므로 나중에 이을 수 있습니다.

## 7. 확인하지 못한 것 · 한계

- 실제 C 서버가 없어 §4-3 의 답은 모릅니다. 계약의 칸 이름은 C 의 S0 보고 전까지 초안입니다.
- `logic.ts` 의 상태는 "그 온실의 식물 전부 + 스캔 전부" 를 한 번에 다룹니다. 스캔이 많이 쌓인 뒤의 읽기 양은 재지 않았습니다 (필요하면 최근 스캔만 읽도록 좁힘).
- "옮겼어요 → 다른 온실" 은 두 온실을 한 번에 바꿉니다. `save_shelf_state` 가 온실 두 개를 한 트랜잭션에서 다뤄야 하는지는 2단계에서 `logic.ts` 를 줄 단위로 보고 정합니다.
- 실제 폰에서의 사진 올리기 (크기 줄이기, 방향, 위치 정보 빼기 — 계획 §6-4) 는 이 제안에 넣지 않았습니다. 스캔 사진을 진짜로 올리게 되므로 3단계에서 함께 다뤄야 합니다.
