-- Runtime grants for the Receipts service identity in Postgres.
--
-- The service role can read and append. It can never update, delete or
-- truncate: the audit store is append-only by grant, not by convention.
-- Applied by the migration identity after 001_audit_schema.sql.

SET search_path TO receipts, public;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'receipts_app') THEN
        CREATE ROLE receipts_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS;
    END IF;
END;
$$;

-- The service role is a reader and an appender, nothing else.
REVOKE ALL ON SCHEMA receipts FROM PUBLIC;
GRANT USAGE ON SCHEMA receipts TO receipts_app;

GRANT SELECT, INSERT ON ALL TABLES IN SCHEMA receipts TO receipts_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA receipts TO receipts_app;

-- Explicitly remove everything else, including privileges that may have been
-- granted by a previous migration or by default privileges. Sequence USAGE is
-- intentionally kept: identity inserts need nextval.
REVOKE UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER ON ALL TABLES IN SCHEMA receipts FROM receipts_app;

-- Future objects created by the migration role follow the same policy.
ALTER DEFAULT PRIVILEGES IN SCHEMA receipts GRANT SELECT, INSERT ON TABLES TO receipts_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA receipts GRANT USAGE, SELECT ON SEQUENCES TO receipts_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA receipts REVOKE UPDATE, DELETE, TRUNCATE ON TABLES FROM receipts_app;
