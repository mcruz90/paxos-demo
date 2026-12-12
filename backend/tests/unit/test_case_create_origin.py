import pytest
from pydantic import ValidationError

from models.case_store import CaseCreateRequest


@pytest.mark.parametrize("extra", [{}, {"data_origin": None}, {"data_origin": "unknown"}])
def test_create_rejects_missing_or_unknown_origin(extra):
    with pytest.raises(ValidationError):
        CaseCreateRequest.model_validate({"idempotency_key": "create-a", **extra})


def test_synthetic_case_create():
    assert (
        CaseCreateRequest(idempotency_key="create-a", data_origin="synthetic").data_origin
        == "synthetic"
    )
