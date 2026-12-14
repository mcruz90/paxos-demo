from datetime import UTC, datetime

import pytest


def test_sweep_rejects_unbounded_batches_before_query():
    from storage.retention_sweep import sweep_expired

    for batch in (0, -1, 1001):
        with pytest.raises(ValueError, match="batch"):
            sweep_expired(None, datetime.now(UTC), batch)
