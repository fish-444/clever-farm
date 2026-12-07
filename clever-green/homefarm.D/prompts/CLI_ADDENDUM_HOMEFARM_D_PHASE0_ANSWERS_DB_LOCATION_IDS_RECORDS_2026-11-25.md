# CLI ADDENDUM — homefarm D Phase 0: owner answers to your six questions (2026-11-25)

Read together with `CLI_PROMPT_HOMEFARM_D_UI_DB_PHASE0_SURVEY_DESIGN_2026-11-25.md` (the main prompt; its full text is in `homefarm.D/prompts/`). Where they differ, **this addendum wins**. Everything else in the main prompt still applies: Phase 0 is survey + design only, read-only outside `homefarm.D`, stop and report in Korean.

Your earlier design was made from the title only. **Redo it against the main prompt §3–§4**, using the answers below. Add these answers to `homefarm.D/docs/decisions.md` as D5–D10.

---

## Answers

| # | Your question | Owner answer |
|---|---|---|
| D5 | Prompt body | The main prompt is now in `homefarm.D/prompts/`. Read it in full before anything else. |
| D6 | DB location | **Outside OneDrive:** `C:/homefarm_data/homefarm_d.db` (path in a config file, not in code). The app's JSON backups go **inside** OneDrive, in `homefarm.D/backups/`, so they sync. Photos the app stores: propose a location in the design (outside OneDrive next to the DB, or kept where A/C already have them and only referenced). |
| D7 | Server vs A's "no server" (A's D2/D3) | **No conflict intended.** D is a screen on the PC bound to `127.0.0.1` only; nothing is installed, run or written on the Pi. Check what A's D2/D3 actually say: if they cover only the Pi / an analysis server, write in the report that D is outside them; if they forbid any local web screen on the PC, stop and quote the text. Do not edit A's decision file in Phase 0; propose the one line to add there. |
| D8 | A plant IDs (`pot_id` changes every time) | **Yes, a hand-made mapping table.** JSON config in `homefarm.D/config/`: one entry per row = bed position (as A names it) → D plant ID, with `valid_from` date (and optional `valid_to`), so a plant that is moved keeps its history. Positions with no entry show as "미지정". Propose the exact fields in the design; the owner fills it. |
| D9 | D vs alocasia-farm app | **D replaces the app's screen** (main prompt D1): one app, the alocasia-farm code edited inside D. C33/C34 still hold; only the place changes from C to D. The copy into D happens **after C's current phase is reported done**; until then design around C's app as it is. |
| D10 | Format of hand-entered records | **SQLite is primary** for watering, memos, plants and manual corrections (as the app does now). **Every backup also exports these tables to CSV** next to the JSON backup in `homefarm.D/backups/`. A's and C's measurements (sensors, analysis results) stay **CSV-primary**; the DB holds a rebuildable import of them. A manual correction never overwrites the measured value: store the corrected value in its own column/row with who/when, keep the original. |

---

## What changes in the design (`docs/10_design.md`)

1. §4.2 (DB location): settled by D6; give only the photo-location options.
2. §4.3 (what is primary): settled by D10; describe the CSV export (file names, columns, when it runs) and the rebuild path for A/C imports.
3. §4.4 (schema): use D8 for plant identity; show how an A position and a C `plant_id` can point to the same D plant (owner links them by hand; no automatic matching).
4. §4.1 (how C's app comes in): D9 picks option (a) in principle; describe the copy step and what is frozen in C.
5. §5 questions: drop the ones answered here; ask only what is still open.

No code in Phase 0. Stop after the report and wait.
