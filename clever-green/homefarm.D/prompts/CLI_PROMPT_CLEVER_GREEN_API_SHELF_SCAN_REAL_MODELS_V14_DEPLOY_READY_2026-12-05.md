# CLEVER-GREEN — shelf scan with the real models (v14), ready to deploy

Date: 2026-12-05
Where: `homefarm.D/` (`api/`, a little of `web/`). `homefarm.C` is **read-only**.
Kind: build. Replaces the fake scan answer (`api/scan_stub.py`, D64 ⑥) with real model output.

## 0. Owner decision behind this prompt

"For now, use the models the app uses today for the shelf scan — and the same must work when
deployed." Source of the model list: `homefarm.C/docs/model_list.md` (sections 1–4, 8–9).

Do not wait for the unfinished C work (canopy v2 R1 labels, pot↔plant association S1, small-leaf
T3, petiole K3). Build with what is registered today and say plainly what it cannot do.

Read first:
- `homefarm.C/docs/model_list.md` and the C code that loads and runs canopy v14 and leaf v14
- `docs/decisions.md` (D55, D57–D64), `docs/50_shelf_scan_backend_proposal.md` (§4, §4-3)
- `docs/shelf_scan_contract_draft.md`, `web/lib/scan/contract.ts`, `web/lib/scan/logic.ts`
- `api/scan_stub.py`, `api/run_stub.py`, `api/supabase_auth.py`, `web/lib/scan/backend-repository.ts`

## 1. Rules that stay

- Replies to the owner in Korean, plain words. Code, comments, commits in English.
- Never write a key, token or secret into a file, log or chat. Keys only in environment
  variables. Never open `api.txt`. Never commit `farm_env.bat`.
- `homefarm.C` and its `data/`, `runs/`, `models/`, `_ref/` are read-only. Copy out, never edit.
- No billing code. No GitHub repo, no push (D52). Do not sign up for any hosting service,
  create any account, or deploy anything: prepare, then stop and report (section 5).
- The analysis server answers only; it never writes to the database (D64). `logic.ts` is not changed.
- Never delete a plant automatically. Old records and photos stay untouched.
- Do not run at the same time as another prompt that edits `docs/decisions.md`,
  `supabase/migrations/` or the scan screens. New decisions get the **next free D number**.
- No migration is expected. If you need one, stop and report first.

## 2. Which model does what in the scan

| Model | In the scan | Why |
|---|---|---|
| Canopy detector v14 | **Used** — one item per canopy box | The only plant finder we have |
| Leaf detector v14 | **Used** — leaf count per item | Cheap, already scored (mAP50 0.88) |
| SAM 2.1 | **Not called** in the scan | Slow; registration needs boxes, not masks |
| Depth Anything V2 | **Not called** in the scan | Not needed to register |
| Roboflow (leaf stage, tomato truss) | **Not called** in the scan | Needs a key and internet; not needed to register |

The three unused models stay available to the per-plant analysis path; do not remove anything.
If you believe one of them is needed for registration, say why in the report and wait — do not add it.

## 3. What to build

### 3.1 Real scan engine in `api/`

A new module (for example `api/scan_engine.py`) and a server entry that serves `POST /v1/scan`
with the **same request and response shape** as the stub, same token check, same
"photo must be inside the caller's own folder" rule.

- **Photo**: read it from Supabase Storage using the caller's own bearer token (RLS applies).
  No service key in this server. Honour EXIF orientation; `photo_size` is the upright size.
- **Items**: one per canopy box (`canopy_box`).
- **Pots**: there is no pot model. `pot_box = null`, `association = "canopy_without_pot"` for
  every item. Do not invent pot boxes. Check in `logic.ts` what the screens do with this value
  and report it; if it forces every item to "확인 필요", report that as a finding, do not work around it.
- **Row / slot**: the greenhouse's rows × slots come from D. Add `grid: {rows, slots}` to the
  request (D-side addition; note it in the contract draft). Assign each box to a row and slot from
  its centre (group by vertical position into rows, order by horizontal position into slots;
  row 1 = front, slot 1 = left as today). Write a short `slot_reason`. If C already has slot
  code, reuse its logic by copying with the source noted; otherwise write the smallest rule that works.
- **Crop**: canopy v14 was trained on Alocasia only (a tomato shelf gave 0 canopies).
  Return `crop_type = "alocasia"` with `crop_prob` = detector confidence, and state the limit in
  `engine` and on screen (3.3). Never return `tomato` from this engine.
- **Match**: an active plant already at that row/slot → `same_plant` with its `plant_id`;
  nobody there → `new_plant`; more than one candidate → `ambiguous` with `candidate_plant_ids`.
  Active plants with a place that got no item → `missing_now`.
- **Leaf count**: count leaf v14 boxes whose centre lies inside the item's canopy box; return it
  as `leaf_count` (D-side addition, optional number or null). Add it to `contract.ts` and the
  contract draft. Screens may ignore it for now.
- **needs_check** when any of: detector confidence under a threshold; two items land in one slot;
  a box is much wider than the slot (likely two plants merged — a known v14 weakness);
  a box is cut by the photo edge. Thresholds are named constants marked "proposed value".
  Fill `confidence_parts` honestly; a part with no model behind it (association) is 0, not a made-up number.
- **engine**: model names, versions and a short hash of each weight file, plus the limits in one line.
- **summary**: counts as in the contract.

Keep `scan_stub.py` and its tests. One environment variable chooses the engine
(`CG_SCAN_ENGINE=real|stub`); if the weights are missing, the server must say so at start-up and
in `/health`, never silently fall back to fake answers.

### 3.2 Weights and environment that travel

- Copy the two v14 weight files into a D-owned model folder **outside git and outside OneDrive**
  (for example `C:\homefarm_data\clever_green_models\`). The path comes from `CG_MODELS_DIR`.
  No absolute laptop path in code.
- A small manifest file next to the weights: name, version, file hash, score, known limits,
  date copied, source path. `/health` reports what is loaded.
- Pin the Python packages the server needs in one file under `api/` (versions from the working
  venv). The server must run on **CPU only**; use the GPU when present.
- Load models once at start-up. One scan at a time (a simple lock) so two requests cannot exhaust memory.
- Measure on this laptop and report: start-up time, memory after loading, seconds per scan on CPU
  for a typical phone photo (and on GPU if present).
- Reject photos over a size limit with a clear Korean message. No request body, token or photo
  content in logs.

### 3.3 Screen wording (small)

- The banner "시험용 분석 — 스캔 결과는 예시예요" is true only for the stub. With the real engine show
  instead: "알로카시아 전용 모델이에요 — 다른 식물은 못 찾을 수 있어요 · 잠정".
  Choose the text from the `engine` field of the answer, not from a build flag.
- When the scan finds 0 plants: "식물을 찾지 못했어요. 지금 모델은 알로카시아만 찾아요." plus the
  existing way to add a plant by hand.
- Nothing else on the screens changes in this prompt.

## 4. Checks

- Unit tests with the model replaced by fixed boxes: slot assignment (full grid, empty slots,
  two boxes in one slot), match rules, `missing_now`, leaf counting, needs_check triggers,
  foreign photo path → 403, no token → 401, missing weights → clear failure.
- One real run: 5 or more of the owner's shelf photos through the real engine. Report per photo:
  plants found, how many `auto` vs `needs_check`, time. Save the boxes drawn on the photo to a
  folder outside git for the owner to look at. Do not tune thresholds on these same photos and
  then report them as a score.
- Signed in on port 3000: real photo → real answer → result screen → saved → reload shows the
  same state. Stub mode still works. If you could not open the browser, say so plainly.
- All existing tests (web and api) still pass.

## 5. Deployment readiness — prepare, then stop

Do **not** deploy. Write `docs/60_scan_server_deploy.md` (Korean, plain words) with:

1. What the server needs to run anywhere: packages file, weights folder, the environment
   variables by **name only** (no values), start command, `/health`.
2. Measured memory and time from 3.2, and what that means for a small paid/free server.
3. Two or three hosting options with honest trade-offs (always-on small server / container that
   sleeps / keep the laptop + tunnel), including rough monthly cost ranges labelled as estimates
   to verify, and what happens to scan speed without a GPU.
4. How the weights get to the server without GitHub (D52) and how a new model version is swapped
   in (manifest + `CG_MODELS_DIR`).
5. What must be decided by the owner before deploying: host, cost, CORS origin of the real site,
   whether Roboflow is ever called from the server.

## 6. Report (Korean, plain words)

1. What was built, and which model does what.
2. The real-photo run table from section 4.
3. What the engine cannot do yet (pots, tomato and other crops, merged neighbours, small leaves,
   new shoots) and which C work would lift each limit.
4. What was not checked.
5. Open questions for the owner and for C (§4-3 of the backend proposal is still unanswered).
6. New decision numbers.
