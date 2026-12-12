from unittest.mock import Mock

import pytest

from audit.boundary import with_audit
from audit.store import AuditStore
from models.schemas import ErrorEvent


@pytest.mark.asyncio
async def test_failed_audit_write_yields_a_sanitized_failure(caplog):
    from audit.store import AuditWriteError

    store = Mock(spec=AuditStore)
    store.write.side_effect = AuditWriteError("private storage diagnostic")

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

    assert "synthetic:a1" in caplog.text
    assert "AuditWriteError" in caplog.text
    assert "private storage diagnostic" not in caplog.text
    assert all(record.exc_info is None for record in caplog.records)


@pytest.mark.asyncio
@pytest.mark.parametrize("error", [RuntimeError, ValueError])
async def test_unexpected_store_failure_propagates(error):
    store = Mock(spec=AuditStore)
    store.write.side_effect = error("unexpected failure")

    async def terminal():
        yield ErrorEvent(message="original outcome")

    with pytest.raises(error, match="unexpected failure"):
        await anext(
            with_audit(
                terminal(), audit_store=store, correlation_id="synthetic:a2", build_record=Mock()
            )
        )
