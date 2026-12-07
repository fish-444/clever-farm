# CLI PROMPT — CLEVER-GREEN web: build the 기록 tab (calendar + day list + add / edit / delete records) (2026-12-05)

- **Repo:** `C:\Users\sho36\OneDrive\작업물저장소\홈팜\homefarm.D` (`web/`, `supabase/`, `docs/`)
- **Read first:** `docs/decisions.md` (all, D1–D65), `docs/40_clever_green_gap_plan.md` (schema and screen order), `docs/20_ui_spec.md` (S1-1 기록, S1-3 전체 기록), `supabase/migrations/*`, `web/` (the greenhouse page and its tabs, `web/lib/scan/*` for the repository pattern, the watering code from D49 if it exists), `mockup/` (design reference).
- **Decisions:** append with the next free D number(s). One LOG line.
- **Language:** code and comments English; all screen text and the report Korean. Address the owner as "소유자".
- Do not run at the same time as another prompt that edits `docs/decisions.md` or `supabase/migrations/`.

## 1. Owner decisions

| Topic | Decision |
|---|---|
| Layout | **Month calendar on top, the selected day's records below, one "+ 기록" button** (bottom right, thumb reach). |
| Default view | **Calendar is the default.** A toggle switches to **"목록"** = a timeline, newest first, grouped by date. The choice is remembered per device. |
| Edit / delete | **Records can be edited and deleted** by their owner. Delete asks once ("이 기록을 지울까요? 되돌릴 수 없어요") — propose in the report whether a short "실행 취소" toast is cheap to add; do not build a trash. |
| Unchanged | D13 (care records are dated logs written by the user), D14 (stock is never changed by a log), per-day comments are separate from the plant memo, watering due date computed in the frontend with the "잠정 프로필" label (D49), plain words on screen, colour never alone, billing not connected. |

## 2. What the tab shows

**Calendar view**
- Month grid, swipe or arrows to change month, "오늘" button. Today and the selected day are visibly different (not by colour alone).
- Each day shows small marks for the kinds present that day: 물주기, 비료, 분갈이·기타 관리, 사진, 코멘트, 스캔·분석. A legend with text sits under the grid. If a day has more kinds than fit, show "+n".
- Watering **due** days (from the frontend calculation) are an outline only, with "잠정 프로필" in the legend; they are not records.
- Below the grid: the selected day's records in time order. One row = kind (icon + text) · plant name(s) · content; photos as thumbnails; tap a row to open it.
- Empty day: "이 날은 기록이 없어요" + the add button. Empty greenhouse: one line inviting the first record.

**목록 (timeline) view**
- Same records, newest first, date headers, loads more as the user scrolls (page size in one constant).

**Filters** (chips above both views): 전체 / 식물 (pick one or more) / 종류. Opening the tab from a plant (식물 탭 → that plant) arrives pre-filtered to that plant, with a visible chip that can be cleared.

**Automatic rows** (read-only here): a shelf scan ("스캔: 자동 등록 7 · 확인 필요 2", links to that scan) and an analysis result, on the day they happened. They cannot be edited or deleted from this tab; a scan is undone only through its own "되돌리기".

## 3. Adding, editing, deleting

- **"+ 기록" sheet:** kind (물주기 / 비료 / 분갈이 / 기타 관리 / 코멘트 / 사진) → plants (multi-select, plus "온실 전체"; not required for a greenhouse-level comment) → date (default: the selected day, else today; future dates not allowed for records) and optional time → optional memo; optional amount + unit for 비료. Photo: camera or file, resized in the browser and stripped of location data before upload (reuse the helper if the scan work already added one; if not, build it once in a shared place), stored in the user's private folder.
- **"오늘 물 줬어요"** shortcut above the day list: pick plants (all preselected), confirm — one tap less than the sheet. It writes ordinary watering records.
- **Edit:** the same sheet, prefilled. Editing a record that covers several plants edits that one record (say in the report how multi-plant records are stored: one row per plant with a shared group id, or one row with many plants — choose the one that fits the existing tables and RLS, and explain in one line).
- **Delete:** confirm once; the photo file of a deleted photo record is removed from Storage too. Editing or deleting a watering record updates the due date shown.
- Every write goes straight to Supabase (works with the analysis server off). On failure: keep the sheet open with the text entered and show "저장하지 못했어요 — 다시 시도"; never lose what the user typed.

## 4. Data

- **Use the existing tables** if they already cover dated comments, care logs, watering and photos (the 13 tables from 1-B). Map each record kind to its table in the spec.
- If something is missing (e.g. a group id for multi-plant records, greenhouse-level comments, an index by date): write **one** new migration (add columns only; do not rename or drop), with RLS as on the other tables (rows visible and writable only by their owner), and extend the two-user SQL test with the new cases (other user cannot read, edit or delete; cannot attach a record to someone else's plant or greenhouse). Apply it to `clever-green-dev` only.
- Read the month's records in one query per kind at most (no query per day); say what happens with a greenhouse that has thousands of records.
- Put the data access behind the same repository pattern as the scan screens, with a fixture implementation so the demo entrance (D63) still works without login.

## 5. All-greenhouse view

Build "전체 기록 보기" as **the same component** with no greenhouse filter and an extra 온실 chip filter — not a second screen. Route it where the plan put S1-3. If that turns out to need more than wiring (e.g. different queries), do the greenhouse tab first and report what the all-greenhouse view still needs.

## 6. Tests and checks

- Unit tests: month grid for months starting on each weekday and for a leap-year February; day marks from a set of records; filters (plant, kind, both); timeline grouping and order; add / edit / delete change the right records; deleting a watering record changes the due date; future date rejected; multi-plant record behaves as designed; automatic rows are not editable.
- The two-user SQL test passes, including the earlier cases (re-run the full file, not only the new part).
- lint, type check, build pass; existing tests still pass (report the totals before and after).
- Accessibility basics: the calendar is usable by keyboard (arrow keys move the day, Enter selects), each day has a spoken label with its date and what it holds, sheets trap and return focus.
- Walk through it **logged in on port 3000**: add each kind, edit one, delete one, reload and see the same state; then the same at 390 px. Say plainly which of these you actually did.
- Screenshots at 390 px → `docs/ui_screens/web/`: calendar (with marks), day list, timeline, add sheet, edit sheet, delete confirm, filter by plant, empty state, all-greenhouse view.

## 7. Not in this build

Stock deduction, reminders / push notifications, export, sharing, fertiliser recommendations, any model output beyond linking existing scan / analysis rows. If one of them seems necessary, ask.

## 8. Report (Korean, short)

1. 만든 화면과 파일, 실행 방법.
2. 기록 종류 ↔ 표 대응, 새 마이그레이션이 있으면 무엇을 더했는지.
3. 테스트·빌드·2인 시험 결과, 그리고 실제로 걸어 본 것 / 안 한 것.
4. 전체 기록 보기 상태.
5. 소유자가 정할 것, 한계 한 줄씩.

Then stop and wait.
