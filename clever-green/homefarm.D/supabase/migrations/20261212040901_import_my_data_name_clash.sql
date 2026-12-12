-- import_my_data() (D73), D129 survey fixes. Otherwise unchanged from 20261206054131_import_my_data_column_defaults.sql.
-- 1. A place in the file with the same name as another active place of the caller (workbenches_name_per_user)
--    stops the restore with place_name_taken (23505, detail = that name). Before, the insert skipped it silently
--    and the check below then refused the whole file as another account's data.
-- 2. scans.result.photo (the photo path the scan screens use) gets the caller's folder, as photos.storage_path does,
--    so the scan photos show after a restore into another account.
-- No table, policy or grant changes.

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
  cols     text;
  cleared  integer := 0;
  taken    text;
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
                       else '{}'::jsonb end
               -- the scan's own copy of its photo path (what the scan screens show) moves with the photo
               || case when t = 'scans' and jsonb_typeof(r #> '{result,photo}') = 'string'
                            and (r #>> '{result,photo}') ~* '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/'
                       then jsonb_build_object('result', jsonb_set(r -> 'result', '{photo}',
                              to_jsonb(regexp_replace(r #>> '{result,photo}', '^[^/]*', me::text))))
                       else '{}'::jsonb end), '[]'::jsonb)
      into rows_me
      from jsonb_array_elements(rows_in) r;

    -- D129: a place in the file whose name an other place of mine already uses (workbenches_name_per_user)
    -- stops the whole restore and says which name, instead of being skipped and then read as foreign_rows.
    if t = 'workbenches' then
      select r ->> 'name' into taken
        from jsonb_array_elements(rows_me) r
       where (r ->> 'archived_at') is null
         and exists (select 1 from public.workbenches w
                      where w.user_id = me and w.archived_at is null and w.id <> (r ->> 'id')::uuid
                        and lower(regexp_replace(w.name, '\s', '', 'g')) = lower(regexp_replace(r ->> 'name', '\s', '', 'g')))
       limit 1;
      if taken is not null then
        raise exception 'place_name_taken' using errcode = '23505', detail = taken;
      end if;
    end if;

    -- Only the columns the file has: a column it lacks keeps its default (an older file, a newer column).
    select string_agg(quote_ident(a.attname), ', ' order by a.attnum) into cols
      from pg_catalog.pg_attribute a
     where a.attrelid = format('public.%I', t)::pg_catalog.regclass and a.attnum > 0 and not a.attisdropped
       and exists (select 1 from jsonb_array_elements(rows_me) r where r ? a.attname::text);
    added := 0;
    if cols is not null then
      execute format('insert into public.%I (%s) select %s from jsonb_populate_recordset(null::public.%I, $1) on conflict do nothing',
                     t, cols, cols, t) using rows_me;
      get diagnostics added = row_count;
    end if;

    -- Every row of the file is now the caller's, or was already there in the caller's own data.
    execute format(
      'select count(*) from jsonb_array_elements($1) r
        where not exists (select 1 from public.%I tb where tb.id = (r ->> ''id'')::uuid) %s',
      t,
      case t
        when 'water_logs' then 'and not exists (select 1 from public.water_logs tb where tb.plant_id = (r ->> ''plant_id'')::uuid and tb.watered_on = (r ->> ''watered_on'')::date)'
        when 'photos'     then 'and not exists (select 1 from public.photos tb where tb.storage_path = r ->> ''storage_path'')'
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
