# Shelf scan contract — draft (초안, C S0 전)

> **2026-12-09, D106–D109 (deprecated):** `grid`, `row`/`slot` placement, `slot_reason`, and slot-based `same_plant`/`missing_now` are no longer used. The web sends no `grid`; without it the server returns every box as `new_plant`, `missing_now = []`. The 3D layout is by registration order (D108). The slot text below is history.

- Date: 2026-12-04. Status: **draft, before homefarm C's S0 report.** C fixes the final field names; D follows.
- Source: `prompts/CLI_PROMPT_HOMEFARM_D_SHELF_SCAN_AUTO_REGISTER_SCREENS_FROM_C_CONTRACT_2026-12-04.md` §1–§2,
  with the owner decisions of `prompts/CLI_PROMPT_CLEVER_GREEN_WEB_SHELF_SCAN_AUTO_REGISTER_NEXTJS_BUILD_2026-12-04.md` §1 (D56–D63).
- Fake data written to this contract: `mockup/demo/shelf_scan_fixture.json` (one copy; `web/scripts/sync-demo-assets.mjs`
  copies it to `web/public/demo/` before `npm run dev` and `npm run build`).
- Types in the app: `web/lib/scan/contract.ts`.

## 1. What C returns per shelf scan

| Field | Meaning |
|---|---|
| `scan_id` | id of this scan |
| `photo` | the photo (path or storage key) |
| `taken_at` | ISO time |
| `shelf_id` | the shelf. **In D one greenhouse = one shelf, so this is the greenhouse (workbench) id** (§4) |
| `engine` | models used, with versions (shown only under "근거 보기") |
| `items[]` | one per plant found |
| `missing_now[]` | `plant_id`s registered on this shelf before but not found in this photo |
| `summary` | counts by `registration_status` and by `match` |

### Per item

| Field | Meaning | Values |
|---|---|---|
| `item_id` | id within this scan | |
| `canopy_box`, `pot_box` | boxes on the photo, `[x1, y1, x2, y2]` in pixels of the upright photo | `pot_box` may be null |
| `association` | pot ↔ plant pairing | `matched`, `canopy_without_pot`, `pot_without_canopy`, `ambiguous` |
| `row`, `slot` | place on the shelf | integers; assumed row 1 = front, slot 1 = left until C S0 Q2 |
| `slot_reason` | why the place is uncertain, if it is | e.g. "두 줄 사이", "화분 가림", "원근이 심함"; null otherwise |
| `crop_type`, `crop_prob` | crop and its probability | `alocasia`, `tomato`, `other`; `crop_prob` (and `confidence_parts.crop`) is `null` when no crop classifier produced it. The real engine sends `other` + `null` for every item until a classifier exists (D74) |
| `match`, `plant_id` | same plant as before? | `same_plant` (with `plant_id`), `new_plant`, `ambiguous` (with candidates) |
| `confidence` | one number 0–1 for the whole item | |
| `confidence_parts` | what went into it | `detector`, `association`, `slot`, `crop`, `match` |
| `registration_status` | what the app does with it | `auto` (registered without asking) or `needs_check` |
| `registered_by` | who set the current values | `auto`, `owner` |

The **auto-accept threshold is not decided** (the owner picks it from C's S6 table). D shows no number for it and has
none in its code: `registration_status` alone decides. A test (`web/lib/scan/logic.test.ts`) fails if the app source
compares `confidence` or `crop_prob` with a number.

## 2. Rules the screens follow

1. **Automatic first.** `auto` items are registered as soon as the scan returns. The owner sees a short result
   ("자동 등록 5 · 확인 필요 3 · 이번에 안 보임 0"), not a checklist.
2. **Only `needs_check` items ask for action**, one at a time, each with a one-line reason and only the fitting choices:
   맞아요 / 다른 식물과 연결 / 식물 아님 / 작물 바꾸기 / 칸 바꾸기. A `needs_check` item is **not registered** until the owner answers.
3. **Auto items stay editable** (same edit sheet). Mark "자동 등록" until the owner edits or confirms, then "확인함".
4. **Every owner action is recorded** with old and new value and `registered_by: owner` (§4.4). Nothing about training is shown.
5. **Re-scan.** `same_plant` updates that plant (place updated if moved, shown as "칸 이동: 3-1 → 3-2"); `new_plant`
   becomes a new plant; `missing_now` plants are listed as "이번 사진에 안 보임" with 그대로 두기 / 옮겼어요 / 없어졌어요.
   **A plant is never deleted automatically.**
6. **Plain words.** No model names, probabilities or confidence numbers on the main screens; they are under "근거 보기".
7. **Undo.** "이번 스캔 되돌리기" on the latest scan until the next scan of that greenhouse or 24 hours (proposal, one
   constant: `UNDO_WINDOW_HOURS` in `web/lib/scan/crops.ts`). It puts the greenhouse's plants back exactly as before the scan.
8. Colour never alone: every mark is icon + text.

### How D picks the one-line reason (no numbers)

First match wins: crop is `other` → "종류 확인 필요"; `pot_without_canopy`; `match: ambiguous`; `association: ambiguous`;
`slot_reason` present; `canopy_without_pot`; otherwise **the smallest value in `confidence_parts`** names the reason
(crop / slot / match / detector / association).

## 3. Fixture (`mockup/demo/shelf_scan_fixture.json`)

- Photo `mockup/demo/photos/shelf_example.jpg` (1200 × 900), boxes placed by hand (caption "시연용 표시").
- `scan-001`: 8 items — 5 `auto` (one `same_plant`, four `new_plant`, one of them `canopy_without_pot`), 3 `needs_check`
  (one `match: ambiguous`, one `crop_type: other` with low `crop_prob`, one `pot_without_canopy`).
- `scan-002` (same shelf): 1 moved plant (3-1 → 3-2), 1 new plant, 1 `missing_now`, 1 `needs_check` with `slot_reason` "두 줄 사이".
- `demo_seed`: the two greenhouses and two plants that exist before the first scan (D only, not part of C's answer).
- Fixture convention only: a plant created from a `new_plant` item gets the id `pl-<scan_id>-<item_id>`, so `scan-002`
  can refer to plants that `scan-001` created. In the real system D creates plant ids and sends the shelf's plants to C.

## 4. D가 추가로 필요한 것 (things the screens needed that §1 does not give — to confirm with C)

1. **One greenhouse = one shelf.** `shelf_id` is the greenhouse id; `row` / `slot` are places inside that greenhouse and
   the screen label is "줄-칸" ("1-3"). A greenhouse with more than one shelf is **not supported now**. D needs the shelf's
   grid size (rows × slots) from somewhere: today it is a greenhouse setting on the D side.
2. **`archived` plant status.** "없어졌어요" archives the plant (`status: archived`, `archived_at`, `archived_reason`
   "없어졌어요"); calendar, photos and records stay and it can be restored. C should treat archived plants as not on the shelf
   (not a match candidate, not in `missing_now`).
3. **`cultivar_name`** — owner-entered free text (e.g. an Alocasia cultivar), optional. "품종 바꾸기" of the first draft is
   split into **작물 바꾸기** (crop from D's crop list) and **품종 이름** (`cultivar_name`). C does not predict it.
4. **Owner-action record**, one row per changed field:
   `{ action_id, at, scan_id, item_id, plant_id, field, old, new, registered_by: "owner" }`.
   `field` values used now: `mark`, `crop`, `plant_crop`, `place`, `name`, `cultivar_name`, `linked_item`, `plant`
   (created / taken back), `status`, `greenhouse_id`, `missing_choice`, `scan` (undone). C reads only these as truth.
5. **`other` → always `needs_check`.** `crop_type` maps `alocasia` → 관엽 (알로카시아), `tomato` → 토마토, `other` →
   "종류 확인 필요". An `other` item is asked even if C sends `auto`, until the owner picks a crop. (A `same_plant` item
   whose plant already has a crop keeps that crop.) Mapping: `web/lib/scan/crops.json`.
6. **`candidate_plant_ids`** — the name D assumed for the candidates of `match: ambiguous`. "맞아요" links the first candidate.
7. **`photo_size` `{w, h}`** of the upright photo, to draw the pixel boxes at any screen width.
8. **`canopy_box: null`** when `association` is `pot_without_canopy` (the draft only says `pot_box` may be null).
9. **Input to C:** the shelf's active plants (`plant_id`, `row`, `slot`, crop) so C can answer `same_plant` / `missing_now`.
   If C answers `same_plant` with a plant that is no longer active on that shelf, D treats the item as `new_plant`.
10. **Auto names** are D's: `<작물 표시명> <n>` with the smallest free number in the greenhouse ("알로카시아 3");
    numbers of archived plants are not reused. C does not need to send names.
11. **`grid: {rows, slots}` in the request** (D68): the greenhouse's rows × slots, so the engine can place each plant.
    The real engine refuses a request without it (400). The stub ignores it.
12. **`leaf_count`** per item (D68, optional number or null): leaf detector boxes whose centre lies in the item's
    `canopy_box` (a leaf in two boxes counts for the smaller one). The screens do not show it yet.
13. **`grid_trusted`** (D69, optional boolean, absent = true): the real engine places plants by the extent of all
    boxes, so a whole empty edge row / column shifts every place. When the boxes fill fewer rows or columns than the
    grid, or there are fewer items than placed plants, it answers `false`: every item is `needs_check`, none is
    `same_plant` (`ambiguous` with the plants at and around its place, nearest first), `missing_now` is empty and
    `confidence_parts.slot` is 0. The screen shows one line above the list. The real fix is shelf calibration (D62, later).
15. **`expected_pots` in the request** (D99, optional integer 1–99 or null): the owner's typed "pots in this photo"
    (total only). Anything else is refused with 422. The answer echoes it with **`found_count`** (= number of `items`)
    and **`count_status`**: `match`, `fewer`, `more`, or `not_given` (field empty). **The items do not change** (U1, flag only);
    an empty field gives the same answer as before plus `expected_pots: null`, `found_count`, `count_status: "not_given"`.
    The three fields are stored inside `scans.result` with the rest of the answer (no new column). The result screen shows
    one line for `fewer` / `more`. Trimming or filling boxes from the count (U2 / U3) waits for the owner
    (`docs/92_scan_pot_count_eval.md`). Both the real engine and the stub answer it.
14. **Open (owner, plan §11-0):** how `row` / `slot` relates to the old app's fixed 60 × 40 cm shelf with 50 places
    A1–E10 (N1), and plants outside the assigned places (N5 — in these screens it is always "ask, never delete").
