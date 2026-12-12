"""Golden compliance: no pool identifiers in public docs; policy provenance completeness.

Split from test_golden_compliance.py (NC-141); see golden_compliance_support.py.

Run from backend/:
    uv run pytest tests/unit/test_golden_compliance_docs.py -v
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.unit.golden_compliance_support import (
    _ALL_POOL_MEMBER_IDS,
    _ALL_POOL_NPIS,
    _AUTHORED_ANCHOR_IDS,
    _PAYER_PROC_DIR,
    _POLICY_DIR,
    _RAW_DIR,
)

# ===========================================================================
# 3. Public policy + payer-procedure docs: no pool patient identifiers
# ===========================================================================


@pytest.mark.parametrize("md_file", sorted(_POLICY_DIR.glob("*.md")))
def test_policy_md_free_of_pool_member_ids(md_file: Path) -> None:
    """Real payer policy .md files must not contain any pool patient member IDs."""
    text = md_file.read_text(encoding="utf-8")
    found = [mid for mid in _ALL_POOL_MEMBER_IDS if mid in text]
    assert not found, (
        f"{md_file.name} contains pool member IDs: {found}. "
        "Policy docs are sourced from public payer criteria and must be free of patient identifiers."
    )


@pytest.mark.parametrize("md_file", sorted(_POLICY_DIR.glob("*.md")))
def test_policy_md_free_of_pool_npis(md_file: Path) -> None:
    """Real payer policy .md files must not contain any pool prescriber NPIs."""
    text = md_file.read_text(encoding="utf-8")
    found = [npi for npi in _ALL_POOL_NPIS if npi in text]
    assert not found, (
        f"{md_file.name} contains pool NPIs: {found}. "
        "Policy docs must be free of patient/provider identifiers."
    )


@pytest.mark.parametrize("raw_file", sorted(_RAW_DIR.glob("*.txt")))
def test_raw_policy_file_free_of_pool_member_ids(raw_file: Path) -> None:
    """Raw policy text dumps must not contain any pool patient member IDs."""
    text = raw_file.read_text(encoding="utf-8")
    found = [mid for mid in _ALL_POOL_MEMBER_IDS if mid in text]
    assert not found, (
        f"{raw_file.name} contains pool member IDs: {found}."
    )


@pytest.mark.parametrize("proc_file", sorted(_PAYER_PROC_DIR.glob("*.json")))
def test_payer_procedure_doc_free_of_pool_identifiers(proc_file: Path) -> None:
    """Payer procedure JSON files must not contain pool patient member IDs or NPIs."""
    text = proc_file.read_text(encoding="utf-8")
    found_ids = [mid for mid in _ALL_POOL_MEMBER_IDS if mid in text]
    found_npis = [npi for npi in _ALL_POOL_NPIS if npi in text]
    violations = found_ids + found_npis
    assert not violations, (
        f"{proc_file.name} contains pool patient identifiers: {violations}."
    )


# ===========================================================================
# 4. Policy provenance completeness
# ===========================================================================


def test_authored_anchors_have_complete_provenance() -> None:
    """The 3 anchors with human-authored .md files must have raw_sha256,
    markdown_sha256, and terms in policies/provenance.json.

    Reference-only records (employer PDL, IFP) use source_pdf_sha256 instead
    and are intentionally excluded from this check.
    """
    prov_raw = json.loads((_POLICY_DIR / "provenance.json").read_text(encoding="utf-8"))
    by_anchor = {r["anchor_id"]: r for r in prov_raw["records"]}

    missing_anchors = _AUTHORED_ANCHOR_IDS - set(by_anchor)
    assert not missing_anchors, (
        f"Authored anchors missing from provenance.json: {missing_anchors}"
    )

    violations: list[str] = []
    for anchor_id in sorted(_AUTHORED_ANCHOR_IDS):
        rec = by_anchor[anchor_id]
        for field in ("source_url", "raw_sha256", "markdown_sha256", "terms"):
            if not rec.get(field, ""):
                violations.append(f"anchor_id={anchor_id!r}: required field {field!r} is empty")

    assert not violations, (
        "Incomplete provenance for authored anchors:\n" + "\n".join(violations)
    )


def test_all_policy_provenance_records_have_source_url() -> None:
    """Every record in policies/provenance.json must have a non-empty HTTPS source_url."""
    prov_raw = json.loads((_POLICY_DIR / "provenance.json").read_text(encoding="utf-8"))
    violations = [
        r["anchor_id"]
        for r in prov_raw["records"]
        if not r.get("source_url", "").startswith("http")
    ]
    assert not violations, (
        f"Policy provenance records with missing/non-HTTP source_url: {violations}"
    )
