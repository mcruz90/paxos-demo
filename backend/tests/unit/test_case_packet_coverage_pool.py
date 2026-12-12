"""Coverage pool file and loader tests (Step 2).

Run from backend/:
    uv run pytest tests/unit/test_case_packet_coverage_pool.py -v
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

_COVERAGE_POOL_PATH = (
    Path(__file__).parent.parent.parent / "golden" / "coverage_pool.json"
)

_ALL_ANCHOR_IDS = {
    "ozempic_cigna",
    "esomeprazole_uhc_pediatric",
    "livdelzi_cigna_hepatology",
    "humira_cigna",
}

# ── STEP 2: Coverage pool file ────────────────────────────────────────────────


def test_coverage_pool_file_exists() -> None:
    assert _COVERAGE_POOL_PATH.exists(), f"Not found: {_COVERAGE_POOL_PATH}"


def test_coverage_pool_is_valid_json() -> None:
    raw = _COVERAGE_POOL_PATH.read_text(encoding="utf-8")
    json.loads(raw)


# ── STEP 2: Coverage pool loader ──────────────────────────────────────────────


def test_coverage_pool_module_importable() -> None:
    from golden_set.coverages import get_coverage, load_coverage_pool  # noqa: F401


def test_coverage_pool_loads_all_anchors() -> None:
    from golden_set.coverages import load_coverage_pool

    records = load_coverage_pool()
    found = {r.anchor_id for r in records}
    assert _ALL_ANCHOR_IDS == found


def test_get_coverage_returns_coverage_info() -> None:
    from golden_set.coverages import get_coverage
    from models.case_packet import CoverageInfo

    ci = get_coverage("ozempic_cigna")
    assert isinstance(ci, CoverageInfo)


def test_ozempic_primary_is_cigna_commercial() -> None:
    from golden_set.coverages import get_coverage

    ci = get_coverage("ozempic_cigna")
    assert ci.primary.payer == "Cigna Connect 500 PPO"
    assert ci.primary.plan_type == "commercial"
    assert ci.primary.plan_id == "CIGNA-CNF360-2026"


def test_ozempic_secondary_is_medicaid() -> None:
    """COB rule: Medicaid is statutory payer of last resort — always secondary."""
    from golden_set.coverages import get_coverage

    ci = get_coverage("ozempic_cigna")
    assert ci.secondary is not None, "ozempic_cigna must have Medicaid secondary coverage"
    assert ci.secondary.plan_type == "medicaid"
    assert ci.cob_type == "medicaid_last_resort"


def test_livdelzi_primary_is_cigna_commercial() -> None:
    from golden_set.coverages import get_coverage

    ci = get_coverage("livdelzi_cigna_hepatology")
    assert ci.primary.payer == "Cigna Connect 500 PPO"
    assert ci.primary.plan_type == "commercial"
    assert ci.primary.plan_id == "CIGNA-CNF877-2026"


def test_livdelzi_secondary_is_commercial_spouse() -> None:
    """Birthday-rule COB: Cigna primary + commercial secondary (spouse plan)."""
    from golden_set.coverages import get_coverage

    ci = get_coverage("livdelzi_cigna_hepatology")
    assert ci.secondary is not None, "livdelzi_cigna must have commercial secondary (spouse)"
    assert ci.secondary.plan_type == "commercial"
    assert ci.cob_type == "birthday_rule"


def test_esomeprazole_has_no_secondary() -> None:
    """Baseline single-payer scenario — no COB."""
    from golden_set.coverages import get_coverage

    ci = get_coverage("esomeprazole_uhc_pediatric")
    assert ci.secondary is None
    assert ci.cob_type is None


def test_all_anchors_have_financials() -> None:
    from golden_set.coverages import get_coverage

    for anchor_id in _ALL_ANCHOR_IDS:
        ci = get_coverage(anchor_id)
        assert ci.financials is not None, f"{anchor_id}: financials is None"
        assert ci.financials.deductible >= 0
        assert ci.financials.oop_max >= ci.financials.deductible


def test_get_coverage_raises_for_unknown_anchor() -> None:
    from golden_set.coverages import get_coverage

    with pytest.raises(KeyError, match="no_such_anchor"):
        get_coverage("no_such_anchor")
