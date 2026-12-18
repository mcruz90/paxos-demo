"""Patient-scoped synthetic file intake."""

import logging
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from starlette.concurrency import run_in_threadpool

from api.case_dependencies import case_errors, case_service
from api.document_parts import read_parts
from etl.document_file import CASE_LIMIT, FILE_LIMIT, PAGE_LIMIT, DocumentError
from models.case_erasure import ErasureNotFound
from models.document_file import (
    DocumentConflictResponse,
    DocumentErrorResponse,
    DocumentReceipt,
    DocumentUnavailableResponse,
    DocumentValidationResponse,
)
from models.schemas import PatientRef, PersistentCaseId
from storage.case_documents import PARSE_SECONDS, save_document
from storage.case_service import CaseService

router = APIRouter()
logger = logging.getLogger(__name__)
_BODY = {
    "required": True,
    "content": {
        "multipart/form-data": {
            "schema": {
                "type": "object",
                "required": ["file", "data_origin"],
                "additionalProperties": False,
                "properties": {
                    "file": {"type": "string", "format": "binary"},
                    "data_origin": {"type": "string", "enum": ["synthetic"]},
                },
            }
        }
    },
}


@router.put(
    "/{case_id}/documents/{document_id}/file",
    description=(
        f"Accepts a synthetic PDF (up to {PAGE_LIMIT} pages), JPEG, PNG, TIFF or UTF-8 "
        f"text file. Limits are {FILE_LIMIT} bytes per file, {CASE_LIMIT} bytes per case "
        "and 255 UTF-8 bytes per filename. Identical retries return the original receipt."
    ),
    openapi_extra={"requestBody": _BODY},
    responses={
        404: {"model": ErasureNotFound, "description": "Case unavailable or erased"},
        409: {"model": DocumentConflictResponse, "description": "document_content_conflict"},
        413: {"model": DocumentErrorResponse, "description": "File or case byte cap exceeded"},
        415: {"model": DocumentErrorResponse, "description": "Unsupported file or form type"},
        422: {
            "model": DocumentValidationResponse,
            "description": "Invalid metadata, provenance, multipart body or PDF",
        },
        503: {
            "model": DocumentUnavailableResponse,
            "description": "Document inspection or case service unavailable",
            "headers": {
                "Retry-After": {
                    "description": "Seconds to wait when all document inspection slots are busy",
                    "schema": {"type": "integer", "minimum": 1},
                }
            },
        },
    },
)
async def upload_document(
    patient_ref: PatientRef,
    case_id: PersistentCaseId,
    document_id: UUID,
    request: Request,
    service: Annotated[CaseService, Depends(case_service)],
) -> DocumentReceipt:
    try:
        with case_errors():
            await run_in_threadpool(service.read, patient_ref, case_id)
        slots = getattr(request.app.state, "document_inspection_slots", None)
        if slots is None:
            raise DocumentError(503, "document_inspection_unavailable")
        filename, raw, origin = await read_parts(request)
        with case_errors():
            return await run_in_threadpool(
                save_document,
                service,
                patient_ref,
                case_id,
                document_id,
                filename,
                raw,
                origin,
                slots,
            )
    except DocumentError as exc:
        if exc.status == 503:
            logger.warning("%s", exc.code)
        headers = (
            {"Retry-After": str(PARSE_SECONDS)} if exc.code == "document_inspection_busy" else None
        )
        raise HTTPException(exc.status, detail={"code": exc.code}, headers=headers) from None
