# CLI PROMPT — homefarm D: "식물장 스캔" screens for automatic registration (information hand-over from homefarm C)

- Date: 2026-12-04
- Repo: `C:\Users\sho36\OneDrive\작업물저장소\홈팜\homefarm.D`
- Read-only: `C:\Users\sho36\OneDrive\작업물저장소\홈팜\homefarm.C` (nothing there is changed)
- Decision number: next free D number in `homefarm.D/docs/decisions.md` (append only). One line in the LOG as before.
- Language: code and the contract file in English; every screen text and the report to the owner in Korean. Address the owner as "소유자".

## Why this prompt

D29 (2026-11-25) designed the shelf scan as **"the model proposes, the owner ticks every plant, then 전체 등록"**. The owner's goal has changed: **automatic registration**. homefarm C is now building the model side (prompt `CLI_PROMPT_HOMEFARM_C_SHELF_PHOTO_REGISTRATION_POT_PLANT_ASSOCIATION_SLOTS_2026-12-04`). This prompt passes to D what C will return, so D can redesign the screens now, against a fake data file, before C is finished.

Nothing in C's server exists yet for this. D stays a **static mockup**: no server, no DB, no install, fake data only.

## 1. What C will return per shelf scan (draft contract)

C fixes the final field names in its own S0 report. Until then, use these names and mark the contract file "초안 (C S0 전)".

Per scan:
- `scan_id`, `photo`, `taken_at`, `shelf_id` (the greenhouse shelf), `engine` (models used, with versions)
- `items[]` — one per plant found
- `missing_now[]` — plants registered on this shelf before but not found in this photo
- `summary` — counts by `registration_status` and by `match`

Per item:

| Field | Meaning | Values |
|---|---|---|
| `item_id` | id within this scan | |
| `canopy_box`, `pot_box` | boxes on the photo (pixels of the upright photo) | `pot_box` may be null |
| `association` | pot ↔ plant pairing | `matched`, `canopy_without_pot`, `pot_without_canopy`, `ambiguous` |
| `row`, `slot` | place on the shelf | integers; convention from C S0 Q2 (assume row 1 = front, slot 1 = left until then) |
| `slot_reason` | why the place is uncertain, if it is | e.g. "두 줄 사이", "화분 가림", "원근이 심함" |
| `crop_type`, `crop_prob` | crop and its probability | `alocasia`, `tomato`, `other` |
| `match`, `plant_id` | same plant as before? | `same_plant` (with `plant_id`), `new_plant`, `ambiguous` (with candidate `plant_id`s) |
| `confidence` | one number 0–1 for the whole item | |
| `confidence_parts` | what went into it | detector score, association cost, slot confidence, crop prob, match score |
| `registration_status` | what the app does with it | `auto` (registered without asking) or `needs_check` |
| `registered_by` | who set the current values | `auto`, `owner` |

The **auto-accept threshold** is not decided yet; the owner will choose it from C's S6 table. D must not show or hard-code a number for it; the fake data simply sets `registration_status`.

## 2. Rules the screens must follow

- **Automatic first.** After the photo, auto items are already registered. The owner sees a short result, not a checklist: e.g. "자동 등록 7 · 확인 필요 2 · 이번에 안 보임 1".
- **Only `needs_check` items ask for action.** Each shows why in one line (from `slot_reason`, a low `crop_prob`, `association`, or `match: ambiguous`), with the choices that fit: 맞아요 / 다른 식물과 연결 / 식물 아님 / 품종 바꾸기 / 칸 바꾸기.
- **Auto items stay editable.** Tapping one opens the same edit sheet. Visible mark "자동 등록" until the owner edits or confirms it; after that "확인함".
- **Every owner action is recorded** as `registered_by: owner` with the old and new value. Show nothing about training on screen; just keep the record (C uses only owner-confirmed or corrected values as truth).
- **Re-scan.** `same_plant` items update that plant (new photo in its calendar, place updated if moved; show "칸 이동: 1-3 → 1-4"). `new_plant` items are new plants. `missing_now` plants are listed as "이번 사진에 안 보임" with: 그대로 두기 / 옮겼어요 / 없어졌어요. Never delete a plant automatically.
- **Plain words.** No model names, probabilities or confidence numbers on the main screens. Put them under "근거 보기" (D27), with the engine line.
- **Undo.** "이번 스캔 되돌리기" on the result screen for a short time, restoring the shelf as before the scan.
- Colour never alone: "자동 등록" / "확인 필요" also as text or icon with text.

## 3. Screens to (re)design

Keep D29's entry points (the "식물장 스캔" button and the 스캔 history tab). Replace the four-step tick-all flow with:

1. **사진** — as D29, plus the capture tip from C's guide: "정면에서 약간 위, 선반 한 칸 전체, 화분 테두리가 보이게".
2. **분석 중** — progress text; scan can take tens of seconds.
3. **결과** — photo with numbered boxes, each labelled with its place ("1-3") and a mark (자동 등록 / 확인 필요); the summary line; list grouped: 확인 필요 first, then 자동 등록, then 이번에 안 보임.
4. **확인 필요 sheet** — one item at a time, the reason line, the fitting choices.
5. **수정 sheet** — for any item: 품종, 칸, 연결된 식물, 식물 아님.
6. **재스캔 결과** — same as 3, plus moved and missing plants.
7. **스캔 기록** — per scan: date, photo, counts (자동 / 확인함 / 수정함 / 제외), "되돌리기" only on the latest.

The 3D view after a scan places pots by `row` / `slot` (as D29), and marks `needs_check` ones.

## 4. Fake data

- `mockup/demo/shelf_scan_fixture.json` written to the contract in §1, using the existing `mockup/demo/photos/shelf_example.jpg` and its hand-placed boxes. Include at least: 5 `auto`, 2 `needs_check` (one `ambiguous` match, one low crop probability), 1 `canopy_without_pot`, and a second scan of the same shelf with 1 moved plant, 1 new plant and 1 `missing_now`.
- Also write the contract itself as `docs/shelf_scan_contract_draft.md` (fields, values, rules in §2), so C can check it against its S0 report.
- All boxes still carry the caption "시연용 표시".

## 5. Rules

- Edit only inside `homefarm.D`. Do not touch homefarm.C.
- Static mockup only: no server, no DB, no install, no network calls.
- Existing screens and decisions D1–D29 stay unless this prompt replaces them; write in the new decision exactly what D29 parts are replaced.
- Keep the login screens from the Kakao login work as they are.

## 6. Screens to shoot (390 px) and report

Shoot every screen in §3, both scans. Report in Korean:
1. What changed from D29 — one table
2. Screen list with one line each
3. Anything in the draft contract that the screens needed but §1 does not give (send these back to C)
4. Open questions for the owner