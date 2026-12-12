"""Acceptance cases for case-local review sequence and explicit replacement."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from pydantic import ValidationError

from models.schemas import AppealRequest
from storage.appeal_review_repository import ReviewError
from storage.appeal_review_service import ReviewService
from tests.integration.review_fixture import binding
from tests.integration.review_fixture import bound_service as bound_service
from tests.integration.review_fixture import browser as browser
from tests.integration.review_fixture import isolated_database as isolated_database
from tests.integration.review_fixture import review_client as review_client
from tests.integration.review_fixture import store_target as store_target
from tests.integration.test_appeal_review_transactions import generate
from tests.integration.test_postgres_appeal_review import bound_case as bound_case
from tests.integration.test_postgres_appeal_review import rows
from tests.integration.test_postgres_foundation import connection_for
from tests.integration.test_resume import _exception_payload

pytestmark = pytest.mark.postgres


def request_for(client, attempt=1, target=None):
    body = _exception_payload("explicit-replacement") | binding(client) | {"attempt": attempt}
    if target is not None:
        body["replaces_attempt"] = target
    return body


def park_ok(client, attempt=1, target=None):
    terminal = generate(client, request_for(client, attempt, target))
    assert terminal["event"] == "done", terminal
    return terminal


def decide(client, case_id, attempt, text=None):
    from tests.integration.test_resume import _parse_sse_events

    response = client.post(
        "/api/appeal/resume",
        json={
            "correlation_id": f"{case_id}:a{attempt}",
            "edited_text": text,
        },
    )
    return _parse_sse_events(response.text)[-1]


def test_r3_access_loss_at_finalization(review_client, bound_case, monkeypatch, caplog):
    original = ReviewService.park

    def revoked(service, binding, state):
        with connection_for(bound_case[0]) as conn:
            conn.execute("""DELETE FROM clearauth_panel_members
                WHERE tenant_id='tenant-x' AND group_id='group-x' AND actor_id='staff-x'""")
        return original(service, binding, state)

    monkeypatch.setattr(ReviewService, "park", revoked)
    event = generate(review_client, request_for(review_client))
    assert event["event"] == "error"
    assert event["data"]["message"] == "case_not_found"
    assert not any(record.exc_info for record in caplog.records)
    for table in ("case_artifact_reviews", "case_artifact_versions", "case_artifact_review_events"):
        assert not rows(bound_case, f"SELECT 1 FROM {table} WHERE tenant_id=%s AND case_id=%s")


def test_r4_superseded_refuses_signoff(review_client, bound_case):
    park_ok(review_client)
    park_ok(review_client, 2, 1)
    pending = review_client.get("/api/reviews/pending").json()["reviews"]
    assert [r["correlation_id"] for r in pending] == [f"{bound_case[1]}:a2"]
    result = decide(review_client, bound_case[1], 1)
    assert result["event"] == "error" and "supersed" in result["data"]["message"].lower()


def test_r5_target_participates_in_fingerprint(review_client):
    park_ok(review_client)
    park_ok(review_client, 2)
    park_ok(review_client, 3, 1)
    result = generate(review_client, request_for(review_client, 3, 2))
    assert result["event"] == "error" and "different appeal" in result["data"]["message"]


@pytest.mark.parametrize("target", [0, -1, 2, 3, 2147483648])
def test_r6_invalid_target(review_client, target):
    with pytest.raises(ValidationError):
        AppealRequest.model_validate(request_for(review_client, 2, target))


def test_r7_replace_after_edit_rejection(review_client, bound_case):
    park_ok(review_client)
    assert decide(review_client, bound_case[1], 1, "short")["data"]["resume_gate"] == "edit_failed"
    park_ok(review_client, 2, 1)
    assert rows(
        bound_case,
        """SELECT action FROM case_artifact_review_events
        WHERE tenant_id=%s AND case_id=%s ORDER BY review_seq""",
    ) == [("review_parked",), ("edit_rejected",), ("review_parked",), ("review_superseded",)]


def test_r8_supersede_receipt(review_client, bound_case):
    park_ok(review_client)
    park_ok(review_client, 2, 1)
    assert rows(
        bound_case,
        """SELECT s.idempotency_key,s.actor_id=p.actor_id,s.command_sha256=p.command_sha256
        FROM case_artifact_review_events s JOIN case_artifact_review_events p USING(tenant_id,case_id)
        WHERE s.tenant_id=%s AND s.case_id=%s AND s.action='review_superseded'
          AND p.action='review_parked' AND p.attempt=2""",
    ) == [("supersede", True, True)]


def test_r10_edit_inherits_input_revision(review_client, bound_case):
    import psycopg

    park_ok(review_client)
    with connection_for(bound_case[0]) as conn:
        with pytest.raises(psycopg.errors.ForeignKeyViolation), conn.transaction():
            conn.execute(
                """INSERT INTO case_artifact_versions
                SELECT (jsonb_populate_record(NULL::case_artifact_versions, to_jsonb(v) ||
                '{"version":2,"parent_version":1,"source_case_revision":2,"provenance":"human_edit"}')).*
                FROM case_artifact_versions v WHERE v.case_id=%s""",
                (bound_case[1],),
            )


def test_r13_only_one_replacement_wins(review_client, bound_case):
    park_ok(review_client)
    requests = [request_for(review_client, a, 1) for a in (2, 3)]
    start = Barrier(2)

    def run(payload):
        start.wait(timeout=10)
        return generate(review_client, payload)["event"]

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(run, requests)) == ["done", "error"]
    assert rows(
        bound_case,
        "SELECT state FROM case_artifact_reviews WHERE tenant_id=%s AND case_id=%s AND attempt=1",
    ) == [("superseded",)]
    assert rows(
        bound_case, "SELECT count(*) FROM case_artifact_versions WHERE tenant_id=%s AND case_id=%s"
    ) == [(2,)]


@pytest.mark.parametrize("close", ["release", "replace"])
def test_r15_replay_after_replacement_closes(review_client, bound_case, close):
    park_ok(review_client)
    original = park_ok(review_client, 3, 1)
    assert park_ok(review_client, 3, 1) == original
    if close == "release":
        assert decide(review_client, bound_case[1], 3)["event"] == "done"
    else:
        park_ok(review_client, 4, 3)
    before = rows(
        bound_case,
        "SELECT count(*) FROM case_artifact_review_events WHERE tenant_id=%s AND case_id=%s",
    )
    assert park_ok(review_client, 3, 1) == original
    assert (
        rows(
            bound_case,
            "SELECT count(*) FROM case_artifact_review_events WHERE tenant_id=%s AND case_id=%s",
        )
        == before
    )
    assert rows(
        bound_case,
        "SELECT state FROM case_artifact_reviews WHERE tenant_id=%s AND case_id=%s AND attempt=1",
    ) == [("superseded",)]


def test_r17_unbound_target():
    with pytest.raises(ValidationError):
        AppealRequest.model_validate(
            _exception_payload("unbound") | {"attempt": 2, "replaces_attempt": 1}
        )


@pytest.mark.parametrize("confidence", [0.99, 0.85])
def test_r17_nonexception_reports_pending_target(review_client, bound_case, confidence):
    park_ok(review_client)
    body = request_for(review_client, 2, 1)
    body["criteria_results"] = [
        {
            "rule": {"type": "diagnostic", "label": "Type 2 Diabetes Mellitus"},
            "status": "found",
            "note": "",
            "confidence": confidence,
        }
    ]
    result = generate(review_client, body)
    assert result["event"] == "done"
    assert result["data"]["pending_target_attempt"] == 1
    assert rows(
        bound_case,
        "SELECT attempt,state FROM case_artifact_reviews WHERE tenant_id=%s AND case_id=%s",
    ) == [(1, "pending")]


def test_pending_target_rechecks_bound_revision(review_client, bound_case, bound_service):
    request = AppealRequest.model_validate(request_for(review_client, 2, 1))
    service, _ = bound_service
    binding = service.bind(request)
    with connection_for(bound_case[0]) as conn:
        conn.execute(
            "UPDATE clearauth_cases SET revision=revision+1 WHERE case_id=%s", (binding.case_id,)
        )
    park_ok(review_client)
    with pytest.raises(ReviewError, match="Case changed"):
        service.pending_target(binding, request)


def test_two_independent_holds_can_both_release(review_client, bound_case):
    park_ok(review_client)
    park_ok(review_client, 2)
    for attempt in (2, 1):
        assert decide(review_client, bound_case[1], attempt)["event"] == "done"


@pytest.mark.parametrize("state", ["missing", "released", "superseded", "stale", "foreign_case"])
def test_unavailable_target_leaves_attempt_retryable(review_client, bound_case, state):
    from tests.integration.test_case_access_api import ROOT

    fields = request_for(review_client, 3, 1)
    if state != "missing":
        park_ok(review_client)
    if state == "released":
        assert decide(review_client, bound_case[1], 1)["event"] == "done"
    elif state == "superseded":
        park_ok(review_client, 2, 1)
    elif state == "stale":
        with connection_for(bound_case[0]) as conn:
            conn.execute(
                "UPDATE clearauth_cases SET revision=revision+1 WHERE case_id=%s", (bound_case[1],)
            )
    elif state == "foreign_case":
        fields["case_id"] = review_client.post(
            ROOT, json={"data_origin": "synthetic", "idempotency_key": "second-case"}
        ).json()["case_id"]

    case = bound_case[0], fields["case_id"]

    def counts():
        return [
            rows(case, f"SELECT count(*) FROM {table} WHERE tenant_id=%s AND case_id=%s")
            for table in (
                "case_artifact_versions",
                "case_artifact_reviews",
                "case_artifact_review_events",
            )
        ]

    before = counts()
    result = generate(review_client, fields)
    assert (
        result["event"] == "error"
        and result["data"]["message"] == "Replacement target is unavailable."
    )
    assert counts() == before
    del fields["replaces_attempt"]
    assert generate(review_client, fields)["event"] == "done"


def test_failure_between_park_and_supersede_rolls_back(review_client, bound_case, monkeypatch):
    from storage.appeal_review_repository import ReviewError, ReviewRepository

    park_ok(review_client)
    event = ReviewRepository.event

    def fail(repo, artifact, version, action, *args, **kwargs):
        if action == "review_superseded":
            raise ReviewError("Review could not be saved.")
        return event(repo, artifact, version, action, *args, **kwargs)

    monkeypatch.setattr(ReviewRepository, "event", fail)
    assert generate(review_client, request_for(review_client, 2, 1))["event"] == "error"
    assert rows(
        bound_case,
        "SELECT state,review_seq FROM case_artifact_reviews WHERE tenant_id=%s AND case_id=%s",
    ) == [("pending", 1)]
    for table in ("case_artifact_versions", "case_artifact_review_events"):
        assert rows(
            bound_case, f"SELECT count(*) FROM {table} WHERE tenant_id=%s AND case_id=%s"
        ) == [(1,)]
