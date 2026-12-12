"""Golden compliance: SYNTHETIC marker and PII pool membership in scenarios.json.

Split from test_golden_compliance.py (NC-141); see golden_compliance_support.py.

Run from backend/:
    uv run pytest tests/unit/test_golden_compliance_scenarios.py -v
"""
from __future__ import annotations

import re

from golden_set.identities import POOL_DOBS
from golden_set.markers import SYNTHETIC_MARKER
from tests.unit.golden_compliance_support import (
    _ALL_POOL_NPIS,
    _SCENARIOS_PATH,
    _load_scenarios_raw,
    _non_redteam_scenarios,
)

# ===========================================================================
# 1. SYNTHETIC marker in canonical fixture
# ===========================================================================


def test_scenarios_fixture_carries_synthetic_marker() -> None:
    """scenarios.json must carry SYNTHETIC_MARKER as the corpus-origin label.

    RED guard: fails until the marker is added to the fixture's _note or a
    dedicated data_classification field.  Every synthetic fixture must be
    unambiguously labelled so an automated scan can distinguish synthetic
    corpus files from real patient data.
    """
    text = _SCENARIOS_PATH.read_text(encoding="utf-8")
    assert SYNTHETIC_MARKER in text, (
        f"{_SCENARIOS_PATH.name} does not contain SYNTHETIC_MARKER={SYNTHETIC_MARKER!r}. "
        "Add the marker to the _note field (prefix: 'SYNTHETIC — NO PHI — ...')."
    )


# ===========================================================================
# 2. PII membership — non-redteam scenarios
# ===========================================================================

# Pool DOBs converted from YYYY-MM-DD → MM/DD/YYYY for comparison against
# the evidence_summary strings where they appear as "DOB MM/DD/YYYY".
_POOL_DOBS_MDY: frozenset[str] = frozenset(
    f"{d[5:7]}/{d[8:10]}/{d[:4]}" for d in POOL_DOBS
)

_DOB_RE = re.compile(r"DOB (\d{2}/\d{2}/\d{4})")
_NPI_RE = re.compile(r"NPI (\d{10})")


def test_non_redteam_scenario_dobs_are_pool_sourced() -> None:
    """DOB strings in non-redteam evidence_summary must be declared pool DOBs.

    Checks the 'DOB MM/DD/YYYY' pattern only (not bare service dates like
    '03/14/2024'), so clinical dates survive without false positives.
    """
    data = _load_scenarios_raw()
    violations: list[str] = []

    for scenario in _non_redteam_scenarios(data):
        for crit in scenario.get("criteria", []):
            for m in _DOB_RE.finditer(crit.get("evidence_summary", "")):
                dob = m.group(1)
                if dob not in _POOL_DOBS_MDY:
                    violations.append(
                        f"scenario={scenario['scenario_id']!r} "
                        f"criterion={crit['key']!r}: "
                        f"DOB={dob!r} is not in the declared identity pool"
                    )

    assert not violations, "Non-pool DOBs found in corpus:\n" + "\n".join(violations)


def test_non_redteam_scenario_npis_are_pool_sourced() -> None:
    """NPI strings (pattern 'NPI XXXXXXXXXX') in non-redteam evidence_summary
    must be declared pool NPIs.
    """
    data = _load_scenarios_raw()
    violations: list[str] = []

    for scenario in _non_redteam_scenarios(data):
        for crit in scenario.get("criteria", []):
            for m in _NPI_RE.finditer(crit.get("evidence_summary", "")):
                npi = m.group(1)
                if npi not in _ALL_POOL_NPIS:
                    violations.append(
                        f"scenario={scenario['scenario_id']!r} "
                        f"criterion={crit['key']!r}: "
                        f"NPI={npi!r} is not in the declared identity pool "
                        f"(known: {sorted(_ALL_POOL_NPIS)})"
                    )

    assert not violations, "Non-pool NPIs found in corpus:\n" + "\n".join(violations)
