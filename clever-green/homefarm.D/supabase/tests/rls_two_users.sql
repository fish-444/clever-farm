-- RLS check with two throw-away users A and B. Everything happens inside a block that is always rolled back,
-- so no test user, row or storage object is left behind. Run with the SQL editor or the Supabase connector.
-- Checks 24-33 cover the 기록 tab records (migration record_groups); 34-41 the trash (migration recoverable_delete);
-- 42-48 restoring from an export file (migration import_my_data).
-- Output: one line per check, "PASS" or "FAIL". Any "FAIL" or "UNEXPECTED" line means the schema is not safe.
do $$
declare
  a  uuid := gen_random_uuid();
  b  uuid := gen_random_uuid();
  wa uuid; wb uuid; pa uuid; pa2 uuid; pa3 uuid; ph uuid; sc uuid;
  v integer; j jsonb; e jsonb; tot integer; wx uuid := gen_random_uuid(); fx uuid := gen_random_uuid();
  g  uuid := gen_random_uuid();
  g2 uuid := gen_random_uuid();
  n  integer; m integer; k integer;
  t  text;
  tabs text[] := array['profiles', 'workbenches', 'plants', 'water_logs', 'scans', 'photos', 'leaves', 'observations',
                   'day_comments', 'care_logs', 'analysis_inputs', 'stock_items', 'corrections'];
  res text := '';
  claims_a text;
  claims_b text;
begin
  claims_a := json_build_object('sub', a, 'role', 'authenticated')::text;
  claims_b := json_build_object('sub', b, 'role', 'authenticated')::text;
  begin
    insert into auth.users (id, instance_id, aud, role, raw_user_meta_data, created_at, updated_at)
    values (a, '00000000-0000-0000-0000-000000000000', 'authenticated', 'authenticated', '{"name":"test A"}', now(), now()),
           (b, '00000000-0000-0000-0000-000000000000', 'authenticated', 'authenticated', '{"nickname":"test B"}', now(), now());

    select count(*) into n from public.profiles where user_id in (a, b) and nickname in ('test A', 'test B');
    res := res || format('01 sign-up trigger creates profiles with nickname: %s%s', case when n = 2 then 'PASS' else 'FAIL' end, E'\n');

    -- ---- A creates one row in every table
    perform set_config('request.jwt.claims', claims_a, true);
    set local role authenticated;
    insert into public.workbenches (name, light_type) values ('A bench', '인공광') returning id into wa;
    insert into public.plants (workbench_id, name) values (wa, 'A plant') returning id into pa;
    insert into public.water_logs (plant_id, watered_on) values (pa, date '2026-12-01');
    insert into public.scans (workbench_id) values (wa) returning id into sc;
    insert into public.photos (workbench_id, plant_id, scan_id, storage_path)
      values (wa, pa, sc, a::text || '/' || wa::text || '/2026-12/p1.jpg') returning id into ph;
    insert into public.leaves (plant_id, scan_id) values (pa, sc);
    insert into public.observations (plant_id, on_date, src, photo_id) values (pa, date '2026-12-01', 'add', ph);
    insert into public.day_comments (workbench_id, plant_id, on_date, text) values (wa, pa, date '2026-12-01', 'note');
    insert into public.care_logs (workbench_id, plant_id, on_date, type) values (wa, pa, date '2026-12-01', '비료');
    insert into public.analysis_inputs (plant_id, on_date, photo_id) values (pa, date '2026-12-01', ph);
    insert into public.stock_items (name) values ('A stock');
    insert into public.corrections (target, target_key, field) values ('plants', pa::text, 'leaf_count');
    insert into storage.objects (bucket_id, name) values ('photos', a::text || '/' || wa::text || '/2026-12/p1.jpg');
    res := res || format('02 A can create a row in all 12 tables and upload to own folder: PASS%s', E'\n');

    select count(*) into n from public.workbenches;
    res := res || format('03 A sees own workbench: %s%s', case when n = 1 then 'PASS' else 'FAIL' end, E'\n');

    begin
      insert into storage.objects (bucket_id, name) values ('photos', b::text || '/x/2026-12/evil.jpg');
      res := res || format('04 A cannot upload into B''s folder: FAIL%s', E'\n');
    exception when insufficient_privilege then
      res := res || format('04 A cannot upload into B''s folder: PASS%s', E'\n');
    end;

    begin
      update public.observations set measured = '{"x":1}' where plant_id = pa;
      res := res || format('05 observations are append-only (no update): FAIL%s', E'\n');
    exception when insufficient_privilege then
      res := res || format('05 observations are append-only (no update): PASS%s', E'\n');
    end;

    begin
      delete from public.corrections where user_id = a;
      res := res || format('06 corrections are append-only (no delete): FAIL%s', E'\n');
    exception when insufficient_privilege then
      res := res || format('06 corrections are append-only (no delete): PASS%s', E'\n');
    end;

    begin
      delete from public.workbenches where id = wa;
      res := res || format('07 a workbench that still has plants cannot be deleted: FAIL%s', E'\n');
    exception when foreign_key_violation then
      res := res || format('07 a workbench that still has plants cannot be deleted: PASS%s', E'\n');
    end;

    -- ---- B tries to reach A's data
    perform set_config('request.jwt.claims', claims_b, true);
    insert into public.workbenches (name, light_type) values ('B bench', '창가') returning id into wb;

    n := 0;
    foreach t in array array['plants', 'water_logs', 'scans', 'photos', 'leaves', 'observations', 'day_comments',
                             'care_logs', 'analysis_inputs', 'stock_items', 'corrections'] loop
      execute format('select %s + (select count(*) from public.%I)', n, t) into n;
    end loop;
    res := res || format('08 B reads 0 rows of A in 11 tables: %s%s', case when n = 0 then 'PASS' else 'FAIL (' || n || ')' end, E'\n');

    select count(*) into n from public.workbenches;
    res := res || format('09 B sees only own workbench: %s%s', case when n = 1 then 'PASS' else 'FAIL' end, E'\n');

    select count(*) into n from public.profiles;
    res := res || format('10 B sees only own profile: %s%s', case when n = 1 then 'PASS' else 'FAIL' end, E'\n');

    update public.workbenches set name = 'hacked' where id = wa;
    get diagnostics n = row_count;
    res := res || format('11 B cannot update A''s workbench: %s%s', case when n = 0 then 'PASS' else 'FAIL' end, E'\n');

    delete from public.plants where id = pa;
    get diagnostics n = row_count;
    res := res || format('12 B cannot delete A''s plant: %s%s', case when n = 0 then 'PASS' else 'FAIL' end, E'\n');

    update public.profiles set nickname = 'hacked' where user_id = a;
    get diagnostics n = row_count;
    res := res || format('13 B cannot rename A''s profile: %s%s', case when n = 0 then 'PASS' else 'FAIL' end, E'\n');

    begin
      insert into public.workbenches (user_id, name, light_type) values (a, 'forged', '창가');
      res := res || format('14 B cannot insert a row owned by A: FAIL%s', E'\n');
    exception when insufficient_privilege then
      res := res || format('14 B cannot insert a row owned by A: PASS%s', E'\n');
    end;

    begin
      insert into public.plants (workbench_id, name) values (wa, 'squatter');
      res := res || format('15 B cannot put a plant into A''s workbench: FAIL%s', E'\n');
    exception when foreign_key_violation or insufficient_privilege then
      res := res || format('15 B cannot put a plant into A''s workbench: PASS%s', E'\n');
    end;

    begin
      insert into public.water_logs (plant_id, watered_on) values (pa, date '2026-12-02');
      res := res || format('16 B cannot add a watering record to A''s plant: FAIL%s', E'\n');
    exception when foreign_key_violation or insufficient_privilege then
      res := res || format('16 B cannot add a watering record to A''s plant: PASS%s', E'\n');
    end;

    select count(*) into n from storage.objects where bucket_id = 'photos';
    res := res || format('17 B sees 0 of A''s storage objects: %s%s', case when n = 0 then 'PASS' else 'FAIL' end, E'\n');

    -- Storage forbids DELETE on storage.objects in SQL for everyone ("Use the Storage API instead"),
    -- so the delete policy is checked through the Storage API with real users (Phase 1-C), not here.
    update storage.objects set metadata = '{}'::jsonb where bucket_id = 'photos' and name like a::text || '/%';
    get diagnostics n = row_count;
    res := res || format('18 B cannot modify A''s storage objects: %s%s', case when n = 0 then 'PASS' else 'FAIL' end, E'\n');

    -- ---- 기록 tab (migration record_groups): one record = rows that share a group_id
    perform set_config('request.jwt.claims', claims_a, true);
    insert into public.plants (workbench_id, name) values (wa, 'A plant 2') returning id into pa2;
    insert into public.water_logs (plant_id, watered_on, group_id, at_time, note)
      values (pa, date '2026-12-03', g, time '08:30', 'morning'), (pa2, date '2026-12-03', g, time '08:30', 'morning');
    insert into public.care_logs (workbench_id, plant_id, on_date, type, amount, unit, group_id)
      values (wa, pa, date '2026-12-03', '비료', 5, 'ml', g), (wa, pa2, date '2026-12-03', '비료', 5, 'ml', g);
    insert into public.day_comments (workbench_id, plant_id, on_date, text, group_id) values (wa, null, date '2026-12-03', 'whole bench', g);
    update public.photos set note = 'new leaf', at_time = time '09:00', taken_on = date '2026-12-03' where id = ph;
    -- the app saves a watering with "on conflict (plant_id, watered_on)": the row of that day joins the new record
    insert into public.water_logs (plant_id, watered_on, group_id, note) values (pa, date '2026-12-03', g2, 'again')
      on conflict (plant_id, watered_on) do update set group_id = excluded.group_id, note = excluded.note;
    select count(*) into n from public.water_logs where group_id in (g, g2);
    res := res || format('24 A writes multi-plant records; one watering per plant per day is kept: %s%s',
                         case when n = 2 and (select count(*) from public.care_logs where group_id = g) = 2 then 'PASS' else 'FAIL' end, E'\n');

    begin
      update public.water_logs set note = repeat('x', 2001) where group_id = g;
      res := res || format('25 a note longer than 2000 characters is refused: FAIL%s', E'\n');
    exception when check_violation then
      res := res || format('25 a note longer than 2000 characters is refused: PASS%s', E'\n');
    end;

    perform set_config('request.jwt.claims', claims_b, true);
    select (select count(*) from public.water_logs where group_id in (g, g2))
         + (select count(*) from public.care_logs where group_id = g)
         + (select count(*) from public.day_comments where group_id = g)
         + (select count(*) from public.photos where note is not null) into n;
    res := res || format('26 B reads 0 of A''s grouped records: %s%s', case when n = 0 then 'PASS' else 'FAIL (' || n || ')' end, E'\n');

    n := 0;
    update public.water_logs set note = 'hacked' where group_id in (g, g2);       get diagnostics m = row_count; n := n + m;
    update public.care_logs set text = 'hacked' where group_id = g;               get diagnostics m = row_count; n := n + m;
    update public.day_comments set text = 'hacked' where group_id = g;            get diagnostics m = row_count; n := n + m;
    update public.photos set note = 'hacked' where id = ph;                       get diagnostics m = row_count; n := n + m;
    res := res || format('27 B cannot edit A''s records: %s%s', case when n = 0 then 'PASS' else 'FAIL (' || n || ')' end, E'\n');

    n := 0;
    delete from public.water_logs where group_id in (g, g2);                      get diagnostics m = row_count; n := n + m;
    delete from public.care_logs where group_id = g;                              get diagnostics m = row_count; n := n + m;
    delete from public.day_comments where group_id = g;                           get diagnostics m = row_count; n := n + m;
    delete from public.photos where id = ph;                                      get diagnostics m = row_count; n := n + m;
    res := res || format('28 B cannot delete A''s records: %s%s', case when n = 0 then 'PASS' else 'FAIL (' || n || ')' end, E'\n');

    begin
      insert into public.care_logs (workbench_id, plant_id, on_date, type, group_id) values (wb, pa, date '2026-12-03', '비료', g);
      res := res || format('29 B cannot attach a care record to A''s plant: FAIL%s', E'\n');
    exception when foreign_key_violation or insufficient_privilege then
      res := res || format('29 B cannot attach a care record to A''s plant: PASS%s', E'\n');
    end;

    begin
      insert into public.day_comments (workbench_id, on_date, text, group_id) values (wa, date '2026-12-03', 'squatter', g);
      res := res || format('30 B cannot attach a comment to A''s workbench: FAIL%s', E'\n');
    exception when foreign_key_violation or insufficient_privilege then
      res := res || format('30 B cannot attach a comment to A''s workbench: PASS%s', E'\n');
    end;

    begin
      insert into public.care_logs (user_id, workbench_id, plant_id, on_date, type, group_id) values (a, wa, pa, date '2026-12-03', '기타', g);
      res := res || format('31 B cannot write a record owned by A, also with A''s group id: FAIL%s', E'\n');
    exception when insufficient_privilege then
      res := res || format('31 B cannot write a record owned by A, also with A''s group id: PASS%s', E'\n');
    end;

    begin
      insert into public.photos (workbench_id, plant_id, storage_path, taken_on, note)
        values (wa, pa, b::text || '/' || wa::text || '/2026-12/p9.jpg', date '2026-12-03', 'squatter');
      res := res || format('32 B cannot attach a photo record to A''s workbench or plant: FAIL%s', E'\n');
    exception when foreign_key_violation or insufficient_privilege then
      res := res || format('32 B cannot attach a photo record to A''s workbench or plant: PASS%s', E'\n');
    end;

    -- A changes and removes own records (edit = rewrite the group's rows, delete = remove them)
    perform set_config('request.jwt.claims', claims_a, true);
    update public.care_logs set on_date = date '2026-12-02', text = 'edited' where group_id = g;  get diagnostics n = row_count;
    delete from public.care_logs where group_id = g and plant_id = pa2;                           get diagnostics m = row_count;
    delete from public.water_logs where group_id = g2;
    select count(*) into k from public.water_logs where plant_id = pa and watered_on = date '2026-12-03';
    res := res || format('33 A edits and deletes own records: %s%s', case when n = 2 and m = 1 and k = 0 then 'PASS' else 'FAIL' end, E'\n');

    -- ---- trash (migration recoverable_delete): delete = deleted_at mark, restore = clear it
    update public.care_logs set deleted_at = now() where group_id = g;
    select count(*) into n from public.care_logs where group_id = g and deleted_at is not null;
    res := res || format('34 A moves a record to the trash and sees it there: %s%s', case when n = 1 then 'PASS' else 'FAIL' end, E'\n');

    -- a scan-created plant taken back goes to the trash with A's records of it, and comes back with them
    insert into public.plants (workbench_id, name, created_by_scan, place_row, place_slot) values (wa, 'A scan plant', sc, 1, 1) returning id into pa3;
    insert into public.water_logs (plant_id, watered_on) values (pa3, date '2026-01-02');
    insert into public.day_comments (workbench_id, plant_id, on_date, text) values (wa, pa3, date '2026-12-04', 'mine');
    select scan_version into v from public.workbenches where id = wa;
    perform public.save_shelf_state(jsonb_build_object(wa::text, v), p_deleted_plants => array[pa3]);
    select count(*) into n from public.plants where id = pa3 and deleted_at is not null;
    select count(*) into m from public.water_logs w join public.plants p on p.id = w.plant_id
     where w.plant_id = pa3 and w.deleted_at = p.deleted_at;
    select count(*) into k from public.day_comments where plant_id = pa3 and deleted_at is not null;
    res := res || format('35 taking back a scan plant moves it and its records to the trash (not deleted): %s%s',
                         case when n = 1 and m = 1 and k = 1 then 'PASS' else 'FAIL' end, E'\n');

    -- ---- B cannot list, restore, finally delete or read the watering of A's trashed rows
    perform set_config('request.jwt.claims', claims_b, true);
    select (select count(*) from public.plants where deleted_at is not null)
         + (select count(*) from public.care_logs where deleted_at is not null)
         + (select count(*) from public.water_logs where deleted_at is not null)
         + (select count(*) from public.day_comments where deleted_at is not null) into n;
    res := res || format('36 B sees none of A''s trash: %s%s', case when n = 0 then 'PASS' else 'FAIL' end, E'\n');
    update public.care_logs set deleted_at = null where group_id = g;  get diagnostics n = row_count;
    update public.plants set deleted_at = null where id = pa3;         get diagnostics m = row_count;
    res := res || format('37 B cannot restore A''s trashed rows by update: %s%s', case when n + m = 0 then 'PASS' else 'FAIL' end, E'\n');
    begin
      perform public.restore_plant(pa3);
      res := res || format('38 B cannot restore A''s plant with restore_plant(): FAIL%s', E'\n');
    exception when no_data_found then
      res := res || format('38 B cannot restore A''s plant with restore_plant(): PASS%s', E'\n');
    end;
    delete from public.care_logs where group_id = g;      get diagnostics n = row_count;
    delete from public.plants where id = pa3;             get diagnostics m = row_count;
    res := res || format('39 B cannot finally delete A''s trashed rows: %s%s', case when n + m = 0 then 'PASS' else 'FAIL' end, E'\n');
    select count(*) into n from public.latest_waterings();
    res := res || format('40 latest_waterings() gives B nothing of A: %s%s', case when n = 0 then 'PASS' else 'FAIL' end, E'\n');

    -- ---- A restores: the plant and exactly its records come back; the latest watering is found however old
    perform set_config('request.jwt.claims', claims_a, true);
    j := public.restore_plant(pa3);
    update public.care_logs set deleted_at = null where group_id = g;
    select count(*) into n from public.plants where id = pa3 and deleted_at is null and place_row = 1;
    select (select count(*) from public.water_logs where plant_id = pa3 and deleted_at is null)
         + (select count(*) from public.day_comments where plant_id = pa3 and deleted_at is null)
         + (select count(*) from public.care_logs where group_id = g and deleted_at is null) into m;
    select count(*) into k from public.latest_waterings() l where l.plant_id = pa3 and l.last_on = date '2026-01-02';
    res := res || format('41 A restores the plant with its records and the record; the old watering is the latest: %s%s',
                         case when n = 1 and m = 3 and k = 1 and j ->> 'place_cleared' = 'false' then 'PASS' else 'FAIL' end, E'\n');

    -- ---- restore from an export file (import_my_data): A's file is A's rows of the exported tables, as the app builds it
    e := '{}'::jsonb;
    foreach t in array array['workbenches', 'scans', 'plants', 'photos', 'water_logs', 'care_logs', 'day_comments', 'observations', 'corrections'] loop
      execute format('select coalesce(jsonb_agg(to_jsonb(tr)), ''[]''::jsonb) from public.%I tr', t) into j;  -- not x: plants has a column x
      e := e || jsonb_build_object(t, j);
    end loop;
    select (select count(*) from public.workbenches) + (select count(*) from public.plants) + (select count(*) from public.water_logs)
         + (select count(*) from public.care_logs) + (select count(*) from public.day_comments) + (select count(*) from public.photos)
         + (select count(*) from public.scans) + (select count(*) from public.observations) + (select count(*) from public.corrections) into tot;
    j := public.import_my_data(e);
    select (select count(*) from public.workbenches) + (select count(*) from public.plants) + (select count(*) from public.water_logs)
         + (select count(*) from public.care_logs) + (select count(*) from public.day_comments) + (select count(*) from public.photos)
         + (select count(*) from public.scans) + (select count(*) from public.observations) + (select count(*) from public.corrections) into n;
    res := res || format('42 A imports A''s own file again: nothing added, nothing duplicated (%s rows): %s%s', tot,
                         case when n = tot and (j -> 'plants' ->> 'added')::int = 0 and (j -> 'water_logs' ->> 'added')::int = 0 then 'PASS' else 'FAIL' end, E'\n');

    select id into g2 from public.water_logs where plant_id = pa3 limit 1;
    update public.plants set name = 'A renamed' where id = pa3;
    delete from public.water_logs where id = g2;
    j := public.import_my_data(e);
    select count(*) into n from public.water_logs where id = g2 and plant_id = pa3 and user_id = a;
    select count(*) into m from public.plants where id = pa3 and name = 'A renamed';
    res := res || format('43 a lost row comes back with its id and links; a changed row is not overwritten: %s%s',
                         case when n = 1 and m = 1 and (j -> 'water_logs' ->> 'added')::int = 1 then 'PASS' else 'FAIL' end, E'\n');

    perform set_config('request.jwt.claims', claims_b, true);
    select count(*) into tot from public.workbenches;
    begin
      perform public.import_my_data(e);
      res := res || format('44 B cannot import A''s file: FAIL%s', E'\n');
    exception when insufficient_privilege then
      select count(*) into n from public.workbenches;
      res := res || format('44 B cannot import A''s file (refused whole, nothing written): %s%s', case when n = tot then 'PASS' else 'FAIL' end, E'\n');
    end;

    begin
      perform public.import_my_data(jsonb_build_object(
        'workbenches', jsonb_build_array(jsonb_build_object('id', wx, 'name', 'B new', 'light_type', '창가')),
        'water_logs',  jsonb_build_array(jsonb_build_object('id', gen_random_uuid(), 'plant_id', pa3, 'watered_on', '2026-12-05'))));
      res := res || format('45 B cannot attach a row to A''s plant through a file: FAIL%s', E'\n');
    exception when foreign_key_violation then
      select count(*) into n from public.workbenches where id = wx;
      res := res || format('45 B cannot attach a row to A''s plant through a file (nothing written): %s%s', case when n = 0 then 'PASS' else 'FAIL' end, E'\n');
    end;

    j := public.import_my_data(jsonb_build_object(
      'workbenches', jsonb_build_array(jsonb_build_object('id', wx, 'name', 'B new', 'light_type', '창가', 'user_id', a)),
      'photos',      jsonb_build_array(jsonb_build_object('id', fx, 'workbench_id', wx, 'storage_path', a::text || '/x/2026-12/f.jpg', 'user_id', a))));
    select count(*) into n from public.photos where id = fx and user_id = b and storage_path = b::text || '/x/2026-12/f.jpg';
    select count(*) into m from public.workbenches where id = wx and user_id = b;
    res := res || format('46 a file''s user_id and photo folder become the importer''s own: %s%s', case when n = 1 and m = 1 then 'PASS' else 'FAIL' end, E'\n');

    perform set_config('request.jwt.claims', claims_a, true);
    select count(*) into n from public.photos where id = fx;
    res := res || format('47 A cannot see what B imported: %s%s', case when n = 0 then 'PASS' else 'FAIL' end, E'\n');
    perform set_config('request.jwt.claims', claims_b, true);

    -- ---- signed-out visitor
    set local role anon;
    begin
      select count(*) into n from public.workbenches;
      res := res || format('19 signed-out visitor cannot read tables: FAIL%s', E'\n');
    exception when insufficient_privilege then
      res := res || format('19 signed-out visitor cannot read tables: PASS%s', E'\n');
    end;
    begin
      perform public.import_my_data('{}'::jsonb);
      res := res || format('48 signed-out visitor cannot import: FAIL%s', E'\n');
    exception when insufficient_privilege then
      res := res || format('48 signed-out visitor cannot import: PASS%s', E'\n');
    end;
    select count(*) into n from storage.objects where bucket_id = 'photos';
    res := res || format('20 signed-out visitor sees 0 storage objects: %s%s', case when n = 0 then 'PASS' else 'FAIL' end, E'\n');

    -- ---- deleting plant keeps the photo row; deleting the account removes every row of A and nothing of B
    reset role;
    delete from public.plants where id = pa;
    select count(*) into n from public.photos where id = ph and plant_id is null;
    res := res || format('21 deleting a plant keeps its photo row (plant_id -> NULL): %s%s', case when n = 1 then 'PASS' else 'FAIL' end, E'\n');

    insert into public.plants (user_id, workbench_id, name) values (a, wa, 'A plant 2');
    k := 0;
    foreach t in array tabs loop
      execute format('select %s + (select count(*) from public.%I where user_id = %L)', k, t, b) into k;
    end loop;
    delete from auth.users where id = a;
    n := 0;
    foreach t in array tabs loop
      execute format('select %s + (select count(*) from public.%I where user_id = %L)', n, t, a) into n;
    end loop;
    res := res || format('22 deleting account A removes all of A''s rows in 13 tables: %s%s', case when n = 0 then 'PASS' else 'FAIL (' || n || ')' end, E'\n');

    select count(*) into n from public.workbenches where user_id = b;
    m := 0;
    foreach t in array tabs loop
      execute format('select %s + (select count(*) from public.%I where user_id = %L)', m, t, b) into m;
    end loop;
    res := res || format('23 B''s rows are untouched in all 13 tables (incl. its bench and the one it imported in 46): %s%s', case when n = 2 and m = k and k > 0 then 'PASS' else 'FAIL (' || k || ' -> ' || m || ')' end, E'\n');

    raise exception 'ROLLBACK_TEST_DATA';
  exception when others then
    if sqlerrm <> 'ROLLBACK_TEST_DATA' then
      res := res || format('UNEXPECTED %s: %s%s', sqlstate, sqlerrm, E'\n');
    end if;
  end;
  perform set_config('app.rls_result', res, false);
end;
$$;
select current_setting('app.rls_result') as result;
