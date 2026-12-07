-- Recoverable delete ("휴지통") and the latest watering per plant (decision D70).
-- * deleted_at on the tables the owner deletes from: a delete hides the row; restore clears the mark. Nothing removes
--   a marked row automatically (how long the trash keeps things is the owner's decision, still open).
-- * save_shelf_state: a scan-created plant that is taken back ("식물 아님", scan undo) goes to the trash with the
--   owner's records of it, instead of being deleted with them (they cascaded before).
-- * restore_plant(): brings such a plant back with those records.
-- * latest_waterings(): one date per plant, however old, for the watering due date (D67 read only 31 days).
-- Row Level Security is unchanged: the existing own-rows policies cover the new column; both functions are
-- SECURITY INVOKER, so a user reaches only their own rows.

alter table public.plants       add column deleted_at timestamptz;
alter table public.water_logs   add column deleted_at timestamptz;
alter table public.care_logs    add column deleted_at timestamptz;
alter table public.day_comments add column deleted_at timestamptz;
alter table public.photos       add column deleted_at timestamptz;

create index plants_trash_idx       on public.plants (user_id, deleted_at)       where deleted_at is not null;
create index water_logs_trash_idx   on public.water_logs (user_id, deleted_at)   where deleted_at is not null;
create index care_logs_trash_idx    on public.care_logs (user_id, deleted_at)    where deleted_at is not null;
create index day_comments_trash_idx on public.day_comments (user_id, deleted_at) where deleted_at is not null;
create index photos_trash_idx       on public.photos (user_id, deleted_at)       where deleted_at is not null;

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

  -- Plants are never deleted, except a registration that a scan made and that is taken back (D58). Since D70 that
  -- plant goes to the trash (deleted_at) instead of away, and the owner's records of it go with it, marked with the
  -- same moment so restore_plant() brings back exactly those.
  if cardinality(p_deleted_plants) > 0 then
    update public.plants set deleted_at = now()
     where id = any (p_deleted_plants) and created_by_scan is not null and deleted_at is null;
    get diagnostics removed = row_count;
    if removed <> cardinality(p_deleted_plants) then
      raise exception 'only plants created by a scan can be removed' using errcode = '22023';
    end if;
    update public.water_logs   set deleted_at = now() where plant_id = any (p_deleted_plants) and deleted_at is null;
    update public.care_logs    set deleted_at = now() where plant_id = any (p_deleted_plants) and deleted_at is null;
    update public.day_comments set deleted_at = now() where plant_id = any (p_deleted_plants) and deleted_at is null;
    update public.photos       set deleted_at = now() where plant_id = any (p_deleted_plants) and deleted_at is null;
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


-- ---------------------------------------------------------------- restore_plant
-- Brings a plant out of the trash with the records that went there with it. If another active plant took its place
-- meanwhile, the restored plant comes back without a place ("아직 안 정함") instead of pushing that plant away.
-- Bumps the workbench's scan_version so a screen holding the old state reloads before saving.
create or replace function public.restore_plant(p_plant uuid)
returns jsonb
language plpgsql
security invoker
set search_path = ''
as $$
declare
  p     public.plants;
  taken boolean;
begin
  select * into p from public.plants where id = p_plant and deleted_at is not null for update;
  if not found then
    raise exception 'not_in_trash' using errcode = 'P0002';
  end if;
  update public.workbenches set scan_version = scan_version + 1 where id = p.workbench_id;
  taken := p.place_row is not null and exists (
    select 1 from public.plants o
     where o.workbench_id = p.workbench_id and o.id <> p.id and o.deleted_at is null and o.status = 'active'
       and o.place_row = p.place_row and o.place_slot = p.place_slot);
  update public.plants
     set deleted_at = null,
         place_row  = case when taken then null else place_row end,
         place_slot = case when taken then null else place_slot end
   where id = p.id;
  update public.water_logs   set deleted_at = null where plant_id = p.id and deleted_at = p.deleted_at;
  update public.care_logs    set deleted_at = null where plant_id = p.id and deleted_at = p.deleted_at;
  update public.day_comments set deleted_at = null where plant_id = p.id and deleted_at = p.deleted_at;
  update public.photos       set deleted_at = null where plant_id = p.id and deleted_at = p.deleted_at;
  return jsonb_build_object('place_cleared', taken);
end;
$$;

revoke all on function public.restore_plant(uuid) from public, anon;
grant execute on function public.restore_plant(uuid) to authenticated;

-- ---------------------------------------------------------------- latest_waterings
create or replace function public.latest_waterings()
returns table (plant_id uuid, last_on date)
language sql
stable
security invoker
set search_path = ''
as $$
  select w.plant_id, max(w.watered_on) from public.water_logs w where w.deleted_at is null group by w.plant_id;
$$;

revoke all on function public.latest_waterings() from public, anon;
grant execute on function public.latest_waterings() to authenticated;
