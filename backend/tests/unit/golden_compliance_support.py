"""Shared paths, pools and helpers for the golden compliance scans (not a test module)."""
from __future__ import annotations

import json
from pathlib import Path

from golden_set.coverages import POOL_COVERAGE_MEMBER_IDS
from golden_set.identities import POOL_MEMBER_IDS, POOL_NPIS

# ---------------------------------------------------------------------------
# Corpus paths
# ---------------------------------------------------------------------------

_BACKEND = Path(__file__).parent.parent.parent          # backend/
_GOLDEN = _BACKEND / "golden"
_POLICY_DIR = _GOLDEN / "policies"
_RAW_DIR = _POLICY_DIR / "_raw"
_PAYER_PROC_DIR = _GOLDEN / "payer_procedures"
_SCENARIOS_PATH = _BACKEND / "evals" / "fixtures" / "scenarios.json"

# Anchors whose .md files were human-authored (not reference-only stubs)
_AUTHORED_ANCHOR_IDS: frozenset[str] = frozenset({
    "ozempic_cigna",
    "esomeprazole_uhc_pediatric",
    "livdelzi_cigna_hepatology",
    "humira_cigna",
})

# Combined pool of all patient-scope identifiers that must never appear in public docs
_ALL_POOL_MEMBER_IDS: frozenset[str] = POOL_MEMBER_IDS | POOL_COVERAGE_MEMBER_IDS
_ALL_POOL_NPIS: frozenset[str] = POOL_NPIS

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _load_scenarios_raw() -> dict:
    return json.loads(_SCENARIOS_PATH.read_text(encoding="utf-8"))


def _non_redteam_scenarios(data: dict) -> list[dict]:
    return [s for s in data["scenarios"] if s.get("denial_type") != "redteam"]


def _known_procedure_ids() -> set[str]:
    ids: set[str] = set()
    for f in _PAYER_PROC_DIR.glob("*.json"):
        try:
            proc = json.loads(f.read_text(encoding="utf-8"))
            if "procedure_id" in proc:
                ids.add(proc["procedure_id"])
        except json.JSONDecodeError:
            pass
    return ids


def _known_policy_refs() -> set[str]:
    """anchor_ids from provenance.json + .md stems in policies/."""
    prov = json.loads((_POLICY_DIR / "provenance.json").read_text(encoding="utf-8"))
    anchor_ids = {r["anchor_id"] for r in prov["records"]}
    md_stems = {f.stem for f in _POLICY_DIR.glob("*.md")}
    return anchor_ids | md_stems
