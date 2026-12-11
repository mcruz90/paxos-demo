"""Patient-authorized appeal review flows in an isolated test database."""

from functools import partial
from uuid import UUID

import pytest

from models.schemas import CaseIdentity
from storage.appeal_review_service import ReviewService
from tests.integration.test_case_access_api import KEY, ROOT
from tests.integration.test_case_access_api import browser as browser
from tests.integration.test_case_repository import store_target as store_target
from tests.integration.test_postgres_foundation import connection_for
from tests.integration.test_postgres_foundation import isolated_database as isolated_database


@pytest.fixture
def review_client(browser, monkeypatch):
    monkeypatch.setenv("LLM_BACKEND", "mock")
    return browser[0]


def binding(client):
    response = client.post(ROOT, json=KEY)
    assert response.status_code == 200, response.text
    case = response.json()
    return {key: case[key] for key in ("case_id", "patient_ref", "tenant_id")}


@pytest.fixture
def bound_service(browser):
    client, target = browser
    fields = binding(client)
    fields["case_id"] = UUID(fields["case_id"])
    identity = CaseIdentity(tenant_id=fields["tenant_id"], subject_id="staff@example.test")
    return ReviewService(partial(connection_for, target), identity), fields
