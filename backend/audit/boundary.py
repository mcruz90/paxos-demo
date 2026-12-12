"""audit/boundary.py — terminal-event interception at the pipeline boundary.

Shared by both lifecycle graphs (appeal + initial-PA): stamps the
correlation_id onto the terminal event and writes the AuditRecord BEFORE the
event is yielded to the client (ACID §Durability — persisted before `done`).

An audit storage failure replaces the terminal outcome with a sanitized error.
"""

from __future__ import annotations

import logging
import time
from collections.abc import AsyncIterator, Callable
from typing import Any

from audit.store import AuditStore, AuditWriteError
from models.schemas import AuditRecord, ErrorEvent

logger = logging.getLogger(__name__)

_TERMINAL_EVENTS = ("done", "error")


async def with_audit(
    events: AsyncIterator[Any],
    *,
    audit_store: AuditStore,
    correlation_id: str,
    build_record: Callable[[Any, int], AuditRecord],
) -> AsyncIterator[Any]:
    """Forward *events*, stamping + auditing the terminal one.

    Args:
        events: The pipeline's event stream (guaranteed to end with exactly
            one ``done`` or ``error`` event).
        audit_store: The store that records each terminal outcome before delivery.
        correlation_id: The logical run's ID (ADR-0009).
        build_record: Lifecycle-specific record builder — receives the
            stamped terminal event and the run duration in ms.

    Yields:
        The events unchanged, except the terminal event carries
        ``correlation_id`` and is preceded by the audit write.
    """
    started = time.monotonic()
    async for event in events:
        if event.event in _TERMINAL_EVENTS:
            event = event.model_copy(update={"correlation_id": correlation_id})
            duration_ms = int((time.monotonic() - started) * 1000)
            record = build_record(event, duration_ms)
            try:
                audit_store.write(record)
            except AuditWriteError as exc:
                logger.error(
                    "Audit write failed correlation_id=%s error_type=%s",
                    correlation_id,
                    type(exc).__name__,
                )
                yield ErrorEvent(message="Audit write failed.", correlation_id=correlation_id)
                return
        yield event
