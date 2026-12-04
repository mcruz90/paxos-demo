from datetime import date

import pytest

from tests.unit.test_case_readiness import assess, source

CHART = """48-year-old with rheumatoid arthritis (M06.9).
Weekly methotrexate from March 1 through September 1 with persistent swelling.
I am the treating rheumatologist and request brand Humira.
Humira | NDC 00074-4339-02.
09/08–10/06/2026 | Cyltezo administered | stopped after generalized hives.
In my judgment, continuing Cyltezo would cause a significant allergy because of an inactive ingredient difference."""


def evaluate(chart):
    return assess(
        source(chart),
        plan_id="CIGNA-IP0652-2026",
        drug="humira",
        diagnosis="M06.9",
        dob=date(1978, 2, 12),
        service_date=date(2026, 12, 2),
        as_of=date(2026, 12, 2),
    )


def test_documented_initial_ra_is_ready():
    result = evaluate(CHART)
    assert result.ready and result.pathway == "initial_pa"
    assert all(row.status == "met" and row.evidence for row in result.findings)


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("March 1 through September 1", "August 1 through September 1"),
        (
            "I am the treating rheumatologist and request brand Humira.",
            "Rheumatology referral pending.",
        ),
        ("09/08–10/06/2026", "Dates unknown"),
        ("continuing Cyltezo would", "continuing Simlandi would"),
        ("00074-4339-02", "83457-4339-02"),
        ("inactive ingredient difference", "unknown mechanism"),
        ("48-year-old", "17-year-old"),
    ],
)
def test_incomplete_or_disputed_evidence_requires_review(old, new):
    assert old in CHART
    assert not evaluate(CHART.replace(old, new)).ready


def test_conflicting_history_requires_review():
    assert not evaluate(CHART + "\nPatient never took methotrexate.").ready


def test_previous_policy_window_is_unbound():
    result = assess(
        source(CHART),
        plan_id="CIGNA-IP0652-2026",
        drug="humira",
        diagnosis="M06.9",
        as_of=date(2026, 11, 30),
    )
    assert not result.ready and result.blockers == ("policy_review",)


def test_independent_dated_records_support_a_qualifying_biologic_waiver():
    chart = "\n".join(
        (
            "Age: 48",
            "Diagnosis: rheumatoid arthritis, M06.9.",
            "Treated with abatacept from May 1 to September 1 for rheumatoid arthritis.",
            "Consultant: treating rheumatologist.",
            "Humira | NDC 00074-4339-02.",
            "Simlandi administered from September 8 to October 6, 2026: discontinued due to rash.",
            "I attest that continuing Simlandi would cause a serious adverse reaction because of an inactive ingredient difference.",
        )
    )
    assert evaluate(chart).ready
    assert not evaluate(chart.replace("abatacept", "Cyltezo")).ready
    assert not evaluate(chart.replace("M06.9", "M79.7")).ready


def test_decision_0061_binding_and_effective_date(monkeypatch):
    from agents.requirements_lookup import resolve_pack_with_trace

    pack = resolve_pack_with_trace(
        "CIGNA-IP0652-2026", "humira", diagnosis="M06.9", as_of=date(2026, 12, 2)
    ).pack
    assert pack and pack.initial_ra_binding
    binding = pack.initial_ra_binding
    assert (
        binding.policy_id,
        binding.version_date,
        binding.clinical_policy,
        binding.effective_from,
    ) == ("PSM013", date(2026, 8, 20), "IP0652 (2026-12-01) §7.A", date(2026, 12, 1))
    monkeypatch.setattr(binding, "effective_from", date(2026, 12, 2))
    assert evaluate(CHART).ready
    monkeypatch.setattr(binding, "effective_from", date(2026, 12, 3))
    assert evaluate(CHART).blockers == ("policy_review",)
