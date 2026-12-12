from uuid import uuid4

import pytest

from tests.integration.test_case_access_api import KEY, ROOT, browser
from tests.integration.test_case_repository import store_target
from tests.integration.test_postgres_foundation import connection_for, isolated_database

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
