-- Letter and package work shares one version identity across review and export.
CREATE TABLE case_artifact_versions (
    tenant_id text NOT NULL,
    case_id uuid NOT NULL,
    kind text NOT NULL CHECK (kind IN ('appeal_letter')),
    artifact_id uuid NOT NULL,
    version integer NOT NULL CHECK (version > 0),
    parent_version integer,
    source_case_revision bigint NOT NULL CHECK (source_case_revision > 0),
    provenance text NOT NULL CHECK (provenance IN ('machine', 'human_edit')),
    body text NOT NULL CHECK (char_length(body) BETWEEN 1 AND 20000),
    text_sha256 bytea NOT NULL CHECK (text_sha256 = sha256(convert_to(body, 'UTF8'))),
    gate_passed boolean NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, case_id, kind, artifact_id, version),
    UNIQUE (tenant_id, case_id, kind, artifact_id, version, gate_passed),
    UNIQUE (tenant_id, case_id, kind, artifact_id, version, source_case_revision),
    FOREIGN KEY (tenant_id, case_id) REFERENCES clearauth_cases,
    FOREIGN KEY (tenant_id, case_id, kind, artifact_id, parent_version, source_case_revision)
        REFERENCES case_artifact_versions (tenant_id, case_id, kind, artifact_id, version, source_case_revision),
    CHECK ((version = 1 AND parent_version IS NULL AND provenance = 'machine')
        OR (version > 1 AND parent_version IS NOT NULL AND parent_version BETWEEN 1 AND version - 1))
);

CREATE TABLE case_artifact_reviews (
    tenant_id text NOT NULL,
    case_id uuid NOT NULL,
    attempt integer NOT NULL CHECK (attempt > 0),
    correlation_id varchar(200) NOT NULL CHECK (correlation_id = case_id::text || ':a' || attempt::text),
    kind text NOT NULL CHECK (kind = 'appeal_letter'),
    artifact_id uuid NOT NULL,
    draft_version integer NOT NULL CHECK (draft_version = 1),
    released_version integer,
    required_pass boolean NOT NULL DEFAULT true CHECK (required_pass),
    state text NOT NULL CHECK (state IN ('pending', 'released', 'superseded')),
    review_seq bigint NOT NULL CHECK (review_seq > 0),
    replaces_attempt integer CHECK (replaces_attempt > 0 AND replaces_attempt < attempt),
    superseded_by_attempt integer CHECK (superseded_by_attempt > attempt),
    parked_at timestamptz NOT NULL DEFAULT now(),
    scenario_id text NOT NULL CHECK (scenario_id ~ '^[a-z0-9-]{1,64}$'),
    drug varchar(200) NOT NULL,
    plan varchar(200) NOT NULL,
    diagnosis varchar(200) NOT NULL,
    denial_reason varchar(500) NOT NULL,
    criterion_labels varchar(500)[] NOT NULL CHECK (
        cardinality(criterion_labels) <= 64 AND COALESCE(array_ndims(criterion_labels), 1) = 1
        AND array_position(criterion_labels, NULL) IS NULL
        AND octet_length(array_to_string(criterion_labels, '')) <= 16384
    ),
    model_name varchar(200) NOT NULL,
    pa_resolution text NOT NULL CHECK (pa_resolution IN ('plan_id', 'drug_alias', 'generic', '')),
    retry_count integer NOT NULL CHECK (retry_count BETWEEN 0 AND 3),
    PRIMARY KEY (tenant_id, case_id, attempt),
    UNIQUE (tenant_id, correlation_id),
    UNIQUE (tenant_id, case_id, replaces_attempt),
    UNIQUE (tenant_id, case_id, attempt, replaces_attempt),
    FOREIGN KEY (tenant_id, case_id, replaces_attempt)
        REFERENCES case_artifact_reviews (tenant_id, case_id, attempt),
    FOREIGN KEY (tenant_id, case_id, superseded_by_attempt, attempt)
        REFERENCES case_artifact_reviews (tenant_id, case_id, attempt, replaces_attempt),
    UNIQUE (tenant_id, case_id, kind, artifact_id),
    UNIQUE (tenant_id, case_id, attempt, kind, artifact_id),
    FOREIGN KEY (tenant_id, case_id, kind, artifact_id, draft_version, required_pass)
        REFERENCES case_artifact_versions (tenant_id, case_id, kind, artifact_id, version, gate_passed),
    FOREIGN KEY (tenant_id, case_id, kind, artifact_id, released_version, required_pass)
        REFERENCES case_artifact_versions (tenant_id, case_id, kind, artifact_id, version, gate_passed),
    CHECK ((state = 'released') = (released_version IS NOT NULL)),
    CHECK ((state = 'superseded') = (superseded_by_attempt IS NOT NULL)),
    CHECK (released_version IS NULL OR released_version >= draft_version)
);

CREATE INDEX case_artifact_reviews_pending ON case_artifact_reviews (tenant_id, parked_at, case_id, attempt)
    WHERE state = 'pending';

CREATE TABLE case_artifact_review_events (
    tenant_id text NOT NULL,
    case_id uuid NOT NULL,
    attempt integer NOT NULL,
    kind text NOT NULL,
    artifact_id uuid NOT NULL,
    version integer NOT NULL,
    action text NOT NULL CHECK (action IN ('review_parked', 'edit_rejected', 'review_released', 'review_superseded')),
    gate_passed boolean NOT NULL CHECK (gate_passed = (action <> 'edit_rejected')),
    review_seq bigint NOT NULL CHECK (review_seq > 0),
    replacement_attempt integer CHECK (replacement_attempt > attempt),
    CHECK ((action = 'review_superseded') = (replacement_attempt IS NOT NULL)),
    FOREIGN KEY (tenant_id, case_id, replacement_attempt, attempt)
        REFERENCES case_artifact_reviews (tenant_id, case_id, attempt, replaces_attempt),
    actor_id text NOT NULL CHECK (actor_id ~ '^[A-Za-z0-9._:-]{1,128}$'),
    idempotency_key text NOT NULL CHECK (idempotency_key ~ '^[A-Za-z0-9._:-]{1,128}$'),
    command_sha256 bytea NOT NULL CHECK (octet_length(command_sha256) = 32),
    occurred_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, case_id, review_seq),
    UNIQUE (tenant_id, case_id, attempt, idempotency_key),
    FOREIGN KEY (tenant_id, case_id, attempt, kind, artifact_id)
        REFERENCES case_artifact_reviews (tenant_id, case_id, attempt, kind, artifact_id),
    FOREIGN KEY (tenant_id, case_id, kind, artifact_id, version, gate_passed)
        REFERENCES case_artifact_versions (tenant_id, case_id, kind, artifact_id, version, gate_passed)
);

CREATE UNIQUE INDEX case_artifact_review_once ON case_artifact_review_events (tenant_id, case_id, attempt, action)
    WHERE action IN ('review_parked', 'review_released', 'review_superseded');

CREATE FUNCTION reject_artifact_history_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'artifact_history_is_immutable' USING ERRCODE = '23514';
END;
$$;

CREATE TRIGGER case_artifact_versions_immutable BEFORE UPDATE OR DELETE OR TRUNCATE ON case_artifact_versions
    FOR EACH STATEMENT EXECUTE FUNCTION reject_artifact_history_change();
CREATE TRIGGER case_artifact_review_events_immutable BEFORE UPDATE OR DELETE OR TRUNCATE ON case_artifact_review_events
    FOR EACH STATEMENT EXECUTE FUNCTION reject_artifact_history_change();

-- A header advances only while pending; the original review context remains reproducible.
CREATE FUNCTION guard_artifact_review_update() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.state <> 'pending' OR NEW.review_seq <= OLD.review_seq
        OR (to_jsonb(NEW) - ARRAY['state', 'released_version', 'review_seq', 'superseded_by_attempt'])
        IS DISTINCT FROM (to_jsonb(OLD) - ARRAY['state', 'released_version', 'review_seq', 'superseded_by_attempt']) THEN
        RAISE EXCEPTION 'invalid_artifact_review_transition' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER case_artifact_review_update BEFORE UPDATE ON case_artifact_reviews
    FOR EACH ROW EXECUTE FUNCTION guard_artifact_review_update();
CREATE TRIGGER case_artifact_review_keep BEFORE DELETE OR TRUNCATE ON case_artifact_reviews
    FOR EACH STATEMENT EXECUTE FUNCTION reject_artifact_history_change();

-- Insert/update the header first, then insert its matching event.
CREATE FUNCTION match_artifact_review_event() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.review_seq <> (SELECT COALESCE(max(e.review_seq), 0) + 1
        FROM case_artifact_review_events e
        WHERE e.tenant_id = NEW.tenant_id AND e.case_id = NEW.case_id) THEN
        RAISE EXCEPTION 'invalid_review_sequence' USING ERRCODE = '23514';
    END IF;
    IF NEW.action = 'review_superseded' AND NOT EXISTS (
        SELECT 1 FROM case_artifact_review_events p
        WHERE (p.tenant_id,p.case_id,p.attempt,p.action,p.review_seq) =
              (NEW.tenant_id,NEW.case_id,NEW.replacement_attempt,'review_parked',NEW.review_seq - 1)
    ) THEN
        RAISE EXCEPTION 'supersede_before_replacement_park' USING ERRCODE = '23514';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM case_artifact_reviews h
        WHERE (h.tenant_id,h.case_id,h.attempt,h.review_seq) =
              (NEW.tenant_id,NEW.case_id,NEW.attempt,NEW.review_seq)
          AND CASE NEW.action
                WHEN 'review_parked' THEN h.state = 'pending' AND NEW.version = h.draft_version
                WHEN 'edit_rejected' THEN h.state = 'pending' AND NEW.version > h.draft_version
                WHEN 'review_released' THEN h.state = 'released' AND NEW.version = h.released_version
                WHEN 'review_superseded' THEN h.state = 'superseded' AND NEW.version = h.draft_version
                      AND NEW.replacement_attempt = h.superseded_by_attempt
              END
    ) THEN
        RAISE EXCEPTION 'review_event_header_mismatch' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER case_artifact_event_matches_header BEFORE INSERT ON case_artifact_review_events
    FOR EACH ROW EXECUTE FUNCTION match_artifact_review_event();

-- Check every transition, including intermediate changes to a header in one transaction.
CREATE FUNCTION require_artifact_review_event() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    expected_action text;
BEGIN
    expected_action := CASE WHEN TG_OP = 'INSERT' THEN 'review_parked'
        WHEN NEW.state = 'pending' THEN 'edit_rejected'
        WHEN NEW.state = 'released' THEN 'review_released' ELSE 'review_superseded' END;
    IF NOT EXISTS (SELECT 1 FROM case_artifact_review_events e
        WHERE (e.tenant_id,e.case_id,e.attempt,e.review_seq,e.action) =
              (NEW.tenant_id,NEW.case_id,NEW.attempt,NEW.review_seq,expected_action)) THEN
        RAISE EXCEPTION 'missing_review_transition_event' USING ERRCODE = '23514';
    END IF;
    IF TG_OP = 'INSERT' AND NEW.replaces_attempt IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM case_artifact_reviews old_hold
        WHERE (old_hold.tenant_id,old_hold.case_id,old_hold.attempt,old_hold.superseded_by_attempt) =
              (NEW.tenant_id,NEW.case_id,NEW.replaces_attempt,NEW.attempt)
    ) THEN
        RAISE EXCEPTION 'replacement_target_not_closed' USING ERRCODE = '23514';
    END IF;
    RETURN NULL;
END;
$$;

CREATE CONSTRAINT TRIGGER case_artifact_header_has_event
    AFTER INSERT OR UPDATE ON case_artifact_reviews DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION require_artifact_review_event();
