"""Transactional writes for a single authorized and locked case."""

from hashlib import sha256
from uuid import uuid4

from psycopg.rows import dict_row

from models.schemas import PipelineState


class ReviewError(ValueError):
    """A bounded public explanation suitable for an appeal stream."""


class ReviewRepository:
    def __init__(self, connection, grant, case_id, revision, attempt):
        self.cursor = connection.cursor(row_factory=dict_row)
        self.key = (grant.tenant_id, case_id, attempt)
        self.actor = grant.actor_id
        self.revision = revision

    def review(self):
        self.cursor.execute(
            """SELECT h.*, v.body, v.source_case_revision FROM case_artifact_reviews h JOIN case_artifact_versions v
               ON (v.tenant_id,v.case_id,v.kind,v.artifact_id,v.version) =
                  (h.tenant_id,h.case_id,h.kind,h.artifact_id,h.draft_version)
               WHERE (h.tenant_id,h.case_id,h.attempt)=(%s,%s,%s) FOR UPDATE OF h""",
            self.key,
        )
        return self.cursor.fetchone()

    def parked_draft(self, request):
        self.cursor.execute(
            """SELECT command_sha256 FROM case_artifact_review_events
            WHERE (tenant_id,case_id,attempt,idempotency_key)=(%s,%s,%s,'park')""",
            self.key,
        )
        existing = self.cursor.fetchone()
        if existing is None:
            return
        if existing["command_sha256"] != sha256(request.model_dump_json().encode()).digest():
            raise ReviewError("This attempt was already used for a different appeal request.")
        return self.review()

    def released_body(self, edited, draft):
        key, fingerprint = self.decision_key(edited or draft, bool(edited and edited != draft))
        self.cursor.execute(
            """SELECT v.body FROM case_artifact_review_events e JOIN case_artifact_versions v
               USING (tenant_id,case_id,kind,artifact_id,version)
               WHERE (e.tenant_id,e.case_id,e.attempt,e.idempotency_key)=(%s,%s,%s,%s)
               AND e.action='review_released' AND e.command_sha256=%s AND e.actor_id=%s""",
            (*self.key, key, fingerprint, self.actor),
        )
        event = self.cursor.fetchone()
        if event is None:
            raise ReviewError("No matching release exists for this review command.")
        return event["body"]

    @staticmethod
    def decision_key(body, changed):
        fingerprint = sha256(body.encode()).digest()
        return ("edit:" if changed else "approve:") + fingerprint.hex(), fingerprint

    def version(self, artifact, version, parent, body, passed, source):
        if not 1 <= len(body) <= 20000:
            raise ReviewError("Letter must contain between 1 and 20,000 characters.")
        self.cursor.execute(
            """INSERT INTO case_artifact_versions
               (tenant_id,case_id,kind,artifact_id,version,parent_version,source_case_revision,
                provenance,body,text_sha256,gate_passed)
               VALUES (%s,%s,'appeal_letter',%s,%s,%s,%s,%s,%s,%s,%s)""",
            (
                *self.key[:2],
                artifact,
                version,
                parent,
                source,
                "machine" if parent is None else "human_edit",
                body,
                sha256(body.encode()).digest(),
                passed,
            ),
        )

    def next_sequence(self):
        # The service holds the case row through every allocation and event insert.
        self.cursor.execute(
            """SELECT COALESCE(max(review_seq), 0) + 1 AS seq FROM case_artifact_review_events
               WHERE tenant_id=%s AND case_id=%s""",
            self.key[:2],
        )
        return self.cursor.fetchone()["seq"]

    def require_pending_target(self, target):
        self.cursor.execute(
            """SELECT h.attempt,h.artifact_id,h.draft_version,h.state,v.source_case_revision
               FROM case_artifact_reviews h JOIN case_artifact_versions v ON
               (v.tenant_id,v.case_id,v.kind,v.artifact_id,v.version) =
               (h.tenant_id,h.case_id,h.kind,h.artifact_id,h.draft_version)
               WHERE h.tenant_id=%s AND h.case_id=%s AND h.attempt=%s FOR UPDATE OF h""",
            (*self.key[:2], target),
        )
        row = self.cursor.fetchone()
        if row is None or row["state"] != "pending" or row["source_case_revision"] != self.revision:
            raise ReviewError("Replacement target is unavailable.")
        return row

    def park(self, state: PipelineState):
        request = state["request"]
        labels = [cr.rule.label for cr in request.criteria_results]
        if len(labels) > 64 or any(len(label) > 500 for label in labels):
            raise ReviewError("Review criteria exceed the storage limit.")
        if sum(len(label.encode()) for label in labels) > 16384 or len(state["model_name"]) > 200:
            raise ReviewError("Review context exceeds the storage limit.")
        target = (
            self.require_pending_target(request.replaces_attempt)
            if request.replaces_attempt
            else None
        )
        seq = self.next_sequence()
        fingerprint = sha256(request.model_dump_json().encode()).digest()
        artifact = uuid4()
        self.version(artifact, 1, None, state["appeal_text"], True, self.revision)
        self._insert_pending_review(state, labels, artifact, seq)
        self.event(
            artifact,
            1,
            "review_parked",
            "park",
            fingerprint,
            seq,
        )
        if target is not None:
            self.cursor.execute(
                """UPDATE case_artifact_reviews SET state='superseded',
                   superseded_by_attempt=%s,review_seq=%s
                   WHERE tenant_id=%s AND case_id=%s AND attempt=%s""",
                (request.attempt, seq + 1, *self.key[:2], target["attempt"]),
            )
            self.event(
                target["artifact_id"],
                target["draft_version"],
                "review_superseded",
                "supersede",
                fingerprint,
                seq + 1,
                target["attempt"],
                request.attempt,
            )

    def _insert_pending_review(self, state: PipelineState, labels, artifact, seq):
        request = state["request"]
        self.cursor.execute(
            """INSERT INTO case_artifact_reviews (tenant_id,case_id,attempt,correlation_id,
               kind,artifact_id,draft_version,state,review_seq,replaces_attempt,scenario_id,drug,plan,
               diagnosis,denial_reason,criterion_labels,model_name,pa_resolution,retry_count)
               VALUES (%s,%s,%s,%s,'appeal_letter',%s,1,'pending',%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            (
                *self.key,
                f"{self.key[1]}:a{self.key[2]}",
                artifact,
                seq,
                request.replaces_attempt,
                request.scenario_id,
                request.drug,
                request.plan,
                request.diagnosis,
                request.denial_reason,
                labels,
                state["model_name"],
                state["pa_resolution"],
                state["retry_count"],
            ),
        )

    def event(
        self, artifact, version, action, key, fingerprint, seq, attempt=None, replacement=None
    ):
        self.cursor.execute(
            """INSERT INTO case_artifact_review_events
               (tenant_id,case_id,attempt,kind,artifact_id,version,action,gate_passed,
                review_seq,actor_id,idempotency_key,command_sha256,replacement_attempt)
               VALUES (%s,%s,%s,'appeal_letter',%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            (
                *self.key[:2],
                attempt or self.key[2],
                artifact,
                version,
                action,
                action != "edit_rejected",
                seq,
                self.actor,
                key,
                fingerprint,
                replacement,
            ),
        )

    def decide(self, row, body, changed, passed):
        key, fingerprint = self.decision_key(body, changed)
        self.cursor.execute(
            """SELECT 1 FROM case_artifact_review_events
            WHERE (tenant_id,case_id,attempt,idempotency_key)=(%s,%s,%s,%s)""",
            (*self.key, key),
        )
        if self.cursor.fetchone():
            return
        version = row["draft_version"]
        artifact = row["artifact_id"]
        if changed:
            self.cursor.execute(
                """SELECT max(version)+1 AS n FROM case_artifact_versions
                WHERE (tenant_id,case_id,kind,artifact_id)=(%s,%s,'appeal_letter',%s)""",
                (*self.key[:2], artifact),
            )
            version = self.cursor.fetchone()["n"]
            self.version(artifact, version, row["draft_version"], body, passed, self.revision)
        seq = self.next_sequence()
        self.cursor.execute(
            """UPDATE case_artifact_reviews SET review_seq=%s,state=%s,released_version=%s
            WHERE (tenant_id,case_id,attempt)=(%s,%s,%s)""",
            (
                seq,
                "released" if passed else "pending",
                version if passed else None,
                *self.key,
            ),
        )
        self.event(
            artifact,
            version,
            "review_released" if passed else "edit_rejected",
            key,
            fingerprint,
            seq,
        )
