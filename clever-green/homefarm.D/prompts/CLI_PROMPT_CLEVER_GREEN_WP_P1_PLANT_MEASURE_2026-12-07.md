# CLI PROMPT — CLEVER-GREEN per-plant measurement P1 (C app endpoint, D calls over HTTP) — 2026-12-07

Address the owner as "소유자님". Reports in Korean, short, decisions first.

## 0. Decisions this prompt implements (do not re-open)

- D77: C and D become one program later. Shelf scan (W-S) and per-plant measurement (W-P) are separate workflows.
- D78: W-P first. The measurement request goes to a **new endpoint in the C app** (`homefarm.C/alocasiafarm/alocasia-farm`), called by D over HTTP. First stage = **P1 only**.
- D79: (1) the endpoint receives `photo_path`, not the photo; it reads the photo from Supabase Storage with the caller's token;
  (2) the C app gets Supabase token check + CORS allow list; (3) the endpoint never changes C's `farm.db` / `PLANTS`;
  (4) the **browser** writes the `observations` row (D64 kept: servers never write to the database).
- Spec: `homefarm.D/docs/90_cd_connection_spec.md` §1-b, §4-b. Map: `homefarm.D/devmap/` (W0).

## 1. Standing rules

- Read first: root `CLAUDE.md`, `공통규약.md`, `handoff/LOG.md` (last 5 lines), `homefarm.C/alocasiafarm/CLAUDE.md`, `homefarm.D/web/AGENTS.md`.
- `data/`, `runs/`, `models/`, `_ref/` read-only. No commit, no push. No new installs (FastAPI, requests, Pillow, ultralytics are already in the C venv; `requests` is already used by D `api/`).
- NEVER open `api.txt`, `farm_env.bat`, `farm_env.sh`, `.env*` values. Env **names** only. Never write keys anywhere.
- No model run on a real photo and no Roboflow call without the owner's yes. Tests use fakes.
- C app rule (`alocasiafarm/CLAUDE.md`): after changes run every `test_*.py` in `alocasia-farm`. Grouping code is not touched, so `bench_real.py` is not required; say so in the report.
- `main.py` keeps "calling lines only" for homefarm.C additions: put the new code in `homefarm_ext.py` (or a new module it imports) and register the route in `homefarm_ext.register`.
- Thresholds, wording shown to users beyond the fields below, and screens are the owner's: do not add UI for the values in P1.

## 2. C side — `POST /api/v1/measure`

### Contract (write `homefarm.C/docs/app_api.md` §7 first, then code)

Request: JSON `{"photo_path": str, "plant_id": str, "crop": str | null}`, header `Authorization: Bearer <Supabase access token>`.

Response 200, schema `homefarm-c-plant-measure-1`:

```
{
  "schema": "homefarm-c-plant-measure-1",
  "plant_id": str, "photo": str, "photo_size": {"w": int, "h": int}, "measured_at": ISO-8601 UTC,
  "engine": {"name": "phone_analysis", "model_name": str, "model_version": str,
             "canopy": "<registry name> <version> (<sha256[:8]>)", "leaf": "<same>"},
  "measured": {
    "leaf_count": int, "size_class": str | null, "canopy_cm": float | null, "leaf_max_cm": float | null,
    "colour_box_rgb": [r, g, b] | null, "colour_box_leaves": int | null, "colour_box_of": int | null, "colour_box_via": str | null
  },
  "limits": [str, ...]
}
```

- Field names, meanings and units are exactly those the C app already computes (`main.py` `analyze_top`, `homefarm_ext.py` colour block).
  Do not rename. `cm` values depend on `CAM_HEIGHT_CM` (default 0 = no calibration): keep the app's own behaviour and add a `limits`
  line saying whether a calibration was applied. Do **not** return stage counts (`shoot/mature/old_count`, `stage_source`): that is P2.
- `limits` always includes the plain facts: Alocasia-trained only, v14 cv-only scores (`models/registry.json`), proposal values.

### Behaviour

1. Token: verify with Supabase `GET {SUPABASE_URL}/auth/v1/user` → user id. 401 when missing/invalid. Same rule as D
   `homefarm.D/api/supabase_auth.py`; C must not import from homefarm.D. Port the few functions into a C module with
   `# shortcut: copy of homefarm.D/api/supabase_auth.py until C and D are one program (D77); merge then.`
2. `photo_path` must start with `<user id>/` and contain no `..` → else 403 (same message style as D `MSG_FOREIGN_PHOTO`).
3. Fetch from Storage bucket `photos` with the caller's token (as D `scan_engine.storage_fetcher`), size limit 20 MB / 50 M pixels,
   EXIF upright. Errors: 404 no photo, 413 too big, 422 unreadable, 503 Storage unreachable.
4. Engine guard: answer 503 "분석 모델이 준비되지 않았어요" unless the active detector is the registered v14 path
   (`FARM_ENGINE=phone_analysis`, `LocalV14Detector`). Never fall back to Roboflow legacy, `yolov8n.pt` or demo boxes for this endpoint.
5. Run the existing per-plant analysis (the `_analyze_file` path: centre canopy + its leaves) **without** `homefarm_ext.analyze`
   side effects: no `raw_extract.submit`, no organ step. If `FARM_LEAF_MASK=sam` is on, its values must not appear in the response.
6. Never touch `PLANTS`, `save_state()`, `farm.db`, `PHOTO_DIR` or growth logs. A test proves `farm.db` bytes are unchanged.
7. Settings (names only): `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY` (publishable), `FARM_ALLOWED_ORIGINS` (comma list, default
   `http://localhost:3000`). If Supabase settings are missing the endpoint answers 503 and `/api/engine` says why; the rest of the app is unchanged.
8. CORS: allow only `FARM_ALLOWED_ORIGINS`, methods `POST` on this route, header `authorization, content-type`. The existing app pages keep working.
9. Do not log tokens, photo paths or photos.

### C tests (`alocasia-farm/test_measure.py`, fakes only)

401 no/invalid token · 403 foreign path and `..` · 413/422 photo errors · 503 not-v14 engine · 503 missing Supabase settings ·
200 with a fake detector returns exactly the `measured` keys above · `farm.db` and `PLANTS` unchanged after a call ·
`raw_extract.submit` not called even with `FARM_RAW_EXTRACT=on` · CORS preflight from an allowed and a not-allowed origin.
Then all `test_*.py` pass (report the count; it was 243 per `alocasiafarm/CLAUDE.md`, check the current number first).

## 3. D side — call it after a plant photo is saved

Where: `homefarm.D/web/lib/records/supabase-records.ts` `addPhoto` (kind `plant`) — the only per-plant photo path today.

1. After the photo row is written, set `photos.analysis_status = 'pending'`, then call `POST {NEXT_PUBLIC_MEASURE_URL}/api/v1/measure`
   with the user's access token. New env name `NEXT_PUBLIC_MEASURE_URL` (add to `web/.env.example` only, empty default; do not edit `.env.local`).
   When it is empty, skip the call and leave `analysis_status = 'none'` (no error to the user).
2. On 200: insert one `observations` row from the browser: `plant_id`, `on_date` = the photo's `taken_on`, `src = 'analyze'`,
   `engine = engine.name`, `model_name`, `model_version`, `measured` = the response `measured` object plus `limits`, `photo_id`.
   Then `analysis_status = 'done'`. RLS already allows own inserts (`core_schema.sql` append-only block).
3. On any failure: `analysis_status = 'failed'`; the photo and the record stay (saving the record never depends on the measurement).
4. Timeouts and the call itself must not block saving the record in the UI (fire after save; the record screen does not wait).
5. Demo / fixture repository: no call (no server in the demo).
6. Types: a `PlantMeasure` type next to `web/lib/scan/contract.ts` style, in `web/lib/records/` (new file `measure.ts`).
7. No new screen. Showing the values is a later owner decision.

### D tests (vitest, fakes)

empty URL → no fetch, status stays `none` · 200 → one observations insert with the mapped fields, status `done` · 401/503/network
error → status `failed`, no observations row, record still saved · fixture repository never calls fetch.
Then `npm test` and `npm run build` in `homefarm.D/web` (report counts; baseline in `handoff/LOG.md`: web 87+10, build ok).
Do not run `npm install`.

## 4. Map

Add the new nodes/edges to `homefarm.D/devmap/build_map.py` with anchors (C endpoint, D call, observations insert), rebuild, run
`test_build_map.py`. Expected: `store_no_writer d.table.observations` disappears from `gaps.csv`; the C measure route and v14
become reachable from a new D entry `d.input.plant_photo` (add it as a second app entry). Report the before/after gap counts.

## 5. Pass criteria

- C: new tests + all existing `test_*.py` pass. D: vitest + node tests pass, build ok. devmap test passes.
- No file in `data/`, `runs/`, `models/`, `_ref/` changed. No key-like string in any new file (`devmap` KEY_LIKE check).
- `app_api.md` §7 matches the code (field list identical).

## 6. Report (Korean, short) then STOP

1. What changed (files). 2. Test counts before/after. 3. gaps.csv before/after. 4. Anything ambiguous.
5. Ask before the first real-photo run (which photo, which machine, `FARM_ENGINE=phone_analysis` set by the owner).

## 7. Logging

- `homefarm.C/docs/decisions.md`: one entry (C side of D78/D79: new endpoint, no farm.db writes).
- `homefarm.D/docs/decisions.md`: one entry (D side: `NEXT_PUBLIC_MEASURE_URL`, observations written by the browser).
- One line in root `handoff/LOG.md`.
