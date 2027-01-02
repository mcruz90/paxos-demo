"""Session-only reading routes. No raw input in validation errors or POST results."""

import logging
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from starlette.concurrency import run_in_threadpool

from api.case_dependencies import case_errors, case_service
from etl.document_file import DocumentError
from models.schemas import (
    InvalidReadingRequest,
    PatientRef,
    PersistentCaseId,
    ReadingNotFound,
    ReadingSummary,
    ReadingUnavailable,
    StoredReading,
)
from storage.case_readings import get_reading, read_once
from storage.case_service import CaseService
from storage.document_worker import READ_SECONDS

logger = logging.getLogger(__name__)
Service = Annotated[CaseService, Depends(case_service)]
PATH = "/{case_id}/documents/{document_id}/reading"


class ReadingRoute(APIRoute):
    def get_route_handler(self):
        handle = super().get_route_handler()

        async def sanitized(request: Request) -> Response:
            try:
                with case_errors():
                    return await handle(request)
            except RequestValidationError:
                raise HTTPException(422, "invalid_reading_request") from None
            except DocumentError as exc:
                if exc.status == 404:
                    raise HTTPException(404, exc.code) from None
                if exc.status != 503:
                    raise HTTPException(422, "invalid_reading_request") from None
                logger.warning("%s", exc.code)
                busy = exc.code == "document_reading_busy"
                headers = {"Retry-After": str(READ_SECONDS)} if busy else None
                raise HTTPException(503, {"code": exc.code}, headers=headers) from None

        return sanitized


router = APIRouter(
    route_class=ReadingRoute,
    responses={
        404: {"model": ReadingNotFound},
        422: {"model": InvalidReadingRequest},
        503: {"model": ReadingUnavailable},
    },
)


@router.post(
    PATH,
    description="Read a stored synthetic file once per reader version. Send no body. Holds return 200.",
    responses={
        503: {
            "model": ReadingUnavailable,
            "headers": {
                "Retry-After": {
                    "description": "Seconds to wait when the reader is busy",
                    "schema": {"type": "integer", "minimum": 1},
                }
            },
        }
    },
)
async def read_document(
    patient_ref: PatientRef,
    case_id: PersistentCaseId,
    document_id: UUID,
    request: Request,
    service: Service,
) -> ReadingSummary:
    async for chunk in request.stream():
        if chunk:
            raise HTTPException(422, "invalid_reading_request")
    slots = getattr(request.app.state, "document_reading_slots", None)
    if slots is None:
        raise DocumentError(503, "document_read_unavailable")
    result = await run_in_threadpool(read_once, service, patient_ref, case_id, document_id, slots)
    return ReadingSummary.model_validate(result, from_attributes=True)


@router.get(
    PATH,
    description="Retrieve the stored reading only. Page offsets count Unicode code points.",
    responses={
        200: {
            "headers": {
                "Cache-Control": {
                    "schema": {"type": "string", "const": "no-store"},
                }
            }
        }
    },
)
def stored_reading(
    patient_ref: PatientRef,
    case_id: PersistentCaseId,
    document_id: UUID,
    response: Response,
    service: Service,
) -> StoredReading:
    response.headers["Cache-Control"] = "no-store"
    return get_reading(service, patient_ref, case_id, document_id)
