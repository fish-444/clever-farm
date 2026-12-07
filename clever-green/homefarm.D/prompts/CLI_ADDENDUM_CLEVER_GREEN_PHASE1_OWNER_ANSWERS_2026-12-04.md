# CLI ADDENDUM — CLEVER-GREEN Phase 1: owner answers given in advance (2026-12-04)

Read after `CLI_PROMPT_CLEVER_GREEN_PHASE1_GAP_ANALYSIS_PLAN_2026-12-04.md`. **This file wins over it.** Add D36–D39 to `homefarm.D/docs/decisions.md`. Phase 1 is still analysis and plan only: no code, no install, no account creation, then stop and report in Korean.

## Owner answers

| # | Question | Decision |
|---|---|---|
| D36 | Frontend | **Staged move to Next.js.** FastAPI and the analysis code stay. New screens are built in Next.js + TypeScript (Tailwind, shadcn/ui); existing screens are moved over one at a time. In §2 item 7 of the main prompt, do **not** compare three options any more: plan this path — the order in which screens move, how old and new screens run side by side during the move (routing, shared login session), what happens to the 3D viewer (`three.js`), and which existing tests keep guarding the API. |
| D37 | UI word | **The screen says "온실".** "Workbench" is the internal / data name only (table and API names may use `workbench`); it does not appear in the UI. Supersedes the "propose which word" line in D32. |
| D38 | Existing data | **No migration. Start empty in Supabase.** The current SQLite records and photos are test data and stay on the laptop untouched (do not delete them). Drop the migration script, dry-run and rollback from §2 item 8; keep only one line saying the old data is left as it is. |
| D39 | Analysis backend | **Runs on the owner's laptop during development**, moved to a server before deployment. Plan for it: how the hosted frontend reaches a laptop backend during development (options with trade-offs, recommendation first — e.g. frontend also run locally vs a tunnel), what the user sees when the laptop is off ("분석 서버에 연결할 수 없어요 — 기록은 저장됩니다"), and what must change when it moves to a CPU server. No GPU server in the plan for now. |

Unchanged: D31, D33 (old Kakao module on hold), D34 (Kakao email undecided — describe both paths), D35 (billing not connected, no limits enforced).

## Report

In the "사용자가 정할 것" part, do not ask these four again. Ask only what is still open (the email path, accounts to create, anything new the analysis finds).
