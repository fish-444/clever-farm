# CLI PROMPT — CLEVER-GREEN Phase 1: current vs target structure — gap analysis and plan (read-only) (2026-12-04)

**Work in:** `C:\Users\sho36\OneDrive\작업물저장소\홈팜\homefarm.D`
**New baseline document:** `prompts/CLEVER_GREEN_개발계획_기술인수인계_2026-12-04.md` — read it in full first. It is the owner's new standard for the software service (CLEVER-GREEN = what homefarm C's app + homefarm D were building).
**Also read:** `docs/decisions.md` (D1–D30), `docs/00_survey.md`, `docs/10_design.md`, `docs/20_ui_spec.md`, `mockup/`, and read-only in `homefarm.C`: `README.md`, `docs/decisions.md`, `docs/app_api.md` (if it exists), `alocasiafarm/alocasia-farm/` (`main.py`, `static/`, `requirements.txt`, tests), `phone_analysis/`, `models/registry.json`.

**Do now: analysis and plan only (baseline §8). No code, no install, no account creation, no edit outside `homefarm.D` except one LOG line. Then stop and report in Korean.**

---

## 1. Owner decisions (add to `docs/decisions.md`)

| # | Decision |
|---|---|
| D31 | **The CLEVER-GREEN document is the new baseline.** Where it differs from earlier decisions, it wins: D3 (runs on the laptop) and D6 (SQLite on the laptop) become the *current state*, not the target. Target: Supabase PostgreSQL + Storage, Supabase Auth with Kakao, FastAPI backend, web app → PWA. |
| D32 | **워크벤치 = 온실.** One workbench is one greenhouse in the mockup and spec (it holds the plants; "식물장 스캔" is the registration feature inside it). Propose which word the UI shows and use one word everywhere. |
| D33 | **Kakao login prompt of 2026-12-03 (D30, self-built FastAPI auth module) is on hold — do not build it.** Login will go through Supabase Auth. If `homefarm.D/auth/` already exists, do not delete it; list it in the report and say what would be reused or dropped. |
| D34 | **Kakao email (`account_email`) is undecided.** Do not assume either way. In the plan, describe both paths: (a) no email — omit `account_email` and enable "Allow users without an email" in the Supabase Kakao provider; (b) Biz App conversion to request email. Say what each changes; the owner decides later. |
| D35 | **Billing is not connected now.** No payment provider, no purchase/subscription code, no limits enforced (no "3 free workbenches" check, no analysis paywall). In the schema proposal only, show where entitlement data would attach later (baseline §6), marked "나중". |

Still in force from earlier work: data read-only; analysis sources and honesty labels ("잠정 프로필", "근거 보기", "사진 분석 모델 없음", "구현 중", "시연 결과"); no keys or secrets in files; D11 (C first; homefarm A / the CLEVER-FARM device connects later); D13–D29 UI decisions unless the baseline contradicts them — list any contradiction instead of choosing.

---

## 2. Write `docs/40_clever_green_gap_plan.md` (Korean)

Answer the eight items of baseline §8, each with file paths as evidence:

1. **구현된 기능 / 미구현 기능** — table: baseline feature (워크벤치 등록, 개체·환경 관리, 자재, 캘린더, 다시점 분석, 시계열, Agent, MCP) × where it exists today (C app, `phone_analysis`, D mockup, nowhere).
2. **현재 스택** — frontend (single `static/index.html` + three.js), backend (FastAPI), DB (SQLite `state`/…), storage (local photo folder), auth (none).
3. **DB·인증 구조** — current tables → proposed PostgreSQL schema keyed by Supabase user UUID (User → Workbench(=온실) → Plant → Images / Logs / Analysis; Calendar; Inventory), RLS policy per table in one line each, Storage bucket layout and access rule. Include the new tables already designed in D (greenhouses, day_comments, care_logs, stock_items, soil_mix).
4. **카카오 로그인에 필요한 변경** — Supabase Auth flow, Kakao console items (Redirect URI = the Supabase callback URL), how FastAPI verifies the Supabase JWT on each request, session handling in a PWA, and the two email paths of D34.
5. **PWA 전환에 영향을 주는 구조 문제** — e.g. relative static mount, local file paths for photos, no HTTPS, server-side sessions, 3D viewer weight on phones.
6. **모바일 호환성 문제** — camera/upload, image size, touch, Safe Area, iOS Safari limits (push, install, OAuth redirect in standalone mode).
7. **기존 기능을 유지하며 확장하는 방법** — give **2–3 options with trade-offs, recommendation first**, for the frontend question in particular: (a) keep the FastAPI + HTML app and make it responsive/PWA; (b) Next.js + TypeScript + Tailwind/shadcn as the baseline recommends, calling the same FastAPI API; (c) hybrid/staged. For each: what is rewritten, what is kept (tests, `phone_analysis`, 3D viewer), rough size, risk. Same for where the analysis models run (CPU server first vs GPU; v14 YOLO runs on CPU).
8. **단계별 구현·검증 계획** — map to baseline Phases 1–5 with a stop-and-report point after each, what is verified at each stop (tests, RLS check with two test users, phone check), and **data migration**: how existing SQLite records and photos move to Supabase (script, dry-run, row counts, rollback), and what happens to the JSON/CSV backup (D10).

Also list:
- **비용·계정:** which accounts the owner must create (Supabase, Vercel, Kakao Developers, server) and which free-tier limits matter (DB size, storage, bandwidth) — check the current official pages and cite them; do not quote limits from memory.
- **개인정보:** photos and records leave the laptop; what the privacy policy / terms must cover (baseline §5.1), account deletion policy.
- **Open questions for the owner**, short, with options.

Verify Kakao / Supabase / Next.js PWA details against the official documents listed in baseline §8 at the time of writing, and cite the page for each claim.

---

## 3. Report (Korean, short)

1. 읽은 것.
2. 만든 파일 (`homefarm.D` 안만).
3. 현재 ↔ 목표 차이 요약 (표 한 개).
4. 추천안: 프런트엔드, DB 이전, 로그인, 분석 서버.
5. 사용자가 정할 것 (이메일 경로 D34 포함).
6. 한계, 한 줄씩.

Then stop and wait. Nothing is built until the owner says go.
