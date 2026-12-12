"""CasePacket sub-model tests (Step 1): Coverage, HubClient, CoverageInfo, RxDetail,
LabResult and the PaHistoryEvent alias.

Run from backend/:
    uv run pytest tests/unit/test_case_packet_models.py -v
"""
from __future__ import annotations

import pytest
from pydantic import ValidationError

# ── STEP 1: Import gate ───────────────────────────────────────────────────────


def test_case_packet_module_importable() -> None:
    from models.case_packet import (  # noqa: F401
        CasePacket,
        CoverageInfo,
        HubClient,
        LabResult,
        PaHistoryEvent,
        RxDetail,
    )


# ── STEP 1: Coverage sub-model ────────────────────────────────────────────────


@pytest.mark.parametrize(
    "plan_type",
    ["commercial", "medicare_advantage", "medicaid", "individual"],
)
def test_coverage_accepts_valid_plan_type(plan_type: str) -> None:
    from models.case_packet import Coverage

    c = Coverage(
        payer="Test Payer",
        plan_type=plan_type,  # type: ignore[arg-type]
        plan_id="PLAN-001",
        member_id="MBR12345",
        group_id="GRP-001",
        bin="004336",
        pcn="CIGNA",
        effective_date="2024-01-01",
    )
    assert c.plan_type == plan_type


def test_coverage_rejects_invalid_plan_type() -> None:
    from models.case_packet import Coverage

    with pytest.raises(ValidationError):
        Coverage(
            payer="Test Payer",
            plan_type="government",  # type: ignore[arg-type]  # not in the allowed set
            plan_id="PLAN-001",
            member_id="MBR12345",
            group_id="GRP-001",
            bin="004336",
            pcn="CIGNA",
            effective_date="2024-01-01",
        )


# ── STEP 1: HubClient sub-model ───────────────────────────────────────────────


def test_hub_client_accepts_valid_client_type() -> None:
    from models.case_packet import HubClient
    from models.schemas import ClientType

    hc = HubClient(
        client_id="hub-001",
        name="Acme Health Hub",
        type=ClientType.medtech,
        letterhead_name="Acme Health Hub, LLC",
    )
    assert hc.type == ClientType.medtech


def test_hub_client_rejects_invalid_type() -> None:
    from models.case_packet import HubClient

    with pytest.raises(ValidationError):
        HubClient(
            client_id="hub-001",
            name="Acme Health Hub",
            type="pharmacy",  # type: ignore[arg-type]  # invalid — not in ClientType
            letterhead_name="Acme Health Hub, LLC",
        )


# ── STEP 1: CoverageInfo sub-model ────────────────────────────────────────────


def test_coverage_info_primary_only() -> None:
    from models.case_packet import Coverage, CoverageInfo

    primary = Coverage(
        payer="UHC",
        plan_type="commercial",
        plan_id="UHC-001",
        member_id="UHC12345",
        group_id="GRP-001",
        bin="610591",
        pcn="MEDCO",
        effective_date="2024-01-01",
    )
    ci = CoverageInfo(primary=primary)
    assert ci.secondary is None
    assert ci.cob_type is None
    assert ci.financials is None


def test_coverage_info_with_medicaid_secondary() -> None:
    from models.case_packet import Coverage, CoverageInfo

    primary = Coverage(
        payer="Cigna",
        plan_type="commercial",
        plan_id="CIGNA-CNF360-2026",
        member_id="CGN001",
        group_id="GRP-001",
        bin="004336",
        pcn="CIGNA",
        effective_date="2024-01-01",
    )
    secondary = Coverage(
        payer="Ohio Medicaid (ODM)",
        plan_type="medicaid",
        plan_id="OH-MEDICAID-2024",
        member_id="ODM99001",
        group_id="",
        bin="610524",
        pcn="OHMCD",
        effective_date="2022-01-01",
    )
    ci = CoverageInfo(primary=primary, secondary=secondary, cob_type="medicaid_last_resort")
    assert ci.secondary is not None
    assert ci.secondary.plan_type == "medicaid"
    assert ci.cob_type == "medicaid_last_resort"


# ── STEP 1: RxDetail sub-model ────────────────────────────────────────────────


def test_rx_detail_round_trips() -> None:
    from models.case_packet import RxDetail

    rx = RxDetail(
        drug="Ozempic (semaglutide)",
        ndc="00169-4149-11",
        dose="0.5 mg/dose",
        sig="0.5 mg subcutaneous once weekly",
        quantity=4.0,
        days_supply=28,
        refills=5,
        written_date="2024-03-14",
        pharmacy="Cigna Specialty Pharmacy Network",
    )
    restored = RxDetail.model_validate_json(rx.model_dump_json())
    assert restored.ndc == rx.ndc
    assert restored.days_supply == rx.days_supply


# ── STEP 1: LabResult sub-model ───────────────────────────────────────────────


def test_lab_result_loinc_is_optional() -> None:
    from models.case_packet import LabResult

    lab = LabResult(
        name="HbA1c",
        value="8.2",
        unit="%",
        ref_range="<5.7",
        collected_date="2024-03-14",
        abnormal_flag=True,
    )
    assert lab.loinc is None


def test_lab_result_with_loinc() -> None:
    from models.case_packet import LabResult

    lab = LabResult(
        name="HbA1c",
        loinc="4548-4",
        value="8.2",
        unit="%",
        ref_range="<5.7",
        collected_date="2024-03-14",
        abnormal_flag=True,
    )
    assert lab.loinc == "4548-4"


# ── STEP 1: PaHistoryEvent — no parallel schema ───────────────────────────────


def test_pa_history_event_is_timeline_event() -> None:
    """PaHistoryEvent must be a TypeAlias for TimelineEvent — no parallel schema."""
    from models.case_packet import PaHistoryEvent
    from models.schemas import TimelineEvent

    event = PaHistoryEvent(label="PA Submitted", date="2024-02-20", status="done")
    assert isinstance(event, TimelineEvent)
