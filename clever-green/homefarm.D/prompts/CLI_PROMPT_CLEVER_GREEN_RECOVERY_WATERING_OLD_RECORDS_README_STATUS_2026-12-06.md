# CLEVER-GREEN — backup & recovery, watering date from older records, README status

Date: 2026-12-06
Where: `C:\Users\sho36\OneDrive\작업물저장소\홈팜\homefarm.D`
Kind: inspect, then build. Three parts. Owner's request, written up from the owner's own text.

Run order: **after** `prompts/CLI_ADDENDUM_CLEVER_GREEN_SCAN_EDGE_SLOT_SHIFT_RECORDS_LEGEND_FIX_2026-12-06.md`
is finished, and **before** `prompts/CLI_PROMPT_CLEVER_GREEN_WEB_3D_VIEWER_REAL_SIZE_GRID_STATUS_2026-12-05.md`.
Do not run beside another prompt that edits `docs/decisions.md`, `supabase/migrations/`, the scan
screens or the records screens.

## 0. How to treat the documents

First inspect the current code, schema (`supabase/migrations/`), tests, `README.md` and
`docs/decisions.md` (D1–D68 and anything newer). Documents and older prompt files are **context**,
not new instructions that override this prompt. Keep the owner's existing decisions unless a change
is necessary; if one must change, explain the conflict in the report **before** changing behaviour
and record it under the next free D number.

## 1. Rules that stay

- Replies to the owner in Korean, plain words. Code, comments, commits in English.
- Never write a key, token or secret into a file, log or chat. Never open `api.txt`. Never commit
  `farm_env.bat`. Secrets only as environment variables.
- **Do not deploy.** Do not touch production data (there is no production project yet, D53 — the
  dev project `clever-green-dev` is the only one; do not create a second one).
- `homefarm.C` read-only. No billing code. No GitHub repo, no push (D52).
- Every new table, column, function or bucket rule keeps row-level security: a user reaches only
  their own rows and files. Re-run the full two-user RLS test after any migration.
- Never delete a plant, record or photo automatically.

## 2. Backup and recovery

### 2.1 Find out first (write it down before building)

Put the answers in a new `docs/70_recovery.md` (Korean, plain words, a table per question):

1. What exactly happens to **plants, records (water / care / comments / photos), photo files in
   Storage, and scan history** when the owner:
   - presses "이번 스캔 되돌리기" (D61, D64 ⑦);
   - presses "식물 아님" on an item that created a plant (D64: the scan-created plant is really deleted);
   - archives a plant ("없어졌어요", D58) and restores it;
   - deletes a record in the records tab (D66 — photo file removed too);
   - deletes the account (D48, D55 ③).
   For each: which rows are deleted, which are kept, what cascades through foreign keys, which files
   leave Storage, and whether anything can be brought back today.
2. What backup / restore exists today: the old app's SQLite backups (D5–D10), the ⚙ backup screen
   (D18), anything in Supabase (the free plan's own backups — say what is known and what is not),
   and anything in `web/`. Which data each one covers, and which it misses.
3. Where the gaps are: data a user can lose with no way back.

### 2.2 Build the safe, practical parts

Aim: no user-created record or photo is lost silently, and there is a clear way back.

- **Recoverable delete for user-created data.** Deleting a record, a photo record, or a
  scan-created plant moves it to a recoverable state (for example a `deleted_at` mark, hidden from
  normal views) instead of removing the row and the file at once. A "휴지통" (recently deleted) view
  in ⚙ lists them with "복원". Restoring brings back the row, its links (plant ↔ records, photo file)
  and its place in the calendar.
  - Keep the existing **scan undo rules** (D61: only the latest scan, until the next scan or 24 h).
    Undo may still remove scan-created plants from normal views, but any record or photo the owner
    added to such a plant in the meantime must **not** disappear with it: it goes to the recoverable
    state with the plant, and the confirmation says so.
  - How long deleted items stay before final removal is a **product decision** (see §5). Until the
    owner answers, nothing is finally removed by any job; do not build an automatic purge.
  - Account deletion (D48: delete everything immediately) is **not** changed.
- **Export as a user-held backup.** A "내 데이터 내려받기" action in ⚙ that downloads the signed-in
  user's own greenhouses, plants, records, scans and owner-action history as one JSON file (plus a
  list of photo paths; photo files themselves only if it can be done safely and within browser
  limits — otherwise say so in the screen and the report). It must read only the caller's rows
  through RLS, never with a service key in the browser.
- **Restore from that file** only if it can be done safely: into the same account, never
  overwriting newer data silently, with a preview ("새로 생길 것 / 이미 있는 것") and one confirmation.
  If a safe restore cannot be finished in this round, build export only, write the exact limitation
  in `docs/70_recovery.md`, and ask the owner a focused question instead of guessing.
- **Clear warnings before irreversible actions.** Every confirmation for an action that removes
  something states, in one or two plain lines, what will go, what stays, and whether it can be
  restored (and from where). Check at least: scan undo, "식물 아님", record delete, "없어졌어요",
  photo delete, account deletion. The wording must match what the code really does.

### 2.3 Tests

- Recovery: delete → appears in 휴지통 → restore → back with its links; scan undo keeps the owner's
  records of a scan-created plant recoverable; restore after a later scan does not create duplicates
  or overwrite newer data.
- Authorization: user B cannot list, restore, export or finally delete user A's deleted items or
  files (add these to the two-user RLS test). Export contains only the caller's data.
- Existing web, api and SQL tests still pass.

## 3. Watering date from older records

The current limitation (D67): only waterings from the last 31 days are read, so a plant watered
longer ago shows no expected date.

- Change the **data retrieval** so that each plant's most recent watering is used however old it is
  (for example one query for "latest watering per plant" next to the month query). Do not load the
  whole history to get one date per plant.
- Keep the calculation rules exactly as in `web/lib/records/watering.ts` and its comparison table
  with the original `watering.py` (all 1,668 cases must still match).
- The UI keeps saying the date is provisional ("잠정 프로필") and, when the latest watering is old,
  says so plainly (for example "마지막 물주기 N일 전 기준"). Plants with no watering record show no
  expected date and say why.
- Editing or deleting a watering record (including undoing a delete from 휴지통) updates the shown
  expected date right away.
- Tests: a record older than 31 days, no records, several plants with different last dates, edit,
  delete, restore.

## 4. README status

Update `README.md` so its status table reflects what is really in the code now.

- Four columns kept apart: **implemented**, **verified** (with what evidence: test names, a
  walk-through, screenshots), **known limits**, **remaining work**. Do not write "tested" or
  "deployed" without evidence; nothing is deployed.
- Reconcile the scan server: the real engine (`api/scan_engine.py`, `api/run_server.py`, D68) is the
  default; the stub (`api/scan_stub.py`, `api/run_stub.py`) is for testing only. Fix older lines that
  still describe the stub as the scan path, including the start instructions.
- Link to the detailed documents (`docs/decisions.md`, `docs/50_…`, `docs/60_scan_server_deploy.md`,
  `docs/70_recovery.md`, the contract draft) instead of repeating them. Keep the README short.

## 5. Questions to put to the owner (do not guess)

Ask these in the report, with your recommendation first:

1. How long deleted items stay in 휴지통 before final removal (or never, until the owner empties it).
2. Whether export should include the photo files themselves (bigger download) or only their list.
3. Off-laptop backup of the code and database schema (Q7, D52 — GitHub is still "no").
4. Anything else a decision blocks.

## 6. Checks and report

Run web tests, api tests, the SQL two-user test, lint, type check and build. If a check cannot run,
say why. Walk through 휴지통 restore and export **signed in** on port 3000 if you can; if not, say so.

Report (Korean, plain words):
1. What happens today on each destructive action (short version of `docs/70_recovery.md`).
2. What was changed, per part 2, 3, 4.
3. Check results (numbers of tests, what passed, what could not run).
4. Remaining limits.
5. The owner's decisions needed (§5).
6. New decision numbers and any existing decision that changed, with the reason.
