from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from uuid import uuid4

import psycopg
import pytest

from storage.retention_sweep import sweep_expired
from tests.integration.test_case_access_api import KEY, ROOT
from tests.integration.test_case_access_api import browser as browser
from tests.integration.test_case_repository import store_target as store_target
from tests.integration.test_document_upload import upload
from tests.integration.test_postgres_foundation import connection_for
from tests.integration.test_postgres_foundation import isolated_database as isolated_database

pytestmark = pytest.mark.postgres


def test_concurrent_quota_then_replay_at_capacity(browser, monkeypatch):
    from storage import case_documents

    client, target = browser
    case = client.post(ROOT, json=KEY).json()["case_id"]
    paths = [f"{ROOT}/{case}/documents/{uuid4()}/file" for _ in range(2)]
    monkeypatch.setattr(case_documents, "CASE_LIMIT", len(b"synthetic"))
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda path: upload(client, path), paths))
    assert sorted(r.status_code for r in results) == [200, 413]
    winner = next(i for i, r in enumerate(results) if r.is_success)
    with ThreadPoolExecutor(2) as pool:
        replays = list(pool.map(lambda _: upload(client, paths[winner]), range(2)))
    assert all(r.json() == results[winner].json() for r in replays)
    with connection_for(target) as conn:
        assert conn.execute("SELECT count(*) FROM case_documents").fetchone() == (1,)


def test_tombstone_guards_expiry_and_tenant_scope(browser):
    client, target = browser
    case = client.post(ROOT, json=KEY).json()["case_id"]
    path = f"{ROOT}/{case}/documents/{uuid4()}/file"
    assert upload(client, path).is_success
    foreign = str(uuid4())
    with connection_for(target) as conn:
        conn.execute(
            "INSERT INTO clearauth_cases(tenant_id,case_id,patient_ref,data_origin) "
            "VALUES ('foreign',%s,'PAT-X','synthetic')",
            (foreign,),
        )
        conn.execute(
            "INSERT INTO case_erasures(tenant_id,case_id,reason,erased_at) "
            "VALUES ('foreign',%s,'expiry',now())",
            (case,),
        )
        # The readings FK rejects non-cascading TRUNCATE before statement triggers.
        with pytest.raises(psycopg.errors.FeatureNotSupported), conn.transaction():
            conn.execute("TRUNCATE case_documents")
        for stmt in [
            "DELETE FROM case_documents",
            "UPDATE case_documents SET filename='x'",
            "TRUNCATE case_documents CASCADE",
        ]:
            with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
                conn.execute(stmt)
    assert upload(client, path.replace(case, foreign)).status_code == 404
    with connection_for(target) as conn:
        conn.execute(
            "UPDATE clearauth_cases SET created_at=now()-interval '31 days' WHERE case_id=%s",
            (case,),
        )
        assert sweep_expired(conn, datetime.now(UTC), 100) == 1
        assert conn.execute("SELECT count(*) FROM case_documents").fetchone() == (0,)
        assert conn.execute("SELECT case_id::text FROM clearauth_cases").fetchone() == (foreign,)
    assert upload(client, path).status_code == 404
