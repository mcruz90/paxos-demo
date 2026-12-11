from dataclasses import replace
from datetime import date

import pytest

from agents.requirements_lookup import resolve_pack_with_trace
from tests.unit.test_case_readiness import assess, source

_GROUP_A_INDICATIONS = (
    "R13.10",
    "dysphagia",
    "inability to swallow solids",
    "unable to swallow tablets due to age",
    "unable to swallow capsules due to age",
    "oral or motor difficulties",
    "feeding tube for medication administration",
)


def _lookup(drug: str, diagnosis: str, day: date):
    return resolve_pack_with_trace("UHC-CHOICE-2026", drug, diagnosis=diagnosis, as_of=day)


@pytest.mark.parametrize(
    "day",
    [
        date(2026, 8, 1),
        date(2026, 10, 23),
        date(2026, 11, 30),
        date(2026, 12, 1),
        date(2026, 12, 2),
    ],
)
def test_brand_suspension_for_group_a_needs_exception_request(day: date):
    trace = _lookup("Nexium oral suspension", "R13.10", day)
    assert trace.hold_reason == "formulary_exclusion" and trace.selected_pack_id is None
    result = assess(source("Dysphagia."), diagnosis="R13.10", as_of=day)
    assert not result.ready and result.pathway == "exception_request"
    assert result.hold_reason == trace.hold_reason


@pytest.mark.parametrize("day", [date(2026, 8, 1), date(2026, 11, 30)])
@pytest.mark.parametrize("indication", _GROUP_A_INDICATIONS)
def test_p2040_39_window_excludes_brand_suspension_for_group_a(day: date, indication: str):
    trace = _lookup("Nexium (esomeprazole) 20mg oral suspension", indication, day)
    assert trace.hold_reason == "formulary_exclusion" and trace.selected_pack_id is None
    result = assess(source("Dysphagia."), diagnosis=indication, as_of=day)
    assert not result.ready and result.pathway == "exception_request"
    assert result.hold_reason == "formulary_exclusion"


@pytest.mark.parametrize(
    ("day", "expected_generic_pack", "expected_brand_hold"),
    [
        (date(2026, 7, 31), None, "indication_mismatch"),
        (date(2026, 8, 1), "esomeprazole_granules_uhc", "formulary_exclusion"),
        (date(2026, 11, 30), "esomeprazole_granules_uhc", "formulary_exclusion"),
        (date(2026, 12, 1), "esomeprazole_granules_uhc_2040_40", "formulary_exclusion"),
    ],
)
def test_group_a_exclusion_keeps_pediatric_and_other_windows_distinct(
    day: date, expected_generic_pack: str | None, expected_brand_hold: str
):
    ped = _lookup("Nexium suspension", "K21.0", day)
    assert ped.selected_pack_id == "esomeprazole_uhc_pediatric"
    for diagnosis in ("R13.10", "unable to swallow tablets due to age"):
        generic = _lookup("esomeprazole granules", diagnosis, day)
        assert generic.selected_pack_id == expected_generic_pack
        if expected_generic_pack is None:
            assert generic.hold_reason == "no_effective_version"
        brand = _lookup("Nexium suspension", diagnosis, day)
        assert brand.selected_pack_id is None and brand.hold_reason == expected_brand_hold
        assert _lookup("Nexium tablets", diagnosis, day).hold_reason == "product_mismatch"


@pytest.mark.parametrize(("reason", "message"), [(None, "Review"), ("formulary_exclusion", None)])
def test_incomplete_trace_holds_for_person(monkeypatch, reason, message):
    trace = resolve_pack_with_trace("UNKNOWN", "", as_of=None)
    incomplete = replace(trace, hold_reason=reason, hold_message=message)
    monkeypatch.setattr("cases.assessment.resolve_pack_with_trace", lambda *a, **kw: incomplete)
    held = assess(source("Dysphagia."))
    assert not held.ready and held.pathway is None
    assert held.blockers == ("policy_review",) and held.hold_reason is None
    assert held.next_action
