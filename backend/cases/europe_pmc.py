"""Keyless Europe PMC REST client (LR5): abstracts first, opt-in short-timeout fullTextXML."""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal

import httpx

from cases.literature_query import LiteratureQuerySpec, build_non_phi_query

LIVE_LITERATURE_ENV = "CLEARAUTH_DEV_LIVE_LITERATURE"
EUROPE_PMC_BASE_URL = "https://www.ebi.ac.uk/europepmc/webservices/rest"
_PMCID_RE = re.compile(r"^PMC\d{1,12}$")


def live_literature_enabled(env: Mapping[str, str] | None = None) -> bool:
    """Return True only when explicit local-dev opt-in is enabled (default False per LR4)."""
    source = os.environ if env is None else env
    raw = str(source.get(LIVE_LITERATURE_ENV, "")).strip().lower()
    return raw in {"1", "true", "yes"}


def _build_query_string(spec: LiteratureQuerySpec) -> str:
    clauses: list[str] = []
    if spec.drug:
        clauses.append(spec.drug)
    if spec.indication_or_icd10:
        clauses.append(spec.indication_or_icd10)
    clauses.extend(spec.required_terms)
    if spec.min_year is not None:
        clauses.append(f"PUB_YEAR:[{spec.min_year} TO 2100]")
    return " AND ".join(f'"{c}"' if " " in c and ":" not in c else c for c in clauses if c)


def _is_guideline_row(raw: dict[str, Any]) -> bool:
    pub_types = raw.get("pubTypeList", {}).get("pubType", [])
    if isinstance(pub_types, str):
        pub_types = [pub_types]
    return any("guideline" in str(pt).casefold() for pt in pub_types)


def _normalize_record(raw: dict[str, Any], *, drug: str, icd10: str) -> dict[str, Any] | None:
    pmid = str(raw.get("pmid") or raw.get("id") or "").strip()
    if not pmid:
        return None
    title = str(raw.get("title") or pmid).strip()
    abstract_raw = raw.get("abstractText")
    abstract = (
        str(abstract_raw).strip()
        if isinstance(abstract_raw, str) and abstract_raw.strip()
        else None
    )
    year_raw = raw.get("pubYear") or 0
    try:
        year = int(year_raw)
    except (TypeError, ValueError):
        year = 0
    is_guideline = _is_guideline_row(raw)
    pmcid = str(raw.get("pmcid") or "").strip() or None
    study_type = "guideline" if is_guideline else "cohort"
    return {
        "pmid": pmid,
        "pmcid": pmcid,
        "provider": "europe_pmc",
        "title": title,
        "abstract": abstract,
        "year": year,
        "guideline_id": f"epmc-gl-{pmid}" if is_guideline else None,
        "category": "guideline" if is_guideline else "research",
        "society": None,
        "study_type": study_type,
        "evidence_grade": 3 if is_guideline else 2,
        "drugs": [drug] if drug else [],
        "icd10_codes": [icd10] if icd10 else [],
        "keywords": [],
        "has_abstract": abstract is not None,
        "is_open_access": str(raw.get("isOpenAccess") or "").upper() == "Y",
        "term_hits": 1,
        "synthetic": False,
    }


@dataclass(frozen=True)
class EuropePmcSearchResult:
    """Explicit result envelope separating available records from unavailable errors."""

    records: tuple[dict[str, Any], ...]
    status: Literal["ok", "source_unavailable"] = "ok"
    reason: str | None = None
    next_cursor_mark: str | None = None


class EuropePmcClient:
    """Read-only keyless Europe PMC REST client (LR5, zero accounts/keys/emails/NCBI)."""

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
        self._by_pmid: dict[str, dict[str, Any]] = {}
        self.last_search_status: Literal["ok", "source_unavailable"] = "ok"
        self.last_unavailable_reason: str | None = None

    def _can_call_http(self) -> bool:
        return self._transport is not None or self._allow_live

    def _http_client(self, timeout_seconds: float) -> httpx.Client:
        return httpx.Client(
            transport=self._transport,
            timeout=httpx.Timeout(timeout_seconds),
            headers={"User-Agent": "ClearAuth-LocalDev-Literature/1.0"},
        )

    def _unavailable(self, reason: str) -> EuropePmcSearchResult:
        self.last_search_status = "source_unavailable"
        self.last_unavailable_reason = reason
        return EuropePmcSearchResult(records=(), status="source_unavailable", reason=reason)

    def search_with_status(
        self,
        spec: LiteratureQuerySpec,
        *,
        cursor_mark: str = "*",
        page_size: int = 25,
    ) -> EuropePmcSearchResult:
        """Query Europe PMC `resultType=core` with explicit timeouts and unavailable status."""
        self.last_search_status = "ok"
        self.last_unavailable_reason = None
        if not self._can_call_http():
            return self._unavailable("live_disabled")
        epmc_query = _build_query_string(spec)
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
            return self._unavailable("search_timeout")
        except httpx.HTTPError:
            return self._unavailable("network_error")
        if response.status_code != 200:
            return self._unavailable(f"http_{response.status_code}")
        try:
            payload = response.json()
        except ValueError:
            return self._unavailable("invalid_response")
        raw_rows = payload.get("resultList", {}).get("result", [])
        if not isinstance(raw_rows, list):
            return self._unavailable("invalid_response")
        normalized: list[dict[str, Any]] = []
        for raw in raw_rows:
            if not isinstance(raw, dict):
                continue
            item = _normalize_record(raw, drug=spec.drug, icd10=spec.indication_or_icd10)
            if item is None:
                continue
            self._by_pmid[item["pmid"]] = item
            normalized.append(item)
        cursor_raw = payload.get("nextCursorMark")
        return EuropePmcSearchResult(
            records=tuple(normalized),
            status="ok",
            next_cursor_mark=str(cursor_raw) if cursor_raw else None,
        )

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
        """Implement LiteratureClient search strictly via non-PHI query spec."""
        spec = build_non_phi_query({"drug": drug, "diagnosis": icd10}, query=query, top_k=2)
        result = self.search_with_status(spec, page_size=limit)
        return list(result.records)

    def fetch_abstract(self, pmid: str) -> dict[str, Any] | None:
        """Return cached abstract record; optionally attempt short-timeout OA fullTextXML."""
        record = self._by_pmid.get(pmid)
        if record is None:
            return None
        out = dict(record)
        if self._include_full_text and out.get("is_open_access") and out.get("pmcid"):
            xml = self.fetch_full_text_xml(str(out["pmcid"]))
            if xml is not None:
                out["full_text_xml"] = xml
        return out

    def list_guidelines(self, drug: str = "", icd10: str = "") -> list[dict[str, Any]]:
        """Return any cached guideline rows from the active search result."""
        return [dict(rec) for rec in self._by_pmid.values() if rec.get("guideline_id")]
