# CLEVER-GREEN web — 3D viewer: real sizes, crop shapes, slot grid, status marks

Date: 2026-12-05
Where: `homefarm.D/` (code in `web/` and `mockup/viewer3d.js`)
Kind: build. Small, visual. **No database change.**

## 0. Why

The 3D view in the 식물 tab draws every pot the same: `greenhouse-view.tsx` passes only
`id, name, crop, x, z` to the viewer, so `viewer3d.js` falls back to its defaults
(canopy 25, 5 leaves, alocasia shape). The owner wants the 3D view to reflect what the
scan actually found, and to be readable at a glance.

Read first:
- `web/components/scan/viewer-3d.tsx`, `web/components/scan/greenhouse-view.tsx`
- `mockup/viewer3d.js` (three.js r128, global `THREE`; copied to `/demo/viewer` at dev/build time)
- `web/lib/scan/contract.ts`, `web/lib/scan/logic.ts`, `web/lib/scan/crops.json`
- `docs/decisions.md` (D22 "3D viewer should look good", D65 3D merged into 식물 tab)

## 1. Rules that stay

- Replies to the owner in Korean, plain words. Code, comments, commits in English.
- Never write a key, token or secret anywhere. Never open `api.txt`. Never commit `farm_env.bat`.
- `homefarm.C` is read-only. No billing code. No GitHub repo, no push (D52).
- No new dependency. Keep three.js r128 and the script-tag loading as they are.
- No migration, no new table or column. If you find you need one, stop and report instead.
- Do not run at the same time as another prompt that edits `docs/decisions.md` or the same
  screen files. Record new decisions under the **next free D number**.
- Honesty labels stay ("확인 필요", "잠정", "시연용 표시"). Do not show a number the data does not hold.

## 2. What to build

### 2.1 Plant size from the scan (no cm claim)

`Plant` has no size field, and the contract has no leaf count. Use what exists:

- For each active plant, find the newest scan record that is not undone and has an item
  registered as that plant (`ItemState.plant_id`), and read that item's `canopy_box` and `pot_box`.
- If both boxes exist: `ratio = canopy_box width / pot_box width`. The viewer already draws a pot
  from the canopy value, so pass a `canopy` value derived from this ratio and the slot width
  (see 2.3), clamped to a sensible range (for example 0.8× to 3× the pot width).
- If a box is missing (`canopy_without_pot`, `pot_without_canopy`, never scanned, hand-added):
  use the default size. Do not guess.
- Put this in one pure function in `web/lib/scan/` with a unit test
  (both boxes, one box missing, undone scan ignored, newest scan wins).
- Leaf count: **not available**. Keep the viewer default. Do not invent one. Add one line to the
  questions-for-C list in the report: "leaf count per item — can the contract carry it?"
- Under the viewer, one short line: "크기는 마지막 스캔 사진 기준의 상대 크기예요." Show it only
  when at least one plant got its size from a scan.

### 2.2 Crop shapes

In `mockup/viewer3d.js`:

- **Dwarf tomato**: replace the tall-vine `tomato` builder with a compact bush: short thick
  stem (about 0.6× canopy tall), dense leaf clusters close to the stem, flower trusses only when
  `pl.truss` is given. The crops grown here are dwarf tomatoes.
- **Unknown crop**: a new neutral builder (small grey-green sprout, 2–3 simple leaves) used when
  `crop` is null or not in `BUILD`. Today unknown plants are drawn as alocasia, which is a false
  statement. In `greenhouse-view.tsx` stop sending `"alocasia"` as the fallback; send null.
- Other builders stay as they are.

### 2.3 Pots fit their slot

- Pass `rows` and `slots` to the viewer.
- Pot radius must not exceed about 42% of the smaller of (W / slots) and (D / rows), so that
  neighbours never overlap. Plant size scales with the pot.
- When width/depth are not entered (defaults 60 × 40), choose the default bed size from
  rows × slots instead (for example 14 cm per slot, 16 cm per row) so a 5-wide shelf is not squeezed.
  Keep the existing "default size" flag true in that case.

### 2.4 Slot grid on the bed

- Thin lines on the bed top between rows and slots.
- Slot numbers along the front edge (1…slots), row numbers along the left edge. Row 1 = front,
  slot 1 = left, as in `pos()` today. Draw them as a canvas texture or flat labels; they must not
  fight with the plant name labels.
- An empty slot shows a faint ring so the owner can see free places.

### 2.5 Status mark that is not only text

- A plant or place that needs a check gets a coloured ring on the bed around the pot
  (the app's `warn` colour). A picked plant gets a ring in the primary colour.
- Colour is never the only signal: keep a text legend under the viewer
  ("주황 고리 = 확인 필요") and keep the existing "확인 필요 표시: …" line.
- Name labels become short: plant name only. Place and "확인 필요" move to the line under the
  viewer that already shows the picked plant.

### 2.6 Two small controls

- A "이름표 끄기 / 켜기" button next to "처음 보기" (the viewer already has `toggleLabels`).
  Minimum touch size 44 px.
- Keep the camera when data changes: today every repository change rebuilds the scene and the
  view jumps back. Save camera position and target before the rebuild and restore them after,
  unless the greenhouse changed.

## 3. Not in this build

Analysis results on plants (leaning, leaf burn), top-view button, animated camera moves,
multi-tier shelves, real cm sizes, leaf-accurate models. List them in the report as "next".

## 4. Checks

- Unit tests for the size function and the pot-fit rule. All existing tests still pass.
- `npm run build` and lint clean.
- Open the 식물 tab on port 3000 **signed in** and in the dev demo entry. At 390 px width take
  screenshots into `docs/ui_screens/web/`: (a) mixed sizes after a scan, (b) a 5-slot shelf with
  no entered size, (c) a needs-check ring, (d) an unknown-crop plant, (e) labels off.
  Replace the outdated 3D screenshots there.
- Rotate, zoom, tap-to-pick and "목록에서 고르면 가까이 보기" still work on a phone-sized screen.
- If you could not open the screen in a browser, say so plainly; do not report it as checked.

## 5. Report (Korean, plain words)

1. What changed, per section 2.1–2.6, with the screenshot names.
2. What was not checked.
3. How many plants in the test data got a scan-based size and how many fell back to default.
4. Questions for C (leaf count; anything else found).
5. New decision numbers added to `docs/decisions.md`.
