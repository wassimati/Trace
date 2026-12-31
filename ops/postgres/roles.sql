-- Cluster roles for the platform profile. Run ONCE as a PostgreSQL admin (compose does it via
-- docker-entrypoint-initdb.d). Passwords come from psql variables, never from this file:
--   psql -v migrator_password=... -v app_password=... -f ops/postgres/roles.sql
-- trace_migrator owns the schema and has BYPASSRLS (needed only by the two SECURITY DEFINER
-- job functions). trace_app is what the API and workers use: not owner, NOBYPASSRLS.
SELECT format('CREATE ROLE trace_migrator LOGIN BYPASSRLS PASSWORD %L', :'migrator_password')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'trace_migrator') \gexec
SELECT format('CREATE ROLE trace_app LOGIN NOBYPASSRLS NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD %L', :'app_password')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'trace_app') \gexec
SELECT 'CREATE DATABASE trace OWNER trace_migrator'
WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = 'trace') \gexec
