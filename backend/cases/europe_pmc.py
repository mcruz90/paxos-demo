"""Keyless Europe PMC REST client (LR5): stateless search, abstracts first, opt-in fullTextXML."""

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
_ICD10_RE = re.compile(r"\b[A-TV-Z][0-9][0-9AB](?:\.[0-9A-TV-Z]{1,4})?\b", re.IGNORECASE)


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


def _pub_types(raw: dict[str, Any]) -> list[str]:
    pub_types = raw.get("pubTypeList", {}).get("pubType", [])
    if isinstance(pub_types, str):
        return [pub_types]
    return [str(pt) for pt in pub_types] if isinstance(pub_types, list) else []


def _classify_pub_types(raw: dict[str, Any]) -> tuple[str | None, int | None]:
    types_cf = [pt.strip().casefold() for pt in _pub_types(raw) if pt.strip()]
    if any("guideline" in pt for pt in types_cf):
        return "guideline", 3
    if any("randomized controlled trial" in pt or "clinical trial" in pt for pt in types_cf):
        return "rct", None
    if any("cohort" in pt for pt in types_cf):
        return "cohort", None
    if any("case series" in pt or "case report" in pt for pt in types_cf):
        return "case_series", None
    if any(pt == "review" or "systematic review" in pt or "meta-analysis" in pt for pt in types_cf):
        return "review", None
    return None, None


def _extract_chemicals(raw: dict[str, Any], *, text_blob: str, queried_drug: str) -> list[str]:
    chem_items = raw.get("chemicalList", {}).get("chemical", [])
    drugs: list[str] = []
    seen_cf: set[str] = set()
    if isinstance(chem_items, list):
        for entry in chem_items:
            name = str(entry.get("name") or "").strip() if isinstance(entry, dict) else ""
            if name and name.casefold() not in seen_cf:
                seen_cf.add(name.casefold())
                drugs.append(name)
    if (
        queried_drug
        and queried_drug.casefold() not in seen_cf
        and re.search(rf"\b{re.escape(queried_drug)}\b", text_blob, re.IGNORECASE)
    ):
        drugs.append(queried_drug)
    return drugs


def _extract_mesh_keywords(raw: dict[str, Any]) -> list[str]:
    headings = raw.get("meshHeadingList", {}).get("meshHeading", [])
    out: list[str] = []
    seen_cf: set[str] = set()
    if isinstance(headings, list):
        for entry in headings:
            desc = str(entry.get("descriptorName") or "").strip() if isinstance(entry, dict) else ""
            if desc and desc.casefold() not in seen_cf:
                seen_cf.add(desc.casefold())
                out.append(desc)
    return out


def _extract_icd10_codes(text_blob: str) -> list[str]:
    codes: list[str] = []
    seen: set[str] = set()
    for match in _ICD10_RE.findall(text_blob):
        code = match.upper()
        if code not in seen:
            seen.add(code)
            codes.append(code)
    return codes


def _count_term_hits(spec: LiteratureQuerySpec, searchable_parts: list[str]) -> int:
    searchable = " ".join(searchable_parts)
    terms: list[str] = []
    seen_cf: set[str] = set()
    for candidate in (spec.drug, spec.indication_or_icd10, *spec.required_terms):
        cleaned = candidate.strip()
        if cleaned and cleaned.casefold() not in seen_cf:
            seen_cf.add(cleaned.casefold())
            terms.append(cleaned)
    return sum(1 for term in terms if re.search(rf"\b{re.escape(term)}\b", searchable, re.I))


def _normalize_record(raw: dict[str, Any], *, spec: LiteratureQuerySpec) -> dict[str, Any] | None:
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
    study_type, evidence_grade = _classify_pub_types(raw)
    is_guideline = study_type == "guideline"
    pmcid = str(raw.get("pmcid") or "").strip() or None
    text_blob = f"{title} {abstract or ''}"
    drugs = _extract_chemicals(raw, text_blob=text_blob, queried_drug=spec.drug)
    icd10_codes = _extract_icd10_codes(text_blob)
    keywords = _extract_mesh_keywords(raw)
    term_hits = _count_term_hits(spec, [text_blob, *drugs, *icd10_codes, *keywords])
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
        "evidence_grade": evidence_grade,
        "drugs": drugs,
        "icd10_codes": icd10_codes,
        "keywords": keywords,
        "has_abstract": abstract is not None,
        "is_open_access": str(raw.get("isOpenAccess") or "").upper() == "Y",
        "term_hits": term_hits,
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
            if isinstance(raw, dict) and (item := _normalize_record(raw, spec=spec)) is not None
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
            _build_query_string(spec),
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
