-- Receipts audit store: append-only tables for every contract document kind.
-- Applied by the migration identity (Postgres Entra administrator), never by
-- the runtime service identity.
--
-- Design rules:
--   * every table is append-only (row triggers reject UPDATE/DELETE, statement
--     triggers reject TRUNCATE);
--   * claim renderings are stored as revisions and only ever append;
--   * (match_id, id) is the primary key where the document has both;
--   * indexes cover as-of reads and claim_id lookups.

CREATE SCHEMA IF NOT EXISTS receipts;

SET search_path TO receipts, public;

CREATE TABLE IF NOT EXISTS events (
    seq bigint GENERATED ALWAYS AS IDENTITY,
    match_id text NOT NULL,
    event_id text NOT NULL,
    doc jsonb NOT NULL,
    appended_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT events_pkey PRIMARY KEY (match_id, event_id)
);

CREATE TABLE IF NOT EXISTS snapshots (
    seq bigint GENERATED ALWAYS AS IDENTITY,
    match_id text NOT NULL,
    snapshot_id text NOT NULL,
    doc jsonb NOT NULL,
    appended_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT snapshots_pkey PRIMARY KEY (match_id, snapshot_id)
);

CREATE TABLE IF NOT EXISTS claims (
    seq bigint GENERATED ALWAYS AS IDENTITY,
    match_id text NOT NULL,
    claim_id text NOT NULL,
    revision integer NOT NULL,
    doc jsonb NOT NULL,
    appended_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT claims_pkey PRIMARY KEY (match_id, claim_id, revision)
);

CREATE TABLE IF NOT EXISTS verdicts (
    seq bigint GENERATED ALWAYS AS IDENTITY,
    match_id text NOT NULL,
    verdict_id text NOT NULL,
    claim_id text NOT NULL,
    doc jsonb NOT NULL,
    appended_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT verdicts_pkey PRIMARY KEY (match_id, verdict_id)
);

CREATE TABLE IF NOT EXISTS overlays (
    seq bigint GENERATED ALWAYS AS IDENTITY,
    match_id text NOT NULL,
    overlay_id text NOT NULL,
    doc jsonb NOT NULL,
    appended_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT overlays_pkey PRIMARY KEY (match_id, overlay_id)
);

CREATE TABLE IF NOT EXISTS matchstate (
    seq bigint GENERATED ALWAYS AS IDENTITY,
    match_id text NOT NULL,
    as_of_seq integer NOT NULL,
    doc jsonb NOT NULL,
    appended_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT matchstate_pkey PRIMARY KEY (match_id, as_of_seq)
);

CREATE TABLE IF NOT EXISTS recaps (
    seq bigint GENERATED ALWAYS AS IDENTITY,
    match_id text NOT NULL,
    recap_id text NOT NULL,
    doc jsonb NOT NULL,
    appended_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT recaps_pkey PRIMARY KEY (match_id, recap_id)
);

CREATE TABLE IF NOT EXISTS profiles (
    seq bigint GENERATED ALWAYS AS IDENTITY,
    profile_id text NOT NULL,
    doc jsonb NOT NULL,
    appended_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT profiles_pkey PRIMARY KEY (profile_id)
);

-- Latest claim revision per claim, used by readers. A view, not a mutable table.
CREATE OR REPLACE VIEW claims_latest AS
SELECT DISTINCT ON (match_id, claim_id)
    seq,
    match_id,
    claim_id,
    revision,
    doc,
    appended_at
FROM claims
ORDER BY match_id, claim_id, revision DESC;

CREATE INDEX IF NOT EXISTS snapshots_as_of_idx
    ON snapshots (match_id, ((doc ->> 'as_of_seq')::integer));
CREATE INDEX IF NOT EXISTS claims_as_of_idx
    ON claims (match_id, ((doc ->> 'as_of_seq')::integer));
CREATE INDEX IF NOT EXISTS claims_claim_id_idx
    ON claims (claim_id);
CREATE INDEX IF NOT EXISTS verdicts_claim_id_idx
    ON verdicts (claim_id);
CREATE INDEX IF NOT EXISTS verdicts_as_of_idx
    ON verdicts (match_id, ((doc ->> 'as_of_seq')::integer));
CREATE INDEX IF NOT EXISTS overlays_match_idx
    ON overlays (match_id);
CREATE INDEX IF NOT EXISTS matchstate_as_of_idx
    ON matchstate (match_id, as_of_seq);

-- Append-only guard for every audit table.
CREATE OR REPLACE FUNCTION forbid_mutation() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'append-only table %: % is not allowed', TG_TABLE_NAME, TG_OP
        USING ERRCODE = 'insufficient_privilege';
END;
$$;

DO $$
DECLARE
    target text;
BEGIN
    FOREACH target IN ARRAY ARRAY[
        'events', 'snapshots', 'claims', 'verdicts', 'overlays', 'matchstate', 'recaps', 'profiles'
    ] LOOP
        EXECUTE format('DROP TRIGGER IF EXISTS %I ON receipts.%I', target || '_no_mutation', target);
        EXECUTE format(
            'CREATE TRIGGER %I BEFORE UPDATE OR DELETE ON receipts.%I '
            'FOR EACH ROW EXECUTE FUNCTION receipts.forbid_mutation()',
            target || '_no_mutation', target
        );
        EXECUTE format('DROP TRIGGER IF EXISTS %I ON receipts.%I', target || '_no_truncate', target);
        EXECUTE format(
            'CREATE TRIGGER %I BEFORE TRUNCATE ON receipts.%I '
            'FOR EACH STATEMENT EXECUTE FUNCTION receipts.forbid_mutation()',
            target || '_no_truncate', target
        );
    END LOOP;
END;
$$;

-- A claim revision may only append renderings: base fields are immutable,
-- existing renderings are immutable and the revision number is monotonic.
CREATE OR REPLACE FUNCTION claim_revision_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    previous_doc jsonb;
    previous_revision integer;
BEGIN
    SELECT doc, revision
      INTO previous_doc, previous_revision
      FROM receipts.claims
     WHERE match_id = NEW.match_id AND claim_id = NEW.claim_id
     ORDER BY revision DESC
     LIMIT 1;

    IF previous_doc IS NULL THEN
        IF NEW.revision <> 1 THEN
            RAISE EXCEPTION 'first claim revision must be 1, got %', NEW.revision;
        END IF;
        RETURN NEW;
    END IF;

    IF NEW.revision <> previous_revision + 1 THEN
        RAISE EXCEPTION 'claim revision % must follow %', NEW.revision, previous_revision;
    END IF;
    IF (previous_doc - 'renderings') IS DISTINCT FROM (NEW.doc - 'renderings') THEN
        RAISE EXCEPTION 'claim revision may change renderings only';
    END IF;
    IF jsonb_array_length(NEW.doc -> 'renderings') <= jsonb_array_length(previous_doc -> 'renderings')
       OR NOT ((NEW.doc -> 'renderings') @> (previous_doc -> 'renderings')) THEN
        RAISE EXCEPTION 'claim revision must append renderings without changing existing ones';
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS claims_revision_guard ON claims;
CREATE TRIGGER claims_revision_guard
    BEFORE INSERT ON claims
    FOR EACH ROW EXECUTE FUNCTION claim_revision_guard();
