from dataclasses import replace
from datetime import date

import pytest

from agents.requirements_lookup import resolve_pack_with_trace
from tests.unit.test_case_readiness import assess, source


def test_brand_suspension_for_group_a_needs_exception_request():
    day = date(2026, 12, 2)
    trace = resolve_pack_with_trace(
        "UHC-CHOICE-2026", "Nexium oral suspension", diagnosis="R13.10", as_of=day
    )
    assert trace.hold_reason == "formulary_exclusion" and trace.selected_pack_id is None
    result = assess(source("Dysphagia."), diagnosis="R13.10", as_of=day)
    assert not result.ready and result.pathway == "exception_request"
    assert result.hold_reason == trace.hold_reason


def test_group_a_exclusion_keeps_pediatric_and_other_windows_distinct():
    def lookup(drug, diagnosis, day):
        return resolve_pack_with_trace("UHC-CHOICE-2026", drug, diagnosis=diagnosis, as_of=day)

    dec = date(2026, 12, 1)
    assert (
        lookup("Nexium suspension", "K21.0", dec).selected_pack_id == "esomeprazole_uhc_pediatric"
    )
    assert (
        lookup("esomeprazole granules", "R13.10", dec).selected_pack_id
        == "esomeprazole_granules_uhc_2040_40"
    )
    assert (
        lookup("Nexium suspension", "R13.10", date(2026, 11, 30)).hold_reason
        == "indication_mismatch"
    )
    assert lookup("Nexium tablets", "R13.10", dec).hold_reason == "product_mismatch"


@pytest.mark.parametrize(("reason", "message"), [(None, "Review"), ("formulary_exclusion", None)])
def test_incomplete_trace_holds_for_person(monkeypatch, reason, message):
    trace = resolve_pack_with_trace("UNKNOWN", "", as_of=None)
    incomplete = replace(trace, hold_reason=reason, hold_message=message)
    monkeypatch.setattr("cases.assessment.resolve_pack_with_trace", lambda *a, **kw: incomplete)
    held = assess(source("Dysphagia."))
    assert not held.ready and held.pathway is None
    assert held.blockers == ("policy_review",) and held.hold_reason is None
    assert held.next_action
