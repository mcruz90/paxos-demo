# Changelog

## Unreleased

ADR 0005 has an amendment (2026-12-19): `demo` is the presentation branch with the live code, and `main` is brought up to date from `demo` (PR #44, T-51).

Case creation and text ingest now require an explicit synthetic origin. Tenant admins can erase a case and its stored history. The retention CLI expires synthetic cases after the tenant's configured period, with a 30-day default. ADR 0026 describes process-local audit retention.

Patient-scoped file intake now accepts synthetic documents with retry-safe IDs. A new file records a document_uploaded event. Reusing its ID with a changed filename returns 409. PDF and image inspection returns 503 when busy, when it times out (previously 422), or when the worker fails. Explicit erasure and retention expiry remove the files with their case. See ADR 0027.
