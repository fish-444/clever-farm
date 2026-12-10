-- Places flow (2026-12-09 prompt "places scan where move 3D autolayout"). A place is a workbench (D102).
-- * workbenches.kind already exists (20261209092140_place_kind.sql). Dev has no light_type = '창가' row, so no
--   kind mapping is needed there; other databases: see the commented update below, run only after the owner's yes.
-- * workbenches.photos_per_scan: how many photos the owner took of this place last time (recommendation only).
-- * plants.placed_at: when the plant last moved to its place (proposed field). 3D order = coalesce(placed_at, created_at).
-- * move_plants(): move active plants of the signed-in user to another of their places, in one transaction.
-- * save_shelf_state is NOT changed: it writes place_row / place_slot as the web sends them; the new flow sends null
--   for new plants and the loaded values for old ones, so nothing is rewritten. place_row, place_slot, grid_rows,
--   grid_slots, pos, x, z stay (deprecated, not dropped).

alter table public.workbenches
  add column photos_per_scan integer check (photos_per_scan is null or photos_per_scan >= 1);

alter table public.plants
  add column placed_at timestamptz;

-- (applied 2026-12-09 after the owner's yes; no 창가 rows on dev)
-- update public.workbenches set kind = 'window' where light_type = '창가';  -- only after the owner's yes

create or replace function public.move_plants(p_plant_ids uuid[], p_to_workbench uuid)
returns jsonb
language plpgsql
security invoker
set search_path = ''
as $$
declare
  me     uuid := (select auth.uid());
  wanted integer;
  moved  integer;
  src    uuid[];
begin
  if me is null then
    raise exception 'not signed in' using errcode = '28000';
  end if;
  select count(distinct x) into wanted from unnest(coalesce(p_plant_ids, '{}'::uuid[])) x;
  if wanted = 0 then
    raise exception 'no plants to move' using errcode = '22023';
  end if;
  if not exists (select 1 from public.workbenches
                  where id = p_to_workbench and user_id = me and archived_at is null) then
    raise exception 'place not found' using errcode = '22023';
  end if;
  if (select count(*) from public.plants
       where id = any (p_plant_ids) and user_id = me and status = 'active' and deleted_at is null) <> wanted then
    raise exception 'only your active plants can be moved' using errcode = '22023';
  end if;

  select array_agg(distinct workbench_id) into src
    from public.plants where id = any (p_plant_ids) and workbench_id <> p_to_workbench;
  update public.plants
     set workbench_id = p_to_workbench, place_row = null, place_slot = null, placed_at = now()
   where id = any (p_plant_ids) and workbench_id <> p_to_workbench;
  get diagnostics moved = row_count;
  if moved > 0 then
    update public.workbenches set scan_version = scan_version + 1
     where id = any (src || p_to_workbench);
  end if;
  return jsonb_build_object('moved', moved, 'from', coalesce(to_jsonb(src), '[]'::jsonb));
end;
$$;

revoke all on function public.move_plants(uuid[], uuid) from public, anon;
grant execute on function public.move_plants(uuid[], uuid) to authenticated;
