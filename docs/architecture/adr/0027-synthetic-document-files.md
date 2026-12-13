# ADR 0027 — Synthetic document files at case intake

T-40 extends the patient-scoped case API described by ADRs 0022 and 0025 and adopts the case lifecycle from ADR 0026. A client chooses a document UUID and sends one multipart file with an explicit synthetic data_origin declaration. The declaration records the source's assertion. It is required independently of the case mark.

Migration 0010 stores the file, its SHA-256 digest and display metadata together in case_documents. The approved synthetic limits are 10 MiB per file, 50 MiB per case, 100 pages per PDF and 255 UTF-8 bytes per filename. Content inspection admits unencrypted PDFs, JPEG, PNG, TIFF and UTF-8 text. Filenames are display values. T-41 owns text extraction and OCR.

The writer takes the same tenant-scoped parent row lock as erasure before resolving document identity or computing total storage. Exact retries replay the first receipt. Conflicting bytes under the same ID return 409. The expiry clock stays anchored to case creation. Upload retries after erasure return the standard case-not-found 404.

Document rows are immutable. A single document cannot be deleted in this increment. The admin erasure route and retention sweep delete all document rows before the case row in the same transaction as the case tombstone. The row guard requires that tombstone to match the tenant, case and current transaction. File contents, filenames and digests stay out of tombstones.
