"""Comprehensive automated tests for CrashCare AI Module 6 (Hospital Matching & Trauma Coordination)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import List

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ai.hospital_requirement import HospitalRequirementEngine
from backend.app.config import Settings, get_settings
from backend.app.main import app
from backend.app.models import (
    AuditLog,
    Evidence,
    HospitalAuditHistory,
    HospitalDestinationDecision,
    HospitalPreAlert,
    Incident,
    PatientAssessment,
)
from backend.app.services.routing_service import route_cache
from simulation.hospital_scenarios import run_all_hospital_scenarios


def _create_hospital(
    client: TestClient,
    name: str,
    lat: float,
    lon: float,
    *,
    specialties: List[str],
    facilities: List[tuple[str, str]],
    icu_avail: str = "VERIFIED_AVAILABLE",
    acceptance: str = "ACCEPTING",
    ed_status: str = "OPEN",
    operating_status: str = "OPERATIONAL",
    last_updated_at: str | None = None,
    verification_state: str = "VERIFIED_AVAILABLE",
) -> dict:
    """Register a hospital via POST /api/v1/hospitals."""
    avail_block = {
        "ed_readiness": "VERIFIED_AVAILABLE" if ed_status == "OPEN" else "UNKNOWN",
        "icu_availability": icu_avail,
        "neuro_icu_availability": icu_avail,
        "cardiac_icu_availability": icu_avail,
        "operating_theatre_readiness": "VERIFIED_AVAILABLE",
        "specialist_availability": "VERIFIED_AVAILABLE",
        "blood_bank_readiness": "VERIFIED_AVAILABLE",
        "incoming_acceptance_status": acceptance,
        "verification_state": verification_state,
        "source": "TEST_REGISTRY",
    }
    if last_updated_at is not None:
        avail_block["last_updated_at"] = last_updated_at

    payload = {
        "name": name,
        "address": f"100 {name} Rd",
        "latitude": lat,
        "longitude": lon,
        "hospital_type": "TRAUMA_CENTRE",
        "ed_status": ed_status,
        "operating_status": operating_status,
        "is_simulation": True,
        "specialties": [
            {
                "specialty_code": s,
                "verification_status": "VERIFIED_AVAILABLE",
                "availability_status": "VERIFIED_AVAILABLE",
                "specialist_available": "VERIFIED_AVAILABLE",
            }
            for s in specialties
        ],
        "facilities": [
            {
                "facility_code": fc,
                "facility_name": fn,
                "verification_status": "VERIFIED_AVAILABLE",
                "availability_status": "VERIFIED_AVAILABLE",
            }
            for fc, fn in facilities
        ],
        "availability": avail_block,
    }
    resp = client.post("/api/v1/hospitals", json=payload)
    assert resp.status_code == 201, resp.text
    return resp.json()


def _create_confirmed_incident(
    db: Session,
    *,
    lat: float = 12.9716,
    lon: float = 77.5946,
    witness_desc: str = "Driver unconscious after high-speed collision.",
    include_assessment: bool = True,
    bleeding: str = "UNKNOWN",
    entrapment: str = "UNKNOWN",
) -> Incident:
    """Create an Incident with CCTV+IoT+Witness evidence and optional responder assessment."""
    t0 = datetime.now(timezone.utc) - timedelta(minutes=2)
    inc = Incident(
        incident_type="vehicle_collision",
        latitude=lat,
        longitude=lon,
        priority="CRITICAL",
        status="VERIFIED_BY_REVIEWER",
        simulation_mode=True,
    )
    db.add(inc)
    db.flush()

    db.add(
        Evidence(
            incident_id=inc.id,
            source_type="CCTV",
            latitude=lat,
            longitude=lon,
            event_timestamp=t0,
            event_category="cctv_potential_accident",
            confidence=0.80,
            raw_payload={"classification": "POTENTIAL_ACCIDENT"},
        )
    )
    db.add(
        Evidence(
            incident_id=inc.id,
            source_type="WITNESS",
            latitude=lat,
            longitude=lon,
            event_timestamp=t0 + timedelta(seconds=15),
            event_category="collision",
            description=witness_desc,
            confidence=0.55,
            raw_payload={},
        )
    )
    if include_assessment:
        db.add(
            PatientAssessment(
                incident_id=inc.id,
                patient_reference="PAT-TEST-1",
                consciousness_status="UNRESPONSIVE",
                breathing_status="LABORED",
                major_visible_bleeding=bleeding,
                entrapment_status=entrapment,
                suspected_injury_areas=["Head"],
                vital_signs={"spo2": 88, "hr": 116},
                assessment_source="RESPONDER_UNIT_1",
            )
        )
    db.commit()
    return inc


# ---------------------------------------------------------------------------
# HOSPITAL REGISTRATION, CAPABILITY, READINESS & VALIDATION TESTS
# ---------------------------------------------------------------------------


def test_hospital_registration_validation_and_unknown_readiness(client: TestClient) -> None:
    """Register hospitals, validate invalid coords, and verify unknown readiness stays UNKNOWN."""
    # Invalid null-island (0,0) and out-of-bounds coordinates rejected
    assert client.post(
        "/api/v1/hospitals",
        json={"name": "Bad Coords", "address": "Nowhere", "latitude": 0.0, "longitude": 0.0},
    ).status_code == 422
    assert client.post(
        "/api/v1/hospitals",
        json={"name": "Bad Lat", "address": "Nowhere", "latitude": 95.0, "longitude": 77.5},
    ).status_code == 422

    # Register hospital without availability -> must stay UNKNOWN (never invented!)
    resp = client.post(
        "/api/v1/hospitals",
        json={
            "name": "SIM-Minimal-Hospital",
            "address": "10 Sim Way",
            "latitude": 12.97,
            "longitude": 77.59,
            "is_simulation": True,
            "specialties": [
                {"specialty_code": "GENERAL_EMERGENCY", "verification_status": "VERIFIED_AVAILABLE", "availability_status": "VERIFIED_AVAILABLE"}
            ],
        },
    )
    assert resp.status_code == 201
    hosp = resp.json()
    assert hosp["availability"]["icu_availability"] == "UNKNOWN"
    assert hosp["availability"]["icu_beds_available"] is None

    readiness = client.get(f"/api/v1/hospitals/{hosp['id']}/readiness").json()
    assert readiness["freshness_state"] == "UNKNOWN"


def test_hospital_requirement_unverified_vs_confirmed_and_multiple_trauma() -> None:
    """Requirement engine must not mandate specialist centers on unverified suspicion alone."""
    req_engine = HospitalRequirementEngine()

    # Unverified witness suspicion only -> clinical_confirmation_required=True, specialist in preferred
    unverified_req = req_engine.derive_requirement(
        incident_id=1,
        urgency_flag="HIGH_PRIORITY_CLINICAL_REVIEW",
        injury_concerns=[{"category": "POSSIBLE_HEAD_INJURY"}],
        missing_information=["Vital signs"],
        clinical_review_status="PENDING_CLINICAL_ASSESSMENT",
        patient_assessments=[],
    )
    assert unverified_req.clinical_confirmation_required is True
    assert unverified_req.require_icu is False
    assert "NEUROSURGERY" in unverified_req.preferred_specialties
    assert "NEUROSURGERY" not in unverified_req.mandatory_specialties

    # Confirmed multiple trauma -> requires EMERGENCY_SURGERY, BLOOD_BANK, INTENSIVE_CARE, icu
    confirmed_req = req_engine.derive_requirement(
        incident_id=2,
        urgency_flag="HIGH_PRIORITY_CLINICAL_REVIEW",
        injury_concerns=[
            {"category": "POSSIBLE_SEVERE_BLEEDING"},
            {"category": "POSSIBLE_MULTIPLE_TRAUMA"},
        ],
        missing_information=[],
        clinical_review_status="CLINICAL_REVIEW_RECORDED",
        patient_assessments=[
            type(
                "A",
                (),
                {
                    "consciousness_status": "CONFUSED",
                    "breathing_status": "LABORED",
                    "major_visible_bleeding": "SEVERE",
                    "reported_symptoms": [],
                    "suspected_injury_areas": [],
                    "notes": "",
                    "vital_signs": {"sbp": 84},
                },
            )()
        ],
    )
    assert confirmed_req.require_icu is True
    assert "EMERGENCY_SURGERY" in confirmed_req.mandatory_specialties
    assert "BLOOD_BANK" in confirmed_req.mandatory_specialties
    assert "blood_bank" in confirmed_req.mandatory_facilities
    assert "icu" in confirmed_req.mandatory_facilities


# ---------------------------------------------------------------------------
# HOSPITAL MATCHING, STALE/UNKNOWN READINESS & ROUTING FAILURE TESTS
# ---------------------------------------------------------------------------


def test_nearest_unsuitable_excluded_farther_suitable_wins_and_unknown_icu_excluded(
    client: TestClient,
    db_session: Session,
) -> None:
    """Nearest General Hospital & unknown-ICU hospital must be excluded; farther verified Neuro hospital wins."""
    test_settings = Settings(osrm_enabled=False, admin_access_token="hosp-secret")
    app.dependency_overrides[get_settings] = lambda: test_settings
    try:
        inc = _create_confirmed_incident(db_session)

        # 1. Nearest General Hospital (lacks NEUROSURGERY, ct_imaging, ICU)
        _create_hospital(
            client,
            "SIM-NEAR-GENERAL",
            12.9720,
            77.5950,
            specialties=["GENERAL_EMERGENCY", "TRAUMA_CARE"],
            facilities=[("xray", "X-Ray")],
            icu_avail="VERIFIED_UNAVAILABLE",
        )
        # 2. Close Neuro Hospital with UNKNOWN ICU availability (must NOT be assumed available!)
        _create_hospital(
            client,
            "SIM-UNKNOWN-ICU-NEURO",
            12.9750,
            77.5980,
            specialties=["GENERAL_EMERGENCY", "TRAUMA_CARE", "NEUROSURGERY"],
            facilities=[("ct_imaging", "CT"), ("neuro_icu", "Neuro ICU")],
            icu_avail="UNKNOWN",
            verification_state="UNKNOWN",
        )
        # 3. Farther Neuro Trauma Centre with VERIFIED_AVAILABLE ICU/CT/Neurosurgery -> MUST WIN!
        _create_hospital(
            client,
            "SIM-FAR-VERIFIED-NEURO",
            12.9950,
            77.6150,
            specialties=["GENERAL_EMERGENCY", "TRAUMA_CARE", "NEUROSURGERY"],
            facilities=[("ct_imaging", "CT"), ("neuro_icu", "Neuro ICU"), ("icu", "ICU")],
            icu_avail="VERIFIED_AVAILABLE",
        )

        rec = client.post(f"/api/v1/hospital-matching/incidents/{inc.id}/recommend").json()
        assert rec["status"] == "DESTINATION_PENDING_APPROVAL"
        assert rec["recommended_hospital"]["name"] == "SIM-FAR-VERIFIED-NEURO"
        excl_names = {e["name"] for e in rec["excluded_hospitals"]}
        assert excl_names == {"SIM-NEAR-GENERAL", "SIM-UNKNOWN-ICU-NEURO"}
    finally:
        app.dependency_overrides.pop(get_settings, None)


def test_no_suitable_hospital_and_stale_availability_and_routing_fallback(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify NO_SUITABLE_HOSPITAL, STALE_INFORMATION confidence penalty, and OSRM failure fallback."""
    route_cache.clear()
    monkeypatch.setattr(httpx, "get", lambda *a, **kw: (_ for _ in ()).throw(httpx.ConnectError("offline")))
    test_settings = Settings(osrm_enabled=True, hospital_availability_stale_seconds=900)
    app.dependency_overrides[get_settings] = lambda: test_settings
    try:
        inc = _create_confirmed_incident(db_session)

        # Only a General Hospital with 2-hour-old STALE availability exists
        stale_ts = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
        _create_hospital(
            client,
            "SIM-STALE-GENERAL",
            12.9750,
            77.5980,
            specialties=["GENERAL_EMERGENCY", "TRAUMA_CARE"],
            facilities=[("xray", "X-Ray")],
            icu_avail="VERIFIED_AVAILABLE",
            last_updated_at=stale_ts,
        )

        # With confirmed head injury requiring NEUROSURGERY -> NO_SUITABLE_HOSPITAL
        no_match = client.post(f"/api/v1/hospital-matching/incidents/{inc.id}/recommend").json()
        assert no_match["status"] == "NO_SUITABLE_HOSPITAL"
        assert no_match["recommended_hospital"] is None

        # With GENERAL_EMERGENCY override (non-ICU) -> SIM-STALE-GENERAL eligible, flagged STALE_INFORMATION + FALLBACK_ESTIMATE
        stale_match = client.post(
            f"/api/v1/hospital-matching/incidents/{inc.id}/recommend",
            json={"override_specialties": ["GENERAL_EMERGENCY"], "override_facilities": [], "require_icu": False},
        ).json()
        cand = stale_match["recommended_hospital"]
        assert cand["name"] == "SIM-STALE-GENERAL"
        assert cand["freshness_state"] == "STALE_INFORMATION"
        assert cand["availability_status"]["ed_readiness"] == "STALE_INFORMATION"
        assert cand["travel_time_source"] == "FALLBACK_ESTIMATE"
        assert cand["is_live_traffic"] is False
        assert cand["availability_confidence"] < 0.5
    finally:
        app.dependency_overrides.pop(get_settings, None)


# ---------------------------------------------------------------------------
# PRE-ALERT, ACCEPTANCE, REJECTION, DESTINATION CHANGE, AUTH & AUDIT TESTS
# ---------------------------------------------------------------------------


def test_pre_alert_acknowledge_reject_reroute_accept_arrival_and_security(
    client: TestClient,
    db_session: Session,
) -> None:
    """Verify auth enforcement, duplicate pre-alert prevention, rejection rerouting, arrival guard, and audits."""
    test_settings = Settings(osrm_enabled=False, admin_access_token="hosp-secret")
    app.dependency_overrides[get_settings] = lambda: test_settings
    try:
        inc = _create_confirmed_incident(db_session)
        h1 = _create_hospital(
            client,
            "SIM-NEURO-1",
            12.9800,
            77.6000,
            specialties=["GENERAL_EMERGENCY", "TRAUMA_CARE", "NEUROSURGERY"],
            facilities=[("ct_imaging", "CT"), ("neuro_icu", "Neuro ICU"), ("icu", "ICU")],
        )
        h2 = _create_hospital(
            client,
            "SIM-NEURO-2",
            12.9900,
            77.6100,
            specialties=["GENERAL_EMERGENCY", "TRAUMA_CARE", "NEUROSURGERY"],
            facilities=[("ct_imaging", "CT"), ("neuro_icu", "Neuro ICU"), ("icu", "ICU")],
        )

        rec = client.post(f"/api/v1/hospital-matching/incidents/{inc.id}/recommend").json()
        assert rec["recommended_hospital"]["hospital_id"] == h1["id"]

        # Unauthorized privileged calls must return 401
        assert client.post(
            f"/api/v1/hospital-matching/incidents/{inc.id}/select",
            json={"hospital_id": h1["id"]},
        ).status_code == 401
        assert client.post(
            f"/api/v1/hospitals/{h1['id']}/capabilities",
            json={"specialties": []},
        ).status_code == 401
        assert client.post(
            f"/api/v1/hospitals/{h1['id']}/availability",
            json={"incoming_acceptance_status": "ACCEPTING"},
        ).status_code == 401

        headers = {"X-Admin-Token": "hosp-secret"}

        # Dispatcher selects h1 -> creates NOT_SENT alert
        sel_1 = client.post(
            f"/api/v1/hospital-matching/incidents/{inc.id}/select",
            headers=headers,
            json={"hospital_id": h1["id"], "reason": "Primary neuro trauma match"},
        )
        assert sel_1.status_code == 201
        alert_1_id = sel_1.json()["id"]
        assert sel_1.json()["status"] == "NOT_SENT"

        # Duplicate pre-alert selection for same hospital must fail with 409
        dup_sel = client.post(
            f"/api/v1/hospital-matching/incidents/{inc.id}/select",
            headers=headers,
            json={"hospital_id": h1["id"]},
        )
        assert dup_sel.status_code == 409

        # Cannot confirm arrival while alert is NOT_SENT / PENDING
        assert client.post(
            f"/api/v1/hospital-matching/incidents/{inc.id}/arrival",
            headers=headers,
        ).status_code == 409

        # Send pre-alert -> PENDING (duplicate send blocked with 409)
        sent_1 = client.post(f"/api/v1/hospital-alerts/{alert_1_id}/send", headers=headers)
        assert sent_1.status_code == 200
        assert sent_1.json()["status"] == "PENDING"
        assert client.post(f"/api/v1/hospital-alerts/{alert_1_id}/send", headers=headers).status_code == 409

        # Hospital acknowledges, then REJECTS
        ack_1 = client.post(
            f"/api/v1/hospital-alerts/{alert_1_id}/respond",
            headers=headers,
            json={"response_status": "ACKNOWLEDGED"},
        )
        assert ack_1.status_code == 200
        assert ack_1.json()["status"] == "ACKNOWLEDGED"

        rej_1 = client.post(
            f"/api/v1/hospital-alerts/{alert_1_id}/respond",
            headers=headers,
            json={"response_status": "REJECTED", "reason": "Neuro ICU full"},
        )
        assert rej_1.status_code == 200
        assert rej_1.json()["status"] == "REJECTED"

        # Alternatives reconsidered -> h2 is now recommended, h1 is excluded!
        rec_after_rej = client.get(f"/api/v1/hospital-matching/incidents/{inc.id}/recommendation").json()
        assert rec_after_rej["recommended_hospital"]["hospital_id"] == h2["id"]
        assert any(e["hospital_id"] == h1["id"] for e in rec_after_rej["excluded_hospitals"])

        # Change destination to h2, send, accept, and confirm arrival
        chg = client.post(
            f"/api/v1/hospital-matching/incidents/{inc.id}/change-destination",
            headers=headers,
            json={"new_hospital_id": h2["id"], "reason": "Redirected after SIM-NEURO-1 rejection"},
        )
        assert chg.status_code == 201
        alert_2_id = chg.json()["id"]

        assert client.post(f"/api/v1/hospital-alerts/{alert_2_id}/send", headers=headers).status_code == 200
        acc_2 = client.post(
            f"/api/v1/hospital-alerts/{alert_2_id}/respond",
            headers=headers,
            json={"response_status": "ACCEPTED"},
        )
        assert acc_2.status_code == 200
        assert acc_2.json()["status"] == "ACCEPTED"

        arr = client.post(
            f"/api/v1/hospital-matching/incidents/{inc.id}/arrival",
            headers=headers,
            json={"notes": "Patient handed over to ED trauma team"},
        )
        assert arr.status_code == 200
        assert arr.json()["status"] == "ARRIVAL_CONFIRMED"

        handover = client.get(f"/api/v1/hospital-matching/incidents/{inc.id}/handover").json()
        assert handover["hospital_coordination"]["selected_hospital_name"] == "SIM-NEURO-2"
        assert handover["hospital_coordination"]["coordination_status"] == "ARRIVAL_CONFIRMED"

        assert db_session.scalar(select(func.count(HospitalDestinationDecision.id))) >= 3
        assert db_session.scalar(select(func.count(HospitalAuditHistory.id))) >= 6
        assert db_session.scalar(select(func.count(AuditLog.id))) >= 5
    finally:
        app.dependency_overrides.pop(get_settings, None)


# ---------------------------------------------------------------------------
# SIMULATION SCENARIOS A-H VERIFICATION
# ---------------------------------------------------------------------------


def test_hospital_simulation_scenarios_a_through_h() -> None:
    """All eight Module 6 hospital simulation scenarios A-H must execute cleanly."""
    out = run_all_hospital_scenarios()
    assert out["seeded_hospitals_count"] == 6
    sc = out["scenarios"]

    assert sc["scenario_a_head_injury"]["recommended_hospital"] == "SIM-HOSP-02 Neuro Trauma Centre"
    assert sc["scenario_b_cardiac"]["recommended_hospital"] == "SIM-HOSP-03 Cardiac Specialty Hospital"
    assert sc["scenario_c_multiple_trauma"]["recommended_hospital"] == "SIM-HOSP-04 Multispecialty Trauma Hospital"
    assert sc["scenario_d_nearest_unsuitable"]["nearest_excluded"] == "SIM-HOSP-01 General Emergency Hospital"
    assert sc["scenario_d_nearest_unsuitable"]["selected_farther"] == "SIM-HOSP-02 Neuro Trauma Centre"
    assert sc["scenario_e_unknown_availability"]["availability_status"]["icu_availability"] == "UNKNOWN"
    assert sc["scenario_f_no_suitable_hospital"]["status"] == "NO_SUITABLE_HOSPITAL"
    assert sc["scenario_g_rejection_and_reroute"]["reconsidered_hospital"] == "SIM-HOSP-04 Multispecialty Trauma Hospital"
    assert sc["scenario_g_rejection_and_reroute"]["arrival_status"] == "ARRIVAL_CONFIRMED"
    assert sc["scenario_h_stale_information"]["freshness_state"] == "STALE_INFORMATION"
    assert sc["scenario_h_stale_information"]["availability_confidence"] < 0.5
