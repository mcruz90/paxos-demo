"""Offline tests for openFDA query syntax, Rx ranking, verbatim spans, and per-field sources."""

from __future__ import annotations

import json
from hashlib import sha256
from pathlib import Path

import httpx

from cases.openfda_labels import OpenFdaDiscovery, OpenFdaLabelClient
from models.case_evidence import CaseRecord
from models.discovery import FullTextSource

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
OPENFDA_JSON = json.loads((FIXTURES / "openfda_label.json").read_text(encoding="utf-8"))


def _sample_case() -> CaseRecord:
    return CaseRecord(
        case_id="case-fda-01", tenant_id="tenant_demo", patient_ref="PT-9988", revision=1
    )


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
    assert [s.source_id for s in r1.sources] == ["openfda-rx-nexium:indications_and_usage"]
    assert [s.source_id for s in r2.sources] == [
        "openfda-rx-nexium:indications_and_usage",
        "openfda-otc-nexium-24hr:indications_and_usage",
    ]


def test_l8_openfda_excerpts_are_verbatim_field_substrings_without_headings() -> None:
    client = OpenFdaLabelClient(
        transport=httpx.MockTransport(lambda _r: httpx.Response(200, json=OPENFDA_JSON))
    )
    res = OpenFdaDiscovery(client=client, top_k=1).search_outcome(_sample_case(), "esomeprazole")
    assert res.status == "ok" and len(res.sources) == 4
    keys = ("indications_and_usage", "pediatric_use", "dosage_and_administration", "boxed_warning")
    for src, key in zip(res.sources, keys, strict=True):
        assert isinstance(src, FullTextSource)
        raw = OPENFDA_JSON["results"][0][key][0]
        assert not src.excerpt.startswith(
            ("Boxed Warning: ", "Indications and Usage: ", "Pediatric Use: ", "Dosage ")
        )
        assert src.excerpt == raw[: len(src.excerpt)]
        assert src.content_sha256 == sha256(raw.encode("utf-8")).hexdigest()
        assert src.start == 0 and src.end == len(src.excerpt)


def test_n1_emits_one_verbatim_source_per_nonempty_label_field() -> None:
    indication = "Indicated for erosive esophagitis in pediatric patients."
    pediatric = "Approved for pediatric patients 1 year and older (age 7 dosing supported)."
    payload = {
        "results": [
            {
                "set_id": "rx-ped",
                "effective_time": "20260115",
                "openfda": {
                    "product_type": ["HUMAN PRESCRIPTION DRUG"],
                    "generic_name": ["ESOMEPRAZOLE MAGNESIUM"],
                    "brand_name": ["NEXIUM"],
                },
                "indications_and_usage": [indication],
                "pediatric_use": [pediatric],
            }
        ]
    }
    client = OpenFdaLabelClient(
        transport=httpx.MockTransport(lambda _r: httpx.Response(200, json=payload))
    )
    res = OpenFdaDiscovery(client=client, top_k=1).search_outcome(_sample_case(), "esomeprazole")
    assert res.status == "ok" and len(res.sources) == 2
    assert [s.source_id for s in res.sources] == [
        "openfda-rx-ped:indications_and_usage",
        "openfda-rx-ped:pediatric_use",
    ]
    assert [s.source_version_id for s in res.sources] == [
        "openfda-rx-ped:indications_and_usage:20260115",
        "openfda-rx-ped:pediatric_use:20260115",
    ]
    for src, raw in zip(res.sources, (indication, pediatric), strict=True):
        assert isinstance(src, FullTextSource) and src.excerpt == raw[: len(src.excerpt)]
        assert src.content_sha256 == sha256(raw.encode("utf-8")).hexdigest()
