# web — CLEVER-GREEN frontend

Next.js (App Router) + TypeScript + Tailwind CSS + shadcn/ui. Plan and decisions: `../docs/40_clever_green_gap_plan.md`, `../docs/decisions.md` (Korean).

## Run

```
npm install
npm run dev      # http://localhost:3000
npm run lint
npm run build
```

## Rules

- The user-visible service name lives in `lib/app-config.ts` only.
- `.env.local` holds publishable values only (see `.env.example`). Secret keys are never written to a file.
- `node_modules` and `.next` must be ordinary folders: directory junctions were tested and fail (npm removes the junction; the Turbopack build cannot resolve modules). See plan §14-0.
- Before writing Next.js code, read `AGENTS.md` here (this Next.js version differs from older ones).

## Shelf scan screens (fixture data, D56)

Routes: `/greenhouses/[id]` (tabs 기록 / 식물 / 스캔; `?tab=rec&plant=<id>` opens 기록 filtered to one plant), `/greenhouses/[id]/scan/new`, `/greenhouses/[id]/scan/[scanId]`, `/records` (전체 기록 보기 — the same `components/records/records-view.tsx` without a greenhouse).
기록 data sits behind `lib/records/repository.ts` (signed in: Supabase; demo entry: `fixture-records.ts` in localStorage), decisions D66–D67.
Demo greenhouses: `gh-a` (two plants) and `gh-c` (empty). They sit behind the login guard (`proxy.ts`) like every page.

- **Fixture:** `../mockup/demo/shelf_scan_fixture.json` is the one copy (contract: `../docs/shelf_scan_contract_draft.md`).
  `scripts/sync-demo-assets.mjs` copies it, the example photo and the 3D viewer files (`../mockup/viewer3d.js`,
  `../mockup/vendor/`) into `public/demo/` (git-ignored) before dev and build. Edit the files in `mockup/`, not the copies.
- **Data layer:** screens call only `ShelfScanRepository` (`lib/scan/repository.ts`). Today `getRepository()` returns
  `FixtureRepository` (`lib/scan/fixture-repository.ts`): state in memory + `localStorage`, rules in `lib/scan/logic.ts`.
  **To plug in the real backend,** write a class that implements `ShelfScanRepository` (Supabase for plants, scans and
  the owner-action records; FastAPI `/v1/scan` for `startScan`) and return it from `getRepository()`. No screen changes.
- **Types:** `lib/scan/contract.ts`. **Crop groups, names and 3D shapes (D83), undo window:** `lib/scan/crop_shape_map.json`, `lib/scan/crops.ts`.
- **No login yet?** Development only: `DEMO_OPEN_FIXTURE_ROUTES=1 npm run dev` opens `/greenhouses/...` without a session
  (D63). A production build ignores the flag. `?demo=fail` on `/scan/new` shows the "server not reachable" state once (dev only).
- **Screenshots:** with that dev server on port 3123, `node scripts/shoot-screens.mjs` writes `../docs/ui_screens/web/*.png` (`node scripts/shoot-screens.mjs http://localhost:3123 records` walks the 기록 tab and writes `rec_*.png`)
  at 390 px (headless Edge, no packages).
