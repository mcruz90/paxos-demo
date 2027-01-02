"""Patient-scoped metadata routes; no evidence, clinical decisions, or artifacts."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.exceptions import RequestValidationError

from api.assessment import CaseAssessment, assessment_reader, public_assessment
from api.case_dependencies import case_errors, case_service
from api.case_documents import router as documents_router
from api.case_readings import router as readings_router
from cases.assessment_sources import SourceReader
from cases.store_rules import (
    DEFAULT_CASE_LIST_LIMIT,
    MAX_CASE_LIST_CURSOR_LEN,
    MAX_CASE_LIST_LIMIT,
    InvalidCaseCursor,
    decode_case_cursor,
)
from models.case_erasure import ErasureConflict, ErasureNotFound, ErasureReceipt, ErasureRequest
from models.schemas import (
    CaseCreateRequest,
    CaseEventRecord,
    CaseListResponse,
    CaseRecord,
    PatientRef,
    PersistentCaseId,
)
from storage.case_service import CaseService

router = APIRouter(prefix="/api/patients/{patient_ref}/cases", tags=["cases"])
list_router = APIRouter(prefix="/api/cases", tags=["cases"])
router.include_router(documents_router)
router.include_router(readings_router)
Service = Annotated[CaseService, Depends(case_service)]


@router.post("")
def create_case(patient_ref: PatientRef, body: CaseCreateRequest, service: Service) -> CaseRecord:
    with case_errors():
        return service.create(patient_ref, body)


@router.get("/{case_id}")
def read_case(patient_ref: PatientRef, case_id: PersistentCaseId, service: Service) -> CaseRecord:
    with case_errors():
        return service.read(patient_ref, case_id)


@router.get("/{case_id}/events")
def read_case_events(
    patient_ref: PatientRef, case_id: PersistentCaseId, service: Service
) -> tuple[CaseEventRecord, ...]:
    with case_errors():
        return service.events(patient_ref, case_id)


@router.get("/{case_id}/assessment")
def read_case_assessment(
    patient_ref: PatientRef,
    case_id: PersistentCaseId,
    service: Service,
    reader: Annotated[SourceReader, Depends(assessment_reader)],
) -> CaseAssessment:
    with case_errors():
        case = service.read(patient_ref, case_id)
        return public_assessment(case, reader)


@list_router.get("")
def list_cases(
    service: Service,
    limit: Annotated[int, Query(ge=1, le=MAX_CASE_LIST_LIMIT)] = DEFAULT_CASE_LIST_LIMIT,
    cursor: Annotated[
        str | None,
        Query(min_length=1, max_length=MAX_CASE_LIST_CURSOR_LEN, pattern=r"^[A-Za-z0-9_-]+$"),
    ] = None,
) -> CaseListResponse:
    try:
        decoded_cursor = None if cursor is None else decode_case_cursor(cursor)
    except InvalidCaseCursor:
        raise RequestValidationError(
            [
                {
                    "loc": ("query", "cursor"),
                    "msg": "Invalid pagination cursor",
                    "type": "value_error",
                }
            ]
        ) from None
    with case_errors():
        return service.list_cases(limit=limit, cursor=decoded_cursor)


@router.post(
    "/{case_id}/erasure",
    responses={404: {"model": ErasureNotFound}, 409: {"model": ErasureConflict}},
)
def erase_case(
    patient_ref: PatientRef, case_id: PersistentCaseId, body: ErasureRequest, service: Service
) -> ErasureReceipt:
    with case_errors():
        return service.erase(patient_ref, case_id, body.request_id)
