-- Shelf scan ("식물장 스캔") state for the real backend (docs/50_shelf_scan_backend_proposal.md, decision D64).
-- No new tables: columns on workbenches / plants / scans / corrections, plus one function that saves a whole
-- change in a single transaction. The rules themselves run in the app (web/lib/scan/logic.ts).

-- ---------------------------------------------------------------- workbenches: place grid and change counter
alter table public.workbenches
  add column grid_rows    integer check (grid_rows between 1 and 20),
  add column grid_slots   integer check (grid_slots between 1 and 20),
  add column scan_version integer not null default 0;   -- +1 on every saved change; guards against stale writes

-- ---------------------------------------------------------------- plants: place, archive, cultivar, origin
-- place_row / place_slot are the "줄-칸" place of the shelf-scan screens. pos / x / z (old app grid) are untouched (N1 open).
alter table public.plants
  add column place_row       integer check (place_row >= 1),
  add column place_slot      integer check (place_slot >= 1),
  add column status          text not null default 'active' check (status in ('active', 'archived')),
  add column archived_at     timestamptz,
  add column archived_reason text,
  add column cultivar_name   text,
  add column registered_by   text not null default 'owner' check (registered_by in ('auto', 'owner')),
  add column created_by_scan uuid,
  add foreign key (created_by_scan, user_id) references public.scans (id, user_id) on delete set null (created_by_scan);

-- A plant whose crop is not known yet is stored as NULL ("종류 확인 필요"), not silently as alocasia.
alter table public.plants alter column crop drop not null;
alter table public.plants alter column crop drop default;

create index plants_created_by_scan_idx on public.plants (created_by_scan);

-- ---------------------------------------------------------------- scans: per-item state, missing plants, undo
-- result      = the analysis answer exactly as received (never changed afterwards)
-- items_state = what the app made of each item (mark, linked plant, place) and what the owner changed
-- missing     = plants not seen in this photo and the owner's choice for each
-- snapshot    = this workbench's plants just before the scan, for "이번 스캔 되돌리기"
alter table public.scans
  add column items_state jsonb not null default '[]'::jsonb,
  add column missing     jsonb not null default '[]'::jsonb,
  add column snapshot    jsonb,
  add column undone_at   timestamptz;

-- ---------------------------------------------------------------- corrections: owner-action record
-- One row per changed field. scan_id / item_id / plant_id are plain values without foreign keys on purpose:
-- the record must outlive the plant or scan it describes (it goes away only with the account).
alter table public.corrections
  add column scan_id  uuid,
  add column item_id  text,
  add column plant_id uuid;

create index corrections_scan_idx  on public.corrections (scan_id);
create index corrections_plant_idx on public.corrections (plant_id);

-- ---------------------------------------------------------------- save_shelf_state
-- Saves one change (a scan being applied, an owner action, an undo ...) atomically.
--   p_versions        {"<workbench id>": <scan_version the client read>, ...} for every workbench touched
--   p_scans           [{id, workbench_id, at, kind, result, items_state, missing, snapshot, undone_at}]
--   p_plants          [{id, workbench_id, name, crop, cultivar_name, place_row, place_slot, status,
--                       archived_at, archived_reason, registered_by, created_by_scan}]
--   p_deleted_plants  plants to remove: only plants that a scan created (a registration taken back or undone)
--   p_actions         [{at, scan_id, item_id, plant_id, field, old, new}]
-- Returns {"<workbench id>": <new scan_version>, ...}.
-- Raises SQLSTATE 40001 ("stale_state") when a workbench changed since the client read it, or is not the caller's.
-- SECURITY INVOKER: every statement runs with the caller's rights, so Row Level Security applies as usual.
create or replace function public.save_shelf_state(
  p_versions       jsonb,
  p_scans          jsonb default '[]'::jsonb,
  p_plants         jsonb default '[]'::jsonb,
  p_deleted_plants uuid[] default '{}'::uuid[],
  p_actions        jsonb default '[]'::jsonb
)
returns jsonb
language plpgsql
security invoker
set search_path = ''
as $$
declare
  k            text;
  v            integer;
  new_version  integer;
  removed      integer;
  result       jsonb := '{}'::jsonb;
begin
  if (select auth.uid()) is null then
    raise exception 'not signed in' using errcode = '28000';
  end if;
  if p_versions is null or jsonb_typeof(p_versions) <> 'object' or p_versions = '{}'::jsonb then
    raise exception 'p_versions must name at least one workbench' using errcode = '22023';
  end if;

  for k, v in select key, value::integer from jsonb_each_text(p_versions) loop
    update public.workbenches
       set scan_version = scan_version + 1
     where id = k::uuid and scan_version = v
    returning scan_version into new_version;
    if not found then
      raise exception 'stale_state' using errcode = '40001';
    end if;
    result := result || jsonb_build_object(k, new_version);
  end loop;

  -- Every scan and plant written must sit in a workbench whose version was just checked.
  if exists (select 1 from jsonb_array_elements(p_scans) s where not p_versions ? (s ->> 'workbench_id'))
     or exists (select 1 from jsonb_array_elements(p_plants) p where not p_versions ? (p ->> 'workbench_id')) then
    raise exception 'workbench version missing for a scan or plant' using errcode = '22023';
  end if;

  insert into public.scans (id, workbench_id, at, kind, result, items_state, missing, snapshot, undone_at)
  select (s ->> 'id')::uuid, (s ->> 'workbench_id')::uuid, (s ->> 'at')::timestamptz, coalesce(s ->> 'kind', 'shelf'),
         coalesce(s -> 'result', '{}'::jsonb), coalesce(s -> 'items_state', '[]'::jsonb),
         coalesce(s -> 'missing', '[]'::jsonb), s -> 'snapshot', (s ->> 'undone_at')::timestamptz
    from jsonb_array_elements(p_scans) s
  on conflict (id) do update
     set items_state = excluded.items_state,
         missing     = excluded.missing,
         undone_at   = excluded.undone_at;   -- result and snapshot never change after the first save

  insert into public.plants (id, workbench_id, name, crop, cultivar_name, place_row, place_slot, status,
                             archived_at, archived_reason, registered_by, created_by_scan)
  select (p ->> 'id')::uuid, (p ->> 'workbench_id')::uuid, p ->> 'name', p ->> 'crop', p ->> 'cultivar_name',
         (p ->> 'place_row')::integer, (p ->> 'place_slot')::integer, coalesce(p ->> 'status', 'active'),
         (p ->> 'archived_at')::timestamptz, p ->> 'archived_reason', coalesce(p ->> 'registered_by', 'owner'),
         (p ->> 'created_by_scan')::uuid
    from jsonb_array_elements(p_plants) p
  on conflict (id) do update
     set workbench_id    = excluded.workbench_id,
         name            = excluded.name,
         crop            = excluded.crop,
         cultivar_name   = excluded.cultivar_name,
         place_row       = excluded.place_row,
         place_slot      = excluded.place_slot,
         status          = excluded.status,
         archived_at     = excluded.archived_at,
         archived_reason = excluded.archived_reason,
         registered_by   = excluded.registered_by,
         created_by_scan = excluded.created_by_scan;

  -- Plants are never deleted, except a registration that a scan made and that is taken back (D58).
  if cardinality(p_deleted_plants) > 0 then
    delete from public.plants where id = any (p_deleted_plants) and created_by_scan is not null;
    get diagnostics removed = row_count;
    if removed <> cardinality(p_deleted_plants) then
      raise exception 'only plants created by a scan can be removed' using errcode = '22023';
    end if;
  end if;

  insert into public.corrections (target, target_key, field, original_value, corrected_value, corrected_at,
                                  scan_id, item_id, plant_id)
  select case when a ->> 'item_id' is not null then 'scan_item'
              when a ->> 'plant_id' is not null then 'plant'
              else 'scan' end,
         coalesce(a ->> 'item_id', a ->> 'plant_id', a ->> 'scan_id', ''),
         a ->> 'field', a -> 'old', a -> 'new', coalesce((a ->> 'at')::timestamptz, now()),
         (a ->> 'scan_id')::uuid, a ->> 'item_id', (a ->> 'plant_id')::uuid
    from jsonb_array_elements(p_actions) a;

  return result;
end;
$$;

revoke all on function public.save_shelf_state(jsonb, jsonb, jsonb, uuid[], jsonb) from public, anon;
grant execute on function public.save_shelf_state(jsonb, jsonb, jsonb, uuid[], jsonb) to authenticated;
