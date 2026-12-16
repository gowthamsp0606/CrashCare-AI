"""Comprehensive tests for CrashCare AI Module 4 (Fusion, Injury Intelligence, Recommendations, Handover)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ai.fusion_engine import (
    EvidenceFusionEngine,
    FieldState,
    MatchClassification,
)
from ai.injury_intelligence import (
    MEDICAL_SAFETY_DISCLAIMER,
    InjuryConcernCategory,
    InjuryIntelligenceEngine,
    PreliminaryUrgencyFlag,
)
from backend.app.config import Settings, get_settings
from backend.app.main import app
from backend.app.models import (
    AuditLog,
    Evidence,
    FusionDecision,
    FusionGroup,
    FusionProposal,
    Incident,
)
from simulation.seed_data import run_all_demo_scenarios


def _add_ev(db: Session, **kwargs) -> Evidence:
    """Helper to persist an Evidence record for fusion tests."""
    ev = Evidence(**kwargs)
    db.add(ev)
    db.flush()
    return ev


# ---------------------------------------------------------------------------
# EVIDENCE QUALITY & NORMALIZATION TESTS
# ---------------------------------------------------------------------------


def test_evidence_normalization_quality_states_and_raw_preservation() -> None:
    """Normalization must detect missing/invalid GPS, missing/skewed timestamps, malfunctions, and preserve raw_payload."""
    engine = EvidenceFusionEngine()
    now = datetime.now(timezone.utc)

    # Missing GPS & missing timestamp
    missing_rec = {
        "evidence_id": "EV-MISS-1",
        "source_type": "WITNESS",
        "event_category": "collision",
        "description": "Saw a crash",
        "event_timestamp": None,
        "received_timestamp": now,
        "latitude": None,
        "longitude": None,
        "confidence": 0.4,
        "raw_payload": {"original": "keep_me_intact"},
    }
    norm_miss = engine.normalize_record(missing_rec)
    assert norm_miss.latitude.state == FieldState.UNKNOWN
    assert norm_miss.event_timestamp.state == FieldState.UNKNOWN
    assert "gps_coordinates" in norm_miss.missing_fields
    assert "event_timestamp" in norm_miss.missing_fields
    assert norm_miss.raw_payload == {"original": "keep_me_intact"}

    # Invalid GPS (> 90) & future skewed timestamp
    invalid_rec = {
        "evidence_id": "EV-BAD-1",
        "source_type": "IOT",
        "event_category": "possible_collision_impact",
        "event_timestamp": now + timedelta(hours=1),
        "received_timestamp": now,
        "latitude": 120.0,
        "longitude": 77.5,
        "confidence": 0.7,
        "raw_payload": {"impact_magnitude": 6.0, "battery_level": 5.0, "signal_strength": -120.0},
    }
    norm_bad = engine.normalize_record(invalid_rec)
    assert norm_bad.latitude.state == FieldState.CONFLICTING
    assert norm_bad.event_timestamp.state == FieldState.CONFLICTING
    assert any("Invalid GPS" in issue for issue in norm_bad.quality_issues)
    assert any("Low IoT battery" in issue for issue in norm_bad.quality_issues)

    # Sensor malfunction & duplicate status
    dup_rec = {
        "evidence_id": "EV-DUP-1",
        "source_type": "IOT",
        "event_category": "sensor_malfunction",
        "event_timestamp": now,
        "received_timestamp": now,
        "latitude": 12.97,
        "longitude": 77.59,
        "confidence": 0.1,
        "processing_status": "DUPLICATE",
        "raw_payload": {"impact_magnitude": 0.0, "battery_level": 3.0, "signal_strength": -125.0},
    }
    norm_dup = engine.normalize_record(dup_rec)
    assert norm_dup.quality_score == 0.05
    assert any("DUPLICATE" in issue for issue in norm_dup.quality_issues)


# ---------------------------------------------------------------------------
# FUSION CORRELATION & EDGE CASE TESTS
# ---------------------------------------------------------------------------


def test_fusion_pairwise_combinations_and_three_source_match() -> None:
    """CCTV+IoT, CCTV+Witness, IoT+Witness, and 3-source matching should correlate with explanations."""
    engine = EvidenceFusionEngine()
    t0 = datetime.now(timezone.utc) - timedelta(minutes=2)

    cctv = {
        "evidence_id": "CCTV-1",
        "source_type": "CCTV",
        "device_id": "CAM-01",
        "event_category": "cctv_potential_accident",
        "description": "Two cars collided at junction",
        "event_timestamp": t0,
        "received_timestamp": t0,
        "latitude": 12.9716,
        "longitude": 77.5946,
        "location_accuracy": 10.0,
        "confidence": 0.80,
        "raw_payload": {"classification": "POTENTIAL_ACCIDENT", "tracked_objects": [{"track_id": 1, "class_name": "car"}]},
    }
    iot = {
        "evidence_id": "IOT-1",
        "source_type": "IOT",
        "device_id": "IOT-01",
        "event_category": "possible_collision_impact",
        "description": "High impact event",
        "event_timestamp": t0 + timedelta(seconds=4),
        "received_timestamp": t0 + timedelta(seconds=5),
        "latitude": 12.97165,
        "longitude": 77.59465,
        "location_accuracy": 5.0,
        "confidence": 0.78,
        "raw_payload": {"impact_magnitude": 6.5, "battery_level": 90.0, "signal_strength": -65.0},
    }
    witness = {
        "evidence_id": "WIT-1",
        "source_type": "WITNESS",
        "event_category": "vehicle_collision",
        "description": "Severe car collision, driver unconscious",
        "event_timestamp": t0 + timedelta(seconds=40),
        "received_timestamp": t0 + timedelta(seconds=50),
        "latitude": 12.9717,
        "longitude": 77.5947,
        "location_accuracy": 15.0,
        "confidence": 0.55,
        "media_path": "uploads/witness/photo.png",
        "raw_payload": {"has_photo": True},
    }

    _, pairs, groups = engine.correlate([cctv, iot, witness])
    assert len(pairs) == 3
    for pair in pairs:
        assert pair.classification in {
            MatchClassification.STRONG_MATCH_CANDIDATE,
            MatchClassification.MANUAL_REVIEW,
        }
        assert len(pair.explanation.increasing_factors) >= 3
        assert pair.explanation.summary

    assert len(groups) == 1
    assert set(groups[0].contributing_evidence_ids) == {"CCTV-1", "IOT-1", "WIT-1"}
    assert groups[0].classification == MatchClassification.STRONG_MATCH_CANDIDATE


def test_fusion_negative_cases_stay_separate() -> None:
    """Nearby unrelated, large time gaps, missing locations, and conflicting records must stay KEEP_SEPARATE."""
    engine = EvidenceFusionEngine()
    t0 = datetime.now(timezone.utc) - timedelta(hours=2)

    # 1. Nearby (~40m) but incompatible descriptions & large time diff (45 min)
    ev_a = {
        "evidence_id": "NEAR-1",
        "source_type": "WITNESS",
        "event_category": "motorcycle_fall",
        "description": "Minor motorcycle skid, rider conscious",
        "event_timestamp": t0,
        "received_timestamp": t0,
        "latitude": 12.9716,
        "longitude": 77.5946,
        "confidence": 0.5,
        "raw_payload": {},
    }
    ev_b = {
        "evidence_id": "NEAR-2",
        "source_type": "CCTV",
        "event_category": "cctv_potential_accident",
        "description": "Severe bus rollover crash",
        "event_timestamp": t0 + timedelta(minutes=45),
        "received_timestamp": t0 + timedelta(minutes=45),
        "latitude": 12.9719,
        "longitude": 77.5948,
        "confidence": 0.8,
        "raw_payload": {"tracked_objects": [{"track_id": 1, "class_name": "bus"}]},
    }
    pair_nearby = engine.score_pair(engine.normalize_record(ev_a), engine.normalize_record(ev_b))
    assert pair_nearby.classification == MatchClassification.KEEP_SEPARATE
    assert len(pair_nearby.explanation.conflicting_observations) >= 1
    assert len(pair_nearby.explanation.reducing_factors) >= 2

    # 2. Missing location must NEVER produce a geographic match signal
    ev_no_gps = {
        "evidence_id": "NOGPS-1",
        "source_type": "WITNESS",
        "event_category": "collision",
        "description": "Crash near flyover",
        "event_timestamp": t0,
        "received_timestamp": t0,
        "latitude": None,
        "longitude": None,
        "confidence": 0.45,
        "raw_payload": {},
    }
    pair_no_gps = engine.score_pair(engine.normalize_record(ev_b), engine.normalize_record(ev_no_gps))
    assert pair_no_gps.geographic_score == 0.0
    assert "gps_coordinates" in pair_no_gps.explanation.missing_fields
    assert pair_no_gps.classification == MatchClassification.KEEP_SEPARATE

    # 3. Duplicate evidence excluded from eligible correlation
    ev_dup = dict(ev_b, evidence_id="DUP-SKIP", processing_status="DUPLICATE")
    _, pairs_with_dup, _ = engine.correlate([ev_b, ev_dup])
    assert pairs_with_dup == []


# ---------------------------------------------------------------------------
# INJURY INTELLIGENCE & MEDICAL SAFETY TESTS
# ---------------------------------------------------------------------------


def test_injury_intelligence_rules_conflicts_and_no_false_diagnosis() -> None:
    """Injury intelligence must map reported observations safely, flag conflicts, and never invent diagnoses or vitals."""
    fusion = EvidenceFusionEngine()
    injury = InjuryIntelligenceEngine()
    t0 = datetime.now(timezone.utc) - timedelta(minutes=1)

    # 1. Witness reports unconsciousness -> POSSIBLE_HEAD_INJURY + HIGH_PRIORITY_CLINICAL_REVIEW
    w_unconscious = fusion.normalize_record(
        {
            "evidence_id": "W-UNC",
            "source_type": "WITNESS",
            "event_category": "collision",
            "description": "Driver is unconscious inside vehicle.",
            "event_timestamp": t0,
            "received_timestamp": t0,
            "confidence": 0.55,
            "raw_payload": {},
        }
    )
    out_unc = injury.assess([w_unconscious])
    assert out_unc.urgency_flag == PreliminaryUrgencyFlag.HIGH_PRIORITY_CLINICAL_REVIEW
    assert any(c.category == InjuryConcernCategory.POSSIBLE_HEAD_INJURY for c in out_unc.concerns)
    assert out_unc.patient_assessment.vital_signs is None
    assert "Vital signs (not supplied by authorized responders)" in out_unc.missing_information
    assert "NOT A MEDICAL DIAGNOSIS" in out_unc.medical_safety_disclaimer

    # 2. Witness reports bleeding + entrapment -> POSSIBLE_SEVERE_BLEEDING & POSSIBLE_MULTIPLE_TRAUMA
    w_multi = fusion.normalize_record(
        {
            "evidence_id": "W-MUL",
            "source_type": "WITNESS",
            "event_category": "collision",
            "description": "Passenger is trapped in wreck with severe bleeding from leg and chest pain.",
            "event_timestamp": t0,
            "received_timestamp": t0,
            "confidence": 0.55,
            "raw_payload": {},
        }
    )
    out_multi = injury.assess([w_multi])
    cats = {c.category for c in out_multi.concerns}
    assert InjuryConcernCategory.POSSIBLE_SEVERE_BLEEDING in cats
    assert InjuryConcernCategory.POSSIBLE_MULTIPLE_TRAUMA in cats
    assert InjuryConcernCategory.POSSIBLE_CHEST_INJURY in cats

    # 3. Severe IoT impact + CCTV ONLY (no patient observations) -> MUST NOT diagnose brain injury!
    cctv_only = fusion.normalize_record(
        {
            "evidence_id": "C-ONLY",
            "source_type": "CCTV",
            "event_category": "cctv_potential_accident",
            "description": "High-speed collision on CCTV.",
            "event_timestamp": t0,
            "received_timestamp": t0,
            "confidence": 0.80,
            "raw_payload": {"classification": "POTENTIAL_ACCIDENT"},
        }
    )
    iot_only = fusion.normalize_record(
        {
            "evidence_id": "I-ONLY",
            "source_type": "IOT",
            "event_category": "possible_collision_impact",
            "description": "Severe impact 9.2g.",
            "event_timestamp": t0,
            "received_timestamp": t0,
            "confidence": 0.85,
            "raw_payload": {"impact_magnitude": 9.2},
        }
    )
    out_no_patient = injury.assess([cctv_only, iot_only])
    no_patient_cats = {c.category for c in out_no_patient.concerns}
    assert InjuryConcernCategory.POSSIBLE_HEAD_INJURY not in no_patient_cats
    assert InjuryConcernCategory.NO_INJURY_INFORMATION in no_patient_cats
    assert out_no_patient.patient_assessment.vital_signs is None

    # 4. Conflicting witness observations preserved and flagged
    w_stable = fusion.normalize_record(
        {
            "evidence_id": "W-OK",
            "source_type": "WITNESS",
            "event_category": "collision",
            "description": "Driver is conscious and talking outside car.",
            "event_timestamp": t0 + timedelta(seconds=10),
            "received_timestamp": t0 + timedelta(seconds=15),
            "confidence": 0.5,
            "raw_payload": {},
        }
    )
    out_conflict = injury.assess([w_unconscious, w_stable])
    assert len(out_conflict.conflicting_observations) >= 1
    assert any(c.verification_state == "CONFLICTING" for c in out_conflict.concerns)


# ---------------------------------------------------------------------------
# API ENDPOINTS, HUMAN REVIEW, UNMERGE, SECURITY & REPLAY TESTS
# ---------------------------------------------------------------------------


def test_intelligence_api_end_to_end_approve_assess_recommend_handover_unmerge(
    client: TestClient,
    db_session: Session,
) -> None:
    """Full lifecycle: run fusion -> replay -> approve -> assess -> recommendations -> handover -> unmerge."""
    test_settings = Settings(admin_access_token="intel-admin-secret")
    app.dependency_overrides[get_settings] = lambda: test_settings
    try:
        t0 = datetime.now(timezone.utc) - timedelta(minutes=3)
        ev_cctv = _add_ev(
            db_session,
            source_type="CCTV",
            device_id="CAM-10",
            latitude=12.9716,
            longitude=77.5946,
            location_accuracy=10.0,
            event_timestamp=t0,
            event_category="cctv_potential_accident",
            description="Two vehicles collided on CCTV.",
            confidence=0.80,
            raw_payload={"classification": "POTENTIAL_ACCIDENT", "tracked_objects": [{"track_id": 1, "class_name": "car"}]},
        )
        ev_iot = _add_ev(
            db_session,
            source_type="IOT",
            device_id="IOT-10",
            latitude=12.97165,
            longitude=77.59465,
            location_accuracy=5.0,
            event_timestamp=t0 + timedelta(seconds=3),
            event_category="possible_collision_impact",
            description="High impact telemetry (6.9g).",
            confidence=0.78,
            raw_payload={"impact_magnitude": 6.9, "battery_level": 85.0, "signal_strength": -62.0},
        )
        ev_witness = _add_ev(
            db_session,
            source_type="WITNESS",
            latitude=12.9717,
            longitude=77.5947,
            location_accuracy=15.0,
            event_timestamp=t0 + timedelta(seconds=30),
            event_category="collision",
            description="Driver is unconscious and bleeding.",
            confidence=0.55,
            contact_info={"name": "Private Witness", "phone": "+91-9876543210"},
            raw_payload={"has_photo": False},
        )
        db_session.commit()

        # Run fusion
        run_resp = client.post("/api/v1/intelligence/fusion/run")
        assert run_resp.status_code == 200
        run_data = run_resp.json()
        assert run_data["eligible_evidence_count"] == 3
        assert run_data["proposals_count"] == 3
        assert run_data["groups_count"] == 1
        assert run_data["groups"][0]["classification"] == "STRONG_MATCH_CANDIDATE"

        # Proposals & Fusion Replay must never leak witness private contact_info
        replay_resp = client.get("/api/v1/intelligence/fusion/replay")
        assert replay_resp.status_code == 200
        assert "+91-9876543210" not in replay_resp.text
        assert "Private Witness" not in replay_resp.text

        proposal_id = run_data["proposals"][0]["proposal_id"]
        prop_detail = client.get(f"/api/v1/intelligence/fusion/proposals/{proposal_id}")
        assert prop_detail.status_code == 200
        assert "increasing_factors" in prop_detail.json()["matching_explanation"]

        # Unauthorized approval must be rejected
        unauth_approve = client.post(f"/api/v1/intelligence/fusion/proposals/{proposal_id}/approve")
        assert unauth_approve.status_code == 401

        # Authorized approval merges evidence into Incident & creates intelligence/recommendation/handover
        auth_headers = {"X-Admin-Token": "intel-admin-secret"}
        approve_resp = client.post(
            f"/api/v1/intelligence/fusion/proposals/{proposal_id}/approve",
            headers=auth_headers,
            json={"reason": "Verified 3-source correlation"},
        )
        assert approve_resp.status_code == 200
        approve_data = approve_resp.json()
        incident_id = approve_data["incident_id"]
        assert incident_id is not None
        assert set(approve_data["affected_evidence_ids"]) == {
            ev_cctv.evidence_id,
            ev_iot.evidence_id,
            ev_witness.evidence_id,
        }

        # Check structured incident intelligence
        intel_resp = client.get(f"/api/v1/intelligence/incidents/{incident_id}")
        assert intel_resp.status_code == 200
        intel_data = intel_resp.json()
        assert intel_data["urgency_flag"] == "HIGH_PRIORITY_CLINICAL_REVIEW"
        assert "+91-9876543210" not in intel_resp.text
        concern_cats = {c["category"] for c in intel_data["injury_concerns"]}
        assert "POSSIBLE_HEAD_INJURY" in concern_cats
        assert "POSSIBLE_SEVERE_BLEEDING" in concern_cats

        # Check recommendations
        rec_resp = client.get(f"/api/v1/intelligence/incidents/{incident_id}/recommendations")
        assert rec_resp.status_code == 200
        rec_data = rec_resp.json()
        assert len(rec_data["recommended_actions"]) >= 3
        assert all("rationale" in a and "supporting_observations" in a for a in rec_data["recommended_actions"])

        # Check structured handover
        handover_resp = client.get(f"/api/v1/intelligence/incidents/{incident_id}/handover")
        assert handover_resp.status_code == 200
        ho_payload = handover_resp.json()["payload"]
        assert ho_payload["clinical_assessment_status"] == "PENDING_CLINICAL_ASSESSMENT"
        assert "unverified_reports" in ho_payload
        assert "confirmed_observations" in ho_payload
        assert "+91-9876543210" not in handover_resp.text

        # Unauthorized clinical assessment fails
        unauth_assess = client.post(
            f"/api/v1/intelligence/incidents/{incident_id}/assess",
            json={"consciousness_status": "ALERT"},
        )
        assert unauth_assess.status_code == 401

        # Authorized clinical assessment updates intelligence & handover
        assess_resp = client.post(
            f"/api/v1/intelligence/incidents/{incident_id}/assess",
            headers=auth_headers,
            json={
                "patient_reference": "PAT-001",
                "consciousness_status": "UNRESPONSIVE",
                "breathing_status": "LABORED",
                "vital_signs": {"spo2": 91, "hr": 112},
                "assessment_source": "PARAMEDIC_UNIT_4",
            },
        )
        assert assess_resp.status_code == 201
        updated_intel = client.get(f"/api/v1/intelligence/incidents/{incident_id}").json()
        assert updated_intel["clinical_review_status"] == "CLINICAL_REVIEW_RECORDED"
        assert updated_intel["patient_assessments"][0]["vital_signs"]["spo2"] == 91

        # Authorized unmerge detaches witness evidence cleanly
        unmerge_resp = client.post(
            f"/api/v1/intelligence/fusion/incidents/{incident_id}/unmerge",
            headers=auth_headers,
            json={"evidence_ids": [ev_witness.evidence_id], "reason": "Reassign witness report"},
        )
        assert unmerge_resp.status_code == 200
        db_session.refresh(ev_witness)
        assert ev_witness.incident_id is None
        assert ev_witness.processing_status == "UNVERIFIED"

        # Audit logs & decisions recorded
        decisions = db_session.scalars(select(FusionDecision)).all()
        assert {d.decision for d in decisions} >= {"APPROVED", "UNMERGED"}
        assert db_session.scalar(select(func.count(AuditLog.id))) >= 4
    finally:
        app.dependency_overrides.pop(get_settings, None)


def test_fusion_rejection_keeps_incidents_separate_and_logs_audit(
    client: TestClient,
    db_session: Session,
) -> None:
    """Authorized rejection must keep evidence unlinked and record FusionDecision + AuditLog."""
    test_settings = Settings(admin_access_token="reject-secret")
    app.dependency_overrides[get_settings] = lambda: test_settings
    try:
        t0 = datetime.now(timezone.utc) - timedelta(minutes=2)
        _add_ev(
            db_session,
            source_type="CCTV",
            latitude=12.9716,
            longitude=77.5946,
            event_timestamp=t0,
            event_category="cctv_potential_accident",
            confidence=0.75,
            raw_payload={},
        )
        _add_ev(
            db_session,
            source_type="IOT",
            latitude=12.9717,
            longitude=77.5947,
            event_timestamp=t0 + timedelta(seconds=5),
            event_category="possible_collision_impact",
            confidence=0.75,
            raw_payload={"impact_magnitude": 6.0},
        )
        db_session.commit()

        run_resp = client.post("/api/v1/intelligence/fusion/run")
        proposal_id = run_resp.json()["proposals"][0]["proposal_id"]

        # Unauthorized reject fails
        assert client.post(f"/api/v1/intelligence/fusion/proposals/{proposal_id}/reject").status_code == 401

        reject_resp = client.post(
            f"/api/v1/intelligence/fusion/proposals/{proposal_id}/reject",
            headers={"X-Admin-Token": "reject-secret"},
            json={"reason": "Confirmed separate lanes by operator"},
        )
        assert reject_resp.status_code == 200
        assert reject_resp.json()["status"] == "REJECTED"
        assert db_session.scalar(select(func.count(Incident.id))) == 0

        prop_after = client.get(f"/api/v1/intelligence/fusion/proposals/{proposal_id}").json()
        assert prop_after["approval_status"] == "REJECTED"
        assert prop_after["human_reviewer_decision"]["decision"] == "REJECTED"
    finally:
        app.dependency_overrides.pop(get_settings, None)


# ---------------------------------------------------------------------------
# SEEDED DEMO SCENARIOS A-D VERIFICATION
# ---------------------------------------------------------------------------


def test_seeded_demo_scenarios_a_through_d() -> None:
    """All four seeded simulation scenarios must execute cleanly and uphold safety rules."""
    output = run_all_demo_scenarios()
    scenarios = output["scenarios"]

    # Scenario A: Head injury concern
    sc_a = scenarios["scenario_a"]
    assert sc_a["fusion_group_classification"] == "STRONG_MATCH_CANDIDATE"
    assert sc_a["urgency_flag"] == "HIGH_PRIORITY_CLINICAL_REVIEW"
    assert any(c["category"] == "POSSIBLE_HEAD_INJURY" for c in sc_a["injury_concerns"])
    assert sc_a["handover"]["evidence_source_summary"]["contains_simulation_data"] is True

    # Scenario B: Multiple trauma concerns + missing clinical info
    sc_b = scenarios["scenario_b"]
    assert "POSSIBLE_SEVERE_BLEEDING" in sc_b["injury_concern_categories"]
    assert "POSSIBLE_MULTIPLE_TRAUMA" in sc_b["injury_concern_categories"]
    assert len(sc_b["missing_information"]) >= 3

    # Scenario C: False match prevention (nearby events kept separate)
    sc_c = scenarios["scenario_c"]
    assert sc_c["proposal_classification"] == "KEEP_SEPARATE"
    assert sc_c["groups_count"] == 2

    # Scenario D: Insufficient information (CCTV-only, no invented patient injuries)
    sc_d = scenarios["scenario_d"]
    assert sc_d["urgency_flag"] == "INSUFFICIENT_INFORMATION"
    assert all(
        c["category"] in {"NO_INJURY_INFORMATION", "UNKNOWN_INJURY"}
        for c in sc_d["injury_concerns"]
    )
