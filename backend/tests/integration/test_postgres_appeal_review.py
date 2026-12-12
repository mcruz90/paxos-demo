"""Durable appeal review below the legacy HTTP-to-case binding boundary."""

import asyncio
from functools import partial
from multiprocessing import get_context
from uuid import UUID

import pytest

from agents.graph import _PIPELINE
from agents.resume import run_resume
from main import app as audit_app
from models.schemas import CaseTier, DoneEvent
from tests.conftest import MockLLMBackend
from tests.integration.test_case_access_api import KEY, ROOT
from tests.integration.test_case_access_api import browser as browser
from tests.integration.test_case_panel_authorization import IDENTITY
from tests.integration.test_case_repository import store_target as store_target
from tests.integration.test_postgres_foundation import connection_for
from tests.integration.test_postgres_foundation import isolated_database as isolated_database
from tests.integration.test_resume import _exception_request, _parse_sse_events

pytestmark = pytest.mark.postgres


@pytest.fixture
def bound_case(browser):
    client, target = browser
    response = client.post(ROOT, json=KEY)
    assert response.status_code == 200, response.text
    return target, response.json()["case_id"]


def review_context(bound_case):
    target, case_id = bound_case
    from storage.appeal_review_service import BoundReview, ReviewService

    return BoundReview(ReviewService(partial(connection_for, target), IDENTITY), case_id, 1)


async def graph_events(bound_case):
    """Supply an already resolved case directly to the graph, independent of HTTP binding."""
    request = _exception_request("durable-review").model_copy(
        update={
            "tenant_id": IDENTITY.tenant_id,
            "patient_ref": "PAT-X",
            "case_id": UUID(bound_case[1]),
        }
    )
    config = {
        "configurable": {
            "llm_backend": MockLLMBackend(),
            "review_context": review_context(bound_case),
        }
    }
    async for event in _PIPELINE.astream({"request": request}, config=config, stream_mode="custom"):
        yield event


async def park(bound_case):
    events = [event async for event in graph_events(bound_case)]
    assert isinstance(events[-1], DoneEvent)
    assert events[-1].tier == CaseTier.exception


def park_in_worker(bound_case):
    asyncio.run(park(bound_case))


def rows(bound_case, query):
    target, case_id = bound_case
    with connection_for(target) as conn:
        return conn.execute(query, (IDENTITY.tenant_id, case_id)).fetchall()


def resume_http(browser, bound_case, text):
    client, _ = browser
    response = client.post(
        "/api/appeal/resume",
        json={"correlation_id": f"{bound_case[1]}:a1", "edited_text": text},
    )
    assert response.status_code == 200, response.text
    [terminal] = _parse_sse_events(response.text)
    return terminal["data"]


async def resume_at_write_boundary(bound_case, text):
    _, case_id = bound_case
    return [
        event
        async for event in run_resume(
            f"{case_id}:a1",
            text,
            reviewed_by="staff-x",
            review_context=review_context(bound_case).service,
            audit_store=audit_app.state.audit_store,
        )
    ]


@pytest.mark.asyncio
async def test_stateless_park_is_committed_before_done(bound_case):
    assert _PIPELINE.checkpointer is None
    done = 0
    async for event in graph_events(bound_case):
        if isinstance(event, DoneEvent):
            assert event.tier == CaseTier.exception
            assert rows(
                bound_case,
                "SELECT state FROM case_artifact_reviews WHERE tenant_id=%s AND case_id=%s",
            ) == [("pending",)]
            done += 1
    assert done == 1


@pytest.mark.asyncio
async def test_new_worker_can_resume_after_original_worker_exits(browser, bound_case):
    worker = get_context("spawn").Process(target=park_in_worker, args=(bound_case,))
    worker.start()
    try:
        worker.join(40)
        assert worker.exitcode == 0
    finally:
        if worker.is_alive():
            worker.terminate()
            worker.join(5)
        worker.close()
    approved = resume_http(browser, bound_case, None)
    assert approved["event"] == "done", approved
    assert approved["resume_gate"] == "draft_reused"


@pytest.mark.asyncio
async def test_failed_edit_retains_both_versions_and_releases_neither(browser, bound_case):
    await park(bound_case)
    rejected = resume_http(browser, bound_case, "Incomplete appeal")
    assert rejected["resume_gate"] == "edit_failed"
    assert rows(
        bound_case,
        "SELECT version, gate_passed FROM case_artifact_versions "
        "WHERE tenant_id=%s AND case_id=%s ORDER BY version",
    ) == [(1, True), (2, False)]
    assert rows(
        bound_case,
        "SELECT state, released_version FROM case_artifact_reviews WHERE tenant_id=%s AND case_id=%s",
    ) == [("pending", None)]
    approved = resume_http(browser, bound_case, None)
    assert approved["resume_gate"] == "draft_reused"
    assert rows(
        bound_case,
        "SELECT released_version FROM case_artifact_reviews WHERE tenant_id=%s AND case_id=%s",
    ) == [(1,)]


@pytest.mark.asyncio
async def test_queue_lists_committed_hold_without_generation_audit(browser, bound_case):
    await park(bound_case)
    audit_app.state.audit_store.clear()
    client, _ = browser
    response = client.get("/api/reviews/pending")
    assert response.status_code == 200
    reviews = response.json()["reviews"]
    assert [item["correlation_id"] for item in reviews] == [f"{bound_case[1]}:a1"]
    assert set(reviews[0]) == {"correlation_id", "scenario_id", "drug", "plan", "tier", "parked_at"}


@pytest.mark.asyncio
async def test_oversize_edit_writes_no_version_or_event(bound_case):
    await park(bound_case)

    def snapshot():
        return [
            rows(bound_case, statement)
            for statement in (
                "SELECT * FROM case_artifact_reviews WHERE tenant_id=%s AND case_id=%s",
                "SELECT * FROM case_artifact_versions WHERE tenant_id=%s AND case_id=%s ORDER BY version",
                "SELECT * FROM case_artifact_review_events WHERE tenant_id=%s AND case_id=%s ORDER BY review_seq",
                "SELECT revision FROM clearauth_cases WHERE tenant_id=%s AND case_id=%s",
            )
        ]

    before = snapshot()
    [rejected] = await resume_at_write_boundary(bound_case, "x" * 20_001)
    assert rejected.event == "error"
    assert snapshot() == before


@pytest.mark.asyncio
async def test_one_event_per_header_change(browser, bound_case):
    await park(bound_case)
    for text, action, revision in [
        (None, "review_parked", 2),
        ("short", "edit_rejected", 3),
        ("short", "edit_rejected", 3),
        (None, "review_released", 4),
    ]:
        if action != "review_parked":
            resume_http(browser, bound_case, text)
        events = rows(
            bound_case,
            "SELECT action, review_seq FROM case_artifact_review_events "
            "WHERE tenant_id=%s AND case_id=%s ORDER BY review_seq",
        )
        assert events[-1:] == [(action, revision - 1)]
        assert len(events) == revision - 1
        for table in ("clearauth_cases", "case_artifact_reviews"):
            field = "revision" if table == "clearauth_cases" else "review_seq"
            assert rows(
                bound_case, f"SELECT {field} FROM {table} WHERE tenant_id=%s AND case_id=%s"
            ) == [(1 if table == "clearauth_cases" else revision - 1,)]


@pytest.mark.asyncio
async def test_stale_source_revision_refuses_park(bound_case):
    target, case_id = bound_case
    with connection_for(target) as conn:
        conn.execute("UPDATE clearauth_cases SET revision=2 WHERE case_id=%s", (case_id,))
    events = [event async for event in graph_events(bound_case)]
    assert events[-1].event == "error"
    assert (
        rows(
            bound_case,
            "SELECT version FROM case_artifact_versions WHERE tenant_id=%s AND case_id=%s",
        )
        == []
    )


@pytest.mark.asyncio
async def test_immutable_history_triggers(bound_case):
    import psycopg

    await park(bound_case)
    target, _ = bound_case
    with connection_for(target) as conn:
        for table in ("case_artifact_versions", "case_artifact_review_events"):
            for statement in (
                f"UPDATE {table} SET version=version",
                f"DELETE FROM {table}",
                f"TRUNCATE {table} CASCADE",
            ):
                with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
                    conn.execute(statement)
        with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
            conn.execute("DELETE FROM case_artifact_reviews")
