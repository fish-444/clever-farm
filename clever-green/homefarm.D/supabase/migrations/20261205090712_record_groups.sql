-- 기록 tab (calendar + day list, decision D66). Adds columns only; nothing is renamed or dropped.
--   group_id : one record that covers several plants is stored as one row per plant with the same group_id
--              (NULL = a single row written before groups existed). The tables keep one plant per row, so the
--              existing foreign keys and the own_rows RLS policies apply to every row unchanged.
--   at_time  : optional time of day of a record (the date stays in the existing date column)
--   note     : memo of a watering or a photo record (care_logs.text and day_comments.text already exist)
-- No new policy or grant is needed: the own_rows policies and table grants cover new columns.

alter table public.water_logs
  add column group_id uuid,
  add column at_time  time,
  add column note     text check (char_length(note) <= 2000);

alter table public.care_logs
  add column group_id uuid,
  add column at_time  time;

alter table public.day_comments
  add column group_id uuid,
  add column at_time  time;

alter table public.photos
  add column at_time time,
  add column note    text check (char_length(note) <= 2000);

-- Editing or deleting one record = its group.
create index water_logs_group_idx   on public.water_logs (group_id);
create index care_logs_group_idx    on public.care_logs (group_id);
create index day_comments_group_idx on public.day_comments (group_id);

-- A month of records is read by date. care_logs and day_comments already have (workbench_id, on_date);
-- water_logs has (plant_id, watered_on) from its unique rule.
create index water_logs_date_idx        on public.water_logs (user_id, watered_on);
create index photos_workbench_taken_idx on public.photos (workbench_id, taken_on);
create index photos_taken_idx           on public.photos (user_id, taken_on);
