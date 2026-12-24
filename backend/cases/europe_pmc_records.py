"""Pure record normalization and query formatting helpers for Europe PMC (G-14 L4/L5)."""

from __future__ import annotations

import re
from typing import Any

from cases.literature_query import LiteratureQuerySpec

_ICD10_DOTTED_RE = re.compile(r"\b[A-TV-Z][0-9][0-9AB]\.[0-9A-TV-Z]{1,4}\b", re.IGNORECASE)
_ICD10_CATEGORY_RE = re.compile(r"\b([A-TV-Z][0-9][0-9AB])(?:\.[0-9A-TV-Z]{1,4})?\b", re.IGNORECASE)


def build_europe_pmc_query(spec: LiteratureQuerySpec) -> str:
    """Build a bounded boolean Europe PMC query string from non-PHI fields only."""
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


def _extract_icd10_codes(text_blob: str, *, queried_indication: str = "") -> list[str]:
    """Extract dotted ICD-10-CM codes unconditionally, plus undotted queried prefixes only (L5)."""
    queried_prefixes = {m.upper() for m in _ICD10_CATEGORY_RE.findall(queried_indication)}
    codes: list[str] = []
    seen: set[str] = set()
    for match in _ICD10_DOTTED_RE.findall(text_blob):
        code = match.upper()
        if code not in seen:
            seen.add(code)
            codes.append(code)
    if queried_prefixes:
        for match in re.finditer(r"\b([A-TV-Z][0-9][0-9AB])\b(?!\.[0-9A-TV-Z])", text_blob, re.I):
            code = match.group(1).upper()
            if code in queried_prefixes and code not in seen:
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


def normalize_europe_pmc_record(
    raw: dict[str, Any], *, spec: LiteratureQuerySpec
) -> dict[str, Any] | None:
    """Normalize a Europe PMC `resultType=core` entry using article evidence only."""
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
    icd10_codes = _extract_icd10_codes(text_blob, queried_indication=spec.indication_or_icd10)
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
