SELECT 'migration', version_num FROM alembic_version ORDER BY version_num;
SELECT format('SELECT %L, count(*) FROM public.%I;', tablename, tablename)
FROM pg_tables WHERE schemaname='public' ORDER BY tablename
\gexec
SELECT 'last_audit_id', max(id) FROM audit_logs;
