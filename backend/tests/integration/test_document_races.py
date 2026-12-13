from concurrent.futures import ThreadPoolExecutor
from threading import Event
from uuid import uuid4

import psycopg
import pytest

from storage.case_erasure import erase_case
from tests.integration.test_case_access_api import KEY, ROOT
from tests.integration.test_case_access_api import browser as browser
from tests.integration.test_case_panel_authorization import IDENTITY
from tests.integration.test_case_repository import store_target as store_target
from tests.integration.test_document_upload import upload
from tests.integration.test_postgres_foundation import connection_for
from tests.integration.test_postgres_foundation import isolated_database as isolated_database

pytestmark = pytest.mark.postgres


def setup_case(browser):
    client, target = browser
    case = client.post(ROOT, json=KEY).json()["case_id"]
    with connection_for(target) as conn:
        conn.execute("UPDATE clearauth_case_principals SET role='admin'")
    return client, target, case, f"{ROOT}/{case}/documents/{uuid4()}/file"


def test_erase_wins_case_lock(browser):
    client, target, case, path = setup_case(browser)
    started = Event()

    def attempt():
        started.set()
        return upload(client, path)

    with ThreadPoolExecutor(1) as pool:
        with connection_for(target) as conn:
            erase_case(conn, IDENTITY, "PAT-X", case, uuid4())
            pending = pool.submit(attempt)
            assert started.wait(5)
        assert pending.result(timeout=10).status_code == 404


def test_upload_wins_case_lock(browser, monkeypatch):
    from storage import case_documents

    client, target, case, path = setup_case(browser)
    original = case_documents.inspect_file
    upload_locked, erase_started = Event(), Event()

    def inspect(filename, raw):
        upload_locked.set()
        assert erase_started.wait(5)
        return original(filename, raw)

    def erase():
        erase_started.set()
        return client.post(f"{ROOT}/{case}/erasure", json={"request_id": str(uuid4())})

    monkeypatch.setattr(case_documents, "inspect_file", inspect)
    with ThreadPoolExecutor(2) as pool:
        pending_upload = pool.submit(upload, client, path)
        assert upload_locked.wait(5)
        pending_erase = pool.submit(erase)
        assert pending_upload.result(timeout=10).is_success
        assert pending_erase.result(timeout=10).is_success
    with connection_for(target) as conn:
        assert conn.execute("SELECT count(*) FROM case_documents").fetchone() == (0,)


def test_old_tombstone_and_erasure_rollback(browser):
    client, target, case, path = setup_case(browser)
    assert upload(client, path).is_success
    with connection_for(target) as conn:
        conn.execute(
            "CREATE TRIGGER reject_final_delete BEFORE DELETE ON clearauth_cases "
            "FOR EACH STATEMENT EXECUTE FUNCTION reject_artifact_history_change()"
        )
    assert (
        client.post(f"{ROOT}/{case}/erasure", json={"request_id": str(uuid4())}).status_code == 503
    )
    with connection_for(target) as conn:
        assert conn.execute("SELECT payload FROM case_documents").fetchone() == (b"synthetic",)
        assert conn.execute("SELECT count(*) FROM case_erasures").fetchone() == (0,)
        conn.execute(
            "INSERT INTO case_erasures(tenant_id,case_id,reason,erased_at) "
            "VALUES ('tenant-x',%s,'expiry',now())",
            (case,),
        )
    with connection_for(target) as conn:
        with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
            conn.execute("DELETE FROM case_documents")
