"""Pure rules for replaying case creation and keyset-paginating case lists."""

import base64
import binascii
import json
import re
from datetime import UTC
from typing import Literal

from pydantic import AwareDatetime, ValidationError

from cases.store_errors import CaseConflict
from models.case_evidence import FrozenRecord
from models.schemas import CaseAccess, CaseListItem, CaseRecord, PersistentCaseId

DEFAULT_CASE_LIST_LIMIT = 20
MAX_CASE_LIST_LIMIT = 50
MAX_CASE_LIST_CURSOR_LEN = 256
_CURSOR_TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]+$")


class InvalidCaseCursor(ValueError):
    """Raised when a pagination cursor fails format or schema validation."""


class CaseListCursor(FrozenRecord):
    """Decoded keyset cursor for deterministic (created_at DESC, case_id DESC) paging."""

    v: Literal[1] = 1
    created_at: AwareDatetime
    case_id: PersistentCaseId


def validate_create_replay(original: CaseRecord, scope: CaseAccess) -> CaseRecord:
    if original.tenant_id != scope.tenant_id or original.patient_ref != scope.patient_ref:
        raise CaseConflict("idempotency_conflict")
    return original


def encode_case_cursor(item: CaseListItem) -> str:
    """Encode a page-boundary item into an opaque URL-safe base64 JSON token."""
    payload = {
        "v": 1,
        "created_at": item.created_at.astimezone(UTC).isoformat(),
        "case_id": item.case_id,
    }
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def decode_case_cursor(token: str) -> CaseListCursor:
    """Decode and strictly validate an opaque keyset pagination cursor."""
    if (
        not isinstance(token, str)
        or not (1 <= len(token) <= MAX_CASE_LIST_CURSOR_LEN)
        or len(token) % 4 == 1
        or not _CURSOR_TOKEN_RE.fullmatch(token)
    ):
        raise InvalidCaseCursor("invalid_case_cursor")
    padded = token + ("=" * (-len(token) % 4))
    try:
        raw = base64.urlsafe_b64decode(padded.encode("ascii"))
    except (binascii.Error, ValueError):
        raise InvalidCaseCursor("invalid_case_cursor") from None
    try:
        return CaseListCursor.model_validate_json(raw)
    except (ValidationError, ValueError):
        raise InvalidCaseCursor("invalid_case_cursor") from None
