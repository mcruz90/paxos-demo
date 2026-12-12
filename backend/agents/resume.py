"""Resume a pending review from the case store, then audit the committed decision."""

from __future__ import annotations

import hashlib
import logging
from asyncio import to_thread
from collections.abc import AsyncIterator

from agents.graph import _build_done_event
from audit.boundary import with_audit
from audit.ids import derive_resume_idempotency_key
from audit.records import build_audit_record
from audit.store import AuditStore
from models.schemas import AppealEvent, AuditProvenance, AuditRecord, ErrorEvent
from storage.appeal_review_repository import ReviewError
from storage.case_authorization import CaseAccessDenied

logger = logging.getLogger(__name__)


def resume_provenance(edited_text: str | None, draft: str) -> AuditProvenance:
    """Provenance of a resumed run's outbound artifact (May's ruling 2026-07-18).

    Approving the machine draft unchanged is a human *decision*, not an edit:
    falsy ``edited_text`` (the hold node keeps the draft) or text byte-identical
    to the parked draft is ``human_approved``; only actually-changed text is
    ``human_edited``. Pure so the honesty rule is unit-testable.
    """
    if not edited_text or edited_text == draft:
        return AuditProvenance.human_approved
    return AuditProvenance.human_edited


async def run_resume(
    correlation_id: str,
    edited_text: str | None,
    reviewed_by: str = "",
    review_context=None,
    *,
    audit_store: AuditStore,
) -> AsyncIterator[AppealEvent]:
    try:
        if review_context is None:
            raise ReviewError("No appeal is awaiting human review for this reference.")
        state = await to_thread(review_context.resume, correlation_id, edited_text)
    except (ReviewError, CaseAccessDenied) as exc:
        yield ErrorEvent(message=str(exc), correlation_id=correlation_id)
        return
    except Exception:
        logger.error("Review transaction failed")
        yield ErrorEvent(message="Appeal review is unavailable.", correlation_id=correlation_id)
        return

    async def terminal():
        if state["passed_gatekeeper"]:
            yield _build_done_event(state)
        else:
            yield ErrorEvent(message=" ".join(state["errors"]), resume_gate="edit_failed")

    def record(event: AppealEvent, duration_ms: int) -> AuditRecord:
        key = derive_resume_idempotency_key(correlation_id)
        if state["resume_gate"] == "edit_failed":
            key += ":rejected:" + hashlib.sha256(state["appeal_text"].encode()).hexdigest()
        return build_audit_record(
            event=event,
            duration_ms=duration_ms,
            correlation_id=correlation_id,
            idempotency_key=key,
            request=state["request"],
            reviewed_by=reviewed_by,
            provenance=AuditProvenance.human_approved
            if state["resume_gate"] == "draft_reused"
            else AuditProvenance.human_edited,
        )

    async for event in with_audit(
        terminal(), correlation_id=correlation_id, audit_store=audit_store, build_record=record
    ):
        yield event
