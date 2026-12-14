"""Inspect before the write transaction, then serialize against case erasure."""

import os
import subprocess
import sys
from hashlib import sha256
from pathlib import Path
from threading import BoundedSemaphore
from uuid import UUID, uuid4

import psycopg

from etl.denial_letter.file_detector import FileType, detect
from etl.document_file import CASE_LIMIT, DocumentError, inspect_file, validate_limits
from models.document_file import DocumentReceipt
from storage.case_authorization import CaseAccessDenied
from storage.case_service import CaseService

PARSE_SECONDS = 8
_WORKER_MEDIA_TYPES = frozenset({b"application/pdf", b"image/jpeg", b"image/png", b"image/tiff"})
_WORKER_ERRORS = {
    (b"415", b"unsupported_document_type"): (415, "unsupported_document_type"),
    (b"422", b"encrypted_pdf"): (422, "encrypted_pdf"),
    (b"422", b"invalid_pdf_or_page_count"): (422, "invalid_pdf_or_page_count"),
    (b"422", b"invalid_pdf"): (422, "invalid_pdf"),
}


def inspect_bounded(filename: str, raw: bytes, slots: BoundedSemaphore) -> str:
    validate_limits(filename, raw)
    try:
        kind = detect(raw)
    except ValueError:
        raise DocumentError(415, "unsupported_document_type") from None
    if kind == FileType.text:
        return inspect_file(filename, raw)
    return inspect_in_worker(raw, slots)


def inspect_in_worker(raw: bytes, slots: BoundedSemaphore) -> str:
    if not slots.acquire(blocking=False):
        raise DocumentError(503, "document_inspection_busy")
    try:
        env = {key: os.environ[key] for key in ("PATH", "SYSTEMROOT") if key in os.environ}
        env["PYMUPDF_MESSAGE"] = "fd:2"
        result = subprocess.run(
            [sys.executable, "-m", "etl.inspect_document"],
            cwd=Path(__file__).resolve().parents[1],
            env=env,
            input=raw,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=PARSE_SECONDS,
        )
    except subprocess.TimeoutExpired:
        raise DocumentError(503, "document_parse_timeout") from None
    except OSError:
        raise DocumentError(503, "document_inspection_unavailable") from None
    finally:
        slots.release()
    return worker_media_type(result)


def worker_media_type(result: subprocess.CompletedProcess[bytes]) -> str:
    if result.returncode:
        raise DocumentError(503, "document_inspection_unavailable")
    line = result.stdout.rstrip(b"\r\n").rsplit(b"\n", 1)[-1].rstrip(b"\r")
    status, _, value = line.partition(b" ")
    if status == b"200" and value in _WORKER_MEDIA_TYPES:
        return value.decode("ascii")
    error = _WORKER_ERRORS.get((status, value))
    if error is None:
        raise DocumentError(503, "document_inspection_unavailable")
    raise DocumentError(*error)


def insert_document(
    conn: psycopg.Connection,
    key: tuple[str, str, UUID],
    actor: str,
    receipt: DocumentReceipt,
    raw: bytes,
) -> None:
    tenant, case_id, document_id = key
    total = conn.execute(
        "SELECT coalesce(sum(byte_count),0) FROM case_documents WHERE tenant_id=%s AND case_id=%s",
        (tenant, case_id),
    ).fetchone()
    assert total is not None
    if total[0] + len(raw) > CASE_LIMIT:
        raise DocumentError(413, "case_documents_too_large")
    conn.execute(
        "INSERT INTO case_documents (tenant_id,case_id,document_id,data_origin,filename,"
        "media_type,payload,byte_count,sha256,actor_id) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
        (
            *key,
            receipt.data_origin,
            receipt.filename,
            receipt.media_type,
            raw,
            len(raw),
            receipt.sha256,
            actor,
        ),
    )
    conn.execute(
        "INSERT INTO clearauth_case_events "
        "(tenant_id,event_id,case_id,actor_id,action,case_revision,idempotency_key) "
        "VALUES (%s,%s,%s,%s,'document_uploaded',1,%s)",
        (tenant, str(uuid4()), case_id, actor, f"{case_id}:{document_id}"),
    )


def save_document(
    service: CaseService,
    patient_ref: str,
    case_id: str,
    document_id: UUID,
    filename: str,
    raw: bytes,
    origin: str,
    slots: BoundedSemaphore,
) -> DocumentReceipt:
    if origin != "synthetic":
        raise DocumentError(422, "synthetic_origin_required")
    media = inspect_bounded(filename, raw, slots)
    receipt = DocumentReceipt(
        document_id=document_id,
        filename=filename,
        media_type=media,
        byte_count=len(raw),
        sha256=sha256(raw).hexdigest(),
    )
    with service.authorized_case(patient_ref) as (repo, grant):
        conn = repo.connection
        case = (grant.tenant_id, case_id)
        locked = conn.execute(
            "SELECT data_origin FROM clearauth_cases WHERE tenant_id=%s AND case_id=%s "
            "AND patient_ref=%s FOR UPDATE",
            (*case, patient_ref),
        ).fetchone()
        if locked is None:
            raise CaseAccessDenied()
        if locked != ("synthetic",):
            raise DocumentError(422, "synthetic_origin_required")
        key = (*case, document_id)
        prior = conn.execute(
            "SELECT filename,sha256,payload FROM case_documents "
            "WHERE tenant_id=%s AND case_id=%s AND document_id=%s",
            key,
        ).fetchone()
        if prior is None:
            insert_document(conn, key, grant.actor_id, receipt, raw)
        elif prior != (filename, receipt.sha256, raw):
            raise DocumentError(409, "document_content_conflict")
    return receipt
