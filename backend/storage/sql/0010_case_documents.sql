ALTER TABLE clearauth_case_events
    DROP CONSTRAINT clearauth_case_events_action_check,
    DROP CONSTRAINT clearauth_case_events_tenant_id_case_id_action_key,
    ADD CHECK (action IN ('case_created', 'document_uploaded'));
CREATE UNIQUE INDEX one_case_creation ON clearauth_case_events (tenant_id, case_id)
    WHERE action = 'case_created';

CREATE TABLE case_documents (
    tenant_id text NOT NULL,
    case_id uuid NOT NULL,
    document_id uuid NOT NULL,
    data_origin text NOT NULL CHECK (data_origin = 'synthetic'),
    filename text NOT NULL CHECK (octet_length(filename) BETWEEN 1 AND 255),
    actor_id text NOT NULL CHECK (actor_id ~ '^[A-Za-z0-9._:-]{1,128}$'),
    created_at timestamptz NOT NULL DEFAULT now(),
    media_type text NOT NULL CHECK (media_type IN
        ('text/plain', 'application/pdf', 'image/png', 'image/jpeg', 'image/tiff')),
    payload bytea NOT NULL,
    byte_count integer NOT NULL CHECK (byte_count BETWEEN 1 AND 10485760 AND byte_count = octet_length(payload)),
    sha256 text NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    PRIMARY KEY (tenant_id, case_id, document_id),
    FOREIGN KEY (tenant_id, case_id) REFERENCES clearauth_cases (tenant_id, case_id)
);
CREATE TRIGGER case_documents_immutable BEFORE UPDATE OR TRUNCATE ON case_documents
    FOR EACH STATEMENT EXECUTE FUNCTION reject_artifact_history_change();
CREATE TRIGGER guarded_delete BEFORE DELETE ON case_documents
    FOR EACH ROW EXECUTE FUNCTION guard_case_history_delete();
