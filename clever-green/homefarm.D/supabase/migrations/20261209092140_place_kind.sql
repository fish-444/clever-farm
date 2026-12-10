-- Named places (owner 2026-12-09, decisions D98-D100): a plant belongs to a place with a user-given name
-- ("선반 A", "창가", "베란다"), not to a row-slot position. Owner choice: the existing greenhouse row
-- (public.workbenches) IS the place, so no new table, no data move and no new RLS policy:
--   * kind        : 'shelf' | 'window', decides only the look (icon, 3D or card). Existing rows become 'shelf'.
--   * archived_at : a place can be archived (the app blocks it while active plants are in it).
--   * one name per user among places that are not archived, ignoring case and spaces.
-- plants.place_row / place_slot and workbenches.grid_rows / grid_slots stay as they are (readable, deprecated);
-- the app stops writing them. Nothing is dropped or overwritten.
-- RLS: the existing own_rows policy on workbenches (for all to authenticated, using/with check user_id = auth.uid())
-- covers the new columns; the table grants cover them too. "내 데이터 내려받기" reads whole rows, and
-- import_my_data() fills missing columns from their defaults, so both carry the new columns unchanged.

alter table public.workbenches
  add column kind        text not null default 'shelf' check (kind in ('shelf', 'window')),
  add column archived_at timestamptz;

create unique index workbenches_name_per_user
  on public.workbenches (user_id, lower(regexp_replace(name, '\s', '', 'g')))
  where archived_at is null;
