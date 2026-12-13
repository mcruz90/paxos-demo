"""API request / response types — strict-validated HTTP boundary bodies.

Depends on ``models.domain`` (CriterionResult). Re-exported through
``models.schemas`` — import from there, not from here.
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from models.domain import CriterionResult
from models.tenancy import SEEDED_TENANT_ID

# Tenancy seam field shapes (ADR-0017), shared by the case-bearing request
# models (DRY — defined once, second occurrence rule). ``tenant_id`` is the
# owning customer org (a column, never part of the correlation ID / idempotency
# key — ADR-0017 Q2); pre-DB it defaults to the seeded tenant. ``patient_ref``
# is the tokenized working identifier (``PT-XXXX``, ADR-0014), absent on flows
# that predate it.
TenantId = Annotated[str, Field(max_length=64, pattern=r"^[a-z0-9_\-]+$")]
PatientRef = Annotated[str, Field(max_length=64, pattern=r"^[A-Za-z0-9\-]+$")]


class AppealRequest(BaseModel):
    """Strict-validated HTTP request body for POST /api/appeal/generate."""

    model_config = ConfigDict(strict=True)

    case_id: Annotated[UUID, Field(strict=False)] | None = None
    scenario_id: Annotated[str, Field(max_length=64, pattern=r"^[a-z0-9\-]+$")]
    drug: Annotated[str, Field(max_length=200)]
    diagnosis: Annotated[str, Field(max_length=200)]
    denial_text: Annotated[str, Field(max_length=5000)]
    denial_reason: Annotated[str, Field(max_length=500)]
    plan: Annotated[str, Field(max_length=200)]
    plan_id: Annotated[str, Field(max_length=100)]
    criteria_results: list[CriterionResult]
    company_names: list[str] = Field(default_factory=list)
    # Tenancy seam (ADR-0017) — see TenantId / PatientRef above.
    tenant_id: TenantId = SEEDED_TENANT_ID
    patient_ref: PatientRef | None = None
    # Deliberate resubmission counter — part of the audit idempotency key
    # (case_id + attempt, ADR-0009). A transport retry reuses the same attempt;
    # a client bumps it to file the same case again on purpose.
    attempt: Annotated[int, Field(ge=1)] = 1
    replaces_attempt: Annotated[int, Field(ge=1, le=2147483647)] | None = None

    @model_validator(mode="after")
    def validate_replacement(self):
        if self.replaces_attempt is not None:
            if self.case_id is None or self.replaces_attempt >= self.attempt:
                raise ValueError("Replacement requires a bound case and a lower attempt.")
        return self

    # Set by ETL pipeline when hidden/suspicious content is detected in source document.
    # Not expected from HTTP clients — defaults to False on inbound requests.
    security_hold: bool = False
    security_reason: str = ""


class ResumeAppealRequest(BaseModel):
    """Strict-validated HTTP request body for POST /api/appeal/resume (S3
    Slice 4b): a human clears a parked exception-tier run for submission.

    ``correlation_id`` is the parked run's handle — the value carried on that
    run's terminal ``DoneEvent`` (its durable review reference). When
    ``edited_text`` is present it replaces the drafted letter as the outbound
    artifact; the resume records ``provenance=human_edited`` when the text
    actually changed and ``human_approved`` when the draft was cleared as-is.
    """

    model_config = ConfigDict(strict=True)

    correlation_id: Annotated[str, Field(min_length=1, max_length=200)]
    # The human-reviewed letter body. None ⇒ approve the machine draft as-is.
    edited_text: Annotated[str, Field(max_length=20000)] | None = None


class InitialPaRequest(BaseModel):
    """Strict-validated HTTP request body for the initial-PA lifecycle (S2).

    Deliberately NOT an AppealRequest extension (Sprint 2 standing rule): an
    initial PA precedes any payer decision, so there is no denial to quote,
    and the flow it drives (CRD check → assemble → PAS submit → determination)
    is a different artifact on a different transmission rail
    (05-state-lifecycle.md).
    """

    model_config = ConfigDict(strict=True)

    scenario_id: Annotated[str, Field(max_length=64, pattern=r"^[a-z0-9\-]+$")]
    # Client-side case reference the PA is filed under (e.g. "PA-2026-0847").
    # A denied PA's appeal continues this reference (AppealHandoff.case_ref),
    # and Slice 4 derives the audit idempotency key from it; falls back to
    # scenario_id when empty.
    case_ref: Annotated[str, Field(max_length=64, pattern=r"^[A-Za-z0-9\-]*$")] = ""
    drug: Annotated[str, Field(max_length=200)]
    diagnosis: Annotated[str, Field(max_length=200)]
    plan: Annotated[str, Field(max_length=200)]
    plan_id: Annotated[str, Field(max_length=100)]
    # The therapy the structured PA request asks the payer to authorize.
    requested_therapy: Annotated[str, Field(max_length=200)]
    criteria_results: list[CriterionResult]
    # Tenancy seam (ADR-0017) — see TenantId / PatientRef above.
    tenant_id: TenantId = SEEDED_TENANT_ID
    patient_ref: PatientRef | None = None
    # Deliberate resubmission counter — part of the audit idempotency key
    # (case_id + attempt, ADR-0009).
    attempt: Annotated[int, Field(ge=1)] = 1
    # Set by ETL pipeline when hidden/suspicious content is detected in source
    # documents. Same detection flag as AppealRequest — the pipeline gate is
    # the single enforcement point for both lifecycles.
    security_hold: bool = False
    security_reason: str = ""


class PaSubmission(BaseModel):
    """Canonical structured PA request assembled by the pa_assembly node (S2).

    Canonical shape only: the PAS/X12-278 rail shape is produced by the rail
    adapter (adapter pattern — canonical in, rail shape out; engine code never
    branches on payer or rail format).
    """

    case_ref: str
    scenario_id: str
    drug: str
    diagnosis: str
    plan_id: str
    requested_therapy: str
    # Chart evidence attached to the submission.
    criteria_evidence: list[CriterionResult]
    # The payer criteria the submission addresses (CRD-resolved).
    pa_context: str
