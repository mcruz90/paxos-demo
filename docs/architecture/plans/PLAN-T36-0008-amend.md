# T-36 amendment to migration 0008

**Revised for Claude’s re-check and May’s DDL confirmation, December 5, 2026.** May approved drafting an amendment that separates review history from case inputs and makes replacement explicit. This document contains the proposed complete SQL. The uncommitted product migration still has SHA-256 `717b45076125907b68777cd2b13b7a6465cdbc5b600baaa652f5d407a81428fe`. No part of this draft has been applied or tested.

## Two revisions with different owners

| Value | Meaning and writer |
| --- | --- |
| `clearauth_cases.revision` | Version of the case inputs. After this amendment no product command advances it. D1 keeps discovery attach/remove outside input changes for this amendment. Revisit their versioning in a follow-up. Review commands never update it. |
| `case_artifact_versions.source_case_revision` | Input revision used to generate or validate this exact version. Bind snapshots it before synthesis. Park checks it under lock. A pending resume compares the locked case revision to the **original draft version's** source revision, read via the header's draft FK. The parent FK enforces the same source revision on accepted and rejected edits (C10). |
| `case_artifact_review_events.review_seq` | Case-local order of committed review transitions across all attempts. The first transition is 1. The primary key is (tenant, case, sequence). |
| `case_artifact_reviews.review_seq` | Sequence of this attempt's last committed transition. Two open attempts can have different values. The lower value does not make either hold stale. |

Keep migration 0002, its case-created event reader, artifact content hashes, immutable history and clinical-text bounds. Do not translate case revisions by subtracting event counts. Current T-36 dependencies to change after approval are review SQL queries, repository/service lock and replay logic, graph binding, the generate request/contract, review tests, migration checksum, and the affected architecture docs. Preserve the existing queue ACL, metadata projection and cache rules. L2 remains separate.

## Command and transaction semantics

1. **Explicit target.** Propose optional `replaces_attempt` on the bound generate request, an integer within 1..2147483647 strictly below the new client attempt (D3/C8). Park time does not determine age. Interpret it only within the authenticated tenant and bound case UUID. Reject a target without case_id in request validation before `_authorized_binding` can return `None`. Include the normalized target (including omission) in the park command fingerprint. A target must already be a pending hold when the new exception is ready to park. Under D2 a stale, released, superseded, missing or foreign target aborts the whole park with a bounded error. Use an indistinguishable unavailable-target error for missing and foreign targets. Discard the new draft and permit retry of the same attempt. For a pending target named on a routine/complex generation, D4/C11 requires a successful terminal event explicitly stating that the target is still pending. This path creates no hold and replaces nothing. A newer attempt with no target leaves all prior holds alone.
2. **Lock order.** For bind, park, and resume, resolve the patient in the authenticated tenant. When only a correlation is supplied, use a scoped, nonlocking case lookup to find the patient. Acquire the existing transaction-held panel/principal grant locks first (`resolve_case_access`, shared locks). Then lock the case with `WHERE tenant_id=%s AND patient_ref=%s AND case_id=%s FOR UPDATE` and verify the input revision (C3). Resume uses the same scoped lock after the nonlocking patient lookup and grant check. A PAT-X grant cannot lock PAT-Y’s case. Acquire any existing affected header rows in ascending attempt order before modifying them; the parent lock also serializes creation of a missing header. Use this order consistently with discovery's grant-then-case write path. Never lock a foreign tenant's case, or hold a transaction over LLM synthesis. Bind is provisional. Reauthorize and reacquire locks at park. First reproduce the current mid-synthesis revocation bug with R3. In `agents/graph.py:121–125` catch both `ReviewError` and `CaseAccessDenied` from park, returning the bounded `case_not_found` ErrorEvent for access loss and preserving bounded review errors (C4).
3. **Allocate under that case lock.** Set READ COMMITTED explicitly on the psycopg review connection immediately after connecting, before its first statement including the identity SELECT in storage/connection.py (C9). In a subsequent statement on the same connection after the case lock, read the largest committed event sequence for this tenant/case (descending PK scan, limit 1; zero if absent). Allocate its successor using bigint arithmetic. Allocate two consecutive values for explicit replacement. Every allocating path follows this protocol; the PK rejects duplicates. Rollback publishes no number or state. Never compute MAX before the lock, use wall-clock order, or treat artifact version/attempt as the review sequence.
4. **Ordinary transitions.** Park inserts the immutable passing draft plus pending header at S and the `review_parked` event at S. A changed candidate gets its own immutable version. Rejection advances only the pending header and writes `edit_rejected`; successful release advances it to released, with the exact passing version and `review_released` event. Unchanged approval reuses the passing draft. Header changes and their events commit together, before emitting the terminal response. Database triggers pair every inserted or updated header with exactly one event of the prescribed action at its sequence. The writer checks freshness. The event BEFORE INSERT trigger enforces next-in-sequence insertion for the case (C2).
5. **Explicit replacement.** After reauthorization, check for an existing matching park receipt **before** demanding the target still be pending. For a fresh command, lock and validate the target, insert the replacement as pending at S and write its park event. Then advance exactly the named older header to `superseded` at S+1, set `superseded_by_attempt`, and append `review_superseded` with the new attempt, original draft version, the replacement park actor as `actor_id`, its park fingerprint as `command_sha256`, and the fixed reserved `idempotency_key` `supersede` (C6). Client keys occupy `edit:<hex>` and `approve:<hex>` namespaces and park uses `park`. Here `gate_passed` describes that original draft's stored verdict; supersession is an administrative close, never a new validation or release. Both transitions share the transaction. The database checks that the links agree in both directions. Other holds stay pending; a replacement can itself later be explicitly replaced.
6. **Retries and races.** Preserve the original park receipt and actor-bound release replay. Identical commands replay their original terminal with no allocations or mutations, including a park replay after its target has closed. A replayed historical park receipt does not certify current pending status. A superseded hold stays out of the queue. In `resume()`, branch explicitly on superseded before `decide()` and return a bounded `ReviewError` so the guard’s 23514 never reaches the client path (C7). Recheck the receipt and terminal state under the case lock at finalization even when the input revision is unchanged: a late identical producer returns its historical receipt; a different fingerprint conflicts; neither reopens the header. A never-parked attempt cannot be named as an already-pending target. Two competing replacements of the same target have one winner; a target released first cannot be replaced. Any failure rolls back versions, both headers, links and events. Durable history survives restart. Audit-record deduplication keeps its existing in-process scope.

## Assessment and discovery

H1 is resolved by checking the captured case **input** revision for pending work: independently parked a1 and a2 remain actionable through review-only changes. For M1, the physical input revision returned by `storage/case_repository.py` remains stable across review operations. Thus both seeded revision-1 bindings in `cases/assessment_sources.py:41–44` continue to resolve after a park, edit, release or replacement. Keep both strict checks in discovery: `storage/discovery.py:check_revision` for caller expectations and the stored search revision checked by `storage/discovery_commands.py:_attach`. Exact receipt matching stays intact. After D1, only test SQL advances the input revision today (C5). Such a change still rejects stale binds, pending resumes, old search results and stale attach/remove commands. Never broaden a revision-1 fixture binding to cover arbitrary later input versions.

**I3 documentation follow-up after approval.** Update the appeal diagram and park/resume description in `docs/architecture/05-state-lifecycle.md`, especially lines 126–135. Show the exception hold committing to the case store before the terminal event, resume in a separate authorized transaction, and closure of the explicitly named older hold. Remove the old `interrupt()` and `thread_id` checkpoint flow.

## Full proposed 0008 SQL

```sql
-- Letter and package work shares one version identity across review and export.
CREATE TABLE case_artifact_versions (
    tenant_id text NOT NULL,
    case_id uuid NOT NULL,
    kind text NOT NULL CHECK (kind IN ('appeal_letter')),
    artifact_id uuid NOT NULL,
    version integer NOT NULL CHECK (version > 0),
    parent_version integer,
    source_case_revision bigint NOT NULL CHECK (source_case_revision > 0),
    provenance text NOT NULL CHECK (provenance IN ('machine', 'human_edit')),
    body text NOT NULL CHECK (char_length(body) BETWEEN 1 AND 20000),
    text_sha256 bytea NOT NULL CHECK (text_sha256 = sha256(convert_to(body, 'UTF8'))),
    gate_passed boolean NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, case_id, kind, artifact_id, version),
    UNIQUE (tenant_id, case_id, kind, artifact_id, version, gate_passed),
    UNIQUE (tenant_id, case_id, kind, artifact_id, version, source_case_revision),
    FOREIGN KEY (tenant_id, case_id) REFERENCES clearauth_cases,
    FOREIGN KEY (tenant_id, case_id, kind, artifact_id, parent_version, source_case_revision)
        REFERENCES case_artifact_versions (tenant_id, case_id, kind, artifact_id, version, source_case_revision),
    CHECK ((version = 1 AND parent_version IS NULL AND provenance = 'machine')
        OR (version > 1 AND parent_version IS NOT NULL AND parent_version BETWEEN 1 AND version - 1))
);

CREATE TABLE case_artifact_reviews (
    tenant_id text NOT NULL,
    case_id uuid NOT NULL,
    attempt integer NOT NULL CHECK (attempt > 0),
    correlation_id varchar(200) NOT NULL CHECK (correlation_id = case_id::text || ':a' || attempt::text),
    kind text NOT NULL CHECK (kind = 'appeal_letter'),
    artifact_id uuid NOT NULL,
    draft_version integer NOT NULL CHECK (draft_version = 1),
    released_version integer,
    required_pass boolean NOT NULL DEFAULT true CHECK (required_pass),
    state text NOT NULL CHECK (state IN ('pending', 'released', 'superseded')),
    review_seq bigint NOT NULL CHECK (review_seq > 0),
    replaces_attempt integer CHECK (replaces_attempt > 0 AND replaces_attempt < attempt),
    superseded_by_attempt integer CHECK (superseded_by_attempt > attempt),
    parked_at timestamptz NOT NULL DEFAULT now(),
    scenario_id text NOT NULL CHECK (scenario_id ~ '^[a-z0-9-]{1,64}$'),
    drug varchar(200) NOT NULL,
    plan varchar(200) NOT NULL,
    diagnosis varchar(200) NOT NULL,
    denial_reason varchar(500) NOT NULL,
    criterion_labels varchar(500)[] NOT NULL CHECK (
        cardinality(criterion_labels) <= 64 AND COALESCE(array_ndims(criterion_labels), 1) = 1
        AND array_position(criterion_labels, NULL) IS NULL
        AND octet_length(array_to_string(criterion_labels, '')) <= 16384
    ),
    model_name varchar(200) NOT NULL,
    pa_resolution text NOT NULL CHECK (pa_resolution IN ('plan_id', 'drug_alias', 'generic', '')),
    retry_count integer NOT NULL CHECK (retry_count BETWEEN 0 AND 3),
    PRIMARY KEY (tenant_id, case_id, attempt),
    UNIQUE (tenant_id, correlation_id),
    UNIQUE (tenant_id, case_id, replaces_attempt),
    UNIQUE (tenant_id, case_id, attempt, replaces_attempt),
    FOREIGN KEY (tenant_id, case_id, replaces_attempt)
        REFERENCES case_artifact_reviews (tenant_id, case_id, attempt),
    FOREIGN KEY (tenant_id, case_id, superseded_by_attempt, attempt)
        REFERENCES case_artifact_reviews (tenant_id, case_id, attempt, replaces_attempt),
    UNIQUE (tenant_id, case_id, kind, artifact_id),
    UNIQUE (tenant_id, case_id, attempt, kind, artifact_id),
    FOREIGN KEY (tenant_id, case_id, kind, artifact_id, draft_version, required_pass)
        REFERENCES case_artifact_versions (tenant_id, case_id, kind, artifact_id, version, gate_passed),
    FOREIGN KEY (tenant_id, case_id, kind, artifact_id, released_version, required_pass)
        REFERENCES case_artifact_versions (tenant_id, case_id, kind, artifact_id, version, gate_passed),
    CHECK ((state = 'released') = (released_version IS NOT NULL)),
    CHECK ((state = 'superseded') = (superseded_by_attempt IS NOT NULL)),
    CHECK (released_version IS NULL OR released_version >= draft_version)
);

CREATE INDEX case_artifact_reviews_pending ON case_artifact_reviews (tenant_id, parked_at, case_id, attempt)
    WHERE state = 'pending';

CREATE TABLE case_artifact_review_events (
    tenant_id text NOT NULL,
    case_id uuid NOT NULL,
    attempt integer NOT NULL,
    kind text NOT NULL,
    artifact_id uuid NOT NULL,
    version integer NOT NULL,
    action text NOT NULL CHECK (action IN ('review_parked', 'edit_rejected', 'review_released', 'review_superseded')),
    gate_passed boolean NOT NULL CHECK (gate_passed = (action <> 'edit_rejected')),
    review_seq bigint NOT NULL CHECK (review_seq > 0),
    replacement_attempt integer CHECK (replacement_attempt > attempt),
    CHECK ((action = 'review_superseded') = (replacement_attempt IS NOT NULL)),
    FOREIGN KEY (tenant_id, case_id, replacement_attempt, attempt)
        REFERENCES case_artifact_reviews (tenant_id, case_id, attempt, replaces_attempt),
    actor_id text NOT NULL CHECK (actor_id ~ '^[A-Za-z0-9._:-]{1,128}$'),
    idempotency_key text NOT NULL CHECK (idempotency_key ~ '^[A-Za-z0-9._:-]{1,128}$'),
    command_sha256 bytea NOT NULL CHECK (octet_length(command_sha256) = 32),
    occurred_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, case_id, review_seq),
    UNIQUE (tenant_id, case_id, attempt, idempotency_key),
    FOREIGN KEY (tenant_id, case_id, attempt, kind, artifact_id)
        REFERENCES case_artifact_reviews (tenant_id, case_id, attempt, kind, artifact_id),
    FOREIGN KEY (tenant_id, case_id, kind, artifact_id, version, gate_passed)
        REFERENCES case_artifact_versions (tenant_id, case_id, kind, artifact_id, version, gate_passed)
);

CREATE UNIQUE INDEX case_artifact_review_once ON case_artifact_review_events (tenant_id, case_id, attempt, action)
    WHERE action IN ('review_parked', 'review_released', 'review_superseded');

CREATE FUNCTION reject_artifact_history_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'artifact_history_is_immutable' USING ERRCODE = '23514';
END;
$$;

CREATE TRIGGER case_artifact_versions_immutable BEFORE UPDATE OR DELETE OR TRUNCATE ON case_artifact_versions
    FOR EACH STATEMENT EXECUTE FUNCTION reject_artifact_history_change();
CREATE TRIGGER case_artifact_review_events_immutable BEFORE UPDATE OR DELETE OR TRUNCATE ON case_artifact_review_events
    FOR EACH STATEMENT EXECUTE FUNCTION reject_artifact_history_change();

-- A header advances only while pending; the original review context remains reproducible.
CREATE FUNCTION guard_artifact_review_update() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.state <> 'pending' OR NEW.review_seq <= OLD.review_seq
        OR (to_jsonb(NEW) - ARRAY['state', 'released_version', 'review_seq', 'superseded_by_attempt'])
        IS DISTINCT FROM (to_jsonb(OLD) - ARRAY['state', 'released_version', 'review_seq', 'superseded_by_attempt']) THEN
        RAISE EXCEPTION 'invalid_artifact_review_transition' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER case_artifact_review_update BEFORE UPDATE ON case_artifact_reviews
    FOR EACH ROW EXECUTE FUNCTION guard_artifact_review_update();
CREATE TRIGGER case_artifact_review_keep BEFORE DELETE OR TRUNCATE ON case_artifact_reviews
    FOR EACH STATEMENT EXECUTE FUNCTION reject_artifact_history_change();

-- Insert/update the header first, then insert its matching event.
CREATE FUNCTION match_artifact_review_event() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.review_seq <> (SELECT COALESCE(max(e.review_seq), 0) + 1
        FROM case_artifact_review_events e
        WHERE e.tenant_id = NEW.tenant_id AND e.case_id = NEW.case_id) THEN
        RAISE EXCEPTION 'invalid_review_sequence' USING ERRCODE = '23514';
    END IF;
    IF NEW.action = 'review_superseded' AND NOT EXISTS (
        SELECT 1 FROM case_artifact_review_events p
        WHERE (p.tenant_id,p.case_id,p.attempt,p.action,p.review_seq) =
              (NEW.tenant_id,NEW.case_id,NEW.replacement_attempt,'review_parked',NEW.review_seq - 1)
    ) THEN
        RAISE EXCEPTION 'supersede_before_replacement_park' USING ERRCODE = '23514';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM case_artifact_reviews h
        WHERE (h.tenant_id,h.case_id,h.attempt,h.review_seq) =
              (NEW.tenant_id,NEW.case_id,NEW.attempt,NEW.review_seq)
          AND CASE NEW.action
                WHEN 'review_parked' THEN h.state = 'pending' AND NEW.version = h.draft_version
                WHEN 'edit_rejected' THEN h.state = 'pending' AND NEW.version > h.draft_version
                WHEN 'review_released' THEN h.state = 'released' AND NEW.version = h.released_version
                WHEN 'review_superseded' THEN h.state = 'superseded' AND NEW.version = h.draft_version
                      AND NEW.replacement_attempt = h.superseded_by_attempt
              END
    ) THEN
        RAISE EXCEPTION 'review_event_header_mismatch' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER case_artifact_event_matches_header BEFORE INSERT ON case_artifact_review_events
    FOR EACH ROW EXECUTE FUNCTION match_artifact_review_event();

-- Check every transition, including intermediate changes to a header in one transaction.
CREATE FUNCTION require_artifact_review_event() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    expected_action text;
BEGIN
    expected_action := CASE WHEN TG_OP = 'INSERT' THEN 'review_parked'
        WHEN NEW.state = 'pending' THEN 'edit_rejected'
        WHEN NEW.state = 'released' THEN 'review_released' ELSE 'review_superseded' END;
    IF NOT EXISTS (SELECT 1 FROM case_artifact_review_events e
        WHERE (e.tenant_id,e.case_id,e.attempt,e.review_seq,e.action) =
              (NEW.tenant_id,NEW.case_id,NEW.attempt,NEW.review_seq,expected_action)) THEN
        RAISE EXCEPTION 'missing_review_transition_event' USING ERRCODE = '23514';
    END IF;
    IF TG_OP = 'INSERT' AND NEW.replaces_attempt IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM case_artifact_reviews old_hold
        WHERE (old_hold.tenant_id,old_hold.case_id,old_hold.attempt,old_hold.superseded_by_attempt) =
              (NEW.tenant_id,NEW.case_id,NEW.replaces_attempt,NEW.attempt)
    ) THEN
        RAISE EXCEPTION 'replacement_target_not_closed' USING ERRCODE = '23514';
    END IF;
    RETURN NULL;
END;
$$;

CREATE CONSTRAINT TRIGGER case_artifact_header_has_event
    AFTER INSERT OR UPDATE ON case_artifact_reviews DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION require_artifact_review_event();
```

## RED and control acceptance cases (C12)

After May confirms, capture failures on the prior behavior and record already-passing controls separately. For C1 rewrite `backend/tests/integration/test_appeal_review_replay.py:105–114`: park 51 distinct attempts sequentially through the normal park path, each with a distinct artifact, version-1 draft and matching event. Retain the oldest-fifty ordering assertion.

- R1. **RED** Use three connections and barriers for discovery, review and a multi-row revoker. Discovery holds a shared grant on m2. The revoker deletes m1 and waits to delete m2. Under the old order review holds the case and needs m1 while discovery needs the case. Observe a deadlock abort under the old order. Require no deadlock abort and correct authorization outcomes under grant-first locking.
- R2. **RED** A caller with a grant for PAT-X who names PAT-Y's case gets `case_not_found`, and a second connection can `FOR UPDATE NOWAIT` PAT-Y's row during the call.
- R3. **RED** Revocation between `bind()` and `park()`: bounded `case_not_found` ErrorEvent, no hold, no internal-error log.
- R4. **RED** Sign-off on a superseded hold returns a bounded `ReviewError`; the queue excludes it.
- R5. **RED** Same attempt and request with a different `replaces_attempt`: fingerprint conflict.
- R6. **RED** `replaces_attempt >= attempt` and `<= 0`: rejected.
- R7. **RED** Replace a target that already has `edit_rejected` history.
- R8. **RED** The supersede key cannot collide with any client key on the target.
- R9. **RED** Direct-SQL negatives: header inserted as `released` or `superseded`; update of `replaces_attempt`; event at a sequence with no matching header; out-of-order or gapped sequence (C2); `artifact_id` reused across attempts; `draft_version <> 1` (C1); second header naming the same target. Also stage replacement header a3 at S+1 and superseded header a1 at S in one transaction. Inserting the supersede event for a1 at S before the park event for a3 at S+1 must immediately raise supersede_before_replacement_park (23514). After rollback, a1 remains pending and a3 is absent.
- R10. **RED** Edit versions carry the parent's `source_case_revision` (C10).
- R11. **RED** Set a dedicated disposable test role default_transaction_isolation to repeatable read before opening fresh connections. Verify an unpinned connection sees repeatable read. Open a normal review connection as that role and assert current_setting('transaction_isolation') equals read committed in its first transaction (C9).
- R12. **RED** Explicit replacement leaves `clearauth_cases.revision`, the discovery results and `/assessment` unchanged for both seeded fixtures.
- R13. **RED** Two competing replacements (a2 and a3 both name a1) on separate connections: exactly one wins.
- R14. **CONTROL** Two producers of the same attempt both bind before either parks, at an unchanged revision, with identical and with conflicting fingerprints: replay or conflict, never a PK driver error.
- R15. **RED** Replay of a3 (`replaces_attempt = 1`) after a1 is superseded, and after a3 is itself released or superseded.
- R16. **CONTROL** Release replay after a real input revision advance: the original actor gets the replay; a different actor is refused.
- R17. **RED** `replaces_attempt` with no case binding is rejected; with a routine/complex result there is no hold, the target stays pending, and the terminal event follows D4.
- R18. **CONTROL** After a test-SQL revision advance: attach of a result searched at revision 1 with `expected_revision = 2` gets 409 `stale_case_revision` from `_attach` (`storage/discovery_commands.py:60`); `/assessment` on both fixtures reports `sources` as a blocker.

## NC-54 local migration history

Yes. The December 4 DDL verification in `.local/coord/mail/to-claude.md` records applying the original 0008 in a disposable PostgreSQL schema, an empty second apply and schema absence after rollback. On December 5 a read-only catalog and ledger check on the running local `clearauth-demo-live-postgres-1` cluster found zero version-0008 rows in `clearauth_integration.public.clearauth_schema_migrations` and no visible migration ledger in `postgres`. Those were its two connectable non-template databases. This inventory covers that cluster only.

## Review and verification order

- The three independent reviews of the previous plan are complete. Claude re-checks this revised plan and hash, then May confirms the exact proposed DDL. Only then begin RED, followed by implementation.
- **After approval, RED first:** capture assessment, source IDs and discovery results for both seeded fixtures. Park and review, then require identical inputs/results and input revision. Attach a result searched before park; separately advance the actual input revision and require stale attachment, removal, pending resume and in-flight generation to be refused. Keep nonreview receipt replay semantics intact.
- Park independent a1/a2, approve or reject one, and successfully review the other. Park a3 naming only a1: verify two consecutive same-case events, both links, a1 excluded from queue and barred from release, a2 untouched. Exercise chains, unknown and cross-case targets, already-closed targets, matching retries, conflicting fingerprints, and a late older producer attempting to finalize after supersession.
- Use separate PostgreSQL connections for simultaneous parks, edit/release and replace/release races, panel revocation, and identical retries. Assert strictly ordered per-case event numbers, no cross-tenant relation, one event per header transition, stable parent input revision and preserved version counts. Inject failures between the two transitions and before commit; assert no partial history or supersession. Test wrong sequence, missing/mismatched event, unilateral replacement link and immutable history constraints. Keep oversize and restart coverage.
- Before changing the checksum, inventory local PostgreSQL endpoints from project connection settings, native services, Docker containers (including stopped ones), Compose projects and their data volumes, including compose.integration-db.yaml. Deduplicate by cluster and data directory or volume. For each cluster inspect every connectable non-template database and schema with a read-only catalog query, then query each visible clearauth_schema_migrations table for version 0008 and its stored checksum. For an offline volume inspect an isolated copy with the matching PostgreSQL version. Record the inspected endpoints, databases, schema names and counts. Treat inaccessible databases or volumes as unverified and resolve them before changing the checksum. If an old row exists, identify whether the history is disposable or needs a separately reviewed upgrade.
- After RED, amend the uncommitted 0008 and update the checksum test to the newly reviewed SQL hash. Apply/reapply on an isolated database through 0007 and check all FKs, triggers and the former 0002 case-created reader. A database that already recorded the old 0008 must fail checksum verification. Recreate disposable test schemas; preserve/reconcile any non-disposable history before a separately reviewed upgrade. Never overwrite an installed checksum. Regenerate contract files from source, run focused PostgreSQL and full backend checks, and have an independent reviewer replay the acceptance cases before merge. W-13 retention and the cutover drain still apply.

## Already delivered separately

- **N1.** ADR 0025 distinguishes audit reconstruction time and replay duration from the original release event's recorded time.
- **N2.** Replay tests cover a different authorized actor, revoked grants, unchanged version counts and unchanged parent revision on retries.
- **N3.** The system overview describes a durable hold. ADR 0010 and its index entry identify ADR 0025 as the proposed successor.

The December 5 N1–N3 DONE entry contains its own 39-file manifest and test evidence (1,025 passing). Those results apply to the existing implementation; no test result is claimed for this proposed amendment.
