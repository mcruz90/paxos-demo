"""Real PostgreSQL tests for GET /api/cases: auth, panel scope, pagination, no-PHI, T-28 seed."""

import base64
import json
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from models.schemas import SEEDED_TENANT_ID
from security.sessions import COOKIE_NAME, create_session, reset_sessions
from tests.integration.test_case_access_api import seed_access
from tests.integration.test_case_repository import store_target as store_target
from tests.integration.test_postgres_foundation import connection_for
from tests.integration.test_postgres_foundation import isolated_database as isolated_database

pytestmark = pytest.mark.postgres
PATIENT_ROOT = "/api/patients/PAT-X/cases"


@pytest.fixture
def browser(store_target, monkeypatch):
    from main import app
    from storage import case_service

    reset_sessions()
    with connection_for(store_target) as conn:
        seed_access(conn)

    @contextmanager
    def connect(_config):
        with connection_for(store_target) as conn:
            yield conn

    monkeypatch.setattr(case_service, "checked_connection", connect)
    monkeypatch.setattr(app.state, "database_config", store_target[0], raising=False)
    client = TestClient(app, base_url="https://testserver", raise_server_exceptions=False)
    sid, csrf = create_session("staff@example.test", "tenant-x")
    client.cookies.set(COOKIE_NAME, sid)
    client.headers["X-CSRF-Token"] = csrf
    yield client, store_target
    client.close()
    reset_sessions()


def _create_n_cases(client: TestClient, count: int) -> list[dict]:
    return [
        client.post(
            PATIENT_ROOT, json={"data_origin": "synthetic", "idempotency_key": f"req-{i}"}
        ).json()
        for i in range(count)
    ]


def test_list_requires_cookie_session_not_bearer_or_expired(browser, monkeypatch):
    import main
    from security import sessions

    client, _ = browser
    assert client.get("/api/cases").status_code == 200

    now = sessions.time.time()
    monkeypatch.setattr(sessions.time, "time", lambda: now + sessions.SESSION_TTL_SECONDS + 1)
    assert client.get("/api/cases").status_code == 401
    monkeypatch.undo()

    client.cookies.clear()
    assert client.get("/api/cases").status_code == 401
    monkeypatch.setattr(main, "_API_SECRET_KEY", "synthetic-service-key")
    client.headers["Authorization"] = "Bearer synthetic-service-key"
    assert client.get("/api/cases").status_code == 401


def test_empty_or_unprivileged_principal_returns_empty_list(browser):
    client, target = browser
    assert client.get("/api/cases").json() == {"cases": [], "next_cursor": None}

    client.post(PATIENT_ROOT, json={"data_origin": "synthetic", "idempotency_key": "req-only"})
    sid, _ = create_session("unassigned@example.test", "tenant-x")
    client.cookies.set(COOKIE_NAME, sid)
    assert client.get("/api/cases").json() == {"cases": [], "next_cursor": None}

    sid2, _ = create_session("staff@example.test", "tenant-x")
    client.cookies.set(COOKIE_NAME, sid2)
    with connection_for(target) as conn:
        conn.execute("UPDATE clearauth_case_principals SET active = false")
    assert client.get("/api/cases").json() == {"cases": [], "next_cursor": None}


def test_deterministic_desc_order_and_created_at_tie_break(browser):
    client, target = browser
    cases = _create_n_cases(client, 3)
    same_ts = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
    with connection_for(target) as conn:
        conn.execute(
            "UPDATE clearauth_cases SET created_at = %s WHERE case_id = ANY(%s)",
            (same_ts, [cases[0]["case_id"], cases[1]["case_id"]]),
        )
        conn.execute(
            "UPDATE clearauth_cases SET created_at = %s WHERE case_id = %s",
            (same_ts - timedelta(minutes=5), cases[2]["case_id"]),
        )
    resp = client.get("/api/cases")
    assert resp.status_code == 200
    returned_ids = [item["case_id"] for item in resp.json()["cases"]]
    expected_ties = sorted([cases[0]["case_id"], cases[1]["case_id"]], reverse=True)
    assert returned_ids == expected_ties + [cases[2]["case_id"]]


def test_pagination_limit_cursor_idempotency_and_summary_fields(browser):
    client, target = browser
    created = _create_n_cases(client, 5)
    base_ts = datetime(2026, 12, 1, 8, 0, tzinfo=UTC)
    with connection_for(target) as conn:
        for idx, row in enumerate(created):
            conn.execute(
                "UPDATE clearauth_cases SET created_at = %s WHERE case_id = %s",
                (base_ts + timedelta(minutes=idx), row["case_id"]),
            )

    page1 = client.get("/api/cases?limit=2").json()
    assert len(page1["cases"]) == 2
    assert page1["next_cursor"] is not None
    assert (
        client.get(f"/api/cases?limit=2&cursor={page1['next_cursor']}").json()
        == client.get(f"/api/cases?limit=2&cursor={page1['next_cursor']}").json()
    )

    page2 = client.get(f"/api/cases?limit=2&cursor={page1['next_cursor']}").json()
    assert len(page2["cases"]) == 2
    assert page2["next_cursor"] is not None

    page3 = client.get(f"/api/cases?limit=2&cursor={page2['next_cursor']}").json()
    assert len(page3["cases"]) == 1
    assert page3["next_cursor"] is None

    all_items = page1["cases"] + page2["cases"] + page3["cases"]
    expected_order = [row["case_id"] for row in reversed(created)]
    assert [item["case_id"] for item in all_items] == expected_order
    for item in all_items:
        assert set(item.keys()) == {
            "case_id",
            "patient_ref",
            "revision",
            "created_at",
            "data_origin",
        }
        assert "tenant_id" not in item


@pytest.mark.parametrize(
    "query",
    [
        "limit=0",
        "limit=51",
        "limit=abc",
        "cursor=not_valid_json_b64",
        f"cursor={'a' * 257}",
        "cursor="
        + base64.urlsafe_b64encode(
            json.dumps(
                {
                    "v": 1,
                    "created_at": "2026-12-01T10:00:00Z",
                    "case_id": "11111111-2222-4333-8444-555555555555",
                    "extra": "nope",
                }
            ).encode()
        )
        .decode("ascii")
        .rstrip("="),
    ],
)
def test_bounds_and_cursor_validation_return_422(browser, query):
    client, _ = browser
    assert client.get(f"/api/cases?{query}").status_code == 422


def test_tenant_panel_isolation_dedupe_and_revocation(browser):
    client, target = browser
    created = client.post(
        PATIENT_ROOT, json={"data_origin": "synthetic", "idempotency_key": "req-x"}
    ).json()
    with connection_for(target) as conn:
        # Overlapping second panel group covering PAT-X must not duplicate rows.
        conn.execute("INSERT INTO clearauth_panel_groups VALUES ('tenant-x','group-x2')")
        conn.execute("INSERT INTO clearauth_panel_members VALUES ('tenant-x','group-x2','staff-x')")
        conn.execute("INSERT INTO clearauth_panel_patients VALUES ('tenant-x','group-x2','PAT-X')")
        # Unassigned patient in same tenant and foreign-tenant case stay hidden.
        conn.execute(
            "INSERT INTO clearauth_cases (tenant_id, case_id, patient_ref, data_origin) VALUES "
            "('tenant-x', 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', 'PAT-Y', 'synthetic'),"
            "('tenant-y', 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb', 'PAT-X', 'synthetic')"
        )

    listed = client.get("/api/cases").json()["cases"]
    assert [row["case_id"] for row in listed] == [created["case_id"]]

    with connection_for(target) as conn:
        conn.execute("DELETE FROM clearauth_panel_patients WHERE patient_ref = 'PAT-X'")
    assert client.get("/api/cases").json()["cases"] == []


def test_seed_live_stack_case_appears_in_list(browser, monkeypatch):
    from tools import seed_live_stack

    client, target = browser

    @contextmanager
    def connect(_config):
        with connection_for(target) as conn:
            yield conn

    monkeypatch.setattr(seed_live_stack, "checked_connection", connect)
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@127.0.0.1:55432/clearauth_integration")
    seed_live_stack.main()

    sid, _ = create_session("reviewer", SEEDED_TENANT_ID)
    client.cookies.set(COOKIE_NAME, sid)
    resp = client.get("/api/cases")
    assert resp.status_code == 200
    items = resp.json()["cases"]
    assert len(items) == 1
    assert items[0]["patient_ref"] == seed_live_stack.PATIENT
    assert items[0]["case_id"] == str(seed_live_stack.CASE_ID)
    assert items[0]["revision"] == 1


def test_every_listed_case_is_readable_and_assessable_by_same_principal(browser):
    client, target = browser
    with connection_for(target) as conn:
        conn.execute("INSERT INTO clearauth_panel_patients VALUES ('tenant-x','group-x','PAT-Y')")
        conn.execute(
            "INSERT INTO clearauth_cases (tenant_id, case_id, patient_ref, data_origin) VALUES "
            "('tenant-x', 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', 'PAT-Z', 'synthetic'),"
            "('tenant-y', 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb', 'PAT-X', 'synthetic')"
        )
    client.post(PATIENT_ROOT, json={"data_origin": "synthetic", "idempotency_key": "req-px"})
    client.post(
        "/api/patients/PAT-Y/cases", json={"data_origin": "synthetic", "idempotency_key": "req-py"}
    )

    listed = client.get("/api/cases").json()["cases"]
    assert {item["patient_ref"] for item in listed} == {"PAT-X", "PAT-Y"}
    for item in listed:
        base = f"/api/patients/{item['patient_ref']}/cases/{item['case_id']}"
        assert client.get(base).status_code == 200
        assert client.get(base + "/assessment").status_code == 200

    assert (
        client.get("/api/patients/PAT-Z/cases/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa").status_code
        == 404
    )
    assert (
        client.get("/api/patients/PAT-X/cases/bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb").status_code
        == 404
    )
