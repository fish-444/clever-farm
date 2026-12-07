-- Checks for save_shelf_state() and the shelf-scan columns, with two throw-away users A and B.
-- Everything runs inside a block that is always rolled back. Output: one line per check, PASS or FAIL.
do $$
declare
  a  uuid := gen_random_uuid();
  b  uuid := gen_random_uuid();
  wa uuid; wa2 uuid; wb uuid;
  sc uuid := gen_random_uuid();
  p1 uuid := gen_random_uuid();
  p2 uuid := gen_random_uuid();
  hand uuid;
  n  integer;
  r  jsonb;
  res text := '';
  claims_a text;
  claims_b text;
begin
  claims_a := json_build_object('sub', a, 'role', 'authenticated')::text;
  claims_b := json_build_object('sub', b, 'role', 'authenticated')::text;
  begin
    insert into auth.users (id, instance_id, aud, role, created_at, updated_at)
    values (a, '00000000-0000-0000-0000-000000000000', 'authenticated', 'authenticated', now(), now()),
           (b, '00000000-0000-0000-0000-000000000000', 'authenticated', 'authenticated', now(), now());

    perform set_config('request.jwt.claims', claims_a, true);
    set local role authenticated;
    insert into public.workbenches (name, light_type, grid_rows, grid_slots) values ('A bench', '인공광', 3, 5) returning id into wa;
    insert into public.workbenches (name, light_type, grid_rows, grid_slots) values ('A bench 2', '창가', 2, 4) returning id into wa2;
    insert into public.plants (workbench_id, name, crop) values (wa, 'hand-made plant', 'alocasia') returning id into hand;

    -- T01: one call saves a scan, two plants (one with unknown crop) and an action, and bumps the version.
    r := public.save_shelf_state(
      jsonb_build_object(wa::text, 0),
      jsonb_build_array(jsonb_build_object('id', sc, 'workbench_id', wa, 'at', now(), 'result', '{"scan_id":"c-1"}'::jsonb,
                                           'items_state', '[{"item_id":"i1"}]'::jsonb, 'missing', '[]'::jsonb,
                                           'snapshot', '[]'::jsonb)),
      jsonb_build_array(
        jsonb_build_object('id', p1, 'workbench_id', wa, 'name', '알로카시아 1', 'crop', 'alocasia', 'place_row', 1, 'place_slot', 2,
                           'registered_by', 'auto', 'created_by_scan', sc),
        jsonb_build_object('id', p2, 'workbench_id', wa, 'name', '식물 1', 'crop', null, 'place_row', 1, 'place_slot', 3,
                           'registered_by', 'auto', 'created_by_scan', sc)),
      '{}'::uuid[],
      jsonb_build_array(jsonb_build_object('at', now(), 'scan_id', sc, 'item_id', 'i1', 'plant_id', p1, 'field', 'mark',
                                           'old', 'auto', 'new', 'confirmed')));
    select count(*) into n from public.plants where workbench_id = wa and created_by_scan = sc;
    res := res || format('T01 one call saves scan, plants and action; version 0 -> 1: %s%s',
      case when (r ->> wa::text)::int = 1 and n = 2
                and (select count(*) from public.scans where id = sc and snapshot = '[]'::jsonb) = 1
                and (select count(*) from public.corrections where scan_id = sc and item_id = 'i1' and plant_id = p1
                      and target = 'scan_item' and original_value = '"auto"'::jsonb) = 1
           then 'PASS' else 'FAIL' end, E'\n');

    select count(*) into n from public.plants where id = p2 and crop is null and status = 'active';
    res := res || format('T02 a plant with unknown crop is stored as NULL, status active: %s%s', case when n = 1 then 'PASS' else 'FAIL' end, E'\n');

    -- T03: stale version is refused and nothing of that call is kept.
    begin
      perform public.save_shelf_state(jsonb_build_object(wa::text, 0), '[]'::jsonb,
        jsonb_build_array(jsonb_build_object('id', p1, 'workbench_id', wa, 'name', 'overwritten')));
      res := res || format('T03 stale version is refused: FAIL%s', E'\n');
    exception when serialization_failure then
      select count(*) into n from public.plants where id = p1 and name = '알로카시아 1';
      res := res || format('T03 stale version is refused and nothing is written: %s%s', case when n = 1 then 'PASS' else 'FAIL' end, E'\n');
    end;

    -- T04: update through the function (archive, owner edit) with the right version.
    r := public.save_shelf_state(jsonb_build_object(wa::text, 1), '[]'::jsonb,
      jsonb_build_array(jsonb_build_object('id', p2, 'workbench_id', wa, 'name', '식물 1', 'crop', 'tomato', 'cultivar_name', '방울',
        'place_row', null, 'place_slot', null, 'status', 'archived', 'archived_at', now(), 'archived_reason', '없어졌어요',
        'registered_by', 'owner', 'created_by_scan', sc)));
    select count(*) into n from public.plants
     where id = p2 and status = 'archived' and archived_reason = '없어졌어요' and cultivar_name = '방울' and place_row is null and crop = 'tomato';
    res := res || format('T04 archive and edit through the function; version 1 -> 2: %s%s',
      case when (r ->> wa::text)::int = 2 and n = 1 then 'PASS' else 'FAIL' end, E'\n');

    -- T05: scan row: per-item state can change, the analysis answer and the snapshot cannot.
    perform public.save_shelf_state(jsonb_build_object(wa::text, 2),
      jsonb_build_array(jsonb_build_object('id', sc, 'workbench_id', wa, 'at', now(), 'result', '{"scan_id":"tampered"}'::jsonb,
        'items_state', '[{"item_id":"i1","mark":"confirmed"}]'::jsonb, 'missing', '[]'::jsonb, 'snapshot', '[{"x":1}]'::jsonb,
        'undone_at', now())));
    select count(*) into n from public.scans
     where id = sc and result ->> 'scan_id' = 'c-1' and snapshot = '[]'::jsonb and undone_at is not null
       and items_state -> 0 ->> 'mark' = 'confirmed';
    res := res || format('T05 saving a scan again keeps the analysis answer and snapshot, updates item state: %s%s', case when n = 1 then 'PASS' else 'FAIL' end, E'\n');

    -- T06: a plant in a workbench whose version was not sent is refused.
    begin
      perform public.save_shelf_state(jsonb_build_object(wa::text, 3), '[]'::jsonb,
        jsonb_build_array(jsonb_build_object('id', gen_random_uuid(), 'workbench_id', wa2, 'name', 'sneaky')));
      res := res || format('T06 plant in an unchecked workbench is refused: FAIL%s', E'\n');
    exception when invalid_parameter_value then
      res := res || format('T06 plant in an unchecked workbench is refused: PASS%s', E'\n');
    end;

    -- T07: moving a plant to another workbench needs both versions and works.
    r := public.save_shelf_state(jsonb_build_object(wa::text, 3, wa2::text, 0), '[]'::jsonb,
      jsonb_build_array(jsonb_build_object('id', p1, 'workbench_id', wa2, 'name', '알로카시아 1', 'crop', 'alocasia',
        'registered_by', 'owner', 'created_by_scan', sc)));
    select count(*) into n from public.plants where id = p1 and workbench_id = wa2 and place_row is null;
    res := res || format('T07 moving a plant between two own workbenches bumps both versions: %s%s',
      case when n = 1 and (r ->> wa::text)::int = 4 and (r ->> wa2::text)::int = 1 then 'PASS' else 'FAIL' end, E'\n');

    -- T08: only a plant created by a scan can be removed.
    begin
      perform public.save_shelf_state(jsonb_build_object(wa::text, 4), '[]'::jsonb, '[]'::jsonb, array[hand]);
      res := res || format('T08 a hand-made plant cannot be removed: FAIL%s', E'\n');
    exception when invalid_parameter_value then
      select count(*) into n from public.plants where id = hand;
      res := res || format('T08 a hand-made plant cannot be removed: %s%s', case when n = 1 then 'PASS' else 'FAIL' end, E'\n');
    end;
    perform public.save_shelf_state(jsonb_build_object(wa::text, 4), '[]'::jsonb, '[]'::jsonb, array[p2]);
    select count(*) into n from public.plants where id = p2 and deleted_at is not null;  -- D70: to the trash, not away
    res := res || format('T09 a plant created by a scan can be taken back (into the trash): %s%s', case when n = 1 then 'PASS' else 'FAIL' end, E'\n');

    -- T10: the action record stays after its plant is gone, and cannot be changed.
    select count(*) into n from public.corrections where plant_id = p1;
    begin
      update public.corrections set field = 'x' where scan_id = sc;
      res := res || format('T10 action record is append-only: FAIL%s', E'\n');
    exception when insufficient_privilege then
      res := res || format('T10 action record is kept (%s row) and is append-only: %s%s', n, case when n = 1 then 'PASS' else 'FAIL' end, E'\n');
    end;

    -- ---- B
    perform set_config('request.jwt.claims', claims_b, true);
    insert into public.workbenches (name, light_type) values ('B bench', '창가') returning id into wb;

    begin
      perform public.save_shelf_state(jsonb_build_object(wa::text, 5), '[]'::jsonb,
        jsonb_build_array(jsonb_build_object('id', gen_random_uuid(), 'workbench_id', wa, 'name', 'squatter')));
      res := res || format('T11 B cannot save into A''s workbench: FAIL%s', E'\n');
    exception when serialization_failure then
      res := res || format('T11 B cannot save into A''s workbench: PASS%s', E'\n');
    end;

    begin
      perform public.save_shelf_state(jsonb_build_object(wb::text, 0), '[]'::jsonb,
        jsonb_build_array(jsonb_build_object('id', p1, 'workbench_id', wb, 'name', 'stolen')));
      res := res || format('T12 B cannot take over A''s plant id: FAIL%s', E'\n');
    exception when others then
      res := res || format('T12 B cannot take over A''s plant id: PASS%s', E'\n');
    end;

    begin
      perform public.save_shelf_state(jsonb_build_object(wb::text, 0), '[]'::jsonb, '[]'::jsonb, array[p1]);
      res := res || format('T13 B cannot remove A''s plant: FAIL%s', E'\n');
    exception when invalid_parameter_value then
      res := res || format('T13 B cannot remove A''s plant: PASS%s', E'\n');
    end;

    select count(*) into n from public.scans;
    res := res || format('T14 B reads 0 of A''s scans (snapshot, item state): %s%s', case when n = 0 then 'PASS' else 'FAIL' end, E'\n');
    select count(*) into n from public.corrections;
    res := res || format('T15 B reads 0 of A''s action records: %s%s', case when n = 0 then 'PASS' else 'FAIL' end, E'\n');
    select count(*) into n from public.plants;
    res := res || format('T16 B reads 0 of A''s plants, archived or active: %s%s', case when n = 0 then 'PASS' else 'FAIL' end, E'\n');

    -- ---- signed out
    set local role anon;
    begin
      perform public.save_shelf_state(jsonb_build_object(wa::text, 5));
      res := res || format('T17 signed-out visitor cannot call the function: FAIL%s', E'\n');
    exception when insufficient_privilege then
      res := res || format('T17 signed-out visitor cannot call the function: PASS%s', E'\n');
    end;

    reset role;
    select count(*) into n from public.plants where id = p1 and user_id = a and workbench_id = wa2;
    res := res || format('T18 A''s plant is unchanged after B''s attempts: %s%s', case when n = 1 then 'PASS' else 'FAIL' end, E'\n');

    raise exception 'ROLLBACK_TEST_DATA';
  exception when others then
    if sqlerrm <> 'ROLLBACK_TEST_DATA' then
      res := res || format('UNEXPECTED %s: %s%s', sqlstate, sqlerrm, E'\n');
    end if;
  end;
  perform set_config('app.shelf_result', res, false);
end;
$$;
select current_setting('app.shelf_result') as result
union all select 'leftover users other than real ones: ' || count(*) from auth.users where raw_user_meta_data = '{}'::jsonb or raw_user_meta_data is null
union all select 'workbenches: ' || count(*) from public.workbenches;
