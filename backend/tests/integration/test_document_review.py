from threading import BoundedSemaphore
from uuid import uuid4

import psycopg
import pymupdf
import pytest

from tests.integration.test_case_access_api import ROOT
from tests.integration.test_case_access_api import browser as browser
from tests.integration.test_case_repository import store_target as store_target
from tests.integration.test_document_races import setup_case
from tests.integration.test_document_upload import upload
from tests.integration.test_postgres_foundation import connection_for
from tests.integration.test_postgres_foundation import isolated_database as isolated_database

pytestmark = pytest.mark.postgres


def test_attribution_and_event_once(browser):
    client, target, case, path = setup_case(browser)
    for url in (path, path, path.rsplit("/", 2)[0] + f"/{uuid4()}/file"):
        assert upload(client, url).is_success
    events = client.get(f"{ROOT}/{case}/events").json()
    assert [e["action"] for e in events] == [
        "case_created",
        "document_uploaded",
        "document_uploaded",
    ]
    with connection_for(target) as conn:
        assert conn.execute(
            "SELECT count(*) FROM case_documents d JOIN clearauth_case_events e "
            "USING(tenant_id,case_id,actor_id) WHERE d.created_at=e.occurred_at AND "
            "e.action='document_uploaded' AND d.actor_id='staff-x'"
        ).fetchone() == (2,)


@pytest.mark.parametrize(("actor", "media"), [("staff-x", "bad"), ("bad actor", "text/plain")])
def test_reject_invalid_document_row(browser, actor, media):
    _, target, case, _ = setup_case(browser)
    with connection_for(target) as conn:
        with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
            conn.execute(
                "INSERT INTO case_documents(tenant_id,case_id,document_id,data_origin,"
                "actor_id,filename,media_type,payload,byte_count,sha256) VALUES ('tenant-x',%s,%s,"
                "'synthetic',%s,'x',%s,'x',1,repeat('a',64))",
                (case, uuid4(), actor, media),
            )


def test_filename_conflict(browser):
    client, _, _, path = setup_case(browser)
    assert upload(client, path).is_success
    assert (
        client.put(
            path, files={"file": ("new", b"synthetic")}, data={"data_origin": "synthetic"}
        ).status_code
        == 409
    )


def test_authorize_before_body_and_limit_pages(browser):
    client, _, case, path = setup_case(browser)
    foreign = client.put(path.replace("PAT-X", "PAT-Y"), content=b"bad")
    absent = upload(client, path.replace(case, str(uuid4())))
    assert foreign.status_code == absent.status_code == 404
    assert foreign.json() == absent.json()
    with pymupdf.open() as doc:
        for _ in range(101):
            doc.new_page()
        assert upload(client, path, doc.tobytes()).status_code == 422


def test_parse_without_case_lock(browser, monkeypatch):
    from storage import case_documents

    client, target, _, path = setup_case(browser)
    original = case_documents.inspect_file

    def check(name, raw):
        with connection_for(target) as conn:
            conn.execute("SELECT case_id FROM clearauth_cases FOR UPDATE NOWAIT")
        return original(name, raw)

    monkeypatch.setattr(case_documents, "inspect_file", check)
    assert upload(client, path).is_success


def test_pdf_parse_without_case_lock(browser, monkeypatch):
    from storage import case_documents

    client, target, _, path = setup_case(browser)
    original = case_documents.subprocess.run

    def check(*args, **kwargs):
        with connection_for(target) as conn:
            conn.execute("SELECT case_id FROM clearauth_cases FOR UPDATE NOWAIT")
        return original(*args, **kwargs)

    monkeypatch.setattr(case_documents.subprocess, "run", check)
    with pymupdf.open() as doc:
        doc.new_page()
        raw = doc.tobytes()
    assert upload(client, path, raw).is_success


def test_upload_returns_503_for_failed_inspection_worker(browser, monkeypatch, caplog):
    from storage import case_documents

    client, _, _, path = setup_case(browser)

    def fail(*args, **kwargs):
        return case_documents.subprocess.CompletedProcess(args, 1, b"")

    monkeypatch.setattr(case_documents.subprocess, "run", fail)
    response = upload(client, path, b"%PDF-test")
    assert response.status_code == 503
    assert "Retry-After" not in response.headers
    assert [record.getMessage() for record in caplog.records] == ["document_inspection_unavailable"]


def test_upload_uses_app_limiter_and_only_busy_response_advises_retry(browser, monkeypatch):
    from storage import case_documents

    client, _, _, path = setup_case(browser)
    limiter = BoundedSemaphore(1)
    monkeypatch.setattr(client.app.state, "document_inspection_slots", limiter, raising=False)

    def run(*args, **kwargs):
        return case_documents.subprocess.CompletedProcess(args, 0, b"200 application/pdf")

    monkeypatch.setattr(case_documents.subprocess, "run", run)
    with limiter:
        response = upload(client, path, b"%PDF-test")
    assert response.status_code == 503
    assert response.json() == {"detail": {"code": "document_inspection_busy"}}
    assert int(response.headers["Retry-After"]) > 0
    assert upload(client, path, b"%PDF-test").is_success


def test_upload_returns_503_without_app_limiter(browser, monkeypatch):
    client, _, _, path = setup_case(browser)
    monkeypatch.delattr(client.app.state, "document_inspection_slots")

    response = upload(client, path)

    assert response.status_code == 503
    assert response.json() == {"detail": {"code": "document_inspection_unavailable"}}
    assert "Retry-After" not in response.headers
