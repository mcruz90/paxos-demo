"""Inspect before the write transaction, then serialize against case erasure."""

import subprocess
import sys
from hashlib import sha256
from uuid import UUID, uuid4

from etl.denial_letter.file_detector import FileType, detect
from etl.document_file import CASE_LIMIT, DocumentError, inspect_file, validate_limits
from models.document_file import DocumentReceipt
from storage.case_authorization import CaseAccessDenied
from storage.case_service import CaseService

PARSE_SECONDS = 8


def inspect_bounded(filename: str, raw: bytes) -> str:
    validate_limits(filename, raw)
    try:
        kind = detect(raw)
    except ValueError:
        raise DocumentError(415, "unsupported_document_type") from None
    if kind == FileType.text:
        return inspect_file(filename, raw)
    try:
        result = subprocess.run(
            [sys.executable, "-m", "etl.inspect_document"],
            input=raw,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=PARSE_SECONDS,
        )
    except subprocess.TimeoutExpired:
        raise DocumentError(422, "document_parse_timeout") from None
    if result.returncode or not result.stdout:
        raise DocumentError(422, "invalid_document")
    status, value = result.stdout.decode("ascii").strip().split(" ", 1)
    if status != "200":
        raise DocumentError(int(status), value)
    return value


def insert_document(conn, key, actor, receipt, raw):
    tenant, case_id, document_id = key
    used = conn.execute(
        "SELECT coalesce(sum(byte_count),0) FROM case_documents WHERE tenant_id=%s AND case_id=%s",
        (tenant, case_id),
    ).fetchone()[0]
    if used + len(raw) > CASE_LIMIT:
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
) -> DocumentReceipt:
    if origin != "synthetic":
        raise DocumentError(422, "synthetic_origin_required")
    media = inspect_bounded(filename, raw)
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
