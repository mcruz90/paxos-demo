# Case intake and shared tokenization

The backend entry point is `etl.case_intake.CaseIntake.ingest`. It accepts
plain UTF-8 bytes and a trusted source-version ID on a case-local snapshot.
The caller supplies the known identity from the authorized case context.
Each successful call returns the prepared document and the next immutable
snapshot. A hold raises a reason code and returns neither.

## Source and token coordinates

The intake limit is 400,000 bytes and 100,000 Unicode code points before and
after sanitization. Line endings become LF. The sanitized text is the
canonical body and its SHA-256 covers its UTF-8 bytes. Excerpts use
zero-based, half-open Unicode code-point offsets into this body. Tokenized
text has its own offsets and must never supply canonical excerpt positions.

Shared tokens reuse an exact value within a token kind. Spelling or formatting
variants may receive separate tokens so that restoration preserves the source
text. Intake reserves literal token strings across snapshots. A document
containing a previously issued token holds without changing the prior table.
Trusted egress must call `restore`. It holds on unmapped tokens, malformed
tokens, and literal double-brace delimiters even when they were meant as
ordinary text. Token maps and canonical document bodies contain identifiers
and belong on the trusted data plane.

## Routing and holds

Sanitization and the deterministic residual-identifier check run before a
result is exposed. The classifier reads the canonical body. Only a first
denial enters the denial field extractor, which reads tokenized text.
Field extraction is heuristic and carries evidence quality per field.
The deterministic residual check looks for identifiers already known to the
case or detected during tokenization. Unrecognized identifiers in free text
remain a risk.

The existing denial-letter ETL also uses the shared sanitizer. Its text
sanitizer preserves ordinary characters such as the registered trademark
sign and checks folded text for instructions. Its PDF hidden-text check
continues to run separately.

Text intake runs in process and remains separate from the document reader.
Live classification, encrypted token-map storage, trusted egress wiring
and the provider-boundary gate are
follow-up work under [ADR 0014](adr/0014-phi-visibility-planes-tokenization.md).
Current appeal and initial-PA routes continue using their existing inputs.

## Provenance

The deterministic product code comes from `ports/clearauth` in the
clearauth-eval revision `8b18c4478f6976389f6dc7fea7335545a9e7d74d`.
The port uses the live document classifier, denial field extractor, sanitizer
and deterministic tokenization chain. The prescriber registry supports offline
entries only. The deterministic combiner checks the tokenized output once
and holds on residual identifiers. The proposed output screening and repair
from decision 0046 remain outside this path. The implementation has no
runtime harness dependency. Product tests use synthetic records and identities.


## Synthetic document files

A caller with write access to the patient case can upload a file with
`PUT /api/patients/{patient_ref}/cases/{case_id}/documents/{document_id}/file`.
Send a multipart `file` part and a `data_origin` part containing `synthetic`.
Choose the document UUID before the first attempt and reuse it on retry.
The response contains the original filename, detected media type, size and
SHA-256. A changed filename or payload returns 409. A retry after case erasure
returns 404. The stored file becomes eligible for deletion with its case.
Upload performs structural validation. Reading requires a separate request.
[ADR 0027](adr/0027-synthetic-document-files.md) records the limits and lifecycle.

## Reading stored files

Use `POST /api/patients/{patient_ref}/cases/{case_id}/documents/{document_id}/reading`
with a session, CSRF token and empty body. The response gives the reader version,
reading number, status, hold code, page count and ordered methods. Retries replay
the stored result. Both `read` and `held` return 200. Busy, timed out and failed
workers return 503. Only a busy response includes `Retry-After`.

GET on the same URL returns the stored result with `Cache-Control: no-store`.
A successful response includes `text`, `pages` and the OCR version if used.
Each page has a one-based number, method and zero-based half-open Unicode
offsets. Slice the canonical text from `start` to `end` to recover the page.
The two LF separators are outside those ranges. A citation identifies the
document, reader version and page within its authorized case. A hold contains
no text or partial page list.

Both routes check tenant, patient panel and case. Missing, foreign and erased
cases share the same 404 `case_not_found`. Authorized callers can distinguish
`document_not_found` from a GET before processing (`document_not_read`).
The reader stops before classification. [ADR 0029](adr/0029-document-readings.md)
describes extraction, isolation, limits, retention and visibility checks.
