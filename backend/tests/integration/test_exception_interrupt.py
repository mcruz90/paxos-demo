"""Generation of an unbound exception cannot announce a durable hold."""

import pytest

from agents.generate import run_pipeline
from audit.store import AuditStore
from tests.conftest import MockLLMBackend
from tests.integration.test_resume import _exception_request


@pytest.mark.asyncio
async def test_unbound_exception_stops_before_done():
    events = [
        e
        async for e in run_pipeline(
            _exception_request("unbound"), MockLLMBackend(), audit_store=AuditStore()
        )
    ]
    assert events[-1].event == "error"
    assert "authorized case" in events[-1].message
    assert all(e.event != "done" for e in events)
