"""Run a request-local appeal graph and audit its terminal event."""

from __future__ import annotations

import logging
from asyncio import to_thread
from collections.abc import AsyncIterator
from typing import cast

from langchain_core.runnables import RunnableConfig

from agents.graph import _PIPELINE, _build_done_event
from audit.boundary import with_audit
from audit.ids import (
    derive_case_id,
    derive_correlation_id,
    derive_idempotency_key,
)
from audit.records import build_audit_record
from audit.store import AuditStore
from models.schemas import (
    AppealEvent,
    AppealRequest,
    AuditProvenance,
    AuditRecord,
    ErrorEvent,
)
from storage.appeal_review_repository import ReviewError
from storage.case_authorization import CaseAccessDenied

logger = logging.getLogger(__name__)


async def run_pipeline(
    request: AppealRequest,
    llm_backend=None,
    review_service=None,
    *,
    audit_store: AuditStore,
    build_backend=None,
) -> AsyncIterator[AppealEvent]:
    """Authorize a bound case before generating or auditing its appeal."""
    case_id = derive_case_id(str(request.case_id or ""), request.scenario_id)
    correlation_id = derive_correlation_id(case_id, request.attempt)
    idempotency_key = derive_idempotency_key(case_id, request.attempt)

    try:
        binding = await to_thread(_authorized_binding, request, review_service)
    except (ReviewError, CaseAccessDenied) as exc:
        yield ErrorEvent(message=str(exc), correlation_id=correlation_id)
        return
    except Exception:
        logger.error("Appeal authorization unavailable")
        yield ErrorEvent(message="Appeal authorization unavailable.", correlation_id=correlation_id)
        return

    if build_backend is not None and (binding is None or binding.parked is None):
        try:
            llm_backend = build_backend()
        except Exception:
            logger.error("LLM backend construction failed")
            yield ErrorEvent(
                message="Server LLM backend is not configured.", correlation_id=correlation_id
            )
            return

    def build_record(event: AppealEvent, duration_ms: int) -> AuditRecord:
        return build_audit_record(
            event=event,
            duration_ms=duration_ms,
            correlation_id=correlation_id,
            idempotency_key=idempotency_key,
            request=request,
            provenance=AuditProvenance.as_is,
            model_name_fallback=getattr(llm_backend, "model_name", ""),
        )

    async for event in with_audit(
        _generate_events(request, llm_backend, binding=binding),
        correlation_id=correlation_id,
        audit_store=audit_store,
        build_record=build_record,
    ):
        yield event


def _authorized_binding(request, service):
    if request.case_id is None:
        return None
    if service is None:
        raise ReviewError("An authorized case is required for this appeal.")
    return service.bind(request)


async def _generate_events(
    request: AppealRequest,
    llm_backend,
    *,
    binding,
) -> AsyncIterator[AppealEvent]:
    """Pipeline event stream: security gate → graph run → guaranteed terminal.

    A node exception must never propagate out of this generator, because SSE
    headers are already sent and the client would see a bare disconnect with
    no event. This is the one deliberate broad catch in the pipeline: it
    converts failures at the API boundary, it does not hide them (full detail
    is logged server-side; the client gets a generic message).

    """
    try:
        # --- security hold enforcement (before any node runs) ---
        # The ETL sets security_hold when a source document is flagged
        # (injection phrases, bidi chars, hidden PDF text). A held request must
        # never reach the LLM — this is the single downstream enforcement point
        # for that flag.
        if request.security_hold:
            reason = request.security_reason or "suspicious content detected in source document"
            yield ErrorEvent(
                message=f"Request blocked by security hold: {reason}",
                retry_count=0,
            )
            return

        if binding is not None and binding.parked is not None:
            yield _build_done_event(binding.parked)
            return
        config: RunnableConfig = {
            "configurable": {"llm_backend": llm_backend, "review_context": binding}
        }
        async for event in _PIPELINE.astream(
            {"request": request}, config=config, stream_mode="custom"
        ):
            # stream_mode="custom" yields exactly what the node wrappers wrote,
            # which is always an AppealEvent; the astream stub types it loosely.
            yield cast(AppealEvent, event)
    except Exception:
        # Log identifiers only — never request/letter text (PHI rule).
        logger.exception("pipeline failed for scenario_id=%s", request.scenario_id)
        yield ErrorEvent(
            message="Appeal generation failed due to an internal error.",
            retry_count=0,
        )
