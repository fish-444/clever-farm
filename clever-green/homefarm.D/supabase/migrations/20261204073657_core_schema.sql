-- CLEVER-GREEN core schema (plan: docs/40_clever_green_gap_plan.md section 3).
-- Every table carries user_id (= auth.users.id) so each RLS policy is the same one line.
-- Internal name "workbench" = the screen word "온실" (decision D40).
-- Dates (on_date, watered_on) are the user's local calendar date sent by the client, never derived from server time.

create or replace function public.set_updated_at()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
  new.updated_at = now();
  return new;
end;
$$;

-- ---------------------------------------------------------------- profiles
create table public.profiles (
  user_id    uuid primary key references auth.users (id) on delete cascade,
  nickname   text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- A profile row is created when a user signs up (Kakao nickname if the provider sent one).
create or replace function public.handle_new_user()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  insert into public.profiles (user_id, nickname)
  values (
    new.id,
    coalesce(
      new.raw_user_meta_data ->> 'nickname',
      new.raw_user_meta_data ->> 'name',
      new.raw_user_meta_data ->> 'preferred_username',
      new.raw_user_meta_data ->> 'full_name'
    )
  )
  on conflict (user_id) do nothing;
  return new;
end;
$$;

revoke all on function public.handle_new_user() from public, anon, authenticated;

create trigger on_auth_user_created
  after insert on auth.users
  for each row execute function public.handle_new_user();

-- ---------------------------------------------------------------- workbenches (온실)
create table public.workbenches (
  id         uuid primary key default gen_random_uuid(),
  user_id    uuid not null default auth.uid() references auth.users (id) on delete cascade,
  name       text not null check (char_length(name) between 1 and 60),
  width_cm   numeric check (width_cm > 0),
  depth_cm   numeric check (depth_cm > 0),
  light_type text not null check (light_type in ('창가', '인공광', '둘 다')),
  memo       text,
  pots       jsonb not null default '[]'::jsonb,   -- pot positions [{i,u,v,slot}]
  env        jsonb not null default '{}'::jsonb,   -- lights
  calib      jsonb not null default '{}'::jsonb,   -- shelf corner calibration
  leaf_fixes jsonb not null default '[]'::jsonb,   -- remembered manual leaf moves
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (id, user_id)
);

-- ---------------------------------------------------------------- plants
-- No ON DELETE action on the workbench reference: a workbench that still has plants cannot be deleted (D25).
create table public.plants (
  id           uuid primary key default gen_random_uuid(),
  user_id      uuid not null default auth.uid() references auth.users (id) on delete cascade,
  workbench_id uuid not null,
  name         text not null check (char_length(name) between 1 and 60),
  crop         text not null default 'alocasia',
  note         text,
  soil         text not null default '일반' check (soil in ('건조', '일반', '과습')),  -- drying speed (D24), used by the watering schedule
  soil_mix     text,                                                                 -- soil recipe (D24)
  leaf_type    text,
  pos          text,
  x            numeric,
  z            numeric,
  rot          numeric,
  water_interval_days numeric check (water_interval_days > 0),
  latest       jsonb not null default '{}'::jsonb,  -- latest analysis values, copied from observations
  manual       boolean not null default false,
  created_at   timestamptz not null default now(),
  updated_at   timestamptz not null default now(),
  unique (id, user_id),
  foreign key (workbench_id, user_id) references public.workbenches (id, user_id)
);

create table public.water_logs (
  id         uuid primary key default gen_random_uuid(),
  user_id    uuid not null default auth.uid() references auth.users (id) on delete cascade,
  plant_id   uuid not null,
  watered_on date not null,
  created_at timestamptz not null default now(),
  unique (plant_id, watered_on),
  foreign key (plant_id, user_id) references public.plants (id, user_id) on delete cascade
);

-- ---------------------------------------------------------------- scans, photos, leaves
create table public.scans (
  id           uuid primary key default gen_random_uuid(),
  user_id      uuid not null default auth.uid() references auth.users (id) on delete cascade,
  workbench_id uuid not null,
  at           timestamptz not null default now(),
  kind         text not null default 'scan',
  result       jsonb not null default '{}'::jsonb,
  unique (id, user_id),
  foreign key (workbench_id, user_id) references public.workbenches (id, user_id) on delete cascade
);

-- The file lives in Storage bucket "photos" at storage_path. Deleting a plant or scan keeps the photo row
-- (plant_id / scan_id become NULL) so the file is never orphaned silently; the app deletes file and row together.
create table public.photos (
  id           uuid primary key default gen_random_uuid(),
  user_id      uuid not null default auth.uid() references auth.users (id) on delete cascade,
  workbench_id uuid,
  plant_id     uuid,
  scan_id      uuid,
  kind         text not null default 'plant' check (kind in ('plant', 'root', 'scan', 'overlay', 'thumb')),
  storage_path text not null unique,
  taken_on     date,
  width        integer check (width > 0),
  height       integer check (height > 0),
  sha256       text,
  analysis_status text not null default 'none' check (analysis_status in ('none', 'pending', 'done', 'failed')),
  created_at   timestamptz not null default now(),
  unique (id, user_id),
  foreign key (workbench_id, user_id) references public.workbenches (id, user_id) on delete set null (workbench_id),
  foreign key (plant_id, user_id)     references public.plants (id, user_id)      on delete set null (plant_id),
  foreign key (scan_id, user_id)      references public.scans (id, user_id)       on delete set null (scan_id)
);

create table public.leaves (
  id         uuid primary key default gen_random_uuid(),
  user_id    uuid not null default auth.uid() references auth.users (id) on delete cascade,
  plant_id   uuid not null,
  scan_id    uuid,
  data       jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  foreign key (plant_id, user_id) references public.plants (id, user_id) on delete cascade,
  foreign key (scan_id, user_id)  references public.scans (id, user_id)  on delete set null (scan_id)
);

-- ---------------------------------------------------------------- observations (analysis results, time series)
-- Append-only (D10): there is no UPDATE or DELETE policy. Rows go away only with their plant.
create table public.observations (
  id            uuid primary key default gen_random_uuid(),
  user_id       uuid not null default auth.uid() references auth.users (id) on delete cascade,
  plant_id      uuid not null,
  on_date       date not null,
  src           text not null check (src in ('add', 'scan', 'rescan', 'analyze', 'manual')),
  engine        text,
  model_name    text,
  model_version text,
  measured      jsonb not null default '{}'::jsonb,
  photo_id      uuid,
  created_at    timestamptz not null default now(),
  foreign key (plant_id, user_id) references public.plants (id, user_id) on delete cascade,
  foreign key (photo_id, user_id) references public.photos (id, user_id) on delete set null (photo_id)
);

-- ---------------------------------------------------------------- hand-written records
create table public.day_comments (
  id           uuid primary key default gen_random_uuid(),
  user_id      uuid not null default auth.uid() references auth.users (id) on delete cascade,
  workbench_id uuid not null,
  plant_id     uuid,                       -- NULL = the whole workbench
  on_date      date not null,
  text         text not null check (char_length(text) between 1 and 2000),
  created_at   timestamptz not null default now(),
  updated_at   timestamptz not null default now(),
  foreign key (workbench_id, user_id) references public.workbenches (id, user_id) on delete cascade,
  foreign key (plant_id, user_id)     references public.plants (id, user_id)      on delete cascade
);

create table public.care_logs (
  id           uuid primary key default gen_random_uuid(),
  user_id      uuid not null default auth.uid() references auth.users (id) on delete cascade,
  workbench_id uuid not null,
  plant_id     uuid,
  on_date      date not null,
  type         text not null check (type in ('비료', '화분갈이', '지지대', '가지치기', '기타')),
  text         text,
  amount       numeric,
  unit         text,
  created_at   timestamptz not null default now(),
  foreign key (workbench_id, user_id) references public.workbenches (id, user_id) on delete cascade,
  foreign key (plant_id, user_id)     references public.plants (id, user_id)      on delete cascade
);

create table public.analysis_inputs (
  id                 uuid primary key default gen_random_uuid(),
  user_id            uuid not null default auth.uid() references auth.users (id) on delete cascade,
  plant_id           uuid not null,
  on_date            date not null,
  soil_mix           text,
  temp_c             numeric,
  rh_pct             numeric check (rh_pct between 0 and 100),
  last_fertilised_on date,
  fertiliser         text,
  other              text,
  photo_id           uuid,
  created_at         timestamptz not null default now(),
  foreign key (plant_id, user_id) references public.plants (id, user_id) on delete cascade,
  foreign key (photo_id, user_id) references public.photos (id, user_id) on delete set null (photo_id)
);

create table public.stock_items (
  id         uuid primary key default gen_random_uuid(),
  user_id    uuid not null default auth.uid() references auth.users (id) on delete cascade,
  name       text not null check (char_length(name) between 1 and 60),
  amount     numeric,
  unit       text,
  memo       text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- Manual corrections never overwrite a measurement (D10): the original stays, the corrected value is stored here.
create table public.corrections (
  id              uuid primary key default gen_random_uuid(),
  user_id         uuid not null default auth.uid() references auth.users (id) on delete cascade,
  target          text not null,
  target_key      text not null,
  field           text not null,
  original_value  jsonb,
  corrected_value jsonb,
  note            text,
  corrected_at    timestamptz not null default now()
);

-- ---------------------------------------------------------------- indexes
create index workbenches_user_idx     on public.workbenches (user_id);
create index plants_user_idx          on public.plants (user_id);
create index plants_workbench_idx     on public.plants (workbench_id);
create index water_logs_user_idx      on public.water_logs (user_id);
create index scans_user_idx           on public.scans (user_id);
create index scans_workbench_idx      on public.scans (workbench_id);
create index photos_user_idx          on public.photos (user_id);
create index photos_plant_idx         on public.photos (plant_id);
create index photos_scan_idx          on public.photos (scan_id);
create index photos_workbench_idx     on public.photos (workbench_id);
create index leaves_user_idx          on public.leaves (user_id);
create index leaves_plant_idx         on public.leaves (plant_id);
create index leaves_scan_idx          on public.leaves (scan_id);
create index observations_user_idx    on public.observations (user_id);
create index observations_plant_idx   on public.observations (plant_id, on_date);
create index observations_photo_idx   on public.observations (photo_id);
create index day_comments_user_idx    on public.day_comments (user_id);
create index day_comments_wb_idx      on public.day_comments (workbench_id, on_date);
create index day_comments_plant_idx   on public.day_comments (plant_id);
create index care_logs_user_idx       on public.care_logs (user_id);
create index care_logs_wb_idx         on public.care_logs (workbench_id, on_date);
create index care_logs_plant_idx      on public.care_logs (plant_id);
create index analysis_inputs_user_idx on public.analysis_inputs (user_id);
create index analysis_inputs_plant_idx on public.analysis_inputs (plant_id, on_date);
create index analysis_inputs_photo_idx on public.analysis_inputs (photo_id);
create index stock_items_user_idx     on public.stock_items (user_id);
create index corrections_user_idx     on public.corrections (user_id);

-- ---------------------------------------------------------------- updated_at triggers
create trigger profiles_updated     before update on public.profiles     for each row execute function public.set_updated_at();
create trigger workbenches_updated  before update on public.workbenches  for each row execute function public.set_updated_at();
create trigger plants_updated       before update on public.plants       for each row execute function public.set_updated_at();
create trigger leaves_updated       before update on public.leaves       for each row execute function public.set_updated_at();
create trigger day_comments_updated before update on public.day_comments for each row execute function public.set_updated_at();
create trigger stock_items_updated  before update on public.stock_items  for each row execute function public.set_updated_at();

-- ---------------------------------------------------------------- privileges and RLS
-- Signed-out visitors (anon) get nothing. Signed-in users get table privileges, then RLS narrows them to their own rows.
do $$
declare
  t text;
begin
  foreach t in array array[
    'profiles', 'workbenches', 'plants', 'water_logs', 'scans', 'photos', 'leaves', 'observations',
    'day_comments', 'care_logs', 'analysis_inputs', 'stock_items', 'corrections'
  ] loop
    execute format('alter table public.%I enable row level security', t);
    execute format('revoke all on public.%I from anon', t);
    execute format('revoke all on public.%I from authenticated', t);
  end loop;

  -- Full access to own rows.
  foreach t in array array[
    'workbenches', 'plants', 'water_logs', 'scans', 'photos', 'leaves',
    'day_comments', 'care_logs', 'analysis_inputs', 'stock_items'
  ] loop
    execute format('grant select, insert, update, delete on public.%I to authenticated', t);
    execute format(
      'create policy own_rows on public.%I for all to authenticated '
      'using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()))', t);
  end loop;

  -- Append-only tables: read and add own rows, never change or remove.
  foreach t in array array['observations', 'corrections'] loop
    execute format('grant select, insert on public.%I to authenticated', t);
    execute format(
      'create policy own_rows_select on public.%I for select to authenticated using (user_id = (select auth.uid()))', t);
    execute format(
      'create policy own_rows_insert on public.%I for insert to authenticated with check (user_id = (select auth.uid()))', t);
  end loop;
end;
$$;

-- profiles: read and edit own row. Rows are created by the sign-up trigger and removed with the account.
grant select, update (nickname) on public.profiles to authenticated;
create policy own_profile_select on public.profiles for select to authenticated using (user_id = (select auth.uid()));
create policy own_profile_update on public.profiles for update to authenticated
  using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));
