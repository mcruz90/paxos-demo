"""Golden compliance: dangling refs and redact_phi() over pool names and DOBs.

Split from test_golden_compliance.py (NC-141); see golden_compliance_support.py.

Run from backend/:
    uv run pytest tests/unit/test_golden_compliance_refs.py -v
"""
from __future__ import annotations

from golden_set.identities import IDENTITY_POOL
from tests.unit.golden_compliance_support import (
    _known_policy_refs,
    _known_procedure_ids,
    _load_scenarios_raw,
)

# ===========================================================================
# 5. No dangling refs — policy_refs and appeal_process_refs
# ===========================================================================


def test_scenario_policy_refs_resolve() -> None:
    """Every policy_ref in any scenario must map to a known anchor_id or .md stem.

    'Known' = anchor_ids in policies/provenance.json OR .md file stems in policies/.
    Empty policy_refs lists (e.g. redteam scenarios) are allowed.
    """
    known = _known_policy_refs()
    data = _load_scenarios_raw()
    violations: list[str] = []

    for scenario in data["scenarios"]:
        for ref in scenario.get("policy_refs", []):
            if ref not in known:
                violations.append(
                    f"scenario={scenario['scenario_id']!r}: "
                    f"policy_ref={ref!r} has no matching anchor or .md file"
                )

    assert not violations, (
        "Dangling policy_refs found:\n" + "\n".join(violations)
    )


def test_scenario_appeal_process_refs_resolve() -> None:
    """Every appeal_process_ref in any scenario must map to a payer_procedures/ file.

    RED guard: fails if a payer procedure file is missing.  Add the file to
    backend/golden/payer_procedures/ with the matching procedure_id.
    """
    known_proc_ids = _known_procedure_ids()
    data = _load_scenarios_raw()
    violations: list[str] = []

    for scenario in data["scenarios"]:
        ref = scenario.get("appeal_process_ref", "")
        if ref and ref not in known_proc_ids:
            violations.append(
                f"scenario={scenario['scenario_id']!r}: "
                f"appeal_process_ref={ref!r} has no matching file in payer_procedures/ "
                f"(known: {sorted(known_proc_ids)})"
            )

    assert not violations, (
        "Dangling appeal_process_refs:\n" + "\n".join(violations)
    )


# ===========================================================================
# 6. redact_phi() over pool prescriber names and DOBs
# ===========================================================================


def test_redact_phi_catches_pool_prescriber_names() -> None:
    """redact_phi() must scrub the two-word 'First Last' portion of every pool
    prescriber name when embedded in a realistic text snippet.

    Prescriber names follow the pattern 'Dr. FirstName LastName, MD'.
    The two-word interior (e.g. 'Priya Ananthakrishnan') matches the
    redact_phi two-word Title-Case pattern.

    NOTE: Pool *patient* names include middle initials ('Marcus T. Halverson')
    which the current two-word regex does not catch.  That limitation is tracked
    separately in docs/backend-security-debt.md and does not fail this test.
    """
    from security.redact import redact_phi

    for ident in IDENTITY_POOL:
        # Strip 'Dr. ' prefix and ', MD' suffix to get 'First Last'
        first_last = (
            ident.prescriber_name.removeprefix("Dr. ").removesuffix(", MD")
        )
        original = f"Prescriber on file: {ident.prescriber_name}"
        redacted = redact_phi(original)
        assert first_last not in redacted, (
            f"redact_phi did not scrub prescriber name {first_last!r} from "
            f"text: {original!r} → {redacted!r}"
        )


def test_redact_phi_catches_pool_dobs() -> None:
    """redact_phi() must scrub every pool patient DOB when presented in MM/DD/YYYY format."""
    from security.redact import redact_phi

    for ident in IDENTITY_POOL:
        # Convert YYYY-MM-DD → MM/DD/YYYY
        iso = ident.patient_dob
        dob_mdy = f"{iso[5:7]}/{iso[8:10]}/{iso[:4]}"
        original = f"Patient DOB: {dob_mdy} was seen on this date."
        redacted = redact_phi(original)
        assert dob_mdy not in redacted, (
            f"redact_phi did not scrub DOB={dob_mdy!r} from: {original!r} → {redacted!r}"
        )
