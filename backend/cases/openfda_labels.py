"""Keyless openFDA Drug Labeling client (LR6) emitting `drug_label` context_only sources."""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from typing import Any, Literal

import httpx

from cases.assessment_sources import SourceReader
from cases.discovery import DiscoveryAdapter, Source
from cases.europe_pmc import EuropePmcClient, live_literature_enabled
from cases.literature_discovery import LiteratureDiscovery
from cases.literature_query import LiteratureQuerySpec, build_non_phi_query
from models.case_evidence import CaseRecord
from models.discovery import FullTextSource, MetadataSource

OPENFDA_LABEL_URL = "https://api.fda.gov/drug/label.json"
_LABEL_FIELDS = (
    ("indications_and_usage", "Indications and Usage"),
    ("pediatric_use", "Pediatric Use"),
    ("dosage_and_administration", "Dosage and Administration"),
    ("boxed_warning", "Boxed Warning"),
)


def _clean_id_part(raw: Any, fallback: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._:-]+", "-", str(raw or "")).strip("-")
    return cleaned or fallback


def _label_title(row: dict[str, Any], set_id: str) -> str:
    openfda = row.get("openfda") or {}
    brands = [str(x).strip() for x in openfda.get("brand_name", ()) if str(x).strip()]
    generics = [str(x).strip() for x in openfda.get("generic_name", ()) if str(x).strip()]
    if brands and generics:
        label = f"{brands[0]} ({generics[0]})"
    elif brands:
        label = brands[0]
    elif generics:
        label = generics[0]
    else:
        label = set_id
    return f"[openFDA Label] {label}"[:200]


def _first_nonempty_str(raw_val: Any) -> str | None:
    if isinstance(raw_val, list):
        for item in raw_val:
            if isinstance(item, str) and item.strip():
                return item
        return None
    if isinstance(raw_val, str) and raw_val.strip():
        return raw_val
    return None


def _iter_named_field_texts(row: dict[str, Any]) -> list[tuple[str, str, str]]:
    """Return `(field_key, field_label, raw_text)` tuples verbatim for populated label sections."""
    fields: list[tuple[str, str, str]] = []
    for key, label in _LABEL_FIELDS:
        raw_text = _first_nonempty_str(row.get(key))
        if raw_text is not None:
            fields.append((key, label, raw_text))
    return fields


def _is_prescription_label(row: dict[str, Any]) -> bool:
    """Return True when openFDA metadata marks the product as a human prescription drug."""
    openfda = row.get("openfda")
    if not isinstance(openfda, Mapping):
        return False
    product_types = openfda.get("product_type")
    if isinstance(product_types, str):
        return product_types.strip().upper() == "HUMAN PRESCRIPTION DRUG"
    if isinstance(product_types, (list, tuple)):
        return any(
            isinstance(item, str) and item.strip().upper() == "HUMAN PRESCRIPTION DRUG"
            for item in product_types
        )
    return False


def _row_matches_drug(row: dict[str, Any], drug: str) -> bool:
    """Confirm the openFDA row actually names *drug* in metadata or body text (M1)."""
    pattern = re.compile(rf"\b{re.escape(drug)}\b", re.IGNORECASE)
    openfda = row.get("openfda") or {}
    candidates = [
        *[str(x) for x in openfda.get("generic_name", ())],
        *[str(x) for x in openfda.get("brand_name", ())],
        *[text for _, _, text in _iter_named_field_texts(row)],
    ]
    return any(pattern.search(item) for item in candidates)


def _row_to_sources(row: dict[str, Any], max_excerpt_chars: int) -> tuple[Source, ...]:
    base_id = _clean_id_part(row.get("set_id") or row.get("id"), "unknown")[:80]
    eff = _clean_id_part(row.get("effective_time"), "undated")[:16]
    base_title = _label_title(row, base_id)
    fields = _iter_named_field_texts(row)
    if not fields:
        return (
            MetadataSource(
                source_id=f"openfda-{base_id}",
                source_version_id=f"openfda-{base_id}-{eff}",
                category="drug_label",
                title=base_title,
                content_sha256=sha256(base_title.encode("utf-8")).hexdigest(),
            ),
        )
    sources: list[Source] = []
    for field_key, field_label, text in fields:
        end = min(len(text), max_excerpt_chars)
        sources.append(
            FullTextSource(
                source_id=f"openfda-{base_id}:{field_key}"[:128],
                source_version_id=f"openfda-{base_id}:{field_key}:{eff}"[:128],
                category="drug_label",
                title=f"{base_title} - {field_label}"[:200],
                content_sha256=sha256(text.encode("utf-8")).hexdigest(),
                start=0,
                end=end,
                excerpt=text[:end],
            )
        )
    return tuple(sources)


@dataclass(frozen=True)
class OpenFdaSearchResult:
    """Explicit openFDA search outcome distinguishing clean misses from outages."""

    sources: tuple[Source, ...]
    status: Literal["ok", "source_unavailable"] = "ok"
    reason: str | None = None


class OpenFdaLabelClient:
    """Stateless read-only keyless openFDA Drug Labeling client (`api.fda.gov/drug/label.json`)."""

    def __init__(
        self,
        *,
        allow_live: bool = False,
        transport: httpx.BaseTransport | None = None,
        timeout_seconds: float = 5.0,
        base_url: str = OPENFDA_LABEL_URL,
    ) -> None:
        self._allow_live = allow_live
        self._transport = transport
        self._timeout = timeout_seconds
        self._base_url = base_url

    def _can_call_http(self) -> bool:
        return self._transport is not None or self._allow_live

    def search_labels(self, spec: LiteratureQuerySpec) -> OpenFdaSearchResult:
        """Query openFDA strictly by non-PHI drug name; 404 yields an empty ok result."""
        if not spec.drug:
            return OpenFdaSearchResult(sources=(), status="ok")
        if not self._can_call_http():
            return OpenFdaSearchResult(
                sources=(), status="source_unavailable", reason="live_disabled"
            )
        safe_drug = re.sub(r"[^A-Za-z0-9 -]+", "", spec.drug).strip()
        if not safe_drug:
            return OpenFdaSearchResult(sources=(), status="ok")
        search_expr = f'(openfda.generic_name:"{safe_drug}" OR openfda.brand_name:"{safe_drug}")'
        params = {"search": search_expr, "limit": str(min(max(spec.top_k * 3, 10), 25))}
        try:
            with httpx.Client(
                transport=self._transport,
                timeout=httpx.Timeout(self._timeout),
                headers={"User-Agent": "ClearAuth-LocalDev-Literature/1.0"},
            ) as client:
                response = client.get(self._base_url, params=params)
        except httpx.TimeoutException:
            return OpenFdaSearchResult(
                sources=(), status="source_unavailable", reason="search_timeout"
            )
        except httpx.HTTPError:
            return OpenFdaSearchResult(
                sources=(), status="source_unavailable", reason="network_error"
            )
        if response.status_code == 404:
            return OpenFdaSearchResult(sources=(), status="ok")
        if response.status_code != 200:
            return OpenFdaSearchResult(
                sources=(),
                status="source_unavailable",
                reason=f"http_{response.status_code}",
            )
        try:
            payload = response.json()
        except ValueError:
            return OpenFdaSearchResult(
                sources=(), status="source_unavailable", reason="invalid_response"
            )
        rows = payload.get("results", [])
        if not isinstance(rows, list):
            return OpenFdaSearchResult(
                sources=(), status="source_unavailable", reason="invalid_response"
            )
        matched_rows = [
            row for row in rows if isinstance(row, dict) and _row_matches_drug(row, safe_drug)
        ]
        ranked_rows = sorted(
            matched_rows,
            key=lambda row: 0 if _is_prescription_label(row) else 1,
        )
        sources = tuple(
            src
            for row in ranked_rows[: spec.top_k]
            for src in _row_to_sources(row, spec.max_excerpt_chars)
        )
        return OpenFdaSearchResult(sources=sources, status="ok")


@dataclass(frozen=True)
class OpenFdaDiscovery:
    """DiscoveryAdapter wrapper over OpenFdaLabelClient with non-PHI query enforcement."""

    client: OpenFdaLabelClient = OpenFdaLabelClient()
    context_reader: SourceReader | None = None
    top_k: int = 2

    def search(self, case: CaseRecord, query: str) -> tuple[Source, ...]:
        return self.search_outcome(case, query).sources

    def search_outcome(self, case: CaseRecord, query: str) -> OpenFdaSearchResult:
        inputs = self.context_reader.read(case) if self.context_reader is not None else None
        spec = build_non_phi_query(inputs, query=query, top_k=self.top_k)
        return self.client.search_labels(spec)


def build_local_dev_literature_adapters(
    env: Mapping[str, str] | None = None,
    *,
    context_reader: SourceReader | None = None,
    top_k: int = 2,
) -> tuple[DiscoveryAdapter, ...]:
    """Return offline adapters by default; enable live Europe PMC + openFDA only on local dev opt-in."""
    source = os.environ if env is None else env
    if not live_literature_enabled(source):
        return (LiteratureDiscovery(context_reader=context_reader, top_k=top_k),)
    return (
        LiteratureDiscovery(
            client=EuropePmcClient(allow_live=True),
            context_reader=context_reader,
            top_k=top_k,
        ),
        OpenFdaDiscovery(
            client=OpenFdaLabelClient(allow_live=True),
            context_reader=context_reader,
            top_k=top_k,
        ),
    )
