-- Read-only schema fingerprint: one TSV line per object, "kind<TAB>name<TAB>md5(definition)", sorted.
-- Run on dev and on a project built from the migrations only (e.g. prod right after `db push`, before any user),
-- save each result cell as a .tsv file and compare them with `node supabase/scripts/schema_compare.mjs a.tsv b.tsv`.
-- Covers public + storage policies, the auth.users sign-up trigger and the storage buckets. No data is read.
with objs(kind, name, def) as (
  select 'table', c.relname, c.relkind::text || ' rls=' || c.relrowsecurity::text
    from pg_class c join pg_namespace n on n.oid = c.relnamespace
   where n.nspname = 'public' and c.relkind in ('r', 'v', 'm')
  union all
  select 'column', table_name || '.' || column_name,
         concat_ws('|', data_type, udt_name, is_nullable, column_default, character_maximum_length::text, is_generated, generation_expression)
    from information_schema.columns where table_schema = 'public'
  union all
  select 'constraint', conrelid::regclass::text || '.' || conname, pg_get_constraintdef(oid)
    from pg_constraint where connamespace = 'public'::regnamespace
  union all
  select 'index', indexname, indexdef from pg_indexes where schemaname = 'public'
  union all
  select 'policy', schemaname || '.' || tablename || '.' || policyname,
         concat_ws('|', permissive, roles::text, cmd, qual, with_check)
    from pg_policies where schemaname in ('public', 'storage')
  union all
  select 'function', p.oid::regprocedure::text, pg_get_functiondef(p.oid) || ' acl=' || coalesce(p.proacl::text, '')
    from pg_proc p where p.pronamespace = 'public'::regnamespace
  union all
  select 'trigger', t.tgrelid::regclass::text || '.' || t.tgname, pg_get_triggerdef(t.oid)
    from pg_trigger t join pg_class c on c.oid = t.tgrelid join pg_namespace n on n.oid = c.relnamespace
   where not t.tgisinternal and (n.nspname = 'public' or (n.nspname = 'auth' and c.relname = 'users' and t.tgname not like 'pg_%'))
  union all
  select 'grant', table_name || '.' || grantee, string_agg(privilege_type, ',' order by privilege_type)
    from information_schema.role_table_grants
   where table_schema = 'public' and grantee in ('anon', 'authenticated', 'service_role')
   group by table_name, grantee
  union all
  select 'bucket', id, concat_ws('|', public::text, file_size_limit::text, allowed_mime_types::text) from storage.buckets
)
select string_agg(kind || E'\t' || name || E'\t' || md5(coalesce(def, '')), E'\n' order by kind, name) as fingerprint
from objs;
