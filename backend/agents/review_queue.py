"""Pending-review metadata comes from authorized durable case headers."""

from models.schemas import CaseTier, PendingReviewItem


def pending_reviews(service) -> list[PendingReviewItem]:
    if service is None:
        return []
    return [
        PendingReviewItem(
            correlation_id=corr,
            scenario_id=scenario,
            drug=drug,
            plan=plan,
            tier=CaseTier.exception,
            parked_at=parked.isoformat(),
        )
        for corr, scenario, drug, plan, parked in service.pending()
    ]
