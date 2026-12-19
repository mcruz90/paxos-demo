# ADR-0025: Human holds live in the case store; the graph is stateless per request

**Status:** Accepted (May, 2026-12-19; code merged 2026-12-08, T-36). May approved the implementation plan and migration 0008 on 2026-12-04 and confirmed the case-local sequence amendment on 2026-12-05. Supersedes ADR-0010 and amends ADR-0011.

## Context

Exception-tier appeals can wait for a person across worker restarts. Slice 7 needs a durable identity for the exact letter validated, approved, and eventually exported.

## Decision

LangGraph handles generation, streaming and synthesis retries within one request. A supplied case UUID must match the authenticated tenant, patient and database grant. Unbound exception calls receive a terminal error. A bound exception persists its passing draft, review header and event in one transaction under the authorized case lock. Each transition advances a gap-free, case-local review sequence. The case input revision stays stable. The stream reports the hold after commit.

Resume reauthorizes and locks the case. A changed letter receives a new version and passes through the generation gatekeeper. Rejection keeps the candidate and leaves the original passing draft available. Approval releases the exact validated version. Committed pending headers supply the authorized queue. Audit records continue to describe generation and review. The queue requires a tenant-scoped identity and checks current patient-panel membership. A platform bearer token alone receives HTTP 403. Successful list responses carry Cache-Control: no-store because drug, plan, case reference and time can disclose treatment activity.

A bound generation request may name a lower attempt with `replaces_attempt`. Parking the replacement and superseding the named pending hold commit together as consecutive events. A missing, stale or closed target aborts the new park. Omitting the target preserves other holds. The park receipt fingerprints the target and replays before checking its current state.

## Consequences

- **Input freshness.** Review transitions and discovery attach/remove preserve the input revision. The original draft and its edits retain their source revision. No current product command advances the input revision. A future input-changing command must coordinate with discovery and the revision-bound assessment fixtures.

- **Retention and erasure.** Artifact versions and review events are immutable. There is no delete or purge path for retained clinical text, including rejected edits. A case with letters cannot be deleted. May owns W-13 to decide jurisdiction-specific retention and erasure before real patient data is used.
- **Cutover.** Drain or reconcile every existing in-memory hold while its original worker is running. Restart loses those holds and the migration cannot recover them. New holds survive process restart.
- **Slice 7.** Adding an artifact kind requires a migration to alter the kind checks on versions and reviews. Bind later evidence manifests, assessment and token-map versions, validator versions and rendered export digests to the exact immutable version and its approval event. Today's verdict applies to letter text.
- **Operations.** Parking, queue listing and release depend on PostgreSQL. A lost stream may follow a successful commit. A retry uses the durable receipt and command fingerprint to prevent duplicate history.
- **Audit timing on replay.** If replay rebuilds a missing `:resume` audit record, its `timestamp` records when that audit record was rebuilt. Its `duration_ms` measures terminal-event handling during replay. Use the immutable `review_released` event’s `occurred_at` for the recorded release time. The original request duration cannot be recovered from that event.
