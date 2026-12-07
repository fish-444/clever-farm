# CLI ADDENDUM — homefarm D: connect C first, A later (2026-11-25)

Read after the two files already in `homefarm.D/prompts/`:
1. `CLI_PROMPT_HOMEFARM_D_UI_DB_PHASE0_SURVEY_DESIGN_2026-11-25.md` (main)
2. `CLI_ADDENDUM_HOMEFARM_D_PHASE0_ANSWERS_DB_LOCATION_IDS_RECORDS_2026-11-25.md` (D5–D10)

**This file wins over both.** Add it to `homefarm.D/docs/decisions.md` as D11. Phase 0 is still survey + design only, read-only outside `homefarm.D`, stop and report in Korean.

---

## D11 — Scope: C only for now

The owner wants **homefarm C connected to D first**. homefarm A is connected in a later phase, only when the owner says so.

### What this changes

| Item | Now |
|---|---|
| Main prompt §3 items 1–6 (C survey) | **Do in full.** |
| Main prompt §3 items 7–9 (A survey) | **Skip.** No reading of A's code or data in this phase. |
| Main prompt §3 items 10–11 | Item 10 (A↔C link): skip. Item 11 (OneDrive): C's files only. |
| D7 (server vs A's "no server") | **Deferred** to the A phase. D still binds to `127.0.0.1` only. |
| D8 (A position → plant ID table) | **Deferred** to the A phase. Do not create the mapping file. |
| D6, D9, D10 | Unchanged. DB at `C:/homefarm_data/homefarm_d.db`, backups + CSV export in `homefarm.D/backups/`, D replaces the alocasia-farm screen, copy after C's current phase is reported done. |

### Design (`docs/10_design.md`)

1. Design the schema for **C only** (the alocasia-farm tables + what `phone_analysis` needs). Do not design A tables now.
2. **Leave room for A without building it:** photos/observations carry a `source` column (value `C` for now), and plant identity is not tied to C-only fields, so A can be added later without renaming existing columns. One short paragraph saying how A would plug in later is enough.
3. Phase plan, C only, a stop-and-report point after each:
   1. Bring C's app into D unchanged; DB/backup paths per D6; alocasia-farm test baseline green (C addendum §2.2 rule: any new failure → stop).
   2. Connect `phone_analysis` inside D (the C Phase 2 conditions still apply: photo orientation check first, trust line, `yolo_box` refuses `unscored`/public models, "잠정 프로필").
   3. CSV export on backup (D10).
   4. Later, separate prompt: homefarm A.
4. §5 questions to the owner: C-related only.

No code in Phase 0. Stop after the report and wait.
