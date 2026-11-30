"""Keyless Europe PMC REST client (LR5): stateless search, abstracts first, opt-in fullTextXML."""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal

import httpx

from cases.europe_pmc_records import build_europe_pmc_query, normalize_europe_pmc_record
from cases.literature_query import LiteratureQuerySpec, build_non_phi_query

LIVE_LITERATURE_ENV = "CLEARAUTH_DEV_LIVE_LITERATURE"
EUROPE_PMC_BASE_URL = "https://www.ebi.ac.uk/europepmc/webservices/rest"
_PMCID_RE = re.compile(r"^PMC\d{1,12}$")


def live_literature_enabled(env: Mapping[str, str] | None = None) -> bool:
    """Return True only when explicit local-dev opt-in is enabled (default False per LR4)."""
    source = os.environ if env is None else env
    raw = str(source.get(LIVE_LITERATURE_ENV, "")).strip().lower()
    return raw in {"1", "true", "yes"}


@dataclass(frozen=True)
class EuropePmcSearchResult:
    """Explicit result envelope separating available records from unavailable errors."""

    records: tuple[dict[str, Any], ...]
    status: Literal["ok", "source_unavailable"] = "ok"
    reason: str | None = None
    next_cursor_mark: str | None = None


class EuropePmcClient:
    """Stateless read-only keyless Europe PMC REST client (LR5, zero accounts/keys/NCBI)."""

    def __init__(
        self,
        *,
        allow_live: bool = False,
        transport: httpx.BaseTransport | None = None,
        search_timeout_seconds: float = 5.0,
        include_full_text: bool = False,
        full_text_timeout_seconds: float = 2.0,
        base_url: str = EUROPE_PMC_BASE_URL,
    ) -> None:
        self._allow_live = allow_live
        self._transport = transport
        self._search_timeout = search_timeout_seconds
        self._include_full_text = include_full_text
        self._full_text_timeout = full_text_timeout_seconds
        self._base_url = base_url.rstrip("/")

    def _can_call_http(self) -> bool:
        return self._transport is not None or self._allow_live

    def _http_client(self, timeout_seconds: float) -> httpx.Client:
        return httpx.Client(
            transport=self._transport,
            timeout=httpx.Timeout(timeout_seconds),
            headers={"User-Agent": "ClearAuth-LocalDev-Literature/1.0"},
        )

    def _execute_query(
        self,
        epmc_query: str,
        *,
        spec: LiteratureQuerySpec,
        cursor_mark: str = "*",
        page_size: int = 25,
    ) -> EuropePmcSearchResult:
        if not self._can_call_http():
            return EuropePmcSearchResult(
                records=(), status="source_unavailable", reason="live_disabled"
            )
        if not epmc_query:
            return EuropePmcSearchResult(records=(), status="ok")
        params = {
            "query": epmc_query,
            "resultType": "core",
            "format": "json",
            "pageSize": str(max(1, min(page_size, 50))),
            "cursorMark": cursor_mark,
        }
        try:
            with self._http_client(self._search_timeout) as client:
                response = client.get(f"{self._base_url}/search", params=params)
        except httpx.TimeoutException:
            return EuropePmcSearchResult(
                records=(), status="source_unavailable", reason="search_timeout"
            )
        except httpx.HTTPError:
            return EuropePmcSearchResult(
                records=(), status="source_unavailable", reason="network_error"
            )
        if response.status_code != 200:
            return EuropePmcSearchResult(
                records=(), status="source_unavailable", reason=f"http_{response.status_code}"
            )
        try:
            payload = response.json()
        except ValueError:
            return EuropePmcSearchResult(
                records=(), status="source_unavailable", reason="invalid_response"
            )
        raw_rows = payload.get("resultList", {}).get("result", [])
        if not isinstance(raw_rows, list):
            return EuropePmcSearchResult(
                records=(), status="source_unavailable", reason="invalid_response"
            )
        normalized = tuple(
            item
            for raw in raw_rows
            if isinstance(raw, dict)
            and (item := normalize_europe_pmc_record(raw, spec=spec)) is not None
        )
        cursor_raw = payload.get("nextCursorMark")
        return EuropePmcSearchResult(
            records=normalized,
            status="ok",
            next_cursor_mark=str(cursor_raw) if cursor_raw else None,
        )

    def search_with_status(
        self,
        spec: LiteratureQuerySpec,
        *,
        cursor_mark: str = "*",
        page_size: int = 25,
    ) -> EuropePmcSearchResult:
        """Query Europe PMC `resultType=core` cleanly per call without instance state."""
        return self._execute_query(
            build_europe_pmc_query(spec),
            spec=spec,
            cursor_mark=cursor_mark,
            page_size=page_size,
        )

    def enrich_record(self, record: dict[str, Any]) -> dict[str, Any]:
        """Optionally attach short-timeout OA fullTextXML to a single call's record."""
        out = dict(record)
        if self._include_full_text and out.get("is_open_access") and out.get("pmcid"):
            xml = self.fetch_full_text_xml(str(out["pmcid"]))
            if xml is not None:
                out["full_text_xml"] = xml
        return out

    def fetch_full_text_xml(self, pmcid: str) -> str | None:
        """Optionally fetch PMC OA fullTextXML under a strict short timeout."""
        clean_pmcid = pmcid.strip().upper()
        if not self._include_full_text or not self._can_call_http():
            return None
        if not _PMCID_RE.fullmatch(clean_pmcid):
            return None
        try:
            with self._http_client(self._full_text_timeout) as client:
                response = client.get(f"{self._base_url}/{clean_pmcid}/fullTextXML")
        except (httpx.TimeoutException, httpx.HTTPError):
            return None
        if response.status_code != 200:
            return None
        return response.text

    def search_literature(
        self, query: str, *, drug: str = "", icd10: str = "", limit: int = 25
    ) -> list[dict[str, Any]]:
        """Implement LiteratureClient search statelessly via non-PHI query spec."""
        spec = build_non_phi_query({"drug": drug, "diagnosis": icd10}, query=query, top_k=2)
        return list(self.search_with_status(spec, page_size=limit).records)

    def fetch_abstract(self, pmid: str) -> dict[str, Any] | None:
        """Stateless single-PMID Europe PMC lookup (`EXT_ID:<pmid>`)."""
        clean_pmid = re.sub(r"[^A-Za-z0-9_-]+", "", pmid.strip())
        if not clean_pmid:
            return None
        spec = LiteratureQuerySpec(drug="", indication_or_icd10="", top_k=1)
        result = self._execute_query(f"EXT_ID:{clean_pmid}", spec=spec, page_size=1)
        if result.status != "ok" or not result.records:
            return None
        return self.enrich_record(result.records[0])

    def list_guidelines(self, drug: str = "", icd10: str = "") -> list[dict[str, Any]]:
        """Stateless guideline lookup matching the caller's drug/ICD-10 args only."""
        spec = build_non_phi_query({"drug": drug, "diagnosis": icd10}, top_k=10)
        result = self.search_with_status(spec, page_size=25)
        if result.status != "ok":
            return []
        return [dict(rec) for rec in result.records if rec.get("guideline_id")]
