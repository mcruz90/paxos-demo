-- NULL preserves omitted roles on legacy attachments and their command replays.
ALTER TABLE discovery_attachments
    ADD COLUMN requested_role text CHECK (requested_role IN ('patient_evidence', 'context_only'));
