-- infra/sql/roles.sql — the databases, and who may do what in them.
--
-- Run by infra/10-cloudsql.sh, never by hand. Safe to re-run. What each role is for:
-- docs/data-model.md, "Database roles".
--
-- Why SQL and not `gcloud sql users create`: gcloud puts every user it makes in
-- `cloudsqlsuperuser`, which can create roles and reach every database. That would undo
-- both the wall between dev and prod and the protection on the audit log.
--
-- Passwords come from environment variables set by the script, so they are never in a file
-- or on a command line.

\set ON_ERROR_STOP on
SET client_min_messages = warning; -- no "already granted" notes on a re-run
\set migrator_dev_password `printenv MIGRATOR_DEV_PASSWORD`
\set app_dev_password `printenv APP_DEV_PASSWORD`
\set migrator_prod_password `printenv MIGRATOR_PROD_PASSWORD`
\set app_prod_password `printenv APP_PROD_PASSWORD`

-- 1. Roles. Postgres has no CREATE ROLE IF NOT EXISTS. So each line below builds the
-- command only for the roles that are missing, and \gexec runs what was built.
SELECT format('CREATE ROLE %I NOLOGIN', name)
FROM (VALUES ('membership_tool_runtime')) AS wanted (name)
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = name) \gexec

SELECT format('CREATE ROLE %I LOGIN NOCREATEDB NOCREATEROLE', name)
FROM (VALUES
    ('membership_tool_migrator_dev'), ('membership_tool_app_dev'),
    ('membership_tool_migrator_prod'), ('membership_tool_app_prod')
) AS wanted (name)
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = name) \gexec

-- Set every time, so the database always matches Secret Manager.
ALTER ROLE membership_tool_migrator_dev PASSWORD :'migrator_dev_password';
ALTER ROLE membership_tool_app_dev PASSWORD :'app_dev_password';
ALTER ROLE membership_tool_migrator_prod PASSWORD :'migrator_prod_password';
ALTER ROLE membership_tool_app_prod PASSWORD :'app_prod_password';

-- The app users get all their rights from the shared role (migration 0012 fills it).
GRANT membership_tool_runtime TO membership_tool_app_dev, membership_tool_app_prod;

-- Postgres only lets you hand a database to a role you belong to.
GRANT membership_tool_migrator_dev, membership_tool_migrator_prod TO CURRENT_USER;

-- 2. Databases, each owned by its own migrator, so only that one can change its tables.
SELECT 'CREATE DATABASE membership_dev OWNER membership_tool_migrator_dev'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'membership_dev') \gexec
SELECT 'CREATE DATABASE membership_prod OWNER membership_tool_migrator_prod'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'membership_prod') \gexec

-- 3. The wall between dev and prod. By default everyone may connect to every database.
REVOKE ALL ON DATABASE membership_dev, membership_prod FROM PUBLIC;
GRANT CONNECT ON DATABASE membership_dev TO membership_tool_app_dev;
GRANT CONNECT ON DATABASE membership_prod TO membership_tool_app_prod;

-- 4. Let each migrator create tables, and prove it. Postgres 15 and later don't let every
-- user do this, and finding out here is easier than from a failed deploy.
\connect membership_dev
GRANT USAGE, CREATE ON SCHEMA public TO membership_tool_migrator_dev WITH GRANT OPTION;
SET ROLE membership_tool_migrator_dev;
CREATE TABLE public.setup_check (id integer);
DROP TABLE public.setup_check;
RESET ROLE;

\connect membership_prod
GRANT USAGE, CREATE ON SCHEMA public TO membership_tool_migrator_prod WITH GRANT OPTION;
SET ROLE membership_tool_migrator_prod;
CREATE TABLE public.setup_check (id integer);
DROP TABLE public.setup_check;
RESET ROLE;

-- 5. Check the result, and stop with an error if any role can do more than it should.
DO $$
DECLARE
    too_strong text;
BEGIN
    SELECT string_agg(r.rolname, ', ') INTO too_strong
    FROM pg_roles r
    WHERE r.rolname LIKE 'membership\_tool\_%'
      AND (
          r.rolsuper OR r.rolcreaterole OR r.rolcreatedb
          OR EXISTS (
              SELECT FROM pg_auth_members m
              JOIN pg_roles parent ON parent.oid = m.roleid
              WHERE m.member = r.oid AND parent.rolname = 'cloudsqlsuperuser'
          )
      );
    IF too_strong IS NOT NULL THEN
        RAISE EXCEPTION 'These roles have admin rights and must not: %', too_strong;
    END IF;

    IF has_database_privilege('membership_tool_app_dev', 'membership_prod', 'CONNECT')
        OR has_database_privilege('membership_tool_migrator_dev', 'membership_prod', 'CONNECT')
        OR has_database_privilege('membership_tool_app_prod', 'membership_dev', 'CONNECT')
        OR has_database_privilege('membership_tool_migrator_prod', 'membership_dev', 'CONNECT')
    THEN
        RAISE EXCEPTION 'dev and prod can reach each other''s database';
    END IF;
END
$$;

\echo '    roles OK: no admin rights, and dev and prod cannot reach each other'
