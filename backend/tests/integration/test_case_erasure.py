from uuid import uuid4

import pytest

from main import app as audit_app
from tests.integration.review_fixture import review_client as review_client
from tests.integration.test_case_access_api import KEY, ROOT
from tests.integration.test_case_access_api import browser as browser
from tests.integration.test_case_repository import store_target as store_target
from tests.integration.test_discovery_api import anchor as anchor
from tests.integration.test_discovery_api import command, discover
from tests.integration.test_postgres_appeal_review import bound_case as bound_case
from tests.integration.test_postgres_appeal_review import rows
from tests.integration.test_postgres_foundation import connection_for
from tests.integration.test_postgres_foundation import isolated_database as isolated_database
from tests.integration.test_review_replacement import park_ok

pytestmark = pytest.mark.postgres


def test_erasure_requires_admin_and_replays_without_patient(browser):
    client, target = browser
    case = client.post(ROOT, json=KEY).json()["case_id"]
    path = f"{ROOT}/{case}/erasure"
    body = {"request_id": str(uuid4())}
    assert client.post(path, json=body).status_code == 404
    with connection_for(target) as conn:
        conn.execute("UPDATE clearauth_case_principals SET role = 'admin'")
    result = client.post(path, json=body)
    assert result.status_code == 200, result.text
    replay = client.post(path.replace("PAT-X", "PAT-Y"), json=body)
    assert replay.json() == result.json()
    assert client.get(f"{ROOT}/{case}").status_code == 404
    assert client.post(path, json={"request_id": str(uuid4())}).status_code == 404
    with connection_for(target) as conn:
        assert conn.execute("SELECT count(*) FROM case_erasures").fetchone() == (1,)


def test_erases_replaced_review_history_and_pending_queue(review_client, bound_case):
    target, case_id = bound_case
    park_ok(review_client)
    park_ok(review_client, 2, 1)
    with connection_for(target) as conn:
        conn.execute("UPDATE clearauth_case_principals SET role='admin'")
    response = review_client.post(f"{ROOT}/{case_id}/erasure", json={"request_id": str(uuid4())})
    assert response.status_code == 200, response.text
    assert review_client.get("/api/reviews/pending").json()["reviews"] == []
    for table in ("case_artifact_review_events", "case_artifact_reviews", "case_artifact_versions"):
        assert not rows(bound_case, f"SELECT 1 FROM {table} WHERE tenant_id=%s AND case_id=%s")


def test_failed_erasure_rolls_back_then_retry_succeeds(browser):
    client, target = browser
    case = client.post(ROOT, json=KEY).json()["case_id"]
    body = {"request_id": str(uuid4())}
    path = f"{ROOT}/{case}/erasure"
    with connection_for(target) as conn:
        conn.execute("UPDATE clearauth_case_principals SET role='admin'")
        conn.execute(
            "CREATE TRIGGER reject_case_delete BEFORE DELETE ON clearauth_cases "
            "FOR EACH STATEMENT EXECUTE FUNCTION reject_artifact_history_change()"
        )
    assert client.post(path, json=body).status_code == 503
    with connection_for(target) as conn:
        assert conn.execute("SELECT count(*) FROM case_erasures").fetchone() == (0,)
        assert conn.execute("SELECT count(*) FROM clearauth_case_events").fetchone() == (1,)
        conn.execute("DROP TRIGGER reject_case_delete ON clearauth_cases")
    assert client.post(path, json=body).status_code == 200


def test_erasure_conflict_and_foreign_case_indistinguishable_from_absent(browser):
    client, target = browser
    first = client.post(ROOT, json=KEY).json()["case_id"]
    second = client.post(ROOT, json=KEY | {"idempotency_key": "neighbor"}).json()["case_id"]
    body = {"request_id": str(uuid4())}
    foreign = uuid4()
    with connection_for(target) as conn:
        conn.execute("UPDATE clearauth_case_principals SET role='admin'")
        conn.execute(
            "INSERT INTO clearauth_cases(tenant_id,case_id,patient_ref,data_origin)"
            " VALUES ('foreign',%s,'PAT-X','synthetic')",
            (foreign,),
        )
    assert client.post(f"{ROOT}/{first}/erasure", json=body).status_code == 200
    assert client.post(f"{ROOT}/{second}/erasure", json=body).status_code == 409
    for missing in (foreign, uuid4(), first):
        response = client.post(f"{ROOT}/{missing}/erasure", json={"request_id": str(uuid4())})
        assert (response.status_code, response.json()) == (404, {"detail": "case_not_found"})
    assert client.get(f"{ROOT}/{second}").status_code == 200


def test_sweep_skips_erasure_and_concurrent_case_writer_gets_not_found(browser):
    from concurrent.futures import ThreadPoolExecutor
    from datetime import UTC, datetime, timedelta
    from threading import Event

    from storage.case_erasure import erase_case
    from storage.retention_sweep import sweep_expired
    from tests.integration.test_case_panel_authorization import IDENTITY
    from tests.integration.test_discovery_api import QUERY

    client, target = browser
    case = client.post(ROOT, json=KEY).json()["case_id"]
    started = Event()

    def write():
        started.set()
        return client.post(f"{ROOT}/{case}/discovery", json=QUERY)

    with connection_for(target) as conn:
        conn.execute("UPDATE clearauth_case_principals SET role='admin'")
    with ThreadPoolExecutor(max_workers=1) as executor:
        with connection_for(target) as deleting:
            erase_case(deleting, IDENTITY, "PAT-X", case, uuid4())
            with connection_for(target) as sweep:
                assert sweep_expired(sweep, datetime.now(UTC) + timedelta(days=31), 5) == 0
            future = executor.submit(write)
            assert started.wait(2)
        assert future.result(timeout=5).status_code == 404
    with connection_for(target) as conn:
        assert conn.execute("SELECT count(*) FROM case_erasures").fetchone() == (1,)


def test_erasure_removes_discovery_attachments_receipts_and_events(anchor):
    client, path, target = anchor
    item = discover(client, path)[0]
    assert client.post(path + "/attachments", json=command(item, "attach")).status_code == 200
    with connection_for(target) as conn:
        conn.execute("UPDATE clearauth_case_principals SET role='admin'")
    assert client.post(path + "/erasure", json={"request_id": str(uuid4())}).status_code == 200
    with connection_for(target) as conn:
        for table in (
            "discovery_receipts",
            "discovery_attachments",
            "discovery_results",
            "discovery_queries",
            "clearauth_case_events",
            "clearauth_cases",
        ):
            assert conn.execute(f"SELECT count(*) FROM {table}").fetchone() == (0,)


def test_tombstone_from_an_earlier_transaction_cannot_unlock_history(review_client, bound_case):
    import psycopg

    park_ok(review_client)
    target, case = bound_case
    with connection_for(target) as conn:
        conn.execute(
            "INSERT INTO case_erasures(tenant_id,case_id,reason,erased_at) "
            "VALUES ('tenant-x',%s,'expiry',now())",
            (case,),
        )
    with connection_for(target) as conn:
        for table in (
            "case_artifact_review_events",
            "case_artifact_reviews",
            "case_artifact_versions",
        ):
            with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
                conn.execute(f"DELETE FROM {table} WHERE case_id=%s", (case,))


def test_second_admin_in_same_tenant_cannot_replay_receipt(browser):
    from security.sessions import COOKIE_NAME, create_session

    client, target = browser
    case_id = client.post(ROOT, json=KEY).json()["case_id"]
    path = f"{ROOT}/{case_id}/erasure"
    body = {"request_id": str(uuid4())}
    with connection_for(target) as conn:
        conn.execute("UPDATE clearauth_case_principals SET role='admin'")
        conn.execute(
            "INSERT INTO clearauth_case_principals VALUES "
            "('tenant-x','second@example.test','staff-y','admin',true)"
        )
    assert client.post(path, json=body).status_code == 200
    sid, csrf = create_session("second@example.test", "tenant-x")
    client.cookies.set(COOKIE_NAME, sid)
    client.headers["X-CSRF-Token"] = csrf
    replay = client.post(path, json=body)
    assert (replay.status_code, replay.json()) == (404, {"detail": "case_not_found"})


def test_concurrent_exact_erasure_waits_then_replays(browser):
    from concurrent.futures import ThreadPoolExecutor
    from queue import Empty, Queue
    from time import monotonic, sleep

    from storage.case_erasure import erase_case
    from tests.integration.test_case_panel_authorization import IDENTITY

    client, target = browser
    case = client.post(ROOT, json=KEY).json()["case_id"]
    key = uuid4()
    second_pid: Queue[int] = Queue()
    with connection_for(target) as conn:
        conn.execute("UPDATE clearauth_case_principals SET role='admin'")

    def retry():
        with connection_for(target) as second:
            second_pid.put(second.info.backend_pid)
            return erase_case(second, IDENTITY, "PAT-X", case, key)

    with ThreadPoolExecutor(max_workers=1) as pool:
        with connection_for(target) as first:
            receipt = erase_case(first, IDENTITY, "PAT-X", case, key)
            pending = pool.submit(retry)
            try:
                pid = second_pid.get(timeout=3)
            except Empty:
                pytest.fail(
                    "Retry connection did not report its PostgreSQL backend PID within 3 seconds"
                )
            deadline = monotonic() + 1.5
            while True:
                blockers = first.execute("SELECT pg_blocking_pids(%s)", (pid,)).fetchone()[0]
                if first.info.backend_pid in blockers:
                    break
                assert monotonic() < deadline, "retry did not block on the first transaction"
                sleep(0.01)
        assert pending.result(timeout=3) == receipt
    with connection_for(target) as conn:
        assert conn.execute("SELECT count(*) FROM case_erasures").fetchone() == (1,)


def test_erasure_removes_case_attempt_from_audit_endpoint(browser):
    from tests.unit.test_audit_store import _record

    client, target = browser
    case = client.post(ROOT, json=KEY).json()["case_id"]
    attempt = f"{case}:a1"
    audit_app.state.audit_store.write(_record(attempt).model_copy(update={"tenant_id": "tenant-x"}))

    def visible_attempts():
        response = client.get("/api/audit/records")
        assert response.status_code == 200
        return {r["correlation_id"] for r in response.json()["records"]}

    assert attempt in visible_attempts()
    with connection_for(target) as conn:
        conn.execute("UPDATE clearauth_case_principals SET role='admin'")
    assert (
        client.post(f"{ROOT}/{case}/erasure", json={"request_id": str(uuid4())}).status_code == 200
    )
    assert attempt not in visible_attempts()
