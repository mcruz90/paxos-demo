# Changelog

## Unreleased

Case creation and text ingest now require an explicit synthetic origin. Tenant admins can erase a case and its stored history. The retention CLI expires synthetic cases after the tenant's configured period, with a 30-day default. ADR 0026 describes process-local audit retention.

Patient-scoped file intake now accepts synthetic documents with retry-safe IDs. A new file records a document_uploaded event. Reusing its ID with a changed filename returns 409. PDF and image inspection returns 503 when busy, when it times out (previously 422), or when the worker fails. Explicit erasure and retention expiry remove the files with their case. See ADR 0027.

### Documentation
- ADR 0005 has a proposed amendment (2026-12-19, not yet accepted by May): the original split stands. `main` should hold the latest live code; `demo` is the presentation branch on fixtures. PR #44 (T-51, open) brings `main` up to date. Three open questions (target branch, sync, live calls on `demo`) wait for May.
