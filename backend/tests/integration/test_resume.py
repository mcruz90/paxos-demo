"""Durable appeal review and resume through the driver and HTTP endpoint."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from agents.generate import run_pipeline
from agents.resume import run_resume
from main import app as audit_app
from models.schemas import (
    AppealRequest,
    AuditProvenance,
    CaseTier,
    CriterionResult,
    CriterionStatus,
    DoneEvent,
    Rule,
    RuleType,
)
from security.tenancy import TenancyScope
from tests.conftest import MockLLMBackend
from tests.integration.review_fixture import binding
from tests.integration.review_fixture import bound_service as bound_service
from tests.integration.review_fixture import browser as browser
from tests.integration.review_fixture import isolated_database as isolated_database
from tests.integration.review_fixture import review_client as review_client
from tests.integration.review_fixture import store_target as store_target


@pytest.fixture(autouse=True)
def _clean_audit_log():
    audit_app.state.audit_store.clear()
    yield
    audit_app.state.audit_store.clear()


def _criterion(confidence: float | None) -> CriterionResult:
    return CriterionResult(
        rule=Rule(type=RuleType.diagnostic, label="Type 2 Diabetes Mellitus confirmed"),
        status=CriterionStatus.needs_review,
        note="",
        confidence=confidence,
    )


def _exception_request(scenario_id: str) -> AppealRequest:
    return AppealRequest(
        scenario_id=scenario_id,
        drug="Ozempic (semaglutide)",
        diagnosis="Type 2 Diabetes Mellitus",
        denial_text="Denied.",
        denial_reason="step therapy",
        plan="Cigna Connect 500 PPO",
        plan_id="CIGNA-CNF360-2026",
        criteria_results=[_criterion(0.98), _criterion(0.50)],
    )


async def _park(scenario_id: str, bound_service) -> tuple[str, DoneEvent]:
    """Run an exception request through the pipeline (parks it at hold) and
    return its correlation_id + the draft DoneEvent."""
    events = [
        e
        async for e in run_pipeline(
            _exception_request(scenario_id).model_copy(update=bound_service[1]),
            llm_backend=MockLLMBackend(),
            review_service=bound_service[0],
            audit_store=audit_app.state.audit_store,
        )
    ]
    done = next(e for e in events if isinstance(e, DoneEvent))
    return done.correlation_id, done


# ---------------------------------------------------------------------------
# run_resume driver
# ---------------------------------------------------------------------------


def _resume(correlation_id, **kwargs):
    return run_resume(correlation_id, audit_store=audit_app.state.audit_store, **kwargs)


@pytest.mark.postgres
@pytest.mark.asyncio
async def test_resume_emits_done_and_reaches_clean_end(bound_service) -> None:
    corr, _ = await _park("resume-emits-done", bound_service)
    events = [
        e
        async for e in _resume(
            corr,
            review_context=bound_service[0],
            edited_text=None,
        )
    ]

    assert [e.event for e in events].count("error") == 0
    done = next(e for e in events if isinstance(e, DoneEvent))
    assert done.tier == CaseTier.exception
    assert done.correlation_id == corr
    # The parked run resumed to a clean end.
    assert bound_service[0].pending() == []


@pytest.mark.postgres
@pytest.mark.asyncio
async def test_resume_as_is_writes_distinct_human_approved_record(bound_service) -> None:
    corr, _ = await _park("resume-audit", bound_service)
    assert len(audit_app.state.audit_store.all_records(TenancyScope.platform())) == 1
    assert (
        audit_app.state.audit_store.all_records(TenancyScope.platform())[0].provenance
        is AuditProvenance.as_is
    )  # the machine draft

    [
        e
        async for e in _resume(
            corr,
            review_context=bound_service[0],
            edited_text=None,
        )
    ]

    records = audit_app.state.audit_store.all_records(TenancyScope.platform())
    assert len(records) == 2, "resume must append its own record, not dedup against the draft"
    resume_rec = records[1]
    # Approved unchanged: a human decision, not an edit (May's ruling 2026-07-18).
    assert resume_rec.provenance is AuditProvenance.human_approved
    assert resume_rec.correlation_id == corr  # same saga, end-to-end traceable
    assert resume_rec.idempotency_key == f"{corr}:resume"  # distinct write
    assert records[0].idempotency_key != resume_rec.idempotency_key


@pytest.mark.postgres
@pytest.mark.asyncio
async def test_resume_with_changed_text_writes_human_edited_record(bound_service) -> None:
    corr, draft = await _park("resume-audit-edited", bound_service)
    [
        e
        async for e in _resume(
            corr,
            review_context=bound_service[0],
            edited_text="Materially revised letter body.",
        )
    ]

    records = audit_app.state.audit_store.all_records(TenancyScope.platform())
    assert len(records) == 2
    assert records[1].provenance is AuditProvenance.human_edited

    assert bound_service[0].pending()[0][0] == corr
    [
        e
        async for e in _resume(
            corr,
            review_context=bound_service[0],
            edited_text="Materially revised letter body.",
        )
    ]
    assert len(audit_app.state.audit_store.all_records(TenancyScope.platform())) == 2

    [approved] = [
        e
        async for e in _resume(
            corr,
            review_context=bound_service[0],
            edited_text=None,
        )
    ]
    assert isinstance(approved, DoneEvent)
    assert approved.ref == draft.ref
    assert approved.resume_gate == "draft_reused"


@pytest.mark.postgres
@pytest.mark.asyncio
async def test_resume_applies_human_edited_text(bound_service) -> None:
    corr, draft = await _park("resume-edit", bound_service)
    edited = (
        "Dear Medical Director, the Ozempic appeal for Type 2 Diabetes Mellitus was revised to "
        "materially different, clinically accurate language before submission. "
    ) * 4
    events = [
        e
        async for e in _resume(
            corr,
            review_context=bound_service[0],
            edited_text=edited,
        )
    ]
    done = next(e for e in events if isinstance(e, DoneEvent))
    assert done.ref != draft.ref, "the outbound artifact hash must reflect the human edit"


@pytest.mark.asyncio
async def test_resume_unknown_run_errors_without_audit() -> None:
    events = [e async for e in _resume("never-parked:a1", edited_text=None)]
    assert events[-1].event == "error"
    assert len(audit_app.state.audit_store.all_records(TenancyScope.platform())) == 0, (
        "a resume of a non-existent run is not an auditable pipeline run"
    )


@pytest.mark.postgres
@pytest.mark.asyncio
async def test_resume_twice_is_idempotent(bound_service) -> None:
    corr, _ = await _park("resume-twice", bound_service)
    first = [
        e
        async for e in _resume(
            corr,
            review_context=bound_service[0],
            edited_text=None,
        )
    ]
    second = [
        e
        async for e in _resume(
            corr,
            review_context=bound_service[0],
            edited_text=None,
        )
    ]

    assert second == first and second[-1].event == "done"
    assert len(audit_app.state.audit_store.all_records(TenancyScope.platform())) == 2, (
        "draft + one resume record; no double-write"
    )


# ---------------------------------------------------------------------------
# POST /api/appeal/resume endpoint
# ---------------------------------------------------------------------------


@pytest.fixture
def client(monkeypatch) -> TestClient:
    monkeypatch.setenv("API_SECRET_KEY", "test-secret-key")
    monkeypatch.setenv("LLM_BACKEND", "mock")
    from main import app

    return TestClient(app, raise_server_exceptions=False)


def _auth_headers() -> dict:
    return {"Authorization": "Bearer test-secret-key"}


def _exception_payload(scenario_id: str) -> dict:
    return {
        "scenario_id": scenario_id,
        "drug": "Ozempic (semaglutide)",
        "diagnosis": "Type 2 Diabetes Mellitus",
        "denial_text": "Authorization denied.",
        "denial_reason": "step therapy",
        "plan": "Cigna Connect 500 PPO",
        "plan_id": "CIGNA-CNF360-2026",
        "criteria_results": [],
    }


def _parse_sse_events(body: str) -> list[dict]:
    import json

    events, current = [], {}
    for line in body.splitlines():
        if line.startswith("event:"):
            current["event"] = line.split(":", 1)[1].strip()
        elif line.startswith("data:"):
            current["data"] = json.loads(line.split(":", 1)[1].strip())
        elif line == "" and current:
            events.append(current)
            current = {}
    return events


def test_resume_requires_auth(client: TestClient) -> None:
    resp = client.post("/api/appeal/resume", json={"correlation_id": "x:a1"})
    assert resp.status_code == 401


@pytest.mark.postgres
def test_resume_endpoint_streams_done_terminal(review_client: TestClient) -> None:
    # Park an exception run through the generate endpoint (empty criteria →
    # exception tier), then resume it.
    with review_client.stream(
        "POST",
        "/api/appeal/generate",
        json=_exception_payload("resume-endpoint-e2e") | binding(review_client),
    ) as resp:
        draft_body = resp.read().decode()
    draft_done = next(e for e in _parse_sse_events(draft_body) if e["event"] == "done")
    corr = draft_done["data"]["correlation_id"]
    assert draft_done["data"]["tier"] == "exception"

    with review_client.stream(
        "POST",
        "/api/appeal/resume",
        json={"correlation_id": corr},
    ) as resp:
        resume_body = resp.read().decode()
    resume_events = _parse_sse_events(resume_body)
    assert any(e["event"] == "done" for e in resume_events)
    assert all(e["event"] != "error" for e in resume_events)
