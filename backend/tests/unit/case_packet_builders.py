"""Shared builders for the CasePacket construction tests (not a test module)."""
from __future__ import annotations


def ozempic_patient():  # noqa: ANN201
    from models.schemas import PatientContext

    return PatientContext(
        patient_name="Marcus T. Halverson",
        patient_dob="1972-03-14",
        patient_sex="M",
        member_id="CGN00123456",
        group_id="GRP-78001",
        patient_address="4821 Ridgecrest Drive, Columbus, OH 43215",
        prescriber_name="Dr. Priya Ananthakrishnan, MD",
        prescriber_npi="1234567890",
        prescriber_specialty="Endocrinology",
        prescriber_address="300 Commerce Way, Columbus, OH 43214",
        prescriber_phone="(614) 555-0177",
    )


def ozempic_rx():  # noqa: ANN201
    from models.case_packet import RxDetail

    return RxDetail(
        drug="Ozempic (semaglutide)",
        ndc="00169-4149-11",
        dose="0.5 mg/dose",
        sig="0.5 mg SC weekly",
        quantity=4.0,
        days_supply=28,
        refills=5,
        written_date="2024-03-14",
        pharmacy="Cigna Specialty Pharmacy Network",
    )


def round_trip_patient():  # noqa: ANN201
    from models.schemas import PatientContext

    return PatientContext(
        patient_name="Test Patient",
        patient_dob="1990-01-01",
        patient_sex="F",
        member_id="MBR001",
        group_id="GRP-001",
        patient_address="123 Test St",
        prescriber_name="Dr. Test",
        prescriber_npi="1111111111",
        prescriber_specialty="General",
        prescriber_address="456 Medical Blvd",
        prescriber_phone="(555) 000-0000",
    )


def ozempic_primary_coverage():  # noqa: ANN201
    from models.case_packet import Coverage

    return Coverage(
        payer="Cigna Connect 500 PPO",
        plan_type="commercial",
        plan_id="CIGNA-CNF360-2026",
        member_id="CGN00123456",
        group_id="GRP-78001",
        bin="004336",
        pcn="CIGNA",
        effective_date="2024-01-01",
    )
