"""Offline recorded-fixture tests for the keyless Europe PMC client (G-14)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from hashlib import sha256
from pathlib import Path

import httpx
import pytest

from cases.assessment_sources import AssessmentInputs
from cases.europe_pmc import LIVE_LITERATURE_ENV, EuropePmcClient, live_literature_enabled
from cases.literature_discovery import LiteratureDiscovery
from cases.literature_query import LiteratureQuerySpec
from models.case_evidence import CaseRecord, SourceVersion
from models.discovery import FullTextSource, InvalidEvidenceRole, MetadataSource, attachment_role

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
CORE_JSON = json.loads((FIXTURES / "europe_pmc_core.json").read_text(encoding="utf-8"))
FULLTEXT_XML = (FIXTURES / "europe_pmc_fulltext.xml").read_text(encoding="utf-8")


def _sample_case() -> CaseRecord:
    return CaseRecord(
        case_id="case-epmc-01", tenant_id="tenant_demo", patient_ref="PT-9988", revision=1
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


def test_live_switch_defaults_off_and_returns_source_unavailable() -> None:
    assert live_literature_enabled({}) is False
    assert live_literature_enabled({LIVE_LITERATURE_ENV: "0"}) is False
    assert live_literature_enabled({LIVE_LITERATURE_ENV: "1"}) is True
    client = EuropePmcClient()
    result = client.search_with_status(LiteratureQuerySpec(drug="esomeprazole", top_k=2))
    assert result.status == "source_unavailable"
    assert result.reason == "live_disabled"
    assert result.records == ()
    outcome = LiteratureDiscovery(client=client).search_outcome(_sample_case(), "esomeprazole")
    assert outcome.status == "source_unavailable"
    assert outcome.reason == "live_disabled"
    assert outcome.sources == ()


def test_core_search_returns_abstracts_first_and_t29_categories() -> None:
    seen_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_urls.append(str(request.url))
        assert request.url.host == "www.ebi.ac.uk"
        assert "ncbi.nlm.nih.gov" not in str(request.url)
        assert "resultType=core" in str(request.url)
        assert "/fullTextXML" not in request.url.path
        return httpx.Response(200, json=CORE_JSON)

    client = EuropePmcClient(transport=httpx.MockTransport(handler))
    outcome = LiteratureDiscovery(client=client, top_k=3).search_outcome(
        _sample_case(), "esomeprazole K21.0"
    )
    assert outcome.status == "ok" and outcome.reason is None
    assert len(seen_urls) == 1
    assert [s.category for s in outcome.sources] == ["guideline", "research", "research"]
    for src in outcome.sources:
        assert src.source_id.startswith("epmc-pmid-")
        assert attachment_role(src.category, None) == "context_only"
        with pytest.raises(InvalidEvidenceRole):
            attachment_role(src.category, "patient_evidence")
    assert isinstance(outcome.sources[0], FullTextSource)
    assert isinstance(outcome.sources[1], FullTextSource)
    assert isinstance(outcome.sources[2], MetadataSource)


def test_search_timeout_and_http_error_return_source_unavailable() -> None:
    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    timeout_client = EuropePmcClient(transport=httpx.MockTransport(timeout_handler))
    res = LiteratureDiscovery(client=timeout_client).search_outcome(
        _sample_case(), "esomeprazole K21.0"
    )
    assert res.status == "source_unavailable"
    assert res.reason == "search_timeout"
    assert res.sources == ()

    err_client = EuropePmcClient(
        transport=httpx.MockTransport(lambda _req: httpx.Response(503, text="unavailable"))
    )
    res_503 = err_client.search_with_status(LiteratureQuerySpec(drug="esomeprazole"))
    assert res_503.status == "source_unavailable"
    assert res_503.reason == "http_503"
    assert res_503.records == ()


def test_opt_in_full_text_uses_short_timeout_and_falls_back_to_abstract() -> None:
    xml_calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/fullTextXML"):
            xml_calls.append(request.url.path)
            raise httpx.ReadTimeout("xml timeout", request=request)
        return httpx.Response(200, json=CORE_JSON)

    client = EuropePmcClient(
        transport=httpx.MockTransport(handler),
        include_full_text=True,
        full_text_timeout_seconds=1.5,
    )
    outcome = LiteratureDiscovery(client=client, top_k=2).search_outcome(
        _sample_case(), "esomeprazole K21.0"
    )
    assert outcome.status == "ok"
    assert len(outcome.sources) == 2
    assert xml_calls == ["/europepmc/webservices/rest/PMC14100001/fullTextXML"]

    def ok_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/fullTextXML"):
            return httpx.Response(200, text=FULLTEXT_XML)
        return httpx.Response(200, json=CORE_JSON)

    ok_client = EuropePmcClient(
        transport=httpx.MockTransport(ok_handler),
        include_full_text=True,
        full_text_timeout_seconds=1.5,
    )
    xml = ok_client.fetch_full_text_xml("PMC14100001")
    assert xml is not None and "Pediatric patients aged 2 to 11 years" in xml


def test_phi_is_stripped_from_outbound_europe_pmc_query() -> None:
    captured_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_urls.append(str(request.url))
        return httpx.Response(200, json=CORE_JSON)

    client = EuropePmcClient(transport=httpx.MockTransport(handler))
    dirty = "Alice Wonderland 1988-05-14 MBR-774411 123-45-6789 UHC-CHOICE-2026 esomeprazole"
    outcome = LiteratureDiscovery(client=client, context_reader=_PhiHeavyReader()).search_outcome(
        _sample_case(), dirty
    )
    assert outcome.status == "ok" and len(captured_urls) == 1
    url = captured_urls[0]
    for token in ("Alice", "Wonderland", "1988-05-14", "MBR-774411", "123-45-6789", "UHC-CHOICE"):
        assert token not in url
    assert "esomeprazole" in url.lower()


def test_m1_unrelated_article_gets_no_invented_drug_code_or_term_hits() -> None:
    payload = {
        "hitCount": 2,
        "resultList": {
            "result": [
                {
                    "pmid": "41000099",
                    "title": "Lisinopril outcomes in adult essential hypertension.",
                    "pubYear": "2025",
                    "pubTypeList": {"pubType": ["Journal Article"]},
                    "chemicalList": {"chemical": [{"name": "Lisinopril"}]},
                    "abstractText": "Lisinopril reduced blood pressure in adults with primary hypertension.",
                },
                {
                    "pmid": "41000098",
                    "title": "Esomeprazole magnesium in pediatric reflux.",
                    "pubYear": "2024",
                    "pubTypeList": {"pubType": ["Randomized Controlled Trial"]},
                    "chemicalList": {"chemical": [{"name": "Esomeprazole"}]},
                    "abstractText": "Esomeprazole improved healing in pediatric K21.0 esophagitis.",
                },
            ]
        },
    }
    client = EuropePmcClient(
        transport=httpx.MockTransport(lambda _r: httpx.Response(200, json=payload))
    )
    spec = LiteratureQuerySpec(
        drug="esomeprazole",
        indication_or_icd10="K21.0",
        required_terms=("esomeprazole",),
        top_k=5,
    )
    res = client.search_with_status(spec)
    unrelated, matched = res.records[0], res.records[1]
    assert unrelated["drugs"] == ["Lisinopril"]
    assert unrelated["icd10_codes"] == []
    assert unrelated["term_hits"] == 0
    assert matched["term_hits"] >= 2
    outcome = LiteratureDiscovery(client=client).search_with_spec_outcome(_sample_case(), spec)
    assert [src.source_id for src in outcome.sources] == ["epmc-pmid-41000098"]


def test_m2_stateless_client_does_not_leak_cache_or_status_across_searches() -> None:
    first_payload = {
        "hitCount": 1,
        "resultList": {
            "result": [
                {
                    "pmid": "41000101",
                    "title": "Esomeprazole K21.0 guideline recommendation.",
                    "pubYear": "2025",
                    "pubTypeList": {"pubType": ["Practice Guideline"]},
                    "abstractText": "Esomeprazole is recommended for documented K21.0.",
                }
            ]
        },
    }
    second_payload = {
        "hitCount": 1,
        "resultList": {
            "result": [
                {
                    "pmid": "41000102",
                    "title": "Omeprazole safety cohort review.",
                    "pubYear": "2025",
                    "pubTypeList": {"pubType": ["Cohort Study"]},
                    "abstractText": "Omeprazole observational cohort follow-up.",
                }
            ]
        },
    }
    responses = [
        httpx.Response(200, json=first_payload),
        httpx.Response(503, text="busy"),
        httpx.Response(200, json=second_payload),
        httpx.Response(200, json=second_payload),
    ]

    def handler(_req: httpx.Request) -> httpx.Response:
        return responses.pop(0)

    client = EuropePmcClient(transport=httpx.MockTransport(handler))
    assert not hasattr(client, "_by_pmid")
    assert not hasattr(client, "last_search_status")

    r1 = LiteratureDiscovery(client=client).search_outcome(_sample_case(), "esomeprazole")
    assert r1.status == "ok" and [s.source_id for s in r1.sources] == ["epmc-pmid-41000101"]

    r_err = LiteratureDiscovery(client=client).search_outcome(_sample_case(), "omeprazole")
    assert (
        r_err.status == "source_unavailable" and r_err.reason == "http_503" and r_err.sources == ()
    )

    r2 = LiteratureDiscovery(client=client).search_outcome(_sample_case(), "omeprazole")
    assert r2.status == "ok" and [s.source_id for s in r2.sources] == ["epmc-pmid-41000102"]
    assert client.list_guidelines(drug="omeprazole") == []


def test_l1_pub_type_mapped_or_none_never_invented_cohort() -> None:
    payload = {
        "hitCount": 2,
        "resultList": {
            "result": [
                {
                    "pmid": "41000201",
                    "title": "Esomeprazole unlabeled journal note.",
                    "pubYear": "2025",
                    "pubTypeList": {"pubType": ["Journal Article"]},
                    "abstractText": "Esomeprazole clinical commentary.",
                },
                {
                    "pmid": "41000202",
                    "title": "Esomeprazole randomized trial.",
                    "pubYear": "2025",
                    "pubTypeList": {"pubType": ["Randomized Controlled Trial"]},
                    "abstractText": "Esomeprazole RCT outcome.",
                },
            ]
        },
    }
    client = EuropePmcClient(
        transport=httpx.MockTransport(lambda _r: httpx.Response(200, json=payload))
    )
    res = client.search_with_status(LiteratureQuerySpec(drug="esomeprazole"))
    assert res.records[0]["study_type"] is None
    assert res.records[0]["evidence_grade"] is None
    assert res.records[1]["study_type"] == "rct"
    assert res.records[1]["evidence_grade"] is None
    cohort_only = LiteratureDiscovery(client=client).search_with_spec(
        _sample_case(), LiteratureQuerySpec(drug="esomeprazole", study_types=("cohort",))
    )
    assert cohort_only == ()


def test_l5_vitamin_b12_and_p53_add_no_icd10_codes() -> None:
    payload = {
        "hitCount": 3,
        "resultList": {
            "result": [
                {
                    "pmid": "41000301",
                    "title": "Vitamin B12 deficiency and p53 expression with esomeprazole.",
                    "pubYear": "2025",
                    "pubTypeList": {"pubType": ["Review"]},
                    "abstractText": (
                        "Long-term esomeprazole effects on vitamin B12 levels and p53 signaling."
                    ),
                },
                {
                    "pmid": "41000302",
                    "title": "Esomeprazole for K21.0 esophagitis.",
                    "pubYear": "2025",
                    "pubTypeList": {"pubType": ["Review"]},
                    "abstractText": "Documented erosive esophagitis K21.0 outcomes.",
                },
                {
                    "pmid": "41000303",
                    "title": "Esomeprazole for K21 gastroesophageal reflux disease.",
                    "pubYear": "2025",
                    "pubTypeList": {"pubType": ["Review"]},
                    "abstractText": "Pediatric K21 reflux cohort.",
                },
            ]
        },
    }
    client = EuropePmcClient(
        transport=httpx.MockTransport(lambda _r: httpx.Response(200, json=payload))
    )
    res = client.search_with_status(
        LiteratureQuerySpec(drug="esomeprazole", indication_or_icd10="K21.0")
    )
    assert res.records[0]["icd10_codes"] == []
    assert res.records[1]["icd10_codes"] == ["K21.0"]
    assert res.records[2]["icd10_codes"] == ["K21"]
