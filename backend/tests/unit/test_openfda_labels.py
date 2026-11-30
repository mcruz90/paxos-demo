"""Offline recorded-fixture tests for openFDA drug labels & drug_label contract (G-15)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from hashlib import sha256
from pathlib import Path

import httpx
import pytest

from cases.assessment_sources import AssessmentInputs
from cases.europe_pmc import LIVE_LITERATURE_ENV
from cases.openfda_labels import (
    OpenFdaDiscovery,
    OpenFdaLabelClient,
    build_local_dev_literature_adapters,
)
from models.case_evidence import CaseRecord, SourceVersion
from models.discovery import FullTextSource, InvalidEvidenceRole, MetadataSource, attachment_role

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
OPENFDA_JSON = json.loads((FIXTURES / "openfda_label.json").read_text(encoding="utf-8"))


def _sample_case() -> CaseRecord:
    return CaseRecord(
        case_id="case-fda-01", tenant_id="tenant_demo", patient_ref="PT-9988", revision=1
    )


@dataclass(frozen=True)
class _PhiHeavyReader:
    def read(self, case: CaseRecord) -> AssessmentInputs:
        note = "Patient Alice Wonderland, DOB 1988-05-14, Member ID MBR-774411, SSN 123-45-6789."
        src = SourceVersion(
            source_version_id="gi-note-v1",
            case_id=case.case_id,
            tenant_id=case.tenant_id,
            category="patient_record",
            patient_ref=case.patient_ref,
            body=note,
            body_sha256=sha256(note.encode("utf-8")).hexdigest(),
            origin_ref="gi-note-v1",
        )
        return AssessmentInputs(
            (src,), "UHC-CHOICE-2026", "esomeprazole", "K21.0", date(1988, 5, 14), None, None
        )


def test_drug_label_category_is_always_context_only() -> None:
    passage = "NEXIUM is indicated in pediatric patients 1 year and older."
    full = FullTextSource(
        source_id="openfda-1111",
        source_version_id="openfda-1111-20260115",
        category="drug_label",
        title="[openFDA Label] NEXIUM (ESOMEPRAZOLE MAGNESIUM)",
        content_sha256=sha256(passage.encode("utf-8")).hexdigest(),
        start=0,
        end=len(passage),
        excerpt=passage,
    )
    meta = MetadataSource(
        source_id="openfda-6666",
        source_version_id="openfda-6666-20251201",
        category="drug_label",
        title="[openFDA Label] ESOMEPRAZOLE SODIUM",
        content_sha256=sha256(b"meta").hexdigest(),
    )
    assert full.category == "drug_label" and meta.category == "drug_label"
    assert attachment_role("drug_label", None) == "context_only"
    assert attachment_role("drug_label", "context_only") == "context_only"
    with pytest.raises(InvalidEvidenceRole):
        attachment_role("drug_label", "patient_evidence")


def test_openfda_live_disabled_by_default_and_zero_network() -> None:
    client = OpenFdaLabelClient()
    res = OpenFdaDiscovery(client=client).search_outcome(_sample_case(), "esomeprazole")
    assert res.status == "source_unavailable"
    assert res.reason == "live_disabled"
    assert res.sources == ()


def test_openfda_returns_drug_label_sources_with_verified_spans() -> None:
    seen_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_urls.append(str(request.url))
        assert request.url.host == "api.fda.gov"
        assert request.url.path == "/drug/label.json"
        return httpx.Response(200, json=OPENFDA_JSON)

    client = OpenFdaLabelClient(transport=httpx.MockTransport(handler))
    res = OpenFdaDiscovery(client=client, top_k=2).search_outcome(_sample_case(), "esomeprazole")
    assert res.status == "ok" and res.reason is None
    assert len(seen_urls) == 1
    assert len(res.sources) == 2
    first, second = res.sources
    assert isinstance(first, FullTextSource) and first.category == "drug_label"
    assert first.source_id == "openfda-1111aaaa-2222-bbbb-3333-4444cccc5555"
    assert first.source_version_id == "openfda-1111aaaa-2222-bbbb-3333-4444cccc5555-20260115"
    assert first.title.startswith("[openFDA Label] ")
    assert first.end == len(first.excerpt)
    assert len(first.content_sha256) == 64
    assert isinstance(second, MetadataSource) and second.category == "drug_label"


def test_openfda_404_timeout_and_http_errors() -> None:
    not_found = OpenFdaLabelClient(
        transport=httpx.MockTransport(lambda _r: httpx.Response(404, json={"error": "NOT_FOUND"}))
    )
    ok_empty = OpenFdaDiscovery(client=not_found).search_outcome(_sample_case(), "esomeprazole")
    assert ok_empty.status == "ok" and ok_empty.sources == ()

    def timeout_handler(req: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=req)

    timed = OpenFdaLabelClient(transport=httpx.MockTransport(timeout_handler))
    timed_res = OpenFdaDiscovery(client=timed).search_outcome(_sample_case(), "esomeprazole")
    assert timed_res.status == "source_unavailable" and timed_res.reason == "search_timeout"

    rate_limited = OpenFdaLabelClient(
        transport=httpx.MockTransport(lambda _r: httpx.Response(429, text="rate limit"))
    )
    rl_res = OpenFdaDiscovery(client=rate_limited).search_outcome(_sample_case(), "esomeprazole")
    assert rl_res.status == "source_unavailable" and rl_res.reason == "http_429"


def test_openfda_strips_phi_and_skips_empty_drug() -> None:
    urls: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        urls.append(str(req.url))
        return httpx.Response(200, json=OPENFDA_JSON)

    client = OpenFdaLabelClient(transport=httpx.MockTransport(handler))
    dirty = "Alice Wonderland 1988-05-14 MBR-774411 123-45-6789 UHC-CHOICE esomeprazole"
    res = OpenFdaDiscovery(client=client, context_reader=_PhiHeavyReader()).search_outcome(
        _sample_case(), dirty
    )
    assert res.status == "ok" and len(urls) == 1
    for secret in ("Alice", "Wonderland", "1988-05-14", "MBR-774411", "123-45-6789", "UHC-CHOICE"):
        assert secret not in urls[0]
    assert "esomeprazole" in urls[0].lower()

    empty_res = OpenFdaDiscovery(client=client).search_outcome(_sample_case(), "jane doe no drug")
    assert empty_res.status == "ok" and empty_res.sources == () and len(urls) == 1


def test_local_dev_adapter_factory_defaults_to_offline() -> None:
    offline = build_local_dev_literature_adapters({})
    assert len(offline) == 1
    assert type(offline[0]).__name__ == "LiteratureDiscovery"
    live = build_local_dev_literature_adapters({LIVE_LITERATURE_ENV: "1"})
    assert [type(a).__name__ for a in live] == ["LiteratureDiscovery", "OpenFdaDiscovery"]


def test_openfda_filters_unrelated_drug_rows_and_stays_stateless() -> None:
    unrelated_and_related = {
        "results": [
            {
                "set_id": "9999xxxx-0000-1111-2222-333344445555",
                "effective_time": "20260110",
                "openfda": {
                    "generic_name": ["METFORMIN HYDROCHLORIDE"],
                    "brand_name": ["GLUCOPHAGE"],
                },
                "indications_and_usage": [
                    "Indicated as an adjunct to diet and exercise for type 2 diabetes."
                ],
            },
            *OPENFDA_JSON["results"][:1],
        ]
    }
    responses = [
        httpx.Response(200, json=unrelated_and_related),
        httpx.Response(503, text="unavailable"),
        httpx.Response(200, json=OPENFDA_JSON),
    ]
    client = OpenFdaLabelClient(transport=httpx.MockTransport(lambda _r: responses.pop(0)))
    assert not hasattr(client, "_by_pmid")
    assert not hasattr(client, "last_search_status")

    r1 = OpenFdaDiscovery(client=client, top_k=5).search_outcome(_sample_case(), "esomeprazole")
    assert r1.status == "ok"
    assert [s.source_id for s in r1.sources] == ["openfda-1111aaaa-2222-bbbb-3333-4444cccc5555"]

    r_err = OpenFdaDiscovery(client=client).search_outcome(_sample_case(), "esomeprazole")
    assert (
        r_err.status == "source_unavailable" and r_err.reason == "http_503" and r_err.sources == ()
    )

    r2 = OpenFdaDiscovery(client=client, top_k=2).search_outcome(_sample_case(), "esomeprazole")
    assert r2.status == "ok" and len(r2.sources) == 2


def test_l6_openfda_search_uses_or_operator_not_plus() -> None:
    seen: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.url.params["search"], str(request.url)))
        return httpx.Response(200, json=OPENFDA_JSON)

    client = OpenFdaLabelClient(transport=httpx.MockTransport(handler))
    res = OpenFdaDiscovery(client=client).search_outcome(_sample_case(), "esomeprazole")
    assert res.status == "ok" and len(seen) == 1
    search_param, raw_url = seen[0]
    assert (
        search_param == '(openfda.generic_name:"esomeprazole" OR openfda.brand_name:"esomeprazole")'
    )
    assert "+" not in search_param
    assert "%2B" not in raw_url.upper()


def test_l7_openfda_ranks_prescription_labels_before_otc() -> None:
    seen_limits: list[int] = []
    otc_then_rx = {
        "results": [
            {
                "set_id": "otc-nexium-24hr",
                "effective_time": "20260110",
                "openfda": {
                    "product_type": ["HUMAN OTC DRUG"],
                    "generic_name": ["ESOMEPRAZOLE MAGNESIUM"],
                    "brand_name": ["NEXIUM 24HR"],
                },
                "indications_and_usage": ["OTC heartburn relief for esomeprazole 20 mg capsules."],
            },
            {
                "set_id": "rx-nexium",
                "effective_time": "20260115",
                "openfda": {
                    "product_type": ["HUMAN PRESCRIPTION DRUG"],
                    "generic_name": ["ESOMEPRAZOLE MAGNESIUM"],
                    "brand_name": ["NEXIUM"],
                },
                "indications_and_usage": [
                    "Prescription esomeprazole indicated for erosive esophagitis."
                ],
            },
        ]
    }

    def handler(request: httpx.Request) -> httpx.Response:
        seen_limits.append(int(request.url.params["limit"]))
        return httpx.Response(200, json=otc_then_rx)

    client = OpenFdaLabelClient(transport=httpx.MockTransport(handler))
    r1 = OpenFdaDiscovery(client=client, top_k=1).search_outcome(_sample_case(), "esomeprazole")
    r2 = OpenFdaDiscovery(client=client, top_k=2).search_outcome(_sample_case(), "esomeprazole")
    assert all(limit >= 3 for limit in seen_limits)
    assert [s.source_id for s in r1.sources] == ["openfda-rx-nexium"]
    assert [s.source_id for s in r2.sources] == ["openfda-rx-nexium", "openfda-otc-nexium-24hr"]


def test_l8_openfda_excerpts_are_verbatim_field_substrings_without_headings() -> None:
    client = OpenFdaLabelClient(
        transport=httpx.MockTransport(lambda _r: httpx.Response(200, json=OPENFDA_JSON))
    )
    res = OpenFdaDiscovery(client=client, top_k=1).search_outcome(_sample_case(), "esomeprazole")
    assert res.status == "ok" and len(res.sources) == 1
    first = res.sources[0]
    assert isinstance(first, FullTextSource)
    raw_indication = OPENFDA_JSON["results"][0]["indications_and_usage"][0]
    assert not first.excerpt.startswith("Boxed Warning: ")
    assert not first.excerpt.startswith("Indications and Usage: ")
    assert first.excerpt == raw_indication[: len(first.excerpt)]
    assert first.content_sha256 == sha256(raw_indication.encode("utf-8")).hexdigest()
    assert first.start == 0 and first.end == len(first.excerpt)
