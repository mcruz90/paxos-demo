"""Durable replay, stale input, and the bounded review queue."""

import asyncio

import pytest

from main import app as audit_app
from security.sessions import COOKIE_NAME, create_session
from security.tenancy import TenancyScope
from tests.integration.review_fixture import binding
from tests.integration.review_fixture import browser as browser
from tests.integration.review_fixture import isolated_database as isolated_database
from tests.integration.review_fixture import review_client as review_client
from tests.integration.review_fixture import store_target as store_target
from tests.integration.test_postgres_appeal_review import bound_case as bound_case
from tests.integration.test_postgres_appeal_review import park, resume_http, rows
from tests.integration.test_postgres_foundation import connection_for
from tests.integration.test_resume import _exception_payload, _parse_sse_events

pytestmark = pytest.mark.postgres


def version_count_and_revision(bound_case):
    return rows(
        bound_case,
        """SELECT count(v.version), c.revision FROM clearauth_cases c
        LEFT JOIN case_artifact_versions v USING (tenant_id,case_id)
        WHERE c.tenant_id=%s AND c.case_id=%s GROUP BY c.revision""",
    )[0]


@pytest.mark.parametrize("edited", [False, True])
def test_lost_stream_replays_original_terminal(review_client, browser, bound_case, edited):
    payload = _exception_payload("replay") | binding(review_client)

    def generate():
        response = review_client.post("/api/appeal/generate", json=payload)
        return _parse_sse_events(response.text)

    first = generate()
    draft = "".join(e["data"]["text"] for e in first if e["event"] == "chunk")
    original = first[-1]
    assert original["event"] == "done"
    assert version_count_and_revision(bound_case) == (1, 1)
    assert generate() == [original]
    assert version_count_and_revision(bound_case) == (1, 1)
    body = draft + " Reviewed." if edited else None
    signed = resume_http(browser, bound_case, body)
    assert signed["event"] == "done"
    released = version_count_and_revision(bound_case)
    assert released == (2 if edited else 1, 1)
    audit_app.state.audit_store.clear()  # Model a commit which survived but whose in-process audit did not.
    assert resume_http(browser, bound_case, body) == signed
    assert resume_http(browser, bound_case, body) == signed
    assert resume_http(browser, bound_case, "Different text")["event"] == "error"
    records = audit_app.state.audit_store.all_records(TenancyScope.platform())
    assert [(r.idempotency_key, r.artifact_ref, r.reviewed_by) for r in records] == [
        (signed["correlation_id"] + ":resume", signed["ref"], "staff@example.test")
    ]
    assert generate() == [original]
    assert version_count_and_revision(bound_case) == released
    assert rows(
        bound_case,
        "SELECT count(*) FROM case_artifact_review_events WHERE tenant_id=%s AND case_id=%s",
    ) == [(2,)]


def test_changed_case_revision_blocks_resume(browser, bound_case):
    asyncio.run(park(bound_case))
    with connection_for(bound_case[0]) as conn:
        conn.execute(
            "UPDATE clearauth_cases SET revision=revision+1 WHERE case_id=%s", (bound_case[1],)
        )
    terminal = resume_http(browser, bound_case, None)
    assert terminal["event"] == "error" and "Case changed" in terminal["message"]
    assert rows(
        bound_case,
        "SELECT state,released_version FROM case_artifact_reviews WHERE tenant_id=%s AND case_id=%s",
    ) == [("pending", None)]
    assert rows(
        bound_case,
        "SELECT count(*) FROM case_artifact_review_events WHERE tenant_id=%s AND case_id=%s",
    ) == [(1,)]


@pytest.mark.parametrize(("confidence", "tier"), [(0.99, "routine"), (0.85, "complex")])
def test_bound_non_exception_writes_no_review(review_client, bound_case, confidence, tier):
    payload = _exception_payload("non-exception") | binding(review_client)
    payload["criteria_results"] = [
        {
            "rule": {"type": "diagnostic", "label": "Type 2 Diabetes Mellitus"},
            "status": "found",
            "note": "",
            "confidence": confidence,
        }
    ]
    terminal = _parse_sse_events(review_client.post("/api/appeal/generate", json=payload).text)[-1]
    assert terminal["event"] == "done" and terminal["data"]["tier"] == tier
    for table in ("case_artifact_reviews", "case_artifact_versions", "case_artifact_review_events"):
        assert rows(
            bound_case, f"SELECT count(*) FROM {table} WHERE tenant_id=%s AND case_id=%s"
        ) == [(0,)]


def test_queue_returns_oldest_fifty(review_client, bound_case):
    payload = _exception_payload("queue-order") | binding(review_client)
    for attempt in range(1, 52):
        response = review_client.post("/api/appeal/generate", json=payload | {"attempt": attempt})
        assert _parse_sse_events(response.text)[-1]["event"] == "done"
    reviews = review_client.get("/api/reviews/pending").json()["reviews"]
    assert [r["correlation_id"] for r in reviews] == [f"{bound_case[1]}:a{i}" for i in range(1, 51)]


def test_park_replay_with_unavailable_generator(review_client, monkeypatch):
    payload = _exception_payload("offline-replay") | binding(review_client)

    def generate():
        return _parse_sse_events(review_client.post("/api/appeal/generate", json=payload).text)

    original = generate()[-1]
    assert original["event"] == "done"

    def unavailable():
        raise RuntimeError("offline test")

    monkeypatch.setattr("main._build_llm_backend", unavailable)
    assert generate() == [original]


def test_release_replay_requires_original_actor(review_client, browser, bound_case):
    asyncio.run(park(bound_case))
    assert resume_http(browser, bound_case, None)["event"] == "done"
    with connection_for(bound_case[0]) as conn:
        conn.execute("""INSERT INTO clearauth_case_principals
            (tenant_id,subject_id,actor_id,role,active)
            VALUES ('tenant-x','second@example.test','staff-y','clinician',true)""")
        conn.execute("INSERT INTO clearauth_panel_members VALUES ('tenant-x','group-x','staff-y')")
    sid, csrf = create_session("second@example.test", "tenant-x")
    review_client.cookies.set(COOKIE_NAME, sid)
    review_client.headers["X-CSRF-Token"] = csrf
    assert review_client.get(f"/api/patients/PAT-X/cases/{bound_case[1]}").status_code == 200
    audit_app.state.audit_store.clear()
    denied = resume_http(browser, bound_case, None)
    assert denied["event"] == "error"
    assert "No matching release" in denied["message"]
    assert audit_app.state.audit_store.all_records(TenancyScope.platform()) == []
    assert version_count_and_revision(bound_case) == (1, 1)


def test_replay_rechecks_revoked_panel_grant(review_client, browser, bound_case):
    payload = _exception_payload("revoked-replay") | binding(review_client)

    def generate():
        response = review_client.post("/api/appeal/generate", json=payload)
        return _parse_sse_events(response.text)

    assert generate()[-1]["event"] == "done"
    assert resume_http(browser, bound_case, None)["event"] == "done"
    with connection_for(bound_case[0]) as conn:
        conn.execute("""DELETE FROM clearauth_panel_members
            WHERE tenant_id='tenant-x' AND group_id='group-x' AND actor_id='staff-x'""")
    audit_app.state.audit_store.clear()
    [park_retry] = generate()
    release_retry = resume_http(browser, bound_case, None)
    for terminal in (park_retry["data"], release_retry):
        assert terminal["event"] == "error"
        assert terminal["message"] == "case_not_found"
    assert audit_app.state.audit_store.all_records(TenancyScope.platform()) == []
    assert version_count_and_revision(bound_case) == (1, 1)
