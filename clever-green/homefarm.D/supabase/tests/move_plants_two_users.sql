-- Checks for move_plants() with two throw-away users A and B. Always rolled back. One line per check, PASS or FAIL.
do $$
declare
  a  uuid := gen_random_uuid();
  b  uuid := gen_random_uuid();
  wa uuid; wa2 uuid; wa3 uuid; wb uuid;
  p1 uuid; p2 uuid; pz uuid; pb uuid;
  v1 integer; v2 integer;
  n  integer;
  r  jsonb;
  res text := '';
begin
  begin
    insert into auth.users (id, instance_id, aud, role, created_at, updated_at)
    values (a, '00000000-0000-0000-0000-000000000000', 'authenticated', 'authenticated', now(), now()),
           (b, '00000000-0000-0000-0000-000000000000', 'authenticated', 'authenticated', now(), now());

    perform set_config('request.jwt.claims', json_build_object('sub', a, 'role', 'authenticated')::text, true);
    set local role authenticated;
    insert into public.workbenches (name, light_type) values ('A 선반', '인공광') returning id into wa;
    insert into public.workbenches (name, light_type, kind) values ('A 창가', '창가', 'window') returning id into wa2;
    insert into public.workbenches (name, light_type) values ('A 보관', '인공광') returning id into wa3;
    insert into public.plants (workbench_id, name, place_row, place_slot) values (wa, 'p1', 1, 2) returning id into p1;
    insert into public.plants (workbench_id, name) values (wa, 'p2') returning id into p2;
    insert into public.plants (workbench_id, name, status, archived_at) values (wa, 'old', 'archived', now()) returning id into pz;
    insert into public.water_logs (plant_id, watered_on) values (p1, date '2026-12-01');
    insert into public.care_logs (workbench_id, plant_id, on_date, type) values (wa, p1, date '2026-12-01', '기타');
    update public.workbenches set archived_at = now() where id = wa3;
    select scan_version into v1 from public.workbenches where id = wa;
    select scan_version into v2 from public.workbenches where id = wa2;

    r := public.move_plants(array[p1, p2], wa2);
    select count(*) into n from public.plants
     where id in (p1, p2) and workbench_id = wa2 and place_row is null and place_slot is null and placed_at is not null;
    res := res || format('M01 two plants move, slots cleared, placed_at set: %s%s',
      case when n = 2 and (r ->> 'moved')::int = 2 then 'PASS' else 'FAIL' end, E'\n');
    res := res || format('M02 both places'' versions go up by one: %s%s',
      case when (select scan_version from public.workbenches where id = wa) = v1 + 1
            and (select scan_version from public.workbenches where id = wa2) = v2 + 1 then 'PASS' else 'FAIL' end, E'\n');
    select count(*) into n from public.water_logs where plant_id = p1;
    res := res || format('M03 records of the moved plant are unchanged: %s%s',
      case when n = 1 and (select workbench_id from public.care_logs where plant_id = p1) = wa then 'PASS' else 'FAIL' end, E'\n');

    r := public.move_plants(array[p1], wa2);
    res := res || format('M04 moving into the same place moves nothing: %s%s', case when (r ->> 'moved')::int = 0 then 'PASS' else 'FAIL' end, E'\n');

    begin
      perform public.move_plants(array[pz], wa2);
      res := res || format('M05 an archived plant cannot move: FAIL%s', E'\n');
    exception when invalid_parameter_value then
      res := res || format('M05 an archived plant cannot move: PASS%s', E'\n');
    end;
    begin
      perform public.move_plants(array[p1], wa3);
      res := res || format('M06 nothing moves into an archived place: FAIL%s', E'\n');
    exception when invalid_parameter_value then
      res := res || format('M06 nothing moves into an archived place: PASS%s', E'\n');
    end;

    -- ---- user B
    perform set_config('request.jwt.claims', json_build_object('sub', b, 'role', 'authenticated')::text, true);
    insert into public.workbenches (name, light_type) values ('B 선반', '인공광') returning id into wb;
    insert into public.plants (workbench_id, name) values (wb, 'pb') returning id into pb;
    begin
      perform public.move_plants(array[p1], wb);
      res := res || format('M07 B cannot move A''s plant into B''s place: FAIL%s', E'\n');
    exception when invalid_parameter_value then
      res := res || format('M07 B cannot move A''s plant into B''s place: PASS%s', E'\n');
    end;
    begin
      perform public.move_plants(array[pb], wa);
      res := res || format('M08 B cannot move B''s plant into A''s place: FAIL%s', E'\n');
    exception when invalid_parameter_value then
      res := res || format('M08 B cannot move B''s plant into A''s place: PASS%s', E'\n');
    end;

    set local role anon;
    begin
      perform public.move_plants(array[p1], wa);
      res := res || format('M09 signed-out visitor cannot call it: FAIL%s', E'\n');
    exception when insufficient_privilege then
      res := res || format('M09 signed-out visitor cannot call it: PASS%s', E'\n');
    end;

    reset role;
    select count(*) into n from public.plants where id = p1 and user_id = a and workbench_id = wa2;
    res := res || format('M10 A''s plant is unchanged after B''s attempts: %s%s', case when n = 1 then 'PASS' else 'FAIL' end, E'\n');

    raise exception 'ROLLBACK_TEST_DATA';
  exception when others then
    if sqlerrm <> 'ROLLBACK_TEST_DATA' then
      res := res || format('UNEXPECTED %s: %s%s', sqlstate, sqlerrm, E'\n');
    end if;
  end;
  perform set_config('app.move_result', res, false);
end;
$$;
select current_setting('app.move_result') as result;
