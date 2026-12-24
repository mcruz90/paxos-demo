"""Offline unit tests for Europe PMC record normalization and extraction (G-14)."""

from __future__ import annotations

import httpx

from cases.europe_pmc import EuropePmcClient
from cases.literature_discovery import LiteratureDiscovery
from cases.literature_query import LiteratureQuerySpec
from models.case_evidence import CaseRecord


def _sample_case() -> CaseRecord:
    return CaseRecord(
        case_id="case-epmc-01", tenant_id="tenant_demo", patient_ref="PT-9988", revision=1
    )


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
