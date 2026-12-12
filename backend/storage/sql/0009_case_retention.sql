ALTER TABLE clearauth_cases ADD COLUMN data_origin text NOT NULL
    DEFAULT 'synthetic' CHECK (data_origin = 'synthetic');
ALTER TABLE clearauth_cases ALTER COLUMN data_origin DROP DEFAULT;
CREATE INDEX case_expiry ON clearauth_cases (created_at, tenant_id, case_id);

CREATE TABLE tenant_retention (
    tenant_id text PRIMARY KEY CHECK (tenant_id ~ '^[a-z0-9_-]{1,64}$'),
    retention_days integer NOT NULL CHECK (retention_days BETWEEN 1 AND 365)
);

CREATE TABLE case_erasures (
    tenant_id text NOT NULL,
    case_id uuid NOT NULL,
    request_id uuid,
    actor_id text,
    reason text NOT NULL CHECK (reason IN ('expiry', 'request')),
    erased_at timestamptz NOT NULL,
    erasure_xact xid8 NOT NULL DEFAULT pg_current_xact_id(),
    PRIMARY KEY (tenant_id, case_id),
    UNIQUE (tenant_id, request_id),
    CHECK ((reason = 'request') = (request_id IS NOT NULL)),
    CHECK ((reason = 'request') = (actor_id IS NOT NULL))
);

CREATE FUNCTION guard_case_history_delete() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (
        SELECT FROM case_erasures
        WHERE (tenant_id, case_id) = (OLD.tenant_id, OLD.case_id)
          AND erasure_xact = pg_current_xact_id()
    ) THEN
        RAISE EXCEPTION 'artifact_history_is_immutable' USING ERRCODE = '23514';
    END IF;
    RETURN OLD;
END;
$$;

DROP TRIGGER case_artifact_versions_immutable ON case_artifact_versions;
DROP TRIGGER case_artifact_review_events_immutable ON case_artifact_review_events;
DROP TRIGGER case_artifact_review_keep ON case_artifact_reviews;

CREATE TRIGGER case_artifact_versions_immutable BEFORE UPDATE OR TRUNCATE ON case_artifact_versions
    FOR EACH STATEMENT EXECUTE FUNCTION reject_artifact_history_change();
CREATE TRIGGER case_artifact_review_events_immutable BEFORE UPDATE OR TRUNCATE ON case_artifact_review_events
    FOR EACH STATEMENT EXECUTE FUNCTION reject_artifact_history_change();
CREATE TRIGGER case_artifact_review_keep BEFORE TRUNCATE ON case_artifact_reviews
    FOR EACH STATEMENT EXECUTE FUNCTION reject_artifact_history_change();
CREATE TRIGGER guarded_delete BEFORE DELETE ON case_artifact_versions
    FOR EACH ROW EXECUTE FUNCTION guard_case_history_delete();
CREATE TRIGGER guarded_delete BEFORE DELETE ON case_artifact_reviews
    FOR EACH ROW EXECUTE FUNCTION guard_case_history_delete();
CREATE TRIGGER guarded_delete BEFORE DELETE ON case_artifact_review_events
    FOR EACH ROW EXECUTE FUNCTION guard_case_history_delete();
