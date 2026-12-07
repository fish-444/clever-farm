-- "파일에서 되살리기" (decision D73): import_my_data() adds the rows of a "내 데이터 내려받기" file to the caller's
-- own account, in one transaction (all or nothing).
-- * Never overwrites: a row whose id (or, for watering, plant + day) is already there is skipped.
-- * Every row is written as the caller's (user_id forced), and photo paths move into the caller's Storage folder.
--   The composite foreign keys (x_id, user_id) then refuse any row that points at someone else's greenhouse,
--   plant, scan or photo.
-- * If an id in the file belongs to another account (it exists but the caller cannot see it), the whole import
--   is refused ('foreign_rows'): nothing is half-restored.
-- * A restored plant whose place another active plant has taken comes back without a place (as restore_plant).
-- SECURITY INVOKER: Row Level Security applies to every read and write; no new table, column or policy.

create or replace function public.import_my_data(p_tables jsonb)
returns jsonb
language plpgsql
security invoker
set search_path = ''
as $$
declare
  me       uuid := (select auth.uid());
  -- parents before children (foreign keys)
  tables   text[] := array['workbenches', 'scans', 'plants', 'photos', 'water_logs', 'care_logs', 'day_comments',
                           'observations', 'corrections'];
  t        text;
  rows_in  jsonb;
  rows_me  jsonb;
  added    integer;
  foreign_n integer;
  cleared  integer := 0;
  result   jsonb := '{}'::jsonb;
begin
  if me is null then
    raise exception 'not signed in' using errcode = '28000';
  end if;
  if p_tables is null or jsonb_typeof(p_tables) <> 'object' then
    raise exception 'p_tables must be an object of table name -> rows' using errcode = '22023';
  end if;

  foreach t in array tables loop
    rows_in := coalesce(p_tables -> t, '[]'::jsonb);
    if jsonb_typeof(rows_in) <> 'array' then
      raise exception '% must be an array', t using errcode = '22023';
    end if;
    if exists (select 1 from jsonb_array_elements(rows_in) r where jsonb_typeof(r) <> 'object' or (r ->> 'id') is null) then
      raise exception 'every % row needs an id', t using errcode = '22023';
    end if;

    select coalesce(jsonb_agg(
             r || jsonb_build_object('user_id', me)
               || case when t = 'photos' and r ? 'storage_path'
                       then jsonb_build_object('storage_path', regexp_replace(r ->> 'storage_path', '^[^/]*', me::text))
                       else '{}'::jsonb end), '[]'::jsonb)
      into rows_me
      from jsonb_array_elements(rows_in) r;

    execute format(
      'insert into public.%I select (jsonb_populate_record(null::public.%I, r)).* from jsonb_array_elements($1) r on conflict do nothing',
      t, t) using rows_me;
    get diagnostics added = row_count;

    -- Every row of the file is now the caller's, or was already there in the caller's own data.
    execute format(
      'select count(*) from jsonb_array_elements($1) r
        where not exists (select 1 from public.%I x where x.id = (r ->> ''id'')::uuid) %s',
      t,
      case t
        when 'water_logs' then 'and not exists (select 1 from public.water_logs x where x.plant_id = (r ->> ''plant_id'')::uuid and x.watered_on = (r ->> ''watered_on'')::date)'
        when 'photos'     then 'and not exists (select 1 from public.photos x where x.storage_path = r ->> ''storage_path'')'
        else '' end)
      using rows_me into foreign_n;
    if foreign_n > 0 then
      raise exception 'foreign_rows' using errcode = '42501', detail = t;
    end if;

    if t = 'plants' then
      with mine as (select (r ->> 'id')::uuid id from jsonb_array_elements(rows_me) r)
      update public.plants p set place_row = null, place_slot = null
       where p.id in (select id from mine) and p.place_row is not null and p.deleted_at is null and p.status = 'active'
         and exists (select 1 from public.plants o
                      where o.workbench_id = p.workbench_id and o.id not in (select id from mine)
                        and o.deleted_at is null and o.status = 'active'
                        and o.place_row = p.place_row and o.place_slot = p.place_slot);
      get diagnostics cleared = row_count;
    end if;

    result := result || jsonb_build_object(t, jsonb_build_object('added', added, 'skipped', jsonb_array_length(rows_in) - added));
  end loop;

  -- A screen holding the old state of these greenhouses reloads before it saves (as save_shelf_state).
  update public.workbenches set scan_version = scan_version + 1
   where id in (select (r ->> 'id')::uuid from jsonb_array_elements(coalesce(p_tables -> 'workbenches', '[]'::jsonb)) r);

  return result || jsonb_build_object('place_cleared', cleared);
end;
$$;

revoke all on function public.import_my_data(jsonb) from public, anon;
grant execute on function public.import_my_data(jsonb) to authenticated;
