"""CasePacket full construction and JSON round-trip tests (Step 1).

Run from backend/:
    uv run pytest tests/unit/test_case_packet_construction.py -v
"""
from __future__ import annotations

from tests.unit.case_packet_builders import (
    ozempic_patient,
    ozempic_primary_coverage,
    ozempic_rx,
    round_trip_patient,
)

# ── STEP 1: Full CasePacket construction ──────────────────────────────────────


def test_case_packet_full_construction() -> None:
    from models.case_packet import (
        CasePacket,
        CoverageInfo,
        HubClient,
        LabResult,
    )
    from models.schemas import ClientType, TimelineEvent

    packet = CasePacket(
        case_id="case-ozempic-001",
        hub=HubClient(
            client_id="hub-001",
            name="Acme Hub",
            type=ClientType.medtech,
            letterhead_name="Acme Hub, LLC",
        ),
        patient=ozempic_patient(),
        coverage=CoverageInfo(primary=ozempic_primary_coverage()),
        rx=ozempic_rx(),
        labs=[
            LabResult(
                name="HbA1c",
                loinc="4548-4",
                value="8.2",
                unit="%",
                ref_range="<5.7",
                collected_date="2024-03-14",
                abnormal_flag=True,
            )
        ],
        pa_history=[
            TimelineEvent(label="PA Submitted", date="2024-02-20", status="done"),
        ],
    )
    assert packet.case_id == "case-ozempic-001"
    assert packet.coverage.primary.plan_type == "commercial"
    assert len(packet.labs) == 1
    assert packet.labs[0].abnormal_flag is True
    assert len(packet.pa_history) == 1


def test_case_packet_json_round_trip() -> None:
    from models.case_packet import CasePacket, Coverage, CoverageInfo, HubClient, RxDetail
    from models.schemas import ClientType

    packet = CasePacket(
        case_id="round-trip-001",
        hub=HubClient(
            client_id="hub-rt",
            name="RT Hub",
            type=ClientType.medtech,
            letterhead_name="RT Hub LLC",
        ),
        patient=round_trip_patient(),
        coverage=CoverageInfo(
            primary=Coverage(
                payer="Test Payer",
                plan_type="commercial",
                plan_id="TEST-001",
                member_id="MBR001",
                group_id="GRP-001",
                bin="000001",
                pcn="TEST",
                effective_date="2024-01-01",
            )
        ),
        rx=RxDetail(
            drug="Test Drug",
            ndc="00000-0000-00",
            dose="1 mg",
            sig="1 mg daily",
            quantity=30.0,
            days_supply=30,
            refills=0,
            written_date="2024-01-01",
            pharmacy="Test Pharmacy",
        ),
    )
    restored = CasePacket.model_validate_json(packet.model_dump_json())
    assert restored.case_id == packet.case_id
    assert restored.coverage.primary.payer == packet.coverage.primary.payer
    assert restored.labs == []
    assert restored.pa_history == []
