"""Unit tests — audit/store.py (S2 Slice 4).

Pre-DB audit log: in-memory list[AuditRecord] surviving the request
lifecycle, reset only on server restart (CLAUDE.md ACID §Durability). Writes
are idempotent on idempotency_key — a retried request must never double-write
an audit entry.
"""

from __future__ import annotations

import pytest

from main import app as audit_app
from models.schemas import AuditProvenance, AuditRecord, CaseLifecycle
from security.tenancy import TenancyScope


@pytest.fixture(autouse=True)
def _clean_audit_log():
    audit_app.state.audit_store.clear()
    yield
    audit_app.state.audit_store.clear()


def _record(idempotency_key: str = "PA-2026-0847:a1") -> AuditRecord:
    return AuditRecord(
        correlation_id=idempotency_key,
        idempotency_key=idempotency_key,
        lifecycle=CaseLifecycle.appeal,
        scenario_id="ozempic-cigna-clinical-pa",
        drug="Ozempic (semaglutide)",
        plan="Cigna Connect 500 PPO",
        denial_reason="step therapy",
        timestamp="2026-07-03T00:00:00+00:00",
        duration_ms=42,
        model_name="mock-llm",
        artifact_ref="a1b2c3d4e5f6",
        outcome="done",
        gatekeeper_passed=True,
        retry_count=0,
        pa_resolution="plan_id",
        provenance=AuditProvenance.as_is,
    )


def test_write_appends_record() -> None:
    assert audit_app.state.audit_store.write(_record()) is True
    assert len(audit_app.state.audit_store.all_records(TenancyScope.platform())) == 1


def test_write_dedupes_on_idempotency_key() -> None:
    """Second write with the same idempotency key is a no-op — the retried
    request maps onto the existing entry, never a duplicate."""
    assert audit_app.state.audit_store.write(_record()) is True
    assert audit_app.state.audit_store.write(_record()) is False
    assert len(audit_app.state.audit_store.all_records(TenancyScope.platform())) == 1


def test_distinct_attempts_write_distinct_records() -> None:
    audit_app.state.audit_store.write(_record("PA-2026-0847:a1"))
    audit_app.state.audit_store.write(_record("PA-2026-0847:a2"))
    assert len(audit_app.state.audit_store.all_records(TenancyScope.platform())) == 2


def test_all_records_returns_copy() -> None:
    audit_app.state.audit_store.write(_record())
    snapshot = audit_app.state.audit_store.all_records(TenancyScope.platform())
    snapshot.clear()
    assert len(audit_app.state.audit_store.all_records(TenancyScope.platform())) == 1


def test_provenance_enum_values() -> None:
    """AI-accountability provenance vocabulary (CLAUDE.md §AI Output
    Accountability): model output as-is, gatekeeper-corrected, human-edited,
    or human-approved unchanged (ADR-0009 amendment 2026-07-18)."""
    assert {member.value for member in AuditProvenance} == {
        "as_is",
        "gatekeeper_corrected",
        "human_edited",
        "human_approved",
    }


def test_case_purge_removes_only_target_tenant_and_attempt_keys():

    target = _record("case-a:a1").model_copy(update={"tenant_id": "tenant-x"})
    other = _record("case-a:a2").model_copy(update={"tenant_id": "tenant-y"})
    neighbor = _record("case-ab:a1").model_copy(update={"tenant_id": "tenant-x"})
    for record in (target, other, neighbor):
        audit_app.state.audit_store.write(record)
    audit_app.state.audit_store.purge_case_records("tenant-x", "case-a")
    assert audit_app.state.audit_store.all_records(TenancyScope.platform()) == [other, neighbor]
    assert audit_app.state.audit_store.write(target)


def test_audit_store_instances_isolate_records_and_idempotency_keys():
    from audit.store import AuditStore

    first, second = AuditStore(), AuditStore()
    record = _record()
    assert first.write(record)
    assert second.all_records(TenancyScope.platform()) == []
    assert second.write(record)
    first.clear()
    assert second.all_records(TenancyScope.platform()) == [record]
