# Changelog

## Unreleased

Case creation and text ingest now require an explicit synthetic origin. Tenant admins can erase a case and its stored history. The retention CLI expires synthetic cases after the tenant's configured period, with a 30-day default. ADR 0026 describes process-local audit retention.

Patient-scoped file intake now accepts synthetic documents with retry-safe IDs. A new file records a document_uploaded event. Reusing its ID with a changed filename returns 409. PDF and image inspection returns 503 when busy, when it times out (previously 422), or when the worker fails. Explicit erasure and retention expiry remove the files with their case. See ADR 0027.

ADR statuses settled (May, 2026-12-19): ADRs 0022, 0025, 0026 and 0027 are Accepted; ADR-0010 is superseded by ADR-0025; the ADR index lists 0026 and 0027.

Docs drift fixes (NC-259): the roadmap and sprint plan say ADR-0025 replaced the in-memory checkpointer; CLAUDE.md Durability names the PostgreSQL case store and the in-memory audit list; PLAN-T36-0008-amend.md moved to docs/architecture/plans/.
