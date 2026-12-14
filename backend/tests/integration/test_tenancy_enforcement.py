"""Tenant boundaries on audit reads and patient-panel enforcement for pending reviews."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from main import app as audit_app
from models.schemas import AuditRecord, CaseLifecycle
from security import sessions
from tests.integration.review_fixture import binding
from tests.integration.review_fixture import bound_service as bound_service
from tests.integration.review_fixture import browser as browser
from tests.integration.review_fixture import isolated_database as isolated_database
from tests.integration.review_fixture import review_client as review_client
from tests.integration.review_fixture import store_target as store_target


@pytest.fixture
def client(monkeypatch) -> Iterator[TestClient]:
    monkeypatch.setenv("API_SECRET_KEY", "test-secret-key")
    monkeypatch.setenv("DEMO_USER", "demo")
    monkeypatch.setenv("DEMO_PASSWORD", "demo-pass")
    monkeypatch.setenv("LLM_BACKEND", "mock")
    sessions.reset_sessions()
    audit_app.state.audit_store.clear()
    from main import app

    yield TestClient(app, base_url="https://testserver", raise_server_exceptions=False)
    sessions.reset_sessions()
    audit_app.state.audit_store.clear()


def _bearer() -> dict:
    return {"Authorization": "Bearer test-secret-key"}


def _login(client: TestClient) -> str:
    resp = client.post("/api/auth/login", json={"username": "demo", "password": "demo-pass"})
    assert resp.status_code == 200, resp.text
    return resp.json()["csrf_token"]


def _seed_record(correlation_id: str, tenant_id: str) -> None:
    audit_app.state.audit_store.write(
        AuditRecord(
            correlation_id=correlation_id,
            idempotency_key=correlation_id,
            tenant_id=tenant_id,
            lifecycle=CaseLifecycle.appeal,
            scenario_id="seeded-scn",
            drug="Ozempic (semaglutide)",
            plan="Cigna Connect 500 PPO",
            timestamp="2026-07-18T12:00:00+00:00",
            duration_ms=1,
            outcome="done",
            provenance="as_is",  # type: ignore[arg-type]
        )
    )


# ---------------------------------------------------------------------------
# GET /api/audit/records
# ---------------------------------------------------------------------------


def test_session_audit_records_sees_only_its_tenant(client: TestClient) -> None:
    _seed_record("home:a1", "tenant_demo")
    _seed_record("foreign:a1", "tenant_other")

    _login(client)
    records = client.get("/api/audit/records").json()["records"]  # cookie auth
    corr_ids = {r["correlation_id"] for r in records}
    assert corr_ids == {"home:a1"}, "a session must not see another tenant's records"


def test_bearer_audit_records_sees_every_tenant(client: TestClient) -> None:
    _seed_record("home:a1", "tenant_demo")
    _seed_record("foreign:a1", "tenant_other")

    records = client.get("/api/audit/records", headers=_bearer()).json()["records"]
    corr_ids = {r["correlation_id"] for r in records}
    assert corr_ids == {"home:a1", "foreign:a1"}, "the platform plane sees all tenants"


# ---------------------------------------------------------------------------
# GET /api/reviews/pending
# ---------------------------------------------------------------------------


@pytest.mark.postgres
def test_pending_review_requires_current_case_grant(review_client, browser):
    from tests.integration.test_postgres_foundation import connection_for
    from tests.integration.test_resume import _exception_payload, _parse_sse_events

    payload = _exception_payload("review-tenant") | binding(review_client)
    response = review_client.post("/api/appeal/generate", json=payload)
    assert _parse_sse_events(response.text)[-1]["event"] == "done"
    assert len(review_client.get("/api/reviews/pending").json()["reviews"]) == 1
    with connection_for(browser[1]) as conn:
        conn.execute("DELETE FROM clearauth_panel_members")
    assert review_client.get("/api/reviews/pending").json()["reviews"] == []
    forged = payload | {"tenant_id": "tenant-other"}
    assert (
        _parse_sse_events(review_client.post("/api/appeal/generate", json=forged).text)[-1]["event"]
        == "error"
    )
