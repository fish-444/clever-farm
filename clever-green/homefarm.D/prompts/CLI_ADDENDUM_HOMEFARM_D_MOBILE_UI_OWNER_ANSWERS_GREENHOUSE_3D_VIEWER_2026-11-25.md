# CLI ADDENDUM — homefarm D mobile UI: owner answers + greenhouse fields + 3D viewer (2026-11-25)

Read after `CLI_PROMPT_HOMEFARM_D_MOBILE_UI_SCREEN_MAP_WIREFRAME_2026-11-25.md` (rev 2). **This file wins over it.** Add D17–D22 to `homefarm.D/docs/decisions.md`. Everything else in rev 2 still applies (static wireframe only, fake data, no app code, no DB, no install, nothing outside `homefarm.D` except the LOG line, stop and report).

---

## Owner answers

| # | Topic (rev 2 open item) | Decision |
|---|---|---|
| D17 | Phone access (O1) | **Final deployment = an app.** That needs a server/cloud, which is a later, separate design; D3/D6 (laptop, DB on the laptop) stay as the **development** setup. **Still open:** how the owner tests on the phone before deployment (rev 2 O1 options a–c). Keep it as the only O1 question. |
| D18 | Community (O3) | **Simple login at final deployment.** In the wireframe, S3 shows "준비 중 — 최종 배포 때 로그인과 함께 열림". Do not design accounts now. |
| D19 | Solution texts (O4) | **The owner writes them.** In the wireframe use clearly marked placeholder text ("예시 문구 — 작성 예정"). Propose a simple file format the owner can write in (one Markdown file per topic per crop, with the rule it attaches to and picture file names), keeping D16's "근거 + ~일 수 있음" requirement. |
| D20 | Crop list (O5) | **First list: 관엽(알로카시아), 토마토, 상추, 다육이, 깻잎.** It grows with updates, so it comes from a **config file**, not from code. Which crops have a photo model is a field in that file (today only Alocasia and tomato trusses; the rest show "사진 분석 모델 없음"). |
| D21 | Greenhouses (O6) | **The user adds and removes greenhouses.** Fields on creation: **name**; **size** width × depth in cm (**optional**, may be left blank); **light type** (창가 / 인공광; propose whether "둘 다" is needed); **기타 메모** (free text the user can write). Example: "가로 50 × 세로 30 cm / 인공광". Propose what happens to plants when a greenhouse is deleted (recommend: refuse while it has plants, or ask to move them first). |
| D22 | Existing screens (O7) | **Backup / restore in ⚙ 설정 at the top right of S0** (import status and the `phone_analysis` table view go there too). **3D view and scan are tabs inside S1-1 (온실 상세)**, because both belong to one greenhouse. |

**Consequence for the structure (rev 2 §3.1):** because 3D and scan live inside each greenhouse and each greenhouse has its own size and light type, pots, scans, light layout and calibration belong **per greenhouse**. Redo §3.1 with that in mind: propose how the app's single `pots` / `scans` / `env` / `calib` set becomes one set per greenhouse, which existing code that touches, and how old single-greenhouse data and backups restore (into one default greenhouse). Still options + recommendation; no code.

---

## 3D greenhouse viewer — make it look good (owner request)

The S1-1 "3D" tab is the **greenhouse viewer** and should be attractive, not a debug view. In the spec, write a short design for it; in the wireframe, build a **working static demo**.

- **Scene from the greenhouse fields (D21):** bed drawn at the entered size (if blank, a default size, labelled "크기 미입력 — 기본 크기"); light type changes the scene: **창가** = a window panel on one side with soft daylight from that side; **인공광** = LED bars above with a cool white light.
- **Look:** soft lighting and shadows, a calm colour palette that matches the rest of the UI, simple rounded pots, low-poly plant shapes sized from fake data (leaf count / canopy size), plant name labels that can be turned on/off, a subtle ground/bed texture. No photos of real products, no copied models or artwork.
- **Mobile touch:** one-finger rotate, two-finger pinch zoom and pan, a "처음 시점" reset button, tap a plant → small card (name, last photo date, last record) → link to that plant's calendar.
- **Performance:** must stay smooth on a phone (keep polygon counts low, cap pixel ratio at 2, render only when something moves).
- **Library:** use the app's own `three.min.js` and `OrbitControls.js` (copy them from `homefarm.C/alocasiafarm/alocasia-farm/static/` into `homefarm.D/mockup/vendor/`; read-only on the C side; keep their licence headers). No CDN, no network, no install.
- Screenshot the 3D tab for both light types (창가 and 인공광) at 390 px.

---

## Wireframe additions

- S1: "온실 추가" form with the D21 fields; one greenhouse card with blank size; a delete action showing the D21 rule.
- S0: ⚙ at the top right → 설정 (백업, 복원, 가져오기 상태, 분석 표).
- S1-1: tabs **기록(달력) / 식물 / 3D / 스캔**.
- S2: crop list read from a fake config (same five crops).
- S2-3: placeholder solution text per D19.

## Report additions

In the Korean report, add: the per-greenhouse structure proposal, the 3D viewer screenshots, the solution file format (D19), the crop config format (D20), and keep **O1 (phone testing before deployment)** as the only open question unless the survey shows another.
