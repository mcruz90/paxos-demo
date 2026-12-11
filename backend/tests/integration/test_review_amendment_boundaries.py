"""Authorization, isolation, revision and replay checks for the amendment."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import replace
from functools import partial
from threading import Barrier
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql

from cases.assessment_sources import PediatricFixtureReader
from main import app
from models.schemas import CaseIdentity
from storage.appeal_review_service import ReviewService
from storage.connection import checked_connection
from tests.integration.review_fixture import browser as browser
from tests.integration.review_fixture import isolated_database as isolated_database
from tests.integration.review_fixture import review_client as review_client
from tests.integration.review_fixture import store_target as store_target
from tests.integration.test_case_access_api import KEY, ROOT
from tests.integration.test_case_panel_authorization import IDENTITY
from tests.integration.test_discovery_api import QUERY, command
from tests.integration.test_postgres_appeal_review import bound_case as bound_case
from tests.integration.test_postgres_appeal_review import rows
from tests.integration.test_postgres_foundation import connection_for
from tests.integration.test_resume import _exception_payload
from tests.integration.test_review_replacement import decide, generate, park_ok, request_for

pytestmark = pytest.mark.postgres


@pytest.fixture(params=["PAT-X", None], ids=["explicit-patient", "resolved-patient"])
def review_locks(bound_case, request):
    target, case_id = bound_case
    statements = []

    class Calls:
        def __init__(self, conn):
            self.conn = conn

        def __getattr__(self, name):
            return getattr(self.conn, name)

        def execute(self, query, params=None):
            statements.append((" ".join(query.lower().split()), params))
            return self.conn.execute(query, params)

    @contextmanager
    def observed():
        with connection_for(target) as conn:
            yield Calls(conn)

    with ReviewService(observed, IDENTITY).locked(case_id, 1, request.param):
        pass
    return statements


def test_r1_review_lock_order(review_locks):
    shared = next(i for i, (q, _) in enumerate(review_locks) if "for share" in q)
    case = next(i for i, (q, _) in enumerate(review_locks) if "for update" in q)
    assert shared < case


def test_r2_case_lock_is_patient_scoped(review_locks):
    [(query, params)] = [(q, p) for q, p in review_locks if "for update" in q]
    predicate = query.partition(" where ")[2].partition(" for update")[0].replace(" ", "")
    assert all(f"{column}=%s" in predicate for column in ("tenant_id", "patient_ref", "case_id"))
    assert "tenant-x" in params and "PAT-X" in params


def test_r11_review_isolation_before_identity_query(isolated_database):
    config, _ = isolated_database
    user = "review_test_" + uuid4().hex
    password = uuid4().hex
    ident = sql.Identifier(user)
    with checked_connection(config) as conn:
        conn.execute(
            sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(ident, sql.Literal(password))
        )
        conn.execute(
            sql.SQL("ALTER ROLE {} SET default_transaction_isolation='repeatable read'").format(
                ident
            )
        )
    try:
        with psycopg.connect(
            dbname=config.database, host=config.host, port=config.port, user=user, password=password
        ) as unpinned:
            assert unpinned.execute("SHOW transaction_isolation").fetchone() == ("repeatable read",)
        with checked_connection(replace(config, user=user, password=password)) as review:
            assert review.execute("SHOW transaction_isolation").fetchone() == ("read committed",)
    finally:
        with checked_connection(config) as conn:
            conn.execute(sql.SQL("DROP ROLE {}").format(ident))


@pytest.fixture(params=["PAT-X", "PT-4202"])
def fixture_case(review_client, store_target, request, monkeypatch):
    patient = request.param
    if patient != "PAT-X":
        with connection_for(store_target) as conn:
            conn.execute(
                "INSERT INTO clearauth_panel_patients VALUES ('tenant-x','group-x',%s)", (patient,)
            )
    root = ROOT.replace("PAT-X", patient)
    case = review_client.post(root, json=KEY).json()
    path = root + "/" + case["case_id"]
    reader = PediatricFixtureReader(
        case["case_id"] if patient == "PAT-X" else None,
        "tenant-x",
        patient,
        case["case_id"] if patient == "PT-4202" else None,
    )
    monkeypatch.setattr(app.state, "assessment_reader", reader, raising=False)
    return review_client, path, case, store_target


def test_r12_replacement_keeps_sources_and_discovery(fixture_case):
    client, path, case, _ = fixture_case
    before = client.get(path + "/assessment").json()
    search = client.post(path + "/discovery", json=QUERY).json()
    assert before["revision"] == 1 and "sources" not in before["blockers"]
    fields = {k: case[k] for k in ("tenant_id", "case_id", "patient_ref")}
    for attempt, extra in [(1, {}), (2, {"replaces_attempt": 1})]:
        body = _exception_payload("explicit-replacement") | {"attempt": attempt} | fields | extra
        assert generate(client, body)["event"] == "done"
    assert client.get(path).json()["revision"] == 1
    assert client.get(path + "/assessment").json() == before
    assert client.get(path + "/discovery/" + search["query_id"]).json() == search
    item = search["items"][0]
    attached = client.post(path + "/attachments", json=command(item, "after-replacement"))
    assert attached.status_code == 200, attached.text
    assert attached.json()["item"] == item


def test_r18_genuine_input_change_rejects_old_sources(fixture_case):
    client, path, case, target = fixture_case
    search = client.post(path + "/discovery", json=QUERY).json()
    item = search["items"][0]
    with connection_for(target) as conn:
        conn.execute("UPDATE clearauth_cases SET revision=2 WHERE case_id=%s", (case["case_id"],))
    result = client.post(
        path + "/attachments", json=command(item, "stale") | {"expected_revision": 2}
    )
    assert result.status_code == 409 and "stale_case_revision" in result.text
    assert "sources" in client.get(path + "/assessment").json()["blockers"]


@pytest.mark.parametrize("conflict", [False, True])
def test_r14_same_attempt_producers_bind_before_park(
    review_client, bound_case, monkeypatch, conflict
):
    start = Barrier(2)
    bind = ReviewService.bind

    def synchronized(self, request):
        result = bind(self, request)
        start.wait(timeout=10)
        return result

    monkeypatch.setattr(ReviewService, "bind", synchronized)
    first = request_for(review_client)
    second = first | ({"denial_reason": "other"} if conflict else {})
    with ThreadPoolExecutor(2) as pool:
        outcomes = list(pool.map(partial(generate, review_client), [first, second]))
    if conflict:
        assert sorted(e["event"] for e in outcomes) == ["done", "error"]
        assert (
            "different appeal"
            in next(e for e in outcomes if e["event"] == "error")["data"]["message"]
        )
    else:
        assert outcomes[0] == outcomes[1] and outcomes[0]["event"] == "done"
    assert rows(
        bound_case, "SELECT count(*) FROM case_artifact_versions WHERE tenant_id=%s AND case_id=%s"
    ) == [(1,)]


def test_r16_release_replay_after_input_change(review_client, bound_case):
    from storage.appeal_review_repository import ReviewError

    target, case_id = bound_case
    park_ok(review_client)
    first = decide(review_client, case_id, 1)
    assert first["event"] == "done"
    with connection_for(target) as conn:
        conn.execute("UPDATE clearauth_cases SET revision=revision+1 WHERE case_id=%s", (case_id,))
        conn.execute("""INSERT INTO clearauth_case_principals (tenant_id,subject_id,actor_id,role,active)
            VALUES ('tenant-x','second','second','clinician',true)""")
        conn.execute("INSERT INTO clearauth_panel_members VALUES ('tenant-x','group-x','second')")
    assert decide(review_client, case_id, 1) == first
    other = ReviewService(
        partial(connection_for, target), CaseIdentity(tenant_id="tenant-x", subject_id="second")
    )
    with pytest.raises(ReviewError, match="No matching release"):
        other.resume(f"{case_id}:a1", None)
