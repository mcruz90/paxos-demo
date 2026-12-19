# ADR 0026 — Synthetic data origin, tenant retention and case erasure

Status: Accepted (May, 2026-12-19; merged in PR #42). Amends ADR 0025 consequence (a) and ADR 0011.

## Decision

Case creation and text ingest require an explicit synthetic data origin. Migration 0009 marks existing cases synthetic because the system has only used synthetic data. It removes the migration default so every subsequent writer must declare origin. T-40 owns document persistence and its origin field.

Tenant retention is measured from case creation in fixed 24-hour periods. A missing policy means 30 days. Supported overrides range from 1 to 365 days. Operators can run one bounded batch with an explicit DATABASE_URL and python -m storage.retention_sweep. The operator controls scheduling. Workers skip locked cases for a subsequent sweep.

Tenant admins can erase an assigned patient's case. The transaction locks the case, writes one text-free tombstone and deletes versions, review history, discovery records, events and the case. Migration 0009 keeps history updates and truncation guarded and permits deletion of protected rows only with a matching tombstone from the current transaction. The application and migration runner currently share the owner role.

Only the originating tenant admin can replay the original request UUID for the same tenant and case. The tombstone contains tenant_id, case_id, request_id, actor_id, reason, erased_at and erasure_xact. Expiry has no actor or request UUID. A replay requires no patient reference. The receipt survives erasure and stays outside the review queue.

The route clears matching in-memory audit records in the serving process after database commit. Cleanup matches correlation IDs beginning with the persisted case UUID followed by :a, within the same tenant. Records derived from a different client case_ref or a fallback scenario_id remain in memory because they cannot be linked to that UUID. A standalone CLI cannot purge a running server's in-memory audit store. Other server processes also keep their own audit records until restart. Backups and legal holds are outside this decision.

## Audit write failures

Persistent audit stores must wrap driver write failures in `AuditWriteError`. The stream returns a sanitized terminal error and logs only the correlation ID and exception type. Errors from `build_record` and unexpected exceptions from the store propagate to the caller.
