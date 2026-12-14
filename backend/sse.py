"""sse.py — Server-Sent Events framing + the per-lifecycle stream generators.

Split out of ``main.py`` (Slice 2) to keep the app entry point within the
~300-line cap once the session-auth middleware landed. This is pure transport
glue: it formats event frames and drives each lifecycle's async event stream.

The LLM-backend factory stays in ``main.py`` (the strategy-pattern rule:
"one branch in main.py's factory"). ``_stream_events`` receives it as a
callable rather than importing it, so this module never names a provider and
there is no ``main`` ⇄ ``sse`` import cycle.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Callable
from typing import TYPE_CHECKING

from agents.generate import run_pipeline
from agents.initial_pa_graph import run_initial_pa_pipeline
from agents.resume import run_resume
from audit.store import AuditStore
from models.schemas import (
    AppealEvent,
    AppealRequest,
    InitialPaEvent,
    InitialPaRequest,
    ResumeAppealRequest,
)

if TYPE_CHECKING:
    from ml.llm_backend import LLMBackend

logger = logging.getLogger(__name__)


def sse_line(event: AppealEvent | InitialPaEvent) -> str:
    """Format a single SSE message frame."""
    return f"event: {event.event}\ndata: {event.model_dump_json()}\n\n"


async def stream_events(
    request: AppealRequest,
    build_backend: Callable[[], LLMBackend],
    review_service=None,
    *,
    audit_store: AuditStore,
) -> AsyncIterator[str]:
    async for event in run_pipeline(
        request, review_service=review_service, build_backend=build_backend, audit_store=audit_store
    ):
        yield sse_line(event)


async def stream_initial_pa_events(
    request: InitialPaRequest, *, audit_store: AuditStore
) -> AsyncIterator[str]:
    # No LLM backend construction — the initial-PA path never invokes a model,
    # so the route must serve without LLM_BACKEND being set.
    async for event in run_initial_pa_pipeline(request, audit_store=audit_store):
        yield sse_line(event)


async def stream_resume_events(
    request: ResumeAppealRequest, reviewed_by: str, review_service=None, *, audit_store: AuditStore
) -> AsyncIterator[str]:
    # Resume rechecks a changed letter without invoking the LLM.
    async for event in run_resume(
        request.correlation_id,
        request.edited_text,
        reviewed_by=reviewed_by,
        review_context=review_service,
        audit_store=audit_store,
    ):
        yield sse_line(event)
