"""Existing tenant-scoped audit and pending-review metadata endpoints."""

from fastapi import APIRouter, Request, Response

from agents.review_queue import pending_reviews
from api.appeal_review_dependencies import review_queue_service
from audit.store import all_records
from models.schemas import AuditRecordsResponse, PendingReviewsResponse

router = APIRouter()


@router.get("/api/audit/records")
async def list_audit_records(request: Request) -> AuditRecordsResponse:
    """List the audit trail (S3 Task 3) — read-only, metadata + hashes only.

    Authentication + tenant scoping: enforced by the auth_middleware before this
    is reached, which resolves the caller's :class:`TenancyScope` onto
    ``request.state`` (session tenant, or platform for a Bearer caller). The
    handler stays logic-free — it reads a plain value and passes it to the
    fail-closed store boundary; a session sees only its tenant's records
    (ADR-0017), a service caller sees all.
    """
    return AuditRecordsResponse(records=all_records(request.state.tenancy_scope))


@router.get(
    "/api/reviews/pending",
    responses={
        403: {"description": "A tenant-scoped case identity is required."},
        503: {"description": "The case store is unavailable."},
    },
)
def list_pending_reviews(request: Request, response: Response) -> PendingReviewsResponse:
    """List committed pending reviews visible to this caller."""
    response.headers["Cache-Control"] = "no-store"
    return PendingReviewsResponse(reviews=pending_reviews(review_queue_service(request)))
