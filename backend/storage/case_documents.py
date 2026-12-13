"""Upload, replay and quota accounting under the erasure case lock."""

from hashlib import sha256

from etl.document_file import CASE_LIMIT, DocumentError, inspect_file, validate_limits
from models.document_file import DocumentReceipt
from storage.case_authorization import CaseAccessDenied


def save_document(service, patient_ref, case_id, document_id, filename, raw, origin):
    digest = sha256(raw).hexdigest()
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
        if locked != ("synthetic",) or origin != "synthetic":
            raise DocumentError(422, "synthetic_origin_required")
        key = (*case, document_id)
        prior = conn.execute(
            "SELECT filename, media_type, sha256, payload FROM case_documents "
            "WHERE tenant_id=%s AND case_id=%s AND document_id=%s",
            key,
        ).fetchone()
        if prior:
            validate_limits(filename, raw)
            filename, media, prior_digest, payload = prior
            if prior_digest != digest or payload != raw:
                raise DocumentError(409, "document_content_conflict")
        else:
            media = inspect_file(filename, raw)
            used = conn.execute(
                "SELECT coalesce(sum(byte_count),0) FROM case_documents "
                "WHERE tenant_id=%s AND case_id=%s",
                case,
            ).fetchone()[0]
            if used + len(raw) > CASE_LIMIT:
                raise DocumentError(413, "case_documents_too_large")
            conn.execute(
                "INSERT INTO case_documents (tenant_id,case_id,document_id,data_origin,filename,"
                "media_type,payload,byte_count,sha256) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (*key, origin, filename, media, raw, len(raw), digest),
            )
    return DocumentReceipt(
        document_id=document_id,
        filename=filename,
        media_type=media,
        byte_count=len(raw),
        sha256=digest,
    )
