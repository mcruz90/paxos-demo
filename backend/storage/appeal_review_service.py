"""Authorize each operation against the durable case panel inside its transaction."""

from contextlib import contextmanager
from dataclasses import dataclass
from uuid import UUID

from agents.nodes.gatekeeper import run_gatekeeper
from models.schemas import (
    AppealRequest,
    CaseTier,
    CriterionResult,
    CriterionStatus,
    PipelineState,
    Rule,
    RuleType,
)
from storage.appeal_review_repository import ReviewError, ReviewRepository
from storage.case_authorization import CaseAccessDenied, resolve_case_access


@dataclass(frozen=True)
class BoundReview:
    service: "ReviewService"
    case_id: str
    revision: int
    parked: PipelineState | None = None


class ReviewService:
    def __init__(self, connect, identity):
        self.connect = connect
        self.identity = identity

    @contextmanager
    def locked(self, case_id, attempt, patient=None):
        with self.connect() as conn:
            if patient is None:
                found = conn.execute(
                    "SELECT patient_ref FROM clearauth_cases WHERE tenant_id=%s AND case_id=%s",
                    (self.identity.tenant_id, case_id),
                ).fetchone()
                if found is None:
                    raise CaseAccessDenied()
                patient = found[0]
            grant = resolve_case_access(conn, self.identity, patient)
            row = conn.execute(
                """SELECT revision FROM clearauth_cases
                   WHERE tenant_id=%s AND patient_ref=%s AND case_id=%s FOR UPDATE""",
                (self.identity.tenant_id, patient, case_id),
            ).fetchone()
            if row is None:
                raise CaseAccessDenied()
            yield ReviewRepository(conn, grant, case_id, row[0], attempt), patient

    def _check_bound_case(self, binding, req):
        if (
            req.tenant_id != self.identity.tenant_id
            or not req.patient_ref
            or str(req.case_id) != binding.case_id
        ):
            raise CaseAccessDenied()

    def pending_target(self, binding, request):
        self._check_bound_case(binding, request)
        with self.locked(binding.case_id, request.attempt, request.patient_ref) as (repo, _):
            if repo.revision != binding.revision:
                raise ReviewError("Case changed before the replacement target was checked.")
            repo.require_pending_target(request.replaces_attempt)
        return request.replaces_attempt

    def bind(self, request):
        if request.tenant_id != self.identity.tenant_id or not request.patient_ref:
            raise CaseAccessDenied()
        if request.attempt > 2147483647:
            raise ReviewError("Review attempt exceeds the storage limit.")
        case_id = str(request.case_id)
        with self.locked(case_id, request.attempt, request.patient_ref) as (repo, patient):
            row = repo.parked_draft(request)
            return BoundReview(
                self, case_id, repo.revision, review_state(row, patient) if row else None
            )

    def park(self, binding, state):
        req = state["request"]
        self._check_bound_case(binding, req)
        if not state["passed_gatekeeper"] or state["tier"] != CaseTier.exception:
            raise ReviewError("Review requires a passing exception-tier draft.")
        with self.locked(binding.case_id, req.attempt, req.patient_ref) as (repo, patient):
            if row := repo.parked_draft(req):
                return review_state(row, patient)
            if repo.revision != binding.revision:
                raise ReviewError("Case changed before the review was saved.")
            repo.park(state)
        return state

    def resume(self, correlation, edited):
        case_id, attempt = parse_reference(correlation)
        with self.locked(case_id, attempt) as (repo, patient):
            row = repo.review()
            if not row:
                raise ReviewError("No appeal is awaiting human review for this reference.")
            if edited and len(edited) > 20000:
                raise ReviewError("Edited letter exceeds 20,000 characters.")
            state = review_state(row, patient)
            if row["state"] == "released":
                state["appeal_text"] = repo.released_body(edited, row["body"])
                state["resume_gate"] = (
                    "draft_reused"
                    if row["released_version"] == row["draft_version"]
                    else "edit_passed"
                )
                return state
            if row["state"] == "superseded":
                raise ReviewError("This appeal review was superseded.")
            if repo.revision != row["source_case_revision"]:
                raise ReviewError("Case changed since the draft was reviewed.")
            changed = bool(edited and edited != row["body"])
            if changed:
                state = run_gatekeeper({**state, "appeal_text": edited, "errors": []})
            passed = state["passed_gatekeeper"]
            state["resume_gate"] = (
                ("edit_passed" if passed else "edit_failed") if changed else "draft_reused"
            )
            repo.decide(row, state["appeal_text"], changed, passed)
        return state

    def pending(self):
        with self.connect() as conn:
            return conn.execute(
                """SELECT h.correlation_id,h.scenario_id,h.drug,h.plan,h.parked_at
                FROM case_artifact_reviews h JOIN clearauth_cases c USING(tenant_id,case_id)
                WHERE h.tenant_id=%s AND h.state='pending' AND EXISTS (
                    SELECT 1 FROM clearauth_case_principals p
                    JOIN clearauth_panel_members m USING(tenant_id,actor_id)
                    JOIN clearauth_panel_patients a USING(tenant_id,group_id)
                    WHERE p.tenant_id=c.tenant_id AND a.patient_ref=c.patient_ref AND p.active
                      AND p.subject_id=%s AND p.role IN ('coordinator','clinician','admin'))
                ORDER BY h.parked_at,h.case_id,h.attempt LIMIT 50""",
                (self.identity.tenant_id, self.identity.subject_id),
            ).fetchall()


def parse_reference(correlation):
    try:
        case_id, raw = correlation.rsplit(":a", 1)
        attempt = int(raw)
        if str(UUID(case_id)) != case_id or str(attempt) != raw or not 1 <= attempt <= 2147483647:
            raise ValueError()
    except ValueError:
        raise ReviewError("No appeal is awaiting human review for this reference.") from None
    return case_id, attempt


def review_state(row, patient) -> PipelineState:
    # Only criterion labels participate in structural scoring. The other criterion
    # fields are neutral placeholders and are never used to reassess or route the case.
    criteria = [
        CriterionResult(
            rule=Rule(type=RuleType.diagnostic, label=label),
            status=CriterionStatus.needs_review,
            note="",
        )
        for label in row["criterion_labels"]
    ]
    request = AppealRequest(
        tenant_id=row["tenant_id"],
        patient_ref=patient,
        case_id=row["case_id"],
        attempt=row["attempt"],
        scenario_id=row["scenario_id"],
        drug=row["drug"],
        plan=row["plan"],
        diagnosis=row["diagnosis"],
        denial_reason=row["denial_reason"],
        plan_id="",
        denial_text="",
        criteria_results=criteria,
    )
    return PipelineState(
        request=request,
        pa_context="",
        pa_resolution=row["pa_resolution"],
        appeal_text=row["body"],
        model_name=row["model_name"],
        tier=CaseTier.exception,
        retry_count=row["retry_count"],
        errors=[],
        passed_gatekeeper=True,
    )
