# supabase — schema, RLS and tests

| Item | Value |
|---|---|
| Development project | `clever-green-dev`, ref `ofstskcqwcouyltcnvpf`, region `ap-northeast-2` (Seoul), free plan |
| Production project | not created yet (decision D53): created from these same files before real users |

- `migrations/<version>_<name>.sql`: every schema, RLS and storage-policy change. File versions equal the versions recorded in the project (`supabase_migrations.schema_migrations`). Never change the remote schema by hand in the dashboard.
- Applied with the Supabase connector (`apply_migration`), not the CLI. The SQL sent must be the file content, unchanged.
- `tests/move_plants_two_users.sql`: move_plants() M01-M10 (2026-12-09). Run with the others after every migration.
- `tests/rls_two_users.sql`: two throw-away users, 33 checks (24-33: 기록 tab records), always rolled back. Run it after every migration; any `FAIL` or `UNEXPECTED` line stops the work.
- Not covered by migrations (set per project in the dashboard): Kakao provider and keys, "Allow users without an email", Site URL and Redirect URLs.
- Storage: `DELETE` on `storage.objects` in SQL is refused by Supabase for everyone; files are removed through the Storage API only.

## Live checks with real sessions (Storage API, session cookie, FastAPI token check)

1. Create two throw-away email users in SQL (`rls-test-a@clever-green.invalid`, `rls-test-b@clever-green.invalid`) with a
   freshly generated password: rows in `auth.users` (bcrypt hash via `extensions.crypt`, `email_confirmed_at` set, the four
   token columns as empty strings) and matching `auth.identities` rows with provider `email`. Keep the password out of files.
2. With the dev server running: `TEST_PASSWORD=... node scripts/check-storage-and-session.mjs` in `web/` (Storage S01-S14, proxy P01-P09).
3. From `homefarm.D`: `SUPABASE_URL=... SUPABASE_PUBLISHABLE_KEY=... TEST_PASSWORD=... python -m pytest api/tests -q` (includes one live test).
4. Delete the two users in SQL and confirm `storage.objects` is empty for them.

Known behaviour: after a delete through the Storage API the object leaves the listing at once, but a download by its owner
can still be answered for a short time (measured 5 s to 63 s on 2026-12-04).

## 2026-12-09 places flow (D105–D107)

- `workbenches.photos_per_scan` integer (>= 1, null = unknown): photos taken last visit, recommendation only.
- `plants.placed_at` timestamptz: when the plant last moved to its place; 3D order = `coalesce(placed_at, created_at)`.
- RPC `move_plants(p_plant_ids uuid[], p_to_workbench uuid) returns jsonb {moved, from}`: security invoker, authenticated only; refuses archived plants/places and other users' rows (`22023`); clears `place_row`/`place_slot`, bumps both places' `scan_version`; records keep their `workbench_id`.
