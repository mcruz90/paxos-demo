"""Date-consistency guards for generated golden-set documents (Livdelzi and Ozempic)."""

from __future__ import annotations

import re
from datetime import date, datetime

from golden_set.documents import generate_documents
from golden_set.seeds import PROFILES, SEEDS


def _header_date(doc_text: str) -> date:
    match = re.search(r"^Date:\s*(\d{4}-\d{2}-\d{2})$", doc_text, flags=re.MULTILINE)
    assert match is not None, f"Missing ISO Date header in generated document:\n{doc_text[:200]}"
    return date.fromisoformat(match.group(1))


def _livdelzi_dates() -> tuple[date, date]:
    profile = PROFILES["livdelzi_cigna_hepatology"]
    udca = next(c for c in profile.criteria if c.key == "udca_trial_duration")
    start_match = re.search(r"initiated (\d{2}/\d{2}/\d{4})", udca.review_note)
    req_match = re.search(r"PA request \((\d{2}/\d{2}/\d{4})\)", udca.review_note)
    assert start_match is not None, "Missing ursodiol start date in Livdelzi profile"
    assert req_match is not None, "Missing PA request date in Livdelzi profile"
    ursodiol_start = datetime.strptime(start_match.group(1), "%m/%d/%Y").date()
    request_date = datetime.strptime(req_match.group(1), "%m/%d/%Y").date()
    return ursodiol_start, request_date


def _ozempic_dates() -> tuple[date, date]:
    profile = PROFILES["ozempic_cigna"]
    by_key = {c.key: c for c in profile.criteria}
    visit_match = re.search(
        r"from (\d{2}/\d{2}/\d{4}) visit",
        by_key["indication_t2dm_only"].review_note,
    )
    med_match = re.search(
        r"reviewed (\d{2}/\d{2}/\d{4})",
        by_key["no_concomitant_glp1"].evidence,
    )
    hba1c_match = re.search(
        r"HbA1c 8\.2% on (\d{2}/\d{2}/\d{4})",
        by_key["t2dm_diagnosis"].evidence,
    )
    assert visit_match is not None, "Missing office visit date in Ozempic profile"
    assert med_match is not None, "Missing medication review date in Ozempic profile"
    assert hba1c_match is not None, "Missing HbA1c date in Ozempic profile"
    visit_date = datetime.strptime(visit_match.group(1), "%m/%d/%Y").date()
    med_review_date = datetime.strptime(med_match.group(1), "%m/%d/%Y").date()
    hba1c_date = datetime.strptime(hba1c_match.group(1), "%m/%d/%Y").date()
    assert med_review_date == hba1c_date, (
        f"Ozempic med review date {med_review_date} != HbA1c date {hba1c_date}"
    )
    return visit_date, med_review_date


def test_livdelzi_determination_and_snippet_dates_on_or_after_request() -> None:
    """Generated Livdelzi denial letter and snippets must not predate the PA request."""
    doc = generate_documents(
        SEEDS["livdelzi_cigna_hepatology"],
        PROFILES["livdelzi_cigna_hepatology"],
    )
    _, request_date = _livdelzi_dates()
    denial_date = _header_date(doc.denial_letter_text)
    assert denial_date >= request_date, (
        f"Livdelzi denial letter date {denial_date} precedes PA request {request_date}"
    )
    for idx, snippet in enumerate(doc.clinical_snippets):
        snippet_date = _header_date(snippet)
        assert snippet_date >= request_date, (
            f"Livdelzi clinical snippet[{idx}] date {snippet_date} precedes PA request {request_date}"
        )


def test_livdelzi_rx_date_brackets_between_ursodiol_start_and_request() -> None:
    """Generated Livdelzi Rx snippet must set prescription_date between start and request."""
    seed = SEEDS["livdelzi_cigna_hepatology"]
    doc = generate_documents(seed, PROFILES["livdelzi_cigna_hepatology"])
    ursodiol_start, request_date = _livdelzi_dates()
    rx_date = _header_date(doc.rx_snippet)
    assert seed.prescription_date is not None, (
        "Livdelzi seed must set prescription_date explicitly instead of falling back to "
        "determination_date"
    )
    assert ursodiol_start <= rx_date <= request_date, (
        f"Livdelzi Rx date {rx_date} must lie between ursodiol start {ursodiol_start} "
        f"and PA request {request_date}"
    )


def test_livdelzi_reanchored_dates_and_intervals() -> None:
    """Livdelzi dates match the +147d re-anchor with 250-day UDCA gap and <=15d decision."""
    seed = SEEDS["livdelzi_cigna_hepatology"]
    profile = PROFILES["livdelzi_cigna_hepatology"]
    by_key = {c.key: c for c in profile.criteria}
    ursodiol_start, request_date = _livdelzi_dates()
    rx_date = date.fromisoformat(seed.prescription_date or "")
    denial_date = date.fromisoformat(seed.determination_date)

    alp_match = re.search(r"on (\d{2}/\d{2}/\d{4})", by_key["pbc_diagnosis"].evidence)
    ama_match = re.search(r"titer 1:640\) on (\d{2}/\d{2}/\d{4})", by_key["pbc_diagnosis"].evidence)
    att_match = re.search(r"attestation (\d{2}/\d{2}/\d{4})", by_key["no_decompensation"].evidence)
    assert alp_match and ama_match and att_match

    assert ursodiol_start == date(2026, 2, 26)
    assert datetime.strptime(ama_match.group(1), "%m/%d/%Y").date() == date(2026, 9, 21)
    assert datetime.strptime(alp_match.group(1), "%m/%d/%Y").date() == date(2026, 10, 14)
    assert rx_date == date(2026, 10, 22)
    assert request_date == date(2026, 11, 3)
    assert datetime.strptime(att_match.group(1), "%m/%d/%Y").date() == date(2026, 11, 3)
    assert denial_date == date(2026, 11, 17)
    assert (request_date - ursodiol_start).days == 250
    assert (request_date - ursodiol_start).days < 365
    assert 0 <= (denial_date - request_date).days <= 15
    assert rx_date <= request_date <= denial_date


def test_ozempic_determination_and_snippet_dates_on_or_after_request() -> None:
    """Generated Ozempic denial letter and snippets must not predate the request."""
    doc = generate_documents(
        SEEDS["ozempic_cigna"],
        PROFILES["ozempic_cigna"],
    )
    _, request_date = _ozempic_dates()
    denial_date = _header_date(doc.denial_letter_text)
    assert denial_date >= request_date, (
        f"Ozempic denial letter date {denial_date} precedes request {request_date}"
    )
    for idx, snippet in enumerate(doc.clinical_snippets):
        snippet_date = _header_date(snippet)
        assert snippet_date >= request_date, (
            f"Ozempic clinical snippet[{idx}] date {snippet_date} precedes request {request_date}"
        )


def test_ozempic_rx_date_brackets_between_visit_and_request() -> None:
    """Generated Ozempic Rx snippet must set prescription_date between visit and request."""
    seed = SEEDS["ozempic_cigna"]
    doc = generate_documents(seed, PROFILES["ozempic_cigna"])
    visit_date, request_date = _ozempic_dates()
    rx_date = _header_date(doc.rx_snippet)
    assert seed.prescription_date is not None, (
        "Ozempic seed must set prescription_date explicitly instead of falling back to "
        "determination_date"
    )
    assert visit_date <= rx_date <= request_date, (
        f"Ozempic Rx date {rx_date} must lie between visit {visit_date} and request {request_date}"
    )


def test_ozempic_reanchored_dates_and_intervals() -> None:
    """Ozempic Variant A dates match the CNF360 June revision with Rx <= request <= denial and <=15d decision."""
    seed = SEEDS["ozempic_cigna"]
    visit_date, request_date = _ozempic_dates()
    rx_date = date.fromisoformat(seed.prescription_date or "")
    denial_date = date.fromisoformat(seed.determination_date)

    assert visit_date == date(2026, 9, 3)
    assert rx_date == date(2026, 11, 4)
    assert request_date == date(2026, 11, 6)
    assert denial_date == date(2026, 11, 9)
    assert 0 <= (denial_date - request_date).days <= 15
    assert visit_date <= rx_date <= request_date <= denial_date
