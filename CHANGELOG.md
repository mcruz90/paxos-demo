# Changelog

## Unreleased

Case creation and text ingest now require an explicit synthetic origin. Tenant admins can erase a case and its stored history. The retention CLI expires synthetic cases after the tenant's configured period, with a 30-day default. ADR 0026 describes process-local audit retention.
