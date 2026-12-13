"""Concurrency, rollback and authorization at durable review boundaries."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from threading import Barrier

import pytest

from models.schemas import CaseIdentity
from storage.appeal_review_repository import ReviewError, ReviewRepository
from storage.appeal_review_service import ReviewService
from storage.case_authorization import CaseAccessDenied
from tests.integration.review_fixture import binding
from tests.integration.review_fixture import browser as browser
from tests.integration.review_fixture import isolated_database as isolated_database
from tests.integration.review_fixture import review_client as review_client
from tests.integration.review_fixture import store_target as store_target
from tests.integration.test_postgres_appeal_review import bound_case as bound_case
from tests.integration.test_postgres_appeal_review import graph_events, park, review_context, rows
from tests.integration.test_postgres_foundation import connection_for
from tests.integration.test_resume import _exception_payload, _parse_sse_events

pytestmark = pytest.mark.postgres


def generate(client, payload):
    response = client.post("/api/appeal/generate", json=payload)
    assert response.status_code == 200, response.text
    return _parse_sse_events(response.text)[-1]


def test_concurrent_approvals_release_once(bound_case):
    asyncio.run(park(bound_case))
    barrier = Barrier(2)

    def approve():
        service = review_context(bound_case).service
        barrier.wait(timeout=10)
        return service.resume(f"{bound_case[1]}:a1", None)["resume_gate"]

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(lambda _: approve(), range(2))) == ["draft_reused", "draft_reused"]
    assert rows(
        bound_case,
        "SELECT action FROM case_artifact_review_events "
        "WHERE tenant_id=%s AND case_id=%s ORDER BY review_seq",
    ) == [("review_parked",), ("review_released",)]


@pytest.mark.asyncio
async def test_store_failure_rolls_back_draft_and_header(bound_case, monkeypatch):
    def fail(*args):
        raise ReviewError("Review could not be saved.")

    monkeypatch.setattr(ReviewRepository, "event", fail)
    events = [event async for event in graph_events(bound_case)]
    assert events[-1].event == "error"
    assert all(event.event != "done" for event in events)
    for table in ("case_artifact_reviews", "case_artifact_versions", "case_artifact_review_events"):
        assert rows(
            bound_case, f"SELECT count(*) FROM {table} WHERE tenant_id=%s AND case_id=%s"
        ) == [(0,)]
    assert rows(
        bound_case, "SELECT revision FROM clearauth_cases WHERE tenant_id=%s AND case_id=%s"
    ) == [(1,)]


def test_duplicate_park_and_patient_mismatch(review_client, bound_case):
    payload = _exception_payload("bound-review") | binding(review_client)
    assert generate(review_client, payload | {"patient_ref": "PAT-Y"})["event"] == "error"
    original = generate(review_client, payload)
    assert original["event"] == "done"
    assert generate(review_client, payload) == original
    assert rows(
        bound_case,
        "SELECT count(*) FROM case_artifact_review_events WHERE tenant_id=%s AND case_id=%s",
    ) == [(1,)]


def test_reusing_attempt_with_different_input_conflicts(review_client):
    payload = _exception_payload("bound-conflict") | binding(review_client)
    assert generate(review_client, payload)["event"] == "done"
    terminal = generate(review_client, payload | {"denial_reason": "changed"})
    assert terminal["event"] == "error"
    assert "different appeal" in terminal["data"]["message"]


@pytest.mark.asyncio
async def test_foreign_tenant_cannot_list_or_resume(bound_case):
    await park(bound_case)
    foreign = ReviewService(
        partial(connection_for, bound_case[0]),
        CaseIdentity(tenant_id="tenant-other", subject_id="staff@example.test"),
    )
    assert foreign.pending() == []
    with pytest.raises(CaseAccessDenied):
        foreign.resume(f"{bound_case[1]}:a1", None)
    assert rows(
        bound_case, "SELECT state FROM case_artifact_reviews WHERE tenant_id=%s AND case_id=%s"
    ) == [("pending",)]


@pytest.mark.parametrize("labels", [["a"] * 65, ["a" * 501], [chr(0x754C) * 500] * 12])
def test_review_context_limits_roll_back_before_done(review_client, bound_case, labels):
    payload = _exception_payload("context-limits") | binding(review_client)
    payload["criteria_results"] = [
        {"rule": {"type": "diagnostic", "label": label}, "status": "needs_review", "note": ""}
        for label in labels
    ]
    terminal = generate(review_client, payload)
    assert terminal["event"] == "error"
    assert "limit" in terminal["data"]["message"]
    assert rows(
        bound_case, "SELECT revision FROM clearauth_cases WHERE tenant_id=%s AND case_id=%s"
    ) == [(1,)]
