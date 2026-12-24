from datetime import date

from tests.unit.test_case_readiness import assess, source


def test_december_group_a_with_dysphagia_is_ready():
    chart = source("Dysphagia prevents swallowing tablets or capsules whole.")
    result = assess(
        chart, drug="esomeprazole granules", diagnosis="R13.10", as_of=date(2026, 12, 2)
    )
    assert result.ready and result.pathway == "swallowing"
    assert result.findings[0].evidence[0].excerpt == chart.body


def test_context_only_or_disputed_swallowing_cannot_establish_readiness():
    args = dict(drug="esomeprazole granules", diagnosis="R13.10", as_of=date(2026, 12, 2))
    line = "Unable to swallow whole tablets or capsules due to dysphagia."
    assert not assess(source(line, category="payer_policy"), **args).ready
    assert not assess(source(line + "\nAble to swallow whole tablets or capsules."), **args).ready
    assert not assess(source("No evidence of dysphagia."), **args).ready
    assert assess(source("Medications administered via feeding tube."), **args).ready


def test_numeric_age_prefix_preserves_affirmative_finding():
    result = assess(
        source("Patient is 9 years old. Dysphagia prevents swallowing tablets whole."),
        drug="esomeprazole granules",
        diagnosis="R13.10",
        as_of=date(2026, 12, 1),
    )
    assert result.ready and result.pathway == "swallowing"
