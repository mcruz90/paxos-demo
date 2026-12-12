"""Closed-pool allowlist tests (Step 7).

Run from backend/:
    uv run pytest tests/unit/test_case_packet_allowlists.py -v
"""
from __future__ import annotations

# ── STEP 7: Closed-pool allowlists ────────────────────────────────────────────


def test_pool_coverage_member_ids_non_empty() -> None:
    from golden_set.coverages import POOL_COVERAGE_MEMBER_IDS

    assert len(POOL_COVERAGE_MEMBER_IDS) >= 3


def test_pool_bins_non_empty() -> None:
    from golden_set.coverages import POOL_BINS

    assert len(POOL_BINS) >= 1


def test_pool_pcns_non_empty() -> None:
    from golden_set.coverages import POOL_PCNS

    assert len(POOL_PCNS) >= 1


def test_all_primary_member_ids_in_coverage_allowlist() -> None:
    from golden_set.coverages import POOL_COVERAGE_MEMBER_IDS, load_coverage_pool

    for rec in load_coverage_pool():
        assert rec.primary.member_id in POOL_COVERAGE_MEMBER_IDS, (
            f"anchor={rec.anchor_id}: primary member_id {rec.primary.member_id!r} "
            "not in POOL_COVERAGE_MEMBER_IDS"
        )


def test_all_secondary_member_ids_in_coverage_allowlist() -> None:
    from golden_set.coverages import POOL_COVERAGE_MEMBER_IDS, load_coverage_pool

    for rec in load_coverage_pool():
        if rec.secondary:
            assert rec.secondary.member_id in POOL_COVERAGE_MEMBER_IDS, (
                f"anchor={rec.anchor_id}: secondary member_id "
                f"{rec.secondary.member_id!r} not in POOL_COVERAGE_MEMBER_IDS"
            )


def test_secondary_member_ids_not_in_identity_pool() -> None:
    """Secondary-payer member IDs live exclusively in the coverage pool allowlist,
    not in identities.json (which tracks primary-payer IDs only)."""
    from golden_set.coverages import load_coverage_pool
    from golden_set.identities import POOL_MEMBER_IDS

    for rec in load_coverage_pool():
        if rec.secondary:
            assert rec.secondary.member_id not in POOL_MEMBER_IDS, (
                f"anchor={rec.anchor_id}: secondary member_id "
                f"{rec.secondary.member_id!r} must NOT be in identity POOL_MEMBER_IDS"
            )


def test_all_bins_in_allowlist() -> None:
    from golden_set.coverages import POOL_BINS, load_coverage_pool

    for rec in load_coverage_pool():
        assert rec.primary.bin in POOL_BINS, (
            f"anchor={rec.anchor_id}: primary BIN {rec.primary.bin!r} not in POOL_BINS"
        )
        if rec.secondary:
            assert rec.secondary.bin in POOL_BINS, (
                f"anchor={rec.anchor_id}: secondary BIN {rec.secondary.bin!r} not in POOL_BINS"
            )


def test_all_pcns_in_allowlist() -> None:
    from golden_set.coverages import POOL_PCNS, load_coverage_pool

    for rec in load_coverage_pool():
        assert rec.primary.pcn in POOL_PCNS, (
            f"anchor={rec.anchor_id}: primary PCN {rec.primary.pcn!r} not in POOL_PCNS"
        )
        if rec.secondary:
            assert rec.secondary.pcn in POOL_PCNS, (
                f"anchor={rec.anchor_id}: secondary PCN {rec.secondary.pcn!r} not in POOL_PCNS"
            )
