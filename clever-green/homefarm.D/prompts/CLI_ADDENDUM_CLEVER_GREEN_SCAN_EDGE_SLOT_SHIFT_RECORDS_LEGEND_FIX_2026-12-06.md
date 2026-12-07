# Addendum — scan slot shift on empty edges, records legend hidden by the "+ 기록" button

Date: 2026-12-06
Where: `homefarm.D/` (`api/scan_engine.py`, its tests, the records screen in `web/`)
Follows: D68 (real scan engine), D66 (records tab). Small fix. **No migration, no new dependency.**

All rules of `prompts/CLI_PROMPT_CLEVER_GREEN_API_SHELF_SCAN_REAL_MODELS_V14_DEPLOY_READY_2026-12-05.md`
§1 still apply (no secrets anywhere, `homefarm.C` read-only, no push, no deploy, Korean report,
next free D number, do not run beside another prompt that edits the same files).
The 3D viewer prompt (`…WEB_3D_VIEWER_REAL_SIZE_GRID_STATUS…`) runs **after** this one.

## 1. Scan: a whole empty edge row or column shifts every plant

### The problem

`place_of()` takes the extent of all detected boxes as the shelf and cuts it into rows × slots.
If the shelf's last column (or first row, etc.) is empty, the remaining plants are stretched over
all slots. Plants land in the wrong slot, `match` becomes `same_plant` with the wrong `plant_id`,
`missing_now` lists the wrong plants, and items can still come out `auto`. A silent wrong
registration is worse than a question.

### Owner decision

Use the simple rule now: **when the place rule cannot be trusted, ask.** The full fix
(one-time shelf calibration with the four corners, "선반 보정", D62 "later") stays later; list it in the report.

### What to change in `api/scan_engine.py`

1. After placing the boxes, check whether the grid is trustworthy. It is **not** trustworthy when any of:
   - the detected boxes occupy fewer distinct columns than `slots`, or fewer distinct rows than `rows`
     (counted from the box centres with the same cell rule), or
   - the number of items is smaller than the number of active plants that have a place
     (something is missing, so the extent may be short), or
   - the boxes' extent covers clearly less of the photo than the shelf should
     (skip this one if you cannot state it without a tuned number).
2. When not trustworthy:
   - every item → `registration_status = "needs_check"`;
   - no item gets `same_plant` from the place rule alone: use `ambiguous` with
     `candidate_plant_ids` = the active plants at that place **and** at the neighbouring places
     (nearest first), so the owner picks;
   - `missing_now` = empty (we cannot tell who is missing);
   - `slot_reason` on each item includes "선반 범위를 확신할 수 없음 — 자리를 확인해 주세요";
   - `confidence_parts.slot` = 0 for every item.
   Add one top-level field `grid_trusted: false` (D-side addition; note it in
   `docs/shelf_scan_contract_draft.md` and `web/lib/scan/contract.ts`, optional, default true).
3. When trustworthy, behaviour stays exactly as now.
4. The first scan of an empty greenhouse (no active plants) with every column and row filled is
   the normal case; make sure it still auto-registers.

### Screen (small)

- If the answer has `grid_trusted: false`, show one line above the result list:
  "이번 사진은 선반 끝이 비어 있어 자리를 확신할 수 없어요. 확인 필요 항목에서 자리를 골라 주세요."
- Check that the existing needs-check sheet can show more than one candidate plant and a place
  choice. If it cannot, report it instead of building a new sheet.
- `logic.ts` stays unchanged unless a change is unavoidable; if so, say why in the report.

### Tests (fixed boxes, no model)

- 3×5 grid, all 15 filled → trusted, places right, auto as before.
- 3×5 grid, right column empty (12 boxes) with 15 placed plants → not trusted, all needs_check,
  no `same_plant`, `missing_now` empty, candidates include the true plant.
- Front row empty → same.
- 1×1 grid with one box → trusted.
- Existing engine and stub tests still pass.
- Re-run the real-photo try-out (`api/try_real_photos.py`) on the same photos as before and report,
  per photo, trusted or not, and auto / needs_check counts before and after this change.

## 2. Records tab: legend hidden under the "+ 기록" button

In `docs/ui_screens/web/rec_01_calendar_marks.png` and `rec_02_day_list.png` the floating
"+ 기록" button covers part of the calendar legend ("분갈이·기타 관리").

- Make the legend always fully visible at 390 px width: leave enough space under the calendar card
  for the floating button, or move the legend above the month grid. Choose the smaller change.
- The floating button must not cover the last row of the day list or the "오늘 물 줬어요" button
  either, at any scroll position (add bottom padding equal to the button height plus a margin).
- Re-take `rec_01` and `rec_02` (and any other records screenshot where the button covers content).

## 3. Report (Korean, plain words)

1. What changed for 1 and 2.
2. The before/after table of the real-photo run.
3. What was not checked (for example: not opened in a browser).
4. New decision number(s).
