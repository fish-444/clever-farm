# CLI PROMPT — CLEVER-GREEN web: build the "식물장 스캔" automatic-registration UI in Next.js (2026-12-04, rev 2)

> **rev 2 (2026-12-04, edited by Claude at the owner's request — prompt text only, nothing was built).** The first version was written before Phase 1-A / 1-B / 1-C ran. It assumed no Node, no app folder, no Supabase and an untested OneDrive method. Those are now facts, so §0 (state), §2 (before you start), §3 (app shape), §5–§7 were brought in line with them. The first version is in git (commit `39c9605`). What the screens must do (§1 decisions, §4 screens) is unchanged except where marked **(rev 2)**.

- **Repo:** `C:\Users\sho36\OneDrive\작업물저장소\홈팜\homefarm.D` (git repository; git dir is outside the folder, see `docs/40_clever_green_gap_plan.md` §14-0)
- **Read-only:** `..\homefarm.C` (nothing there is changed)
- **Read first:** `docs/decisions.md` (all, D1–D55), `docs/40_clever_green_gap_plan.md` (especially §7, §14-0, §15-0, §16), `docs/20_ui_spec.md`, `mockup/` (design reference: colours, cards, bottom tabs, `viewer3d.js`), `web/README.md`, `web/AGENTS.md` (this Next.js version differs from older ones — read the guide in `web/node_modules/next/dist/docs/` before writing code), `supabase/README.md`, and `prompts/CLI_PROMPT_HOMEFARM_D_SHELF_SCAN_AUTO_REGISTER_SCREENS_FROM_C_CONTRACT_2026-12-04.md` (called **the contract prompt** below).
- **Decisions:** append with the next free D numbers — **the next free number is D56** (check the file; do not reuse numbers; say which numbers you used). One LOG line.
- **Language:** code, comments and the contract file in English; every screen text and the report in Korean. Address the owner as "소유자".
- **Do not run this at the same time as another prompt that edits `docs/decisions.md`.**

## 0. What this is, and the state it starts from

The contract prompt asked for a **static mockup** of the automatic-registration screens. The owner now wants the **real frontend** for them. So:

- The contract prompt's **§1 (data contract), §2 (screen rules), §3 (screen list), §4 (fixture)** still apply.
- Its deliverable changes: build the screens in the **Next.js app** (D39), not in `mockup/`. `mockup/` is not edited; it stays the design reference. The contract prompt's §5 "static mockup only: no server, no DB, no install" is replaced by this prompt.
- C's scan server does not exist yet. So the **scan and plant data of this build run entirely on the fixture**, behind a data interface that the real backend replaces later with no screen change.

**State on 2026-12-04 (rev 2) — do not redo any of this:**

| Item | State |
|---|---|
| Node.js | 26.14.0 LTS installed (`C:\Program Files\nodejs`; an already-open shell may need it added to PATH) |
| App | `web/` exists: Next.js 16.5 (App Router, Turbopack), React 19, TypeScript, Tailwind CSS 4, shadcn/ui (style `base-nova`, Base UI), ESLint. `npm run lint`, `npm run build` pass |
| OneDrive | **The OneDrive sync client is off and stays off (D51).** The junction method failed on this PC (npm deletes a `node_modules` junction; a `.next` junction breaks the build). `node_modules` and `.next` are ordinary folders in `web/`. Do not create junctions or symlinks |
| git | Local only, **no GitHub, no remote, no push (D52)**. Commit locally at the end |
| Supabase | Project `clever-green-dev` exists with 13 tables, RLS and the `photos` bucket (D53, `supabase/migrations/`). `@supabase/supabase-js` and `@supabase/ssr` are installed |
| Login | `web/proxy.ts` sends every signed-out request to `/login`. The Kakao login screen, callback and sign-out exist, and **Kakao sign-in works** (D54: custom OIDC provider `custom:kakao`, nickname only; verified 2026-12-04). `/account` (account deletion) also exists |
| Service name | `web/lib/app-config.ts` (`APP_NAME`), CLEVER-GREEN |

## 1. Owner decisions for this build (record them)

| Topic | Decision |
|---|---|
| Shelf vs greenhouse | **One 온실 = one shelf.** `shelf_id` in the contract is the greenhouse (internal name `workbench`) id. `row` / `slot` are places inside that greenhouse; the place label is "줄-칸" ("1-3"). A greenhouse with more than one shelf is not supported now; say so in the contract draft so C knows. |
| "없어졌어요" | **Archive, never delete.** The plant gets status `archived` (with date and reason "없어졌어요"); its calendar, photos and records stay and it can be restored from an "보관한 식물" list in the greenhouse. "옮겼어요" lets the owner pick another greenhouse or "아직 안 정함". |
| Names | Service name on screen: **CLEVER-GREEN** (D44; use `APP_NAME`). The word on screen is **온실** (never "워크벤치", D40). |
| Crop values | Screen shows crops from the crop config (관엽(알로카시아), 토마토, 상추, 다육이, 깻잎, …). Contract `crop_type` maps: `alocasia` → 관엽(알로카시아), `tomato` → 토마토, `other` → **"종류 확인 필요"** and the item is always `needs_check` on screen until the owner picks a crop. Put the mapping in one file. |
| "품종 바꾸기" | Split into two actions: **작물 바꾸기** (crop from the config list) and **품종 이름** (free text, e.g. an Alocasia cultivar name; optional). Send this back to C as a contract note (`cultivar_name`, owner-entered). |
| Auto names | An auto-registered plant is named `<작물 표시명> <n>` with the next free number in that greenhouse ("알로카시아 3"); the owner can rename it in the edit sheet. Numbers of archived plants are not reused. |
| Undo | "이번 스캔 되돌리기" is available on the latest scan **until the next scan of that greenhouse or 24 hours, whichever comes first** — label this value "제안" in the decision; it lives in one config constant. |
| Place editing | "칸 바꾸기" in the edit sheet **is** the new-screen version of the old app's "화분 자리 지정" (one of the five functions of D47; plan §16, order 8). Build it once (a small grid of the greenhouse's rows × slots; tap a cell; occupied cells show the plant and offer swap). "선반 보정" stays for its own later phase; do not build it here. |

Unchanged rules: no auto-accept threshold number shown or hard-coded (the fixture sets `registration_status`); no model names / probabilities on main screens (only under "근거 보기"); colour never alone; every owner action recorded with old and new value and `registered_by: owner`; never delete a plant automatically; boxes on the fixture photo carry the caption "시연용 표시".

**(rev 2) Points this build must report, not decide** (they are open in plan §11-0): how `row` / `slot` relates to the old app's fixed 60 × 40 cm shelf with 50 places A1–E10 (N1), and what happens to plants outside the assigned places (N5: here it is always "ask, never delete").

## 2. Before you start (rev 2)

1. **Nothing to install for the base.** Node, Next.js, TypeScript, Tailwind and shadcn/ui are in place (§0). Run `npm install` in `web/` only if `node_modules` is missing.
2. **Packages approved for this build:** Vitest + Testing Library (and `jsdom` or `happy-dom`, whichever Vitest needs), and further shadcn/ui components added with the shadcn CLI. `three` from npm is **not** needed: the 3D tab reuses the r128 files in `mockup/vendor/` (§4.8). Anything else: ask first, with the reason.
3. **OneDrive:** no action. If you find the OneDrive client running, stop and tell the owner before installing or building (D51).
4. **Data in this build:** scans and plants come from the fixture only. **Do not write a migration, do not change the Supabase schema, do not read or write Supabase tables or Storage from these screens.** The existing schema lacks what these screens need (plant `status` / archive date and reason, `cultivar_name`, `row` / `slot`, the owner-action record, scan undo); list those as a **schema proposal** in the report (§7) instead of applying them.
5. **Login guard:** the new routes sit behind `web/proxy.ts` like every other page. Do not weaken the guard for production. Kakao sign-in works, so normally sign in. Only if you cannot get a session for screenshots or tests, add a **development-only demo entry**: one environment flag (name it in `.env.example`, default off) that lets the fixture routes open without a session **only when `NODE_ENV` is `development`**; a production build must ignore the flag (add a test for that). Report whether you used it. If sign-in works, do not add the flag.
6. **No keys or secrets** are needed. `web/.env.local` already holds the publishable values; never print or commit it. No Kakao SDK, no payment code.
7. **git:** commit locally with a clear message. **Do not add a remote, do not create a GitHub repo, do not push** (D52).

## 3. App shape

- Folder: `homefarm.D/web/` (exists). Keep `proxy.ts`, `app/login`, `app/auth/*`, `lib/supabase/*` as they are.
- Mobile-first (360–430 px, one column, touch targets ≥ 44 px, safe-area padding, no hover-only actions), desktop does not break.
- **(rev 2) Design tokens** (colours, radius, spacing, type scale) taken from `mockup/style.css` into the theme so the new screens look like the mockup. This is Tailwind CSS 4: tokens go into `web/app/globals.css` (`@theme` / CSS variables that shadcn already uses), not into a `tailwind.config` file. Minimum body text 13 px; secondary text at ≥ 4.5:1 contrast. System fonts stay (no web-font download).
- Routes (propose final names): `/` 홈 (currently a placeholder showing the nickname and sign-out — keep those, add links), `/greenhouses/[id]` 온실 상세 with tabs 기록 / 식물 / 3D / 스캔, `/greenhouses/[id]/scan/new`, `/greenhouses/[id]/scan/[scanId]`. Screens that are not part of this build show a plain "준비 중" page — do not rebuild the whole mockup.
- **Data layer:** one TypeScript interface (`ScanRepository` / `PlantRepository` or similar) with the operations the screens need — start scan, get scan, list scans, apply an owner action, undo latest scan, list plants (active / archived), archive / restore, update place. Implement it once as **`FixtureRepository`** reading `shelf_scan_fixture.json` and keeping changes in memory (plus `localStorage` in try/catch so a reload keeps the demo state; a "데모 초기화" button in a dev-only corner resets it). No screen imports the fixture directly. The fixture repository is client-side state, so the screens that use it are client components; keep the interface async so a Supabase / FastAPI implementation can replace it.
- **Types** generated by hand from the contract in one file (`contract.ts`), each field with the contract name. Where this prompt adds fields (`archived`, `cultivar_name`, owner-action log), mark them `// D-side addition, to confirm with C`.
- Banner on every screen while the fixture is in use: one line, "데모 데이터 — 실제 분석 연결 전", dismissible.
- Service name only through `APP_NAME`.

## 4. Screens (contract prompt §3, with §1 above)

1. **사진** — take or choose a photo; tip "정면에서 약간 위, 선반 한 칸 전체, 화분 테두리가 보이게". In fixture mode any photo leads to the fixture result; say so under the button. **(rev 2)** The chosen photo is not uploaded anywhere in this build.
2. **분석 중** — progress text, cancellable; the fixture waits ~2 s. Also build the failure state: "분석 서버에 연결할 수 없어요 — 기록은 저장됩니다" with "분석 다시 시도" (D42).
3. **결과** — photo with numbered boxes, each with its place label and a text mark (자동 등록 / 확인 필요); summary line ("자동 등록 7 · 확인 필요 2 · 이번에 안 보임 1"); list grouped 확인 필요 → 자동 등록 → 이번에 안 보임; "이번 스캔 되돌리기"; "근거 보기" (engine line, `confidence_parts`) collapsed.
4. **확인 필요 sheet** — one item at a time, one-line reason (from `slot_reason`, low `crop_prob`, `association`, `match: ambiguous`, or `crop_type: other`), only the fitting choices: 맞아요 / 다른 식물과 연결 / 식물 아님 / 작물 바꾸기 / 칸 바꾸기. After the last one, back to the result with the summary updated.
5. **수정 sheet** — any item: 이름, 작물, 품종 이름, 칸 (grid picker), 연결된 식물, 식물 아님. Mark changes "자동 등록" → "확인함".
6. **재스캔 결과** — as 3, plus "칸 이동: 1-3 → 1-4", new plants, and 이번 사진에 안 보임 with 그대로 두기 / 옮겼어요 / 없어졌어요 (archive, §1).
7. **스캔 기록** (스캔 tab) — per scan: date, thumbnail, counts (자동 / 확인함 / 수정함 / 제외); "되돌리기" only on the latest and only while allowed.
8. **3D tab** — place pots by `row` / `slot`, mark `needs_check` ones. Reuse `mockup/viewer3d.js` with the r128 files from `mockup/vendor/` wrapped in a client component (load on demand, not in the first bundle; plan §7-4 (a)). If wiring it cleanly needs more than a thin wrapper, ship a simple top-view grid of the places instead and report it — do not rewrite the viewer.
9. **식물 tab** — active plants with place and mark; "보관한 식물" list with 복원.

Empty states for a greenhouse with no plants and no scans ("식물장 사진 한 장으로 식물을 한 번에 등록하세요").

## 5. Files to write besides the app

- `mockup/demo/shelf_scan_fixture.json` and `docs/shelf_scan_contract_draft.md` exactly as the contract prompt §4 asks (the app reads the same fixture; keep one copy, import or copy at build time — say which). Add to the draft a section **"D가 추가로 필요한 것"** listing: one greenhouse = one shelf, `archived` status, `cultivar_name`, the owner-action record shape (item, field, old, new, time, `registered_by`), the `other` → needs-check rule, and anything else the screens needed.
- **(rev 2)** `web/README.md` stays in **English** (공통규약 3-b: README of a code folder is English): add how to start it, where the fixture is, and how the real backend plugs in (which file implements the interface). Put the Korean "실행 방법" lines into `homefarm.D/README.md` (it already has a "화면 실행" section) and update its status table.
- **(rev 2)** Update `docs/40_clever_green_gap_plan.md` only where this build changes it (screen order in §7-1: the scan screens arrive before orders 1–5; §16 order 8: place editing done here). Mark the edits with the date.

## 6. Tests and checks

- Vitest: summary counts from a scan; applying each owner action changes the right fields and writes the action record; undo restores the previous state exactly; re-scan applies moved / new / missing correctly; archive never removes records and restore brings the plant back; auto-name picks the next free number and skips archived numbers; `other` is always shown as needs-check; no threshold number exists in the code (a test greps the source for the contract's threshold field name used as a literal comparison). **(rev 2)** If the demo entry flag of §2.5 was added: it has no effect in a production build.
- Type check and lint pass; production build passes (`npm run lint`, `npx tsc --noEmit`, `npm run build` in `web/`).
- **(rev 2)** The existing behaviour still holds: signed-out request to any new route → `/login`; `/login`, `/auth/callback`, `/auth/signout` unchanged.
- Keyboard and screen-reader basics on the sheets (focus moves into the sheet, Esc / back closes it, buttons have names).
- Screenshots at 390 px of every screen in §4 for both scans → `docs/ui_screens/web/`. Use the installed Edge/Chrome headless as before (on this PC headless Edge will not go narrower than 526 px: wrap the page in a 390 × 844 iframe and crop, as in `docs/20_ui_spec.md` §10). The pages need a session or the §2.5 demo entry to render — say which was used. If a test runner with a browser download would be needed, ask first.
- Do not run the Supabase RLS test or touch the database; this build does not change it.

## 7. Stop and report (Korean, short)

1. 설치한 것 (추가한 패키지만) — Node 와 OneDrive 는 §0 의 상태 그대로였는지 한 줄.
2. 만든 폴더·파일, 실행 방법 한 줄, 로컬 커밋 번호.
3. 화면 목록 한 줄씩 + 스크린샷 위치; 3D 탭을 어떻게 처리했는지; 로그인 없이 보는 개발용 입구를 썼는지.
4. 계약 초안에서 C 로 돌려보낼 것.
5. 테스트·빌드 결과.
6. 실제 연결 때 바꿀 곳 (인터페이스 구현 파일) 과 **Supabase 스키마 제안** (더할 열·표 — 적용하지 않음).
7. 소유자가 정할 것 (N1·N5 포함), 한계 한 줄씩.

Then stop and wait.
