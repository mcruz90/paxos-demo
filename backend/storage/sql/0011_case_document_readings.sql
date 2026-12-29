CREATE TABLE case_document_readings (
    tenant_id text NOT NULL,
    case_id uuid NOT NULL,
    document_id uuid NOT NULL,
    reader_version integer NOT NULL CHECK (reader_version > 0),
    reading_number bigint GENERATED ALWAYS AS IDENTITY UNIQUE,
    source_sha256 text NOT NULL CHECK (source_sha256 ~ '^[0-9a-f]{64}$'),
    status text NOT NULL CHECK (status IN ('read', 'held')),
    hold_code text CHECK (hold_code IN ('no_text', 'hidden_text', 'unsafe_text', 'unstable_text',
        'unreadable_page', 'too_many_scanned_pages', 'page_too_large', 'text_too_large')),
    page_count integer NOT NULL CHECK (page_count >= 0),
    pages jsonb NOT NULL CHECK (jsonb_typeof(pages) = 'array'),
    body text,
    text_sha256 text CHECK (text_sha256 ~ '^[0-9a-f]{64}$'),
    ocr_version text,
    actor_id text NOT NULL CHECK (actor_id ~ '^[A-Za-z0-9._:-]{1,128}$'),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, case_id, document_id, reader_version),
    FOREIGN KEY (tenant_id, case_id, document_id)
        REFERENCES case_documents (tenant_id, case_id, document_id),
    CHECK (
        (status = 'read' AND hold_code IS NULL AND body IS NOT NULL
         AND char_length(body) BETWEEN 1 AND 1000000 AND text_sha256 IS NOT NULL
         AND page_count BETWEEN 1 AND 100 AND jsonb_array_length(pages) = page_count)
        OR (status = 'held' AND hold_code IS NOT NULL AND body IS NULL
            AND text_sha256 IS NULL AND pages = '[]'::jsonb)
    )
);
CREATE TRIGGER case_readings_immutable BEFORE UPDATE OR TRUNCATE ON case_document_readings
    FOR EACH STATEMENT EXECUTE FUNCTION reject_artifact_history_change();
CREATE TRIGGER guarded_delete BEFORE DELETE ON case_document_readings
    FOR EACH ROW EXECUTE FUNCTION guard_case_history_delete();
