"""Wire contracts for case erasure."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, Field

from models.case_evidence import FrozenRecord
from models.case_store import PersistentCaseId


class ErasureRequest(FrozenRecord):
    request_id: Annotated[UUID, Field(strict=False)]


class ErasureReceipt(FrozenRecord):
    case_id: PersistentCaseId
    request_id: UUID
    erased_at: AwareDatetime


class ErasureNotFound(FrozenRecord):
    detail: Literal["case_not_found"]


class ErasureConflict(FrozenRecord):
    detail: Literal["case_conflict"]
