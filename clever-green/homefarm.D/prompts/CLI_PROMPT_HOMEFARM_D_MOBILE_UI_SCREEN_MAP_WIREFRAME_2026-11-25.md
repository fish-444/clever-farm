# CLI PROMPT — homefarm D: mobile UI from the owner's sketch — screen map + clickable wireframe (2026-11-25, rev 2)

**rev 2 (2026-11-25 16:45):** checked against `homefarm.D/docs/00_survey.md`, `10_design.md` and C's demo prompt. Changes: owner decisions D13–D16 (care logs, material stock, 흙배합, solution wording); multi-greenhouse vs the app's single `state` (§3.1); dated comments are new data (§3.2); analysis sources corrected to C's demo table (§2); a place for the existing screens (§1 S4); O1 corrected; screenshot method (§5); sketch reading of S2 fixed.

**Work in:** `C:\Users\sho36\OneDrive\작업물저장소\홈팜\homefarm.D`
**Read first:** the three files in `homefarm.D/prompts/` (main Phase 0 prompt, D5–D10, D11), your own `docs/00_survey.md`, `docs/10_design.md`, `docs/decisions.md`, and C's demo prompt (`CLI_PROMPT_HOMEFARM_C_DEMO_READY_CONNECT_ALL_MODELS_2026-11-25.md`) §1 and §4. If `homefarm.C/docs/app_api.md` exists, read it; if not, mark API names in the spec as "API 미정 (C 시연 단계 뒤)". Read the app's `static/index.html` (read-only) to see which existing screens can be reused.
**Owner's sketch:** `homefarm.D/prompts/ui_sketch_2026-11-25.png` (hand-drawn, Korean). §1 is the transcription; if the picture and §1 disagree, ask.
Where this prompt differs from earlier files, **this prompt wins**; record D12–D16 in `docs/decisions.md`.

**Do now:** a UI spec document and a **static, clickable mobile wireframe** (fake data, no server, no DB). Then stop and report in Korean. No app code, no DB, no package install, no edit outside `homefarm.D` (except the one LOG line). This does not wait for C's demo phase; the wireframe uses fake data.

**Target: mobile.** The owner will use this on a phone. Mobile-first: 360–430 px wide, one column, touch targets ≥ 44 px, clear back navigation. Desktop only has to not break.

---

## 1. The sketch, transcribed

### S0 — Home (three entries)
| # | Card | In the sketch |
|---|---|---|
| ① | **내 온실 관리** | large, full width, top |
| ② | **식물 분석** | half width, bottom-left |
| ③ | **커뮤니티** | half width, bottom-right |

Owner's note: **"①, ②, ③은 각각 데이터가 공유되어 사용하기 쉽게"** (§3).

### ① 내 온실 관리
- **S1 — 온실 목록:** one card per greenhouse (`A온실`, `B온실`, …). Tap → S1-1. Two buttons at the bottom: **1-2 자재 관리**, **1-3 전체 기록 보기**.
- **S1-1 — 온실 상세:** plant list + photos + **달력**: per day, photos, a user comment, and care logs (D13). Sketch note: **"Alocasia-farm 참고"** — base it on the app's existing plant list / photo album / record screens.
- **S1-2 — 자재 관리 (D14):** "내 용품이 얼마나 남았는지" — a stock list. Items are free-form and user-added (비료, 화분, 흙, …): name, amount left, unit, optional memo. **Stock is edited by hand**; writing a care log does not change stock.
- **S1-3 — 전체 기록 보기 (달력):** one calendar gathering the records of all greenhouses.

### ② 식물 분석
1. **S2 — 식물 종류 선택:** a list screen: 관엽, 다육이, 상추, 토마토, 깻잎, … (the small list box on the left of the sketch is this screen).
2. **S2-1 — 입력:** plant photo + user inputs: 물주기, **흙배합** (D15; the app already has a per-plant `soil` field — reuse it), 온습도, 비료, …
3. **S2-2 — 분석 결과 + 솔루션:** results, then solution topics: 비료, 온습도, 지지대, 화분갈이, 물주기, 빛 조절, …
4. **S2-3 — 솔루션 상세:** text + **wikiHow-style step pictures** (글 + 그림).

### ③ 커뮤니티
- **S3:** only the card exists in the sketch. See O3.

### S4 — 설정/더보기 (not in the sketch; needed)
The app has screens the sketch does not place: **backup / restore** (must stay reachable, D10), the 3D / scan screen, import status and the `phone_analysis` table view (`10_design.md` §5). Propose where they go (recommended: a "설정/더보기" entry on S0, with 3D/scan reachable from S1-1) and show it in the wireframe. Ask the owner (O7).

---

## 2. Rules

**Owner decisions (new, 2026-11-25):**

| # | Decision |
|---|---|
| D12 | UI follows the owner's sketch of 2026-11-25; mobile-first. |
| D13 | **Care records are allowed in D** (lifts C34 #9 for D only): fertiliser, repotting and other care are **written by the user as dated log entries** (type, date, free text; optional amount). They show in the calendar with watering and comments. |
| D14 | **자재 관리 = stock on hand.** Free-form items the user adds (비료, 화분, 흙, …). Amounts are edited by hand; no automatic deduction from care logs. |
| D15 | The S2-1 input is **흙배합** (soil mix), not ventilation. |
| D16 | **Solution and analysis-result texts in D may use words such as 결핍, 병, 건강** (lifts, for D's solution texts, the C rule that forbids them). Conditions: each such statement shows **what it is based on** (which input or measured value and which rule), is worded as a possibility ("~일 수 있음") unless a registered model with a score says it, and where no model exists the screen still says so (below). C's own code and `status.py` are not edited by this prompt. |

**Still in force:**
- D11: C first. A greenhouse card for homefarm A may appear in the wireframe as fake data only.
- **Analysis sources are exactly C's demo table** (demo prompt §1): Alocasia — canopies and leaf count from local v14 (`cv_only`, "같은 기기·같은 장소 사진을 무작위로 나눈 점수"), leaf stage from the July Roboflow model ("Roboflow 자체 점수만"), colour `colour_box_*` ("상자 안 전경 · 보정 안 함"); tomato — **visible flower trusses only**, v4 via Roboflow ("미채점", "사진 전체 (포기 구분 없음)"), leaf count / stage / size **직접 입력**. Never show a tomato leaf model. Show the fallbacks once in the wireframe: "단계: 연결 안 됨 — 단계 구분 없음", "화방: 연결 안 됨 — 직접 입력".
- Watering due dates from the provisional profile show **"잠정 프로필"**.
- **Crops without a model** (다육이, 상추, 깻잎, 관엽 other than Alocasia): S2-2 says **"사진 분석 모델 없음 — 입력값 기준 안내만"**; guidance comes from the user's inputs only.
- No scores shown as accuracy. No key, password or token anywhere.

---

## 3. Shared data (the "①②③ 공유" note) — propose, owner decides

Table in the spec: which object each screen reads/writes. Minimum:

| Object | Created in | Used in |
|---|---|---|
| 온실 | S1 | S1-1, S1-3, S2-1 (which greenhouse the plant is in) |
| 식물 | S1-1 or S2-1 | everywhere; an analysis in ② is saved to that plant's calendar in ① |
| 사진 | S1-1, S2-1 | S1-1, S1-3, S2-2 |
| 날짜별 코멘트 | S1-1 calendar | S1-3 |
| 관리 로그 (물주기 + D13) | S1-1, S2-1 | S1-3, S2-2 |
| 자재 (D14) | S1-2 | S2-3 may show "보유 자재" next to a solution (read-only) |
| 솔루션 글 | content files | S2-2, S2-3 |

Existing `state(key,value)` and its 7 keys are not renamed (`10_design.md` §4); add new tables only.

### 3.1 More than one greenhouse (structural — give options)
The app keeps **one** set of `pots`, `scans`, `env`, `calib` in `state`, i.e. one greenhouse. Give 2–3 options with trade-offs, recommendation first (e.g. a `greenhouse_id` on plants only, with pots/scan/3D staying for one "main" greenhouse; or one `state` set per greenhouse; or one DB file per greenhouse) and say which existing code each touches. Put it to the owner as O6.

### 3.2 Dated comments and care logs are new data
The app's `note` is one undated memo per plant; `water_log` holds dates only. Per-day comments (S1-1) and care logs (D13) need new tables (propose columns; include them in the backup + CSV export of D10). Keep `note` as it is.

---

## 4. Open decisions for the owner (short, options, recommendation first)

- **O1 Phone access.** D7/D11 and `10_design.md` §1.3/§7 bind the server to `127.0.0.1`, with a test for it; a phone cannot reach that. Options: (a) serve on the home Wi-Fi only with an access PIN — *recommended for now*; (b) private network (e.g. Tailscale) for use away from home; (c) cloud hosting (DB and photos leave the laptop). Say what changes in the design and tests for each, that the laptop must be on, and that over plain http on Wi-Fi "홈 화면에 추가" works only as a shortcut (no install/offline).
- **O3 Community.** Posts between users need a shared server, accounts and moderation. Options: (a) v1 shows "준비 중" — *recommended*; (b) local "내 기록 공유용 이미지 만들기"; (c) hosted later.
- **O4 Solution content.** Who writes the texts and pictures, and the rule format (input/value → topic → text, per D16). Pictures are original only (owner photos or simple drawn illustrations); nothing copied from wikiHow or other sites.
- **O5 Crop list.** Confirm the first list and which crops get input-based guidance only.
- **O6 Multi-greenhouse structure** (§3.1).
- **O7 Where the existing screens go** (S4).

---

## 5. Deliverables (inside `homefarm.D` only)

1. `docs/20_ui_spec.md` (Korean): screens S0, S1, S1-1, S1-2, S1-3, S2, S2-1, S2-2, S2-3, S3, S4 — for each: purpose, elements, actions and where they lead, data objects read/written (§3), which existing app screen/endpoint it reuses, empty state, and "C 기반 실제 기능" vs "새로 만듦" vs "나중". Plus §3.1, §3.2 proposals and O1, O3–O7.
2. `mockup/index.html` (+ CSS/JS in the same folder): static clickable wireframe of every screen, **one hash route per screen** (`index.html#S1-1`), Korean labels, clearly fake sample data (`예시 온실 A`), no network calls, opens by double-click. Must show once each: a care-log entry (D13), a stock item being edited (D14), 흙배합 input, the "모델 없음" case, "잠정 프로필", one "연결 안 됨" fallback, and one D16-style solution sentence with its basis. Plain style; no logos or copied artwork.
3. `docs/ui_screens/<screen>.png`: one screenshot per screen at 390 px width, taken with the **installed** Edge or Chrome in headless mode (`--headless --screenshot --window-size=390,844`). Install nothing; if it cannot be done, say so and skip.
4. `docs/decisions.md`: add D12–D16; list O1, O3–O7 as open.
5. One line (English) in `..\handoff\LOG.md`.

---

## 6. Report (Korean, short)

1. 읽은 것.
2. 만든 파일 + 스크린샷 위치.
3. 화면 지도 (S0–S4, 한 줄씩); 스케치를 다르게 읽은 곳 표시.
4. 공유 데이터 표, 온실 여러 개 안(§3.1), 새 표(§3.2) 요약.
5. 결정이 필요한 것: O1, O3–O7.
6. 한계, 한 줄씩.

Then stop and wait. Real screens are built only after the owner answers and says go.
