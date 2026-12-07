# CLI PROMPT — homefarm D: one UI and one DB for homefarm A and C — Phase 0 (survey + design, read-only) (2026-11-25)

**Work in:** `C:\Users\sho36\OneDrive\작업물저장소\홈팜\homefarm.D` (empty today)
**Read from (read-only in this phase):** `..\homefarm.A`, `..\homefarm.C`
**Do now: Phase 0 only. Then stop and report in Korean.** Phase 1 starts only when the owner says so.

Before starting, follow the repo routine: read `..\공통규약.md`, `..\현황.md`, the last 5 lines of `..\handoff\LOG.md`, and the `CLAUDE.md` / `AGENTS.md` of A and C. Where this prompt and those files differ, **ask**; do not choose silently.

---

## 1. What homefarm D is

| | Role | Stays where it is |
|---|---|---|
| **A** (`homefarm.A`) | Pi `cleverfarm`: rail capture, AHT20 ×2, HC-SR04+ water level, LED relay, servo tilt, calibration, depth/height, `homefarm_analysis` | yes: A's code, config and data are not moved |
| **C** (`homefarm.C`) | phone photos: `phone_analysis` (canopy/leaf boxes, truss, leaf colour), the alocasia-farm app copy in `alocasiafarm/alocasia-farm/` | `phone_analysis` stays in C and is called as a library |
| **D** (`homefarm.D`) | **the one app**: UI + DB for A and C together (plants, photos, sensor history, analysis results, status notes, watering, memos) | new |

### Owner decisions already made (2026-11-25)

| # | Decision |
|---|---|
| D1 | **C's app moves into D.** There will be one app, not two. D is built from the alocasia-farm app that C is adapting (not a new app from scratch), and C's `phone_analysis` is called from D. |
| D2 | **One DB, SQLite**, for A and C together. |
| D3 | **Runs on the Windows laptop.** Pi photos keep coming to the PC with A's `pc/pull_photos.py`; D reads what is on the PC. |
| D4 | **No control buttons yet** (no LED on/off, rail move, capture trigger from the UI). View and record only. Control is a later phase. |

Everything already decided for C's app still holds inside D unless this prompt says otherwise: `CLI_PROMPT_HOMEFARM_C_GOAL_CHANGE_LOG_STATUS_CARE_APP_2026-11-24.md` (rev 2) and `CLI_ADDENDUM_HOMEFARM_C_APP_PHASE0_DECISIONS_GO_PHASE1_2026-11-24.md` (rev 2) — in particular: colour fields `colour_box_*` only ("상자 안 전경 · 보정 안 함"), tomato stage/truss are manual entries, no fertilise/repot/prune records, status-rule table (decision 10), no phone-model or light input fields, "잠정 프로필" next to due dates, no Roboflow key in any file.

---

## 2. Hard rules for this phase

1. **Read-only outside `homefarm.D`.** No file in A, C, `data/`, `docs/` (repo level) is edited, moved, renamed or deleted. No package is installed. No server is started that writes into A or C.
2. **Do not touch C's Phase 1 work in progress.** If C's app is mid-edit (Phase 1 not reported done in `homefarm.C/README.md`, `docs/decisions.md` or `handoff/LOG.md`), say so in the report and design around the C app **as it is now**; do not finish or change it.
3. Inside `homefarm.D` the only files you create in Phase 0 are: `docs/00_survey.md`, `docs/10_design.md`, `docs/decisions.md` (start at D1–D4 above), and a short `README.md` (Korean, what D is + status). No code yet.
4. Language: code/comments in English; `docs/` and the report in Korean (`공통규약.md` §3-b).
5. Never write a key, password or token anywhere.

---

## 3. Phase 0 — survey (write `docs/00_survey.md`)

Read, do not run anything that writes. For every item give the **exact path** and what you found; if something is missing, write "없음" — do not guess.

**C (app + analysis)**
1. Status of C's app phases (0/1/2…): which are reported done, which are open.
2. The alocasia-farm app: entry point, how it is started, port, env vars (`FARM_DB`, `PHOTO_DIR`, engine, the restore-snapshot setting from C's Phase 1 item 4 if it exists), static files, test command and current test totals as last reported.
3. Its DB: list every table and column from the code that creates it (not from a running DB). Mark which columns hold measured values, manual entries, derived values.
4. Where `app_data/` is and what is in it now (names and sizes only; do not open `farm.db` for writing — reading the schema with `sqlite3 ... .schema` on a **copy** in a temp folder outside OneDrive is fine).
5. How (or whether yet) the app calls `phone_analysis`; which `phone_analysis` outputs (CSV names and columns) the app would show.
6. ID fields used in C: `plant_id`, `canopy_id`, `is_centre`, `tray_id`, `photo_class`, session IDs.

**A (Pi + PC side)**
7. What A produces **on the PC** today and where: pulled photos, sensor CSVs (`sensor.csv` or others: file names, columns, units, time zone), water level, LED/servo state logs, calibration JSONs, scan outputs, `homefarm_analysis` outputs (depth/height, mosaic). Mark each as "exists now" / "code exists but no data yet" / "planned".
8. A's capture schedule (09:30 · 17:30) and how a photo file name encodes lane/camera/position/time.
9. ID fields used in A: pot/plant positions, lane, camera, `calib_id`, scan IDs; and `phone/` mode outputs.

**Both**
10. Is there any field that can link the same physical plant in A and in C today? If not, say so.
11. OneDrive: list which of these files live under OneDrive (SQLite DBs, photo folders). Report the risk you see; do not move anything.

---

## 4. Phase 0 — design (write `docs/10_design.md`)

Propose; the owner decides. Where there are real options, give **2–3 options with one-line trade-offs and your recommendation first**.

1. **How C's app comes into D** (D1). Options at least: (a) copy `alocasiafarm/alocasia-farm/` into `homefarm.D/app/` once C's current phase is reported done, and freeze C's copy; (b) keep the code in C and have D only hold config/start scripts; (c) other. Say what happens to C's tests, C's prompts already in flight, and `app_data/`.
2. **DB location.** Inside or outside OneDrive (C currently uses `homefarm.C/app_data/`). Give the risk of SQLite on a synced folder and how backups (the app's existing JSON backup) cover it.
3. **What is primary where** (keep `공통규약.md` §3-d: measurements are CSV, no derived values in raw CSV):
   - A's sensor and photo data: CSV/files in A stay the source; the DB holds an **import that can be rebuilt** from them. Propose the importer (file names, idempotent re-run, how it knows what is new).
   - C's `phone_analysis` results: same rule, or written by the app — say which and why.
   - App-native records (plants, watering, memos, manual corrections, status notes): primary in the DB, covered by the app's backup.
4. **Schema proposal** for the one DB: start from the existing alocasia-farm tables (do not rename existing columns), then add what A needs. For each new table: columns, units, which source fills it. At minimum think about: `source` (`A` / `C`) on photos and observations; sensor readings (time, sensor id, temperature °C, RH %, water level cm or mm — say which A uses); a plant identity that can hold an A position and a C `plant_id` at the same time (decision for the owner, see §5).
5. **UI pages**: list the pages (plant list, plant detail with timeline of photos + values + notes, sensor charts, A capture gallery, import status, backup) and, for each, which tables it reads. Text only, no mockup.
6. **Phase plan** after Phase 0: numbered phases with a stop-and-report point after each (e.g. 1 bring the app into D unchanged + tests green; 2 A importer + sensor page; 3 A photo gallery; 4 plant linking A↔C; later: control buttons). Each phase lists the files it would edit in existing code.
7. **Tests**: how D keeps the alocasia-farm test baseline (C's addendum §2.2 rule: any new failure → stop) and what new tests each phase adds.

---

## 5. Questions to put to the owner in the report

Only the ones the survey shows are real; short, with options:
- Same plant in A and C: should one plant be able to have both A photos and phone photos? If yes, how is the link made (owner picks per plant / by position)?
- DB inside or outside OneDrive.
- When C's app may be copied (after C Phase 1? Phase 2?).
- Anything in A's data that is unclear (units, time zone, file names).

---

## 6. Report (Korean, short)

1. 읽은 것 (A·C 각각, 경로).
2. 만든 파일 (`homefarm.D` 안 4개만) — 밖은 아무것도 안 바꿨다는 확인.
3. 조사 요약: A가 지금 PC에 남기는 데이터, C 앱 상태와 DB 표, A↔C 연결 가능 여부, OneDrive 위험.
4. 설계 요약: §4의 1–3번 추천안과 이유, 단계 계획.
5. 사용자에게 물을 것 (§5).
6. 한계, 한 줄씩.

At the end: add one line to `..\handoff\LOG.md` (`date | Claude | homefarm.D Phase 0 survey+design | homefarm.D/docs/...`) — this one-line append is the only write outside `homefarm.D` allowed. Then stop and wait.
