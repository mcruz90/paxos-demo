# ADR 0027 — Synthetic document files at case intake

T-40 extends the patient-scoped case API described by ADRs 0022 and 0025 and adopts the case lifecycle from ADR 0026. A client chooses a document UUID and sends one multipart file with an explicit synthetic data_origin declaration. The declaration records the source's assertion. It is required independently of the case mark.

Migration 0010 stores the file, its SHA-256 digest and display metadata together in case_documents. The approved synthetic limits are 10 MiB per file, 50 MiB per case, 100 pages per PDF and 255 UTF-8 bytes per filename. Content inspection admits unencrypted PDFs, JPEG, PNG, TIFF and UTF-8 text. Filenames are display values. [ADR 0029](0029-document-readings.md) adds separately requested text extraction and OCR. Reading rows are erased before the source files.

The writer takes the same tenant-scoped parent row lock as erasure before resolving document identity or computing total storage. Exact retries replay the first receipt. Conflicting bytes under the same ID return 409. The expiry clock stays anchored to case creation. Upload retries after erasure return the standard case-not-found 404.

Document rows are immutable. A single document cannot be deleted in this increment. The admin erasure route and retention sweep delete all document rows before the case row in the same transaction as the case tombstone. The row guard requires that tombstone to match the tenant, case and current transaction. File contents, filenames and digests stay out of tombstones.


## Upload attribution and inspection

Each new document records the authorized actor and transaction timestamp.
The same transaction appends one document_uploaded case event keyed by case
and document UUIDs. An exact retry produces no second event. Changing the
filename or payload under an existing ID returns 409.

The route checks patient access and case existence before reading the body.
It buffers one bounded multipart envelope and copies the file once from a
memory view. A separate process inspects PDF and image structure with an
eight-second timeout including startup. Each server process allows two concurrent
native inspections. A busy worker pool, timeout, or worker failure returns 503.
Only a busy pool includes Retry-After. Retrying the same bytes will not resolve
a persistent timeout or crash. The child receives only the required runtime
environment variables, and the service logs only the fixed inspection failure
code. The writer rechecks the panel grant and locks the case after inspection, so erasure or
revocation during inspection prevents persistence.

HTML and SVG can be accepted as UTF-8 text/plain. Any future download route
must send `X-Content-Type-Options: nosniff` and `Content-Disposition: attachment`.
