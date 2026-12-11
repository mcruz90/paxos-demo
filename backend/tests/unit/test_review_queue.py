"""Pending review projections preserve store order and expose only queue metadata."""

from datetime import UTC, datetime
from unittest.mock import Mock

from agents.review_queue import pending_reviews


def test_project_pending_review_rows():
    when = datetime.now(UTC)
    service = Mock()
    service.pending.return_value = [("b:a1", "b", "d", "p", when), ("a:a1", "a", "d", "p", when)]
    rows = pending_reviews(service)
    assert [row.correlation_id for row in rows] == ["b:a1", "a:a1"]
    assert rows[0].model_dump(mode="json") == dict(
        correlation_id="b:a1",
        scenario_id="b",
        drug="d",
        plan="p",
        tier="exception",
        parked_at=when.isoformat(),
    )


def test_missing_identity_returns_empty():
    assert pending_reviews(None) == []
