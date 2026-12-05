"""Date-consistency guards for generated golden-set documents (Livdelzi)."""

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
