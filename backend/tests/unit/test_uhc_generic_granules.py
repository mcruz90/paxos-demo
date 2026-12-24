"""The generic granules and the branded suspension resolve independently."""

from datetime import date

from agents.requirements_lookup import resolve_pack_with_trace


def test_uhc_generic_granules_and_brand_pack():
    def lookup(drug, diagnosis):
        return resolve_pack_with_trace(
            "UHC-CHOICE-2026", drug, diagnosis=diagnosis, as_of=date(2026, 10, 23)
        )

    generic = lookup("esomeprazole granules", "R13.10")
    assert generic.selected_pack_id == "esomeprazole_granules_uhc"
    assert "12 months" in generic.criteria_text
    assert (
        lookup("Nexium oral suspension", "K21.0").selected_pack_id == "esomeprazole_uhc_pediatric"
    )
    assert lookup("Nexium oral suspension", "R13.10").selected_pack_id != generic.selected_pack_id
    assert lookup("esomeprazole capsules", "R13.10").selected_pack_id is None


def test_generic_pack_december_revision_and_non_code_indications():
    for indication in (
        "R13.10",
        "unable to swallow tablets due to age",
        "feeding tube for medication administration",
    ):
        trace = resolve_pack_with_trace(
            "UHC-CHOICE-2026",
            "esomeprazole granules",
            diagnosis=indication,
            as_of=date(2026, 12, 1),
        )
        assert trace.pack is not None
        assert trace.pack.effective_from == date(2026, 12, 1)
        assert "2040-40" in trace.criteria_text


def test_generic_pack_august_window_supports_all_group_a_indications():
    for day in (date(2026, 8, 1), date(2026, 11, 30)):
        for indication in (
            "R13.10",
            "dysphagia",
            "inability to swallow solids",
            "unable to swallow tablets due to age",
            "unable to swallow capsules due to age",
            "oral or motor difficulties",
            "feeding tube for medication administration",
        ):
            trace = resolve_pack_with_trace(
                "UHC-CHOICE-2026",
                "esomeprazole granules",
                diagnosis=indication,
                as_of=day,
            )
            assert trace.selected_pack_id == "esomeprazole_granules_uhc"
