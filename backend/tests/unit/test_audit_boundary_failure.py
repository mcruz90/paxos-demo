from unittest.mock import Mock

import pytest

from audit.boundary import with_audit
from audit.store import AuditStore
from models.schemas import ErrorEvent


@pytest.mark.asyncio
async def test_failed_audit_write_yields_a_sanitized_failure():
    store = Mock(spec=AuditStore)
    store.write.side_effect = RuntimeError("private storage diagnostic")

    async def terminal():
        yield ErrorEvent(message="original outcome")

    events = [
        event
        async for event in with_audit(
            terminal(), audit_store=store, correlation_id="synthetic:a1", build_record=Mock()
        )
    ]
    assert len(events) == 1
    assert events[0].message == "Audit write failed."
    assert events[0].correlation_id == "synthetic:a1"
    store.write.assert_called_once()
