from uuid import uuid4

import pytest

from tests.integration.test_case_access_api import KEY, ROOT
from tests.integration.test_case_access_api import browser as browser
from tests.integration.test_case_repository import store_target as store_target
from tests.integration.test_postgres_foundation import connection_for
from tests.integration.test_postgres_foundation import isolated_database as isolated_database

pytestmark = pytest.mark.postgres


def upload(client, path, payload=b"synthetic", origin="synthetic"):
    return client.put(path, files={"file": ("case.txt", payload)}, data={"data_origin": origin})


def test_document_replay_conflict_and_erasure(browser):
    client, target = browser
    case = client.post(ROOT, json=KEY).json()["case_id"]
    path = f"{ROOT}/{case}/documents/{uuid4()}/file"
    first = upload(client, path)
    assert first.status_code == 200, first.text
    assert upload(client, path).json() == first.json()
    conflict = upload(client, path, b"changed")
    assert conflict.status_code == 409
    assert conflict.json()["detail"]["code"] == "document_content_conflict"
    assert upload(client, path, origin="unknown").status_code == 422
    assert client.put(path, files={"file": ("a", b"x")}).status_code == 422
    assert upload(client, path.replace(case, str(uuid4()))).status_code == 404
    with connection_for(target) as conn:
        conn.execute("UPDATE clearauth_case_principals SET role='admin'")
    assert client.post(f"{ROOT}/{case}/erasure", json={"request_id": str(uuid4())}).is_success
    assert upload(client, path).status_code == 404
    with connection_for(target) as conn:
        assert conn.execute("SELECT count(*) FROM case_documents").fetchone() == (0,)


def test_rejects_invalid_content_without_storing_bytes(browser):
    import pymupdf

    client, target = browser
    case = client.post(ROOT, json=KEY).json()["case_id"]
    path = f"{ROOT}/{case}/documents/{uuid4()}/file"
    with pymupdf.open() as doc:
        doc.new_page()
        pdf = doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw="owner")
    for raw, status in [(pdf, 422), (b"PK\x03\x04", 415), (b"x" * (10 * 1024**2 + 1), 413)]:
        result = upload(client, path, raw)
        assert result.status_code == status, result.text
    with connection_for(target) as conn:
        assert conn.execute("SELECT count(*) FROM case_documents").fetchone() == (0,)
