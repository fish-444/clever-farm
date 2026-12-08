-- Two-step crop registration and 3D shape presets (decision D83, docs/91_crop_shape_phase0.md).
-- * plants gets the owner's crop choice: group (6, step 1), name (free text, step 2), the 3D shape and where each came
--   from, and a status the owner types in. crop_group null = not chosen yet ("종류 확인 필요").
-- * shape_key values are checked by the web against web/lib/scan/crop_shape_map.json, not here, so adding a shape
--   needs no migration (D83 choice 4).
-- * The old crop column stays (D83 choice 2): the web keeps writing a derived value; it goes once nothing reads it.
-- * Existing plants are filled from crop (counts on 2026-12-07: alocasia 6, foliage_other 1, nothing else).
-- * save_shelf_state: unchanged except that it now writes the new columns.

alter table public.plants
  add column crop_group       text check (crop_group in ('foliage', 'leafy_veg', 'fruit_veg', 'succulent', 'flower', 'other')),
  add column crop_name        text check (char_length(crop_name) between 1 and 60),
  add column crop_name_source text check (crop_name_source in ('list', 'free_text')),
  add column shape_key        text check (char_length(shape_key) between 1 and 40),
  add column shape_source     text check (shape_source in ('auto', 'user')),
  add column plant_status     text check (char_length(plant_status) between 1 and 100),
  add column status_source    text check (status_source = 'user'),
  add constraint plants_crop_choice_whole check (
    (crop_group is null and crop_name is null and shape_key is null)
    or (crop_group is not null and shape_key is not null and shape_source is not null
        and (crop_name is null) = (crop_name_source is null))),
  add constraint plants_status_source check ((plant_status is null) = (status_source is null));

update public.plants set crop_group = 'foliage', crop_name = '알로카시아', crop_name_source = 'list',
                         shape_key = 'broad_leaf', shape_source = 'auto' where crop = 'alocasia';
update public.plants set crop_group = 'foliage', shape_key = 'broad_leaf', shape_source = 'auto'
 where crop = 'foliage_other';
update public.plants set crop_group = 'fruit_veg', crop_name = '토마토', crop_name_source = 'list',
                         shape_key = 'bush_fruit', shape_source = 'auto' where crop = 'tomato';
update public.plants set crop_group = 'leafy_veg', crop_name = '상추', crop_name_source = 'list',
                         shape_key = 'rosette', shape_source = 'auto' where crop = 'lettuce';
update public.plants set crop_group = 'succulent', crop_name = '다육이', crop_name_source = 'list',
                         shape_key = 'compact_rosette', shape_source = 'auto' where crop = 'succulent';
update public.plants set crop_group = 'leafy_veg', crop_name = '깻잎', crop_name_source = 'list',
                         shape_key = 'upright_herb', shape_source = 'auto' where crop = 'perilla';
-- anything else (other, null) stays not chosen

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

  insert into public.plants (id, workbench_id, name, crop, crop_group, crop_name, crop_name_source, shape_key,
                             shape_source, plant_status, status_source, cultivar_name, place_row, place_slot, status,
                             archived_at, archived_reason, registered_by, created_by_scan)
  select (p ->> 'id')::uuid, (p ->> 'workbench_id')::uuid, p ->> 'name', p ->> 'crop', p ->> 'crop_group',
         p ->> 'crop_name', p ->> 'crop_name_source', p ->> 'shape_key', p ->> 'shape_source', p ->> 'plant_status',
         p ->> 'status_source', p ->> 'cultivar_name',
         (p ->> 'place_row')::integer, (p ->> 'place_slot')::integer, coalesce(p ->> 'status', 'active'),
         (p ->> 'archived_at')::timestamptz, p ->> 'archived_reason', coalesce(p ->> 'registered_by', 'owner'),
         (p ->> 'created_by_scan')::uuid
    from jsonb_array_elements(p_plants) p
  on conflict (id) do update
     set workbench_id    = excluded.workbench_id,
         name            = excluded.name,
         crop            = excluded.crop,
         crop_group      = excluded.crop_group,
         crop_name       = excluded.crop_name,
         crop_name_source = excluded.crop_name_source,
         shape_key       = excluded.shape_key,
         shape_source    = excluded.shape_source,
         plant_status    = excluded.plant_status,
         status_source   = excluded.status_source,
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
