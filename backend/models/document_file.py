"""Wire metadata for an immutable synthetic document."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel


class DocumentReceipt(BaseModel):
    document_id: UUID
    data_origin: Literal["synthetic"] = "synthetic"
    filename: str
    media_type: str
    byte_count: int
    sha256: str


class DocumentErrorCode(BaseModel):
    code: str


class DocumentErrorResponse(BaseModel):
    detail: DocumentErrorCode


class DocumentUnavailableResponse(BaseModel):
    detail: DocumentErrorCode | Literal["case_service_unavailable"]


class DocumentConflictCode(BaseModel):
    code: Literal["document_content_conflict"]


class DocumentConflictResponse(BaseModel):
    detail: DocumentConflictCode


class DocumentValidationIssue(BaseModel):
    loc: list[str | int]
    msg: str
    type: str


class DocumentValidationResponse(BaseModel):
    detail: DocumentErrorCode | list[DocumentValidationIssue]
