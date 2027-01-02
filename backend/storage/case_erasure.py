"""Case erasure inside the caller's transaction."""

from psycopg import sql

from cases.store_errors import CaseConflict
from models.case_erasure import ErasureReceipt
from storage.case_authorization import CaseAccessDenied, resolve_case_access

_CASE_TABLES = (
    "case_document_readings",
    "case_documents",
    "case_artifact_review_events",
    "case_artifact_reviews",
    "case_artifact_versions",
    "discovery_receipts",
    "discovery_attachments",
    "discovery_results",
    "discovery_queries",
    "clearauth_case_events",
    "clearauth_cases",
)


def purge_locked_case(conn, tenant, case_id, reason, erased_at, request_id=None, actor_id=None):
    """Caller already holds the case row FOR UPDATE."""
    conn.execute(
        "INSERT INTO case_erasures (tenant_id, case_id, request_id, actor_id, reason, erased_at) "
        "VALUES (%s,%s,%s,%s,%s,%s)",
        (tenant, case_id, request_id, actor_id, reason, erased_at),
    )
    for table in _CASE_TABLES:
        conn.execute(
            sql.SQL("DELETE FROM {} WHERE tenant_id=%s AND case_id=%s").format(
                sql.Identifier(table)
            ),
            (tenant, case_id),
        )


def erase_case(conn, identity, patient_ref, case_id, request_id):
    tenant = identity.tenant_id
    admin = conn.execute(
        "SELECT actor_id FROM clearauth_case_principals WHERE tenant_id=%s AND subject_id=%s "
        "AND active AND role='admin' FOR SHARE",
        (tenant, identity.subject_id),
    ).fetchone()
    if admin is None:
        raise CaseAccessDenied()
    conn.execute(
        "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", (f"erase:{tenant}:{request_id}",)
    )
    prior = conn.execute(
        "SELECT case_id::text, erased_at, actor_id FROM case_erasures WHERE tenant_id=%s AND request_id=%s",
        (tenant, request_id),
    ).fetchone()
    if prior and prior[2] != admin[0]:
        raise CaseAccessDenied()
    if prior and prior[0] == case_id:
        return ErasureReceipt(case_id=case_id, request_id=request_id, erased_at=prior[1])
    resolve_case_access(conn, identity, patient_ref)
    row = conn.execute(
        "SELECT transaction_timestamp() FROM clearauth_cases WHERE tenant_id=%s AND "
        "patient_ref=%s AND case_id=%s FOR UPDATE",
        (tenant, patient_ref, case_id),
    ).fetchone()
    if row is None:
        raise CaseAccessDenied()
    if prior:
        raise CaseConflict("idempotency_conflict")
    purge_locked_case(conn, tenant, case_id, "request", row[0], request_id, admin[0])
    return ErasureReceipt(case_id=case_id, request_id=request_id, erased_at=row[0])
