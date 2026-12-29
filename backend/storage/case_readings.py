"""Short, authorized transactions on either side of local document processing."""

from hashlib import sha256
from threading import BoundedSemaphore
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from cases.store_errors import CaseStoreError
from etl.document_file import DocumentError
from models.document_reading import ReadingResult, StoredReading
from storage.case_documents import lock_document_case
from storage.case_service import CaseService
from storage.document_worker import read_in_worker, validate_result

READER_VERSION = 1
Key = tuple[str, str, UUID]


def _digest(text: str | None) -> str | None:
    return sha256(text.encode()).hexdigest() if text is not None else None


def _prior(conn: psycopg.Connection, key: Key) -> StoredReading | None:
    row = conn.execute(
        "SELECT reading_number,status,hold_code,page_count,pages,body,ocr_version,text_sha256 "
        "FROM case_document_readings WHERE tenant_id=%s AND case_id=%s AND document_id=%s "
        "AND reader_version=%s",
        (*key, READER_VERSION),
    ).fetchone()
    if row is None:
        return None
    number, status, code, count, pages, text, version, digest = row
    try:
        result = ReadingResult(
            status=status,
            hold_code=code,
            page_count=count,
            pages=pages,
            text=text,
            ocr_version=version,
        )
        validate_result(result)
        if _digest(text) != digest:
            raise ValueError
        return _stored(result, number)
    except ValueError:
        raise CaseStoreError("stored_case_invalid") from None


def _stored(result: ReadingResult, number: int) -> StoredReading:
    return StoredReading(
        **result.model_dump(),
        reading_number=number,
        reader_version=READER_VERSION,
        methods=[p.method for p in result.pages],
    )


def _lookup(
    service: CaseService, patient_ref: str, case_id: str, document_id: UUID, *, with_payload: bool
) -> StoredReading | bytes:
    with service.authorized_case(patient_ref) as (repo, grant):
        conn = repo.connection
        key = (grant.tenant_id, case_id, document_id)
        lock_document_case(conn, (grant.tenant_id, case_id), patient_ref, write=False)
        prior = _prior(conn, key)
        if prior is not None:
            return prior
        row = conn.execute(
            "SELECT CASE WHEN %s THEN payload END,sha256 FROM case_documents "
            "WHERE tenant_id=%s AND case_id=%s AND document_id=%s",
            (with_payload, *key),
        ).fetchone()
        if row is None:
            raise DocumentError(404, "document_not_found")
        if not with_payload:
            raise DocumentError(404, "document_not_read")
        if sha256(row[0]).hexdigest() != row[1]:
            raise CaseStoreError("stored_case_invalid")
        return row[0]


def get_reading(
    service: CaseService, patient_ref: str, case_id: str, document_id: UUID
) -> StoredReading:
    result = _lookup(service, patient_ref, case_id, document_id, with_payload=False)
    assert isinstance(result, StoredReading)
    return result


def _insert(
    conn: psycopg.Connection, key: Key, actor: str, raw: bytes, result: ReadingResult
) -> StoredReading:
    row = conn.execute(
        "INSERT INTO case_document_readings "
        "(tenant_id,case_id,document_id,reader_version,actor_id,source_sha256,status,hold_code,"
        "page_count,pages,body,text_sha256,ocr_version) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING reading_number",
        (
            *key,
            READER_VERSION,
            actor,
            sha256(raw).hexdigest(),
            result.status,
            result.hold_code,
            result.page_count,
            Jsonb([p.model_dump() for p in result.pages]),
            result.text,
            _digest(result.text),
            result.ocr_version,
        ),
    ).fetchone()
    assert row is not None
    return _stored(result, row[0])


def read_once(
    service: CaseService, patient_ref: str, case_id: str, document_id: UUID, slots: BoundedSemaphore
) -> StoredReading:
    source = _lookup(service, patient_ref, case_id, document_id, with_payload=True)
    if isinstance(source, StoredReading):
        return source
    result = read_in_worker(source, slots)
    with service.authorized_case(patient_ref) as (repo, grant):
        conn = repo.connection
        key = (grant.tenant_id, case_id, document_id)
        lock_document_case(conn, (grant.tenant_id, case_id), patient_ref, write=True)
        return _prior(conn, key) or _insert(conn, key, grant.actor_id, source, result)
