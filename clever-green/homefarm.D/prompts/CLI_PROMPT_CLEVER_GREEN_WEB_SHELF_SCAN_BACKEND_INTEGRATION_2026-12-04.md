# CLI PROMPT — CLEVER-GREEN web: connect the "식물장 스캔" screens to the real backend (2026-12-04)

> Written by Claude at the owner's request, as a hand-off: it sums up what the shelf-scan build did (decisions
> D56–D63, merged into `main` as `b1956b8`) and lists what joining it to the backend (Supabase + the analysis server)
> needs. **Nothing in this prompt has been built yet.**

- **Repo:** `C:\Users\sho36\OneDrive\작업물저장소\홈팜\homefarm.D` (local git only, **no remote, no push**, D52)
- **Read-only:** `..\homefarm.C` (the analysis / scan side). Nothing there is changed from here.
- **Read first:** `docs/decisions.md` (all; D56–D63 are the shelf-scan decisions), `docs/shelf_scan_contract_draft.md`
  (**the contract** below — especially §4 "D가 추가로 필요한 것"), `docs/40_clever_green_gap_plan.md` §7 and §16,
  `supabase/README.md`, `supabase/migrations/`, `api/supabase_auth.py`, `web/README.md`, `web/AGENTS.md`.
- **Decisions:** append with the next free D number (check the file). One LOG line in `..\handoff\LOG.md`.
- **Language:** code, comments, SQL in English; screen text, `docs/` and the report in Korean. Address the owner as "소유자".
- **Do not run this at the same time as another prompt that edits `docs/decisions.md`.**

## 0. What exists now (do not redo)

The screens are finished and run **entirely on fake data in the browser**. Every screen talks to one interface; only the
implementation behind it has to change.

| Piece | File | State |
|---|---|---|
| Data interface | `web/lib/scan/repository.ts` (`ShelfScanRepository`, `getRepository()`) | 15 async methods + `subscribe`. `getRepository()` is the one swap point |
| Fake implementation | `web/lib/scan/fixture-repository.ts` | memory + `localStorage` key `clever-green-demo-v1` |
| Rules (pure) | `web/lib/scan/logic.ts` | `applyScan`, `ownerAction`, `resolveMissing`, `undoScan`, `archivePlant`, `restorePlant`, `autoName`, `itemReason`, … state in → state out. **Reuse these on the server side or port them; do not re-invent the rules** |
| Types | `web/lib/scan/contract.ts` | C's answer (`Scan`, `ScanItem`) + D's additions (marked in the file) |
| Crops | `web/lib/scan/crops.json`, `crops.ts` | `alocasia`→관엽 (알로카시아), `tomato`→토마토, `other`→종류 확인 필요; `UNDO_WINDOW_HOURS = 24` (proposal, D61) |
| Tests | `web/lib/scan/logic.test.ts` (15), `web/lib/demo-entry.test.ts` (1) | `npm test` also runs `lib/account/` (node --test, 10) |
| Screens | `web/app/greenhouses/**`, `web/components/scan/*` | 온실 상세 (기록·식물·3D·스캔 탭), 사진 → 분석 중 → 결과 → 확인 필요 / 수정 시트 → 재스캔 → 스캔 기록 → 되돌리기 |
| Fake data | `mockup/demo/shelf_scan_fixture.json` (copied to `web/public/demo/` by `web/scripts/sync-demo-assets.mjs`) | 2 greenhouses, `scan-001` (8 items), `scan-002` (re-scan) |
| Dev-only entry | `web/lib/demo-entry.ts`, `web/proxy.ts` | `DEMO_OPEN_FIXTURE_ROUTES=1` + `npm run dev` opens the screens without login (D63). Production ignores it |
| Screenshots | `docs/ui_screens/web/` (23, 390 px) | reference for "screens must not change" |
| Backend pieces that already exist | Supabase `clever-green-dev`: 13 tables + RLS + private `photos` bucket (D53); Kakao login (D54); `api/supabase_auth.py` (FastAPI bearer check, 15 tests); `/account` deletion | |

Decisions the screens follow (details in `docs/decisions.md`): D56 build on fixture behind an interface · D57 one
greenhouse = one shelf (`shelf_id` = workbench id, place = "줄-칸") · D58 "없어졌어요" = archive, never delete ·
D59 crop mapping + free-text `cultivar_name` · D60 auto names `<작물> <n>` · D61 undo latest scan for 24 h (proposal) ·
D62 "칸 바꾸기" can swap with an occupied place · D63 dev-only demo entry.

## 1. Goal

Replace `FixtureRepository` with a real implementation of `ShelfScanRepository` so the same screens read and write
Supabase and send the photo to the analysis server. **The screens and `logic.ts` rules must behave exactly as in
`docs/ui_screens/web/`.** Keep `FixtureRepository` for tests and the dev demo.

## 2. Gaps between the screens and the current schema (owner decides before any migration)

The current tables (`supabase/migrations/20261204073657_core_schema.sql`) do not hold everything the screens use.
**Do not write or apply a migration until the owner has answered §2.** Propose, per row, the smallest change; say
which tables/columns and why; show the SQL in the report first.

| Screen needs | Today | Options to propose |
|---|---|---|
| Greenhouse grid size (rows × slots), contract §4-1 | `workbenches` has `width_cm`, `depth_cm`, `pots jsonb` — no rows/slots | `rows`, `slots` columns, or inside an existing jsonb |
| Plant place `row`, `slot` | `plants.pos text`, `x`, `z`, `rot` | new int columns, or encode in `pos` ("3-2"). Relation to the old 50-place A1–E10 grid is **open (N1)** |
| Plant `status` / `archived_at` / `archived_reason` (D58) | none | columns on `plants` |
| `cultivar_name` (D59) | none (`leaf_type`, `note` exist) | column on `plants` |
| Scan items, per-item state (mark, owner answer) | `scans.result jsonb` | keep C's answer in `result`, D's per-item state in a second jsonb or a `scan_items` table |
| Owner-action record, contract §4-4 | `corrections` (`target`, `target_key`, `field`, `original_value`, `corrected_value`) | reuse `corrections` (looks like a fit) or a new table |
| Undo snapshot (D61) | none | snapshot jsonb on `scans`, or undo by replaying `corrections` |
| Scan photo | `photos` (kind `scan`) + bucket path `<user_id>/<workbench_id>/<yyyy-mm>/<photo_id>.jpg` | use as is |

Also decide **where the rules run**: in the browser (simple, but undo/apply-scan become several writes — needs a
transaction, e.g. one Postgres function per action) or on the analysis server (FastAPI, `api/`). Recommend one.

## 3. Analysis server (C)

- C's scan server does not exist yet; its field names are a **draft** until C's S0 report. The contract §4 lists 11
  things D needs from C (candidate ids for `ambiguous`, `photo_size`, `canopy_box: null`, archived plants excluded,
  input = the shelf's active plants, …). Turn them into a short question list for C; do not edit `..\homefarm.C`.
- The browser calls the analysis server with `Authorization: Bearer <Supabase access token>`; the server checks it with
  `api/supabase_auth.py` (`make_require_user`). URL: `NEXT_PUBLIC_ANALYSIS_URL` (`web/.env.example`).
- Keep the "분석 서버에 연결할 수 없어요 — 기록은 저장됩니다" state (`web/components/scan/scan-new.tsx`) for a real
  network failure. The photo must be saved before analysis, so a failed analysis can be retried.
- No threshold numbers anywhere: `registration_status` from C decides (a test in `logic.test.ts` checks this).

## 4. Steps

1. Read §0 files. Write the §2 proposal (tables, columns, where the rules run, the question list for C) into
   `docs/` and **stop for the owner's answer**.
2. After the answer: migration in `supabase/migrations/` (with RLS like the other tables: `user_id = (select auth.uid())`),
   extend `supabase/tests/rls_two_users.sql` for the new tables/columns, run it.
3. `web/lib/scan/supabase-repository.ts` implementing `ShelfScanRepository`; `getRepository()` picks it when signed in,
   the fixture only under the D63 dev flag.
4. Until C exists: a stub analysis answer that returns the fixture's `scan-001` / `scan-002` from the server side, so the
   whole path (upload → scan row → items → owner actions → undo) runs against Supabase.
5. Check: `npm test`, `npm run lint`, `npx tsc --noEmit`, `npm run build`; walk the screens signed in (real Kakao
   session) and compare with `docs/ui_screens/web/`; RLS two-user test passes.

## 5. Do not

- Do not change the screens' behaviour or texts, or `logic.ts` rules, without a decision row.
- Do not delete plants anywhere (D58). Do not show model names / probabilities on main screens.
- No secrets in files. `SUPABASE_SECRET_KEY` / `KAKAO_ADMIN_KEY` only in the server environment. Never print
  `web/.env.local`.
- Do not push, add a remote, or edit `..\homefarm.C` or `data/` originals.
- Do not weaken `web/proxy.ts`: production keeps every new route behind login.

## 6. Report (Korean, to 소유자)

What was proposed / built, decisions used, test results, what was not checked (real phone, real C server), and the
open questions (§2 answers still missing, C's S0 fields, N1).
