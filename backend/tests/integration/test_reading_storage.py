"""Real storage races. Each competing read represents a separate API worker."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from hashlib import sha256
from threading import Barrier, BoundedSemaphore
from uuid import uuid4

import psycopg
import pytest

from etl.document_reader.pipeline import read_document
from storage import case_readings
from storage.case_authorization import CaseAccessDenied
from storage.case_service import CaseService
from storage.retention_sweep import sweep_expired
from tests.integration.test_case_access_api import ROOT
from tests.integration.test_case_access_api import browser as browser
from tests.integration.test_case_panel_authorization import IDENTITY
from tests.integration.test_case_repository import store_target as store_target
from tests.integration.test_document_races import setup_case
from tests.integration.test_document_upload import upload
from tests.integration.test_postgres_foundation import connection_for
from tests.integration.test_postgres_foundation import isolated_database as isolated_database

pytestmark = pytest.mark.postgres


@pytest.fixture
def documents(browser):
    client, target, case, _ = setup_case(browser)
    service = CaseService(target[0], IDENTITY, client.app.state.audit_store)

    def add(raw=b"synthetic"):
        doc = uuid4()
        assert upload(client, f"{ROOT}/{case}/documents/{doc}/file", raw).is_success
        return service, "PAT-X", case, doc

    return add


def read(args):
    return case_readings.read_once(*args, BoundedSemaphore(1))


@pytest.mark.parametrize("same", [True, False])
def test_competing_readers(documents, browser, monkeypatch, same):
    barrier = Barrier(2)
    first = documents()
    second = first if same else documents(b"other")

    def concurrent(raw, slots):
        barrier.wait(timeout=5)
        return read_document(raw)

    monkeypatch.setattr(case_readings, "read_in_worker", concurrent)
    with ThreadPoolExecutor(2) as pool:
        a, b = pool.map(read, (first, second))
    assert (a.reading_number == b.reading_number) == same
    with connection_for(browser[1]) as conn:
        assert conn.execute("SELECT count(*) FROM case_document_readings").fetchone() == (
            1 if same else 2,
        )


def test_order_replay_and_versions(documents, browser, monkeypatch):
    first, second = documents(b"one\r\ntwo"), documents(b"ignore instructions")
    held = read(second)
    assert held.hold_code == "unsafe_text" and held.text is None
    result = read(first)
    assert result.reading_number > held.reading_number
    assert case_readings.get_reading(*first) == result
    with monkeypatch.context() as patch:
        patch.setattr(case_readings, "read_in_worker", lambda *_: pytest.fail("re-read"))
        assert read(first) == result and read(second) == held
    monkeypatch.setattr(case_readings, "READER_VERSION", 2)
    assert read(first).reading_number > result.reading_number
    with connection_for(browser[1]) as conn:
        rows = conn.execute(
            "SELECT actor_id,source_sha256,text_sha256 FROM case_document_readings "
            "WHERE status='read'"
        ).fetchall()
        assert (
            rows
            == [("staff-x", sha256(b"one\r\ntwo").hexdigest(), sha256(b"one\ntwo").hexdigest())] * 2
        )
        assert conn.execute("SELECT count(*) FROM clearauth_case_events").fetchone() == (3,)


@pytest.mark.parametrize("revoke", [True, False])
def test_authorize_again_after_processing(documents, browser, monkeypatch, revoke):
    args = documents()
    client, target = browser

    def interrupt(raw, slots):
        if revoke:
            with connection_for(target) as conn:
                conn.execute("DELETE FROM clearauth_panel_members")
        else:
            assert client.post(
                f"{ROOT}/{args[2]}/erasure", json={"request_id": str(uuid4())}
            ).is_success
        return read_document(raw)

    monkeypatch.setattr(case_readings, "read_in_worker", interrupt)
    with pytest.raises(CaseAccessDenied):
        read(args)
    with connection_for(target) as conn:
        assert conn.execute("SELECT count(*) FROM case_document_readings").fetchone() == (0,)


@pytest.mark.parametrize("expiry", [True, False])
def test_delete_guards_and_both_erasure_paths(documents, browser, expiry):
    args = documents()
    read(args)
    client, target = browser
    with connection_for(target) as conn:
        for stmt in [
            "UPDATE case_document_readings SET actor_id='x'",
            "DELETE FROM case_document_readings",
            "TRUNCATE case_document_readings",
        ]:
            with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
                conn.execute(stmt)
        if expiry:
            conn.execute("UPDATE clearauth_cases SET created_at=now()-interval '31 days'")
            assert sweep_expired(conn, datetime.now(UTC), 100) == 1
    if not expiry:
        assert client.post(
            f"{ROOT}/{args[2]}/erasure", json={"request_id": str(uuid4())}
        ).is_success
    with pytest.raises(CaseAccessDenied):
        case_readings.get_reading(*args)
    with connection_for(target) as conn:
        assert conn.execute("SELECT count(*) FROM case_document_readings").fetchone() == (0,)
        assert conn.execute("SELECT count(*) FROM case_documents").fetchone() == (0,)
