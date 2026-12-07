# CLI PROMPT — homefarm D mobile mockup rev 3: four demo cases + cleanup (2026-11-25)

**Work in:** `C:\Users\sho36\OneDrive\작업물저장소\홈팜\homefarm.D`
**Read first:** your own report of the mockup (D12–D22), `docs/20_ui_spec.md`, `mockup/*`, and the two UI prompts in `prompts/`. **This file wins over them.** Add D23–D28 to `docs/decisions.md`.
**Still static:** fake data + the files below, no server, no DB, no install, no edit outside `homefarm.D` (except one LOG line). Then stop and report in Korean.

**New files (already placed by the owner):**
- `mockup/demo/photos/case1_alocasia_leaning.jpg`, `case2_bostonfern_dead_leaflets.jpg`, `case3_tomato_rootbound_side.jpg`, `case4_alocasia_leaf_burn.jpg` — the owner's own photos (1200 px).
- `mockup/demo/solutions/case1_stake.png`, `case2_water_base_ventilate.png`, `case3_repot.png`, `case4_less_light.png` — original illustrations (800×600, 4:3) for the solution steps.

---

## 1. Owner decisions

| # | Decision |
|---|---|
| D23 | **O1:** phone testing before deployment = home Wi-Fi + access PIN (a). Nothing to build now; keep it in the spec. |
| D24 | **O8:** keep the app's `soil` field as it is (dry-out speed, used by `watering.py`). **흙배합 is a new field `soil_mix`.** Update the spec and the S2-1 wireframe. |
| D25 | Per-greenhouse structure (a), "refuse delete while plants remain; empty → auto-backup then delete", and light type "둘 다" (창가 + 보조 LED) are **accepted**. |
| D26 | **Four demo cases** (§2). The sentences in §2 are the **target final output of a future model** the owner will build. In the mockup they are shown as the analysis result for these four photos. |
| D27 | Analysis text shown to users = result + solution. Model names, scores, colour notes and rule IDs move behind "근거 보기" (§3). |
| D28 | The colour-based example "질소가 부족할 수 있음" (uncorrected phone colour change) is **removed** from the mockup. |

---

## 2. Four demo cases (D26)

Add them to `data.js` and make them reachable from S2 (crop → "시연 사진" list) and from the plant cards in S1-1. Each case: photo → S2-2 result → S2-3 solution with the illustration.

| Case | Crop (D20 list) | Photo | What the result says it sees | Final output (solution, exact wording) | Illustration |
|---|---|---|---|---|---|
| 1 | 관엽 · 알로카시아 | `case1_alocasia_leaning.jpg` | 줄기(주경)·잎자루가 한쪽으로 기울어 있음 | **지지대를 설치해 주세요** | `case1_stake.png` |
| 2 | 관엽 · 보스턴고사리 | `case2_bostonfern_dead_leaflets.jpg` | 일부 잎(소엽)이 갈색으로 말라 죽음 | **물을 줄 때 잎에 물이 닿지 않게 하고, 물을 준 뒤 환기를 잘해 주세요** | `case2_water_base_ventilate.png` |
| 3 | 토마토 | `case3_tomato_rootbound_side.jpg` | 화분 벽 전체에 뿌리가 가득 참 | **화분갈이를 해 주세요** | `case3_repot.png` |
| 4 | 관엽 · 알로카시아 | `case4_alocasia_leaf_burn.jpg` | 잎 한쪽 끝이 갈색으로 탐 | **빛을 약하게 해 주세요** | `case4_less_light.png` |

- Case 3 is a **root photo taken from the side of a clear pot** — a new photo type. On its result screen show the label **"뿌리 사진 — 구현 중"** (exactly these words). Add a photo-type choice on S2-1: 식물 사진 / 뿌리 사진(화분 옆면) — the second marked "구현 중".
- Keep the owner's wording exactly; you may add one short "왜" line per case written as a possibility (D16), e.g. case 4 "강한 빛에 잎이 탔을 수 있음". Put it under "근거 보기", not in the headline.
- On the S2-2 result, mark the region the sentence refers to only if it can be done with a fixed, hand-placed overlay in the mockup (e.g. a dashed circle on the burnt part of case 4). Do not imply a model drew it: caption "시연용 표시".
- Boston fern is a 관엽 without a photo model: the result still shows the case sentence (it is the demo target output), plus a small "시연 결과" tag. Do the same tag on all four cases so nobody reads them as live model output.

---

## 3. Cleanup (from the owner's review)

1. **Developer text off the main screens.** Remove from the visible result/plant cards: "v14 잎·포기 검출기 (cv_only)", "같은 기기·같은 장소…", "colour_box · 상자 안 전경 · 보정 안 함", "Roboflow 7월 모델…", rule IDs like `fert_gap_colour`. Put them in a collapsed **"근거 보기"** section per result. The required labels from earlier prompts ("잠정 프로필", "연결 안 됨", "사진 분석 모델 없음", "구현 중") stay visible.
2. **"C 기반" / "새로 만듦" tags:** hidden by default; a **"개발 표시"** switch in S4 ⚙ 설정 turns them on.
3. **Delete button:** remove the big red "삭제" from each greenhouse card. Put "삭제" in a ⋯ menu on the card (or inside S1-1 settings); keep the D21/D25 delete rule and its confirm dialog.
4. **Bottom tab bar** on all top-level screens: 홈 / 온실 / 분석 / 커뮤니티 (≥ 44 px, active tab highlighted). Sub-screens keep ←.
5. **Text size and contrast:** minimum 13 px body text, secondary grey at WCAG AA contrast (≥ 4.5:1) on its background.
6. **Mockup banner** ("화면 시안 — 모든 값은 예시…"): one line, with ✕ to hide (state in memory only).
7. **Home (S0) empty space:** add two cards under ①②③: "오늘 물 줄 식물" (from fake data, with "잠정 프로필" where it applies) and "최근 기록" (last 3 entries). Keep ①②③ as the owner drew them.
8. **3D viewer:** in the 창가 scene, soften/shorten the dark rail shadow (lighter shadow opacity or smaller shadow camera), and stop plant name labels from overlapping (offset or hide the farther label when two overlap).
9. **S2-3 solution layout:** each step = 4:3 illustration on top, step title, 1–2 lines of text. Use the case illustrations for the four demo cases; for other topics keep a 4:3 "그림 준비 중" placeholder (no icons standing in for pictures).

---

## 4. Screens to re-shoot

Re-take every screenshot at 390 px (same method as before) and add: `S2-2_case1.png` … `S2-2_case4.png`, `S2-3_case1.png` … `S2-3_case4.png`, `S0_tabs.png`, `S4_devswitch.png`, `S1-1_3d_window.png` (after the shadow fix). Remove screenshots of screens that no longer exist.

## 5. Report (Korean, short)

1. 바꾼 것 (§2, §3 항목별 한 줄).
2. 다시 찍은 화면 목록.
3. 네 가지 시연 사례가 어디서 열리는지 (경로).
4. 결정이 필요한 것 (있으면만).
5. 한계, 한 줄씩.

Then stop and wait.
