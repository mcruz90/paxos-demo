"""Build a per-request reader/writer from server-resolved session claims."""

from functools import partial

from fastapi import HTTPException, Request

from models.schemas import CaseIdentity
from storage import case_service
from storage.appeal_review_service import ReviewService


def review_service(request: Request):
    subject = request.state.session_user_id
    scope = request.state.tenancy_scope
    config = getattr(request.app.state, "database_config", None)
    if not subject or not scope.tenant_id or config is None:
        return None
    identity = CaseIdentity(tenant_id=scope.tenant_id, subject_id=subject)
    return ReviewService(partial(case_service.checked_connection, config), identity)


def review_queue_service(request: Request):
    if not request.state.session_user_id or not request.state.tenancy_scope.tenant_id:
        raise HTTPException(403, "case_identity_required")
    if getattr(request.app.state, "database_config", None) is None:
        raise HTTPException(503, "case_service_unavailable")
    return review_service(request)
