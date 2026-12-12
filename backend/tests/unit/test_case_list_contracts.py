"""Unit tests for bounded GET /api/cases contracts, cursor codec, and list boundaries."""

import base64
import json
from datetime import UTC, datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from cases.store_errors import CaseStoreError
from cases.store_rules import InvalidCaseCursor, decode_case_cursor, encode_case_cursor
from models.schemas import CaseIdentity, CaseListItem, CaseListResponse
from storage.case_repository import CaseRepository

CASE_ID = "11111111-2222-4333-8444-555555555555"
CASE_ID_2 = "22222222-3333-4444-8555-666666666666"


def _make_item(**overrides: object) -> CaseListItem:
    payload: dict[str, object] = {
        "case_id": CASE_ID,
        "patient_ref": "PAT-X",
        "data_origin": "synthetic",
        "revision": 1,
        "created_at": datetime(2026, 12, 1, 12, 0, tzinfo=UTC),
    }
    payload.update(overrides)
    return CaseListItem.model_validate(payload)


def _encode_raw(obj: object) -> str:
    raw = json.dumps(obj, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def test_case_list_item_exact_fields_and_no_tenant_id():
    item = _make_item()
    assert set(item.model_dump().keys()) == {
        "case_id",
        "patient_ref",
        "revision",
        "created_at",
        "data_origin",
    }
    assert "tenant_id" not in item.model_dump()


@pytest.mark.parametrize(
    "bad_fields",
    [
        {"tenant_id": "tenant-x"},
        {"actor_id": "staff-x"},
        {"dob": "2019-01-15"},
        {"extra": "nope"},
        {"created_at": datetime(2026, 12, 1, 12, 0)},
        {"case_id": "11111111-2222-1333-8444-555555555555"},
        {"case_id": "not-a-uuid"},
        {"revision": 0},
        {"revision": True},
    ],
)
def test_case_list_item_rejects_untrusted_or_invalid_fields(bad_fields):
    with pytest.raises(ValidationError):
        _make_item(**bad_fields)


def test_case_list_response_validates_tuple_cursor_and_extra():
    item = _make_item()
    token = encode_case_cursor(item)
    resp = CaseListResponse(cases=(item,), next_cursor=token)
    assert resp.cases == (item,)
    assert resp.next_cursor == token

    with pytest.raises(ValidationError):
        CaseListResponse.model_validate({"cases": [item], "next_cursor": "a" * 257})
    with pytest.raises(ValidationError):
        CaseListResponse.model_validate({"cases": (item,), "next_cursor": "bad+char="})
    with pytest.raises(ValidationError):
        CaseListResponse.model_validate({"cases": (item,), "extra": 1})


def test_cursor_roundtrip_preserves_utc_timestamp_and_case_id():
    offset_tz = timezone(timedelta(hours=-5))
    ts = datetime(2026, 12, 1, 7, 30, 15, 123456, tzinfo=offset_tz)
    item = _make_item(created_at=ts, case_id=CASE_ID_2)
    token = encode_case_cursor(item)
    assert len(token) <= 256
    assert "=" not in token
    decoded = decode_case_cursor(token)
    assert decoded.v == 1
    assert decoded.case_id == CASE_ID_2
    assert decoded.created_at == ts.astimezone(UTC)
    assert decoded.created_at.utcoffset() == timedelta(0)


@pytest.mark.parametrize(
    "bad_token",
    [
        "",
        "not!valid!chars",
        "a" * 257,
        "%%%invalidbase64",
        base64.urlsafe_b64encode(b"not json").decode("ascii").rstrip("="),
        _encode_raw([1, 2, 3]),
        _encode_raw({"v": 2, "created_at": "2026-12-01T12:00:00Z", "case_id": CASE_ID}),
        _encode_raw(
            {
                "v": 1,
                "created_at": "2026-12-01T12:00:00Z",
                "case_id": CASE_ID,
                "tenant_id": "tenant-x",
            }
        ),
        _encode_raw({"v": 1, "created_at": "2026-12-01T12:00:00", "case_id": CASE_ID}),
        _encode_raw({"v": 1, "created_at": "not-a-datetime", "case_id": CASE_ID}),
        _encode_raw(
            {
                "v": 1,
                "created_at": "2026-12-01T12:00:00Z",
                "case_id": "11111111-2222-1333-8444-555555555555",
            }
        ),
        _encode_raw({"v": 1, "created_at": "2026-12-01T12:00:00Z", "case_id": "bad"}),
    ],
)
def test_decode_case_cursor_rejects_malformed_tokens(bad_token):
    with pytest.raises(InvalidCaseCursor):
        decode_case_cursor(bad_token)


class _DummyConn:
    pass


@pytest.mark.parametrize("bad_limit", [0, -1, 51, True, False, "10"])
def test_repository_list_cases_rejects_invalid_limit_before_query(bad_limit):
    repo = CaseRepository(_DummyConn())  # type: ignore[arg-type]
    identity = CaseIdentity(tenant_id="tenant-x", subject_id="staff@example.test")
    with pytest.raises(CaseStoreError, match="^case_input_invalid$"):
        repo.list_cases(identity, limit=bad_limit)  # type: ignore[arg-type]


def test_repository_list_cases_rejects_invalid_identity_and_cursor_before_query():
    repo = CaseRepository(_DummyConn())  # type: ignore[arg-type]
    identity = CaseIdentity(tenant_id="tenant-x", subject_id="staff@example.test")
    with pytest.raises(CaseStoreError, match="^case_input_invalid$"):
        repo.list_cases({"tenant_id": "tenant-x", "subject_id": "s"})  # type: ignore[arg-type]
    with pytest.raises(CaseStoreError, match="^case_input_invalid$"):
        repo.list_cases(identity, cursor="raw-string")  # type: ignore[arg-type]


def test_list_and_read_share_single_grant_sql_fragment():
    from storage import case_authorization, case_repository

    fragment = getattr(case_authorization, "GRANT_JOIN_AND_FILTER", None)
    assert isinstance(fragment, str) and "clearauth_case_principals" in fragment
    normalize = lambda s: " ".join(s.split())  # noqa: E731
    assert normalize(fragment.format(tenant_expr="%s", patient_expr="%s")) in normalize(
        case_authorization._GRANT
    )
    assert normalize(
        fragment.format(tenant_expr="c.tenant_id", patient_expr="c.patient_ref")
    ) in normalize(case_repository._LIST_CASES)
