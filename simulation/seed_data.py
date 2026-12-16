"""Repeatable seeded demonstration scenarios for CrashCare AI Module 4.

NOTE:
All scenarios generated here are explicitly labeled SIMULATION. They must
never be presented as real patients or validated clinical outcomes.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.database import Base
from backend.app.models import Evidence
from backend.app.services.intelligence_service import (
    approve_fusion_proposal,
    get_or_build_incident_bundle,
    manual_link_evidences,
    run_fusion_pipeline,
    serialize_proposal,
)

SIMULATION_NOTICE = "SIMULATION DATA ONLY — Not real patients or validated clinical outcomes."


def _base_time() -> datetime:
    """Return a deterministic recent UTC reference timestamp."""
    return datetime.now(timezone.utc) - timedelta(minutes=20)


def run_scenario_a_head_injury(db: Session) -> Dict[str, Any]:
    """SCENARIO A: CCTV + IoT + Witness (unresponsive) -> POSSIBLE_HEAD_INJURY & handover."""
    t0 = _base_time()
    lat, lon = 12.9716, 77.5946

    ev_cctv = Evidence(
        source_type="CCTV",
        source_reference="SIM-CAM-A1:cand-001",
        device_id="SIM-CAM-A1",
        latitude=lat,
        longitude=lon,
        location_accuracy=12.0,
        event_timestamp=t0,
        event_category="cctv_potential_accident",
        description="[SIMULATION] Potential high-speed two-vehicle collision observed on CCTV.",
        confidence=0.78,
        is_simulation=True,
        raw_payload={
            "simulation_label": "SIMULATION",
            "video_id": "SIM-VID-A1",
            "candidate_id": "cand-001",
            "classification": "POTENTIAL_ACCIDENT",
            "tracked_objects": [
                {"track_id": 1, "class_name": "car"},
                {"track_id": 2, "class_name": "car"},
            ],
            "evidence_observations": ["Vehicles converged and stopped abruptly across 5 frames."],
        },
    )
    ev_iot = Evidence(
        source_type="IOT",
        source_reference="SIM-IOT-A1:PKT-A1",
        device_id="SIM-IOT-A1",
        latitude=12.97165,
        longitude=77.59465,
        location_accuracy=6.0,
        event_timestamp=t0 + timedelta(seconds=3),
        event_category="possible_collision_impact",
        description="[SIMULATION] High impact telemetry event (6.8g).",
        confidence=0.72,
        is_simulation=True,
        raw_payload={
            "simulation_label": "SIMULATION",
            "impact_magnitude": 6.8,
            "accelerometer": {"x": -5.6, "y": 3.2, "z": 1.8},
            "gyroscope": {"x": 40.0, "y": -55.0, "z": 70.0},
            "emergency_button": False,
            "battery_level": 89.0,
            "signal_strength": -64.0,
        },
    )
    ev_witness = Evidence(
        source_type="WITNESS",
        latitude=12.9717,
        longitude=77.5947,
        location_accuracy=20.0,
        event_timestamp=t0 + timedelta(seconds=45),
        event_category="severe_collision",
        description="[SIMULATION] Car hit at junction, driver appears unconscious and unresponsive inside.",
        confidence=0.55,
        is_simulation=True,
        raw_payload={
            "simulation_label": "SIMULATION",
            "has_photo": False,
        },
    )
    db.add_all([ev_cctv, ev_iot, ev_witness])
    db.commit()

    ids = [ev_cctv.evidence_id, ev_iot.evidence_id, ev_witness.evidence_id]
    _, groups, proposals = run_fusion_pipeline(db, evidence_ids=ids)
    # Approve the highest-scoring strong match proposal
    best_prop = max(proposals, key=lambda p: p.match_score)
    _prop, _grp, incident, _ = approve_fusion_proposal(
        db=db,
        proposal_id=best_prop.id,
        actor="simulation_reviewer",
        reason="Scenario A correlated three-source review",
    )
    inc, intel, rec, handover, _assessments, _ = get_or_build_incident_bundle(db, incident.id)

    return {
        "scenario": "SCENARIO_A_POSSIBLE_SEVERE_HEAD_INJURY",
        "simulation_notice": SIMULATION_NOTICE,
        "fusion_group_classification": groups[0].classification,
        "fusion_overall_score": groups[0].overall_score,
        "incident_id": inc.id,
        "urgency_flag": intel.urgency_flag,
        "injury_concerns": intel.injury_concerns,
        "missing_information": intel.missing_information,
        "recommended_actions": rec.recommended_actions,
        "handover": handover.payload,
    }


def run_scenario_b_multiple_trauma(db: Session) -> Dict[str, Any]:
    """SCENARIO B: CCTV + IoT + Witness (bleeding & entrapment) -> Multiple trauma concerns."""
    t0 = _base_time() - timedelta(minutes=40)
    lat, lon = 12.9352, 77.6245

    ev_cctv = Evidence(
        source_type="CCTV",
        source_reference="SIM-CAM-B1:cand-001",
        device_id="SIM-CAM-B1",
        latitude=lat,
        longitude=lon,
        location_accuracy=10.0,
        event_timestamp=t0,
        event_category="cctv_potential_accident",
        description="[SIMULATION] Collision candidate involving car and truck on flyover ramp.",
        confidence=0.76,
        is_simulation=True,
        raw_payload={
            "simulation_label": "SIMULATION",
            "video_id": "SIM-VID-B1",
            "candidate_id": "cand-001",
            "classification": "POTENTIAL_ACCIDENT",
            "tracked_objects": [
                {"track_id": 1, "class_name": "car"},
                {"track_id": 2, "class_name": "truck"},
            ],
            "evidence_observations": ["Car and truck collided and remained halted across 6 frames."],
        },
    )
    ev_iot = Evidence(
        source_type="IOT",
        source_reference="SIM-IOT-B1:PKT-B1",
        device_id="SIM-IOT-B1",
        latitude=12.93525,
        longitude=77.62455,
        location_accuracy=5.0,
        event_timestamp=t0 + timedelta(seconds=2),
        event_category="possible_collision_impact",
        description="[SIMULATION] High-energy impact + emergency button pressed.",
        confidence=0.85,
        is_simulation=True,
        raw_payload={
            "simulation_label": "SIMULATION",
            "impact_magnitude": 7.4,
            "emergency_button": True,
            "battery_level": 82.0,
            "signal_strength": -62.0,
        },
    )
    ev_witness = Evidence(
        source_type="WITNESS",
        latitude=12.9353,
        longitude=77.6246,
        location_accuracy=15.0,
        event_timestamp=t0 + timedelta(seconds=35),
        event_category="car_truck_collision",
        description="[SIMULATION] Occupant is trapped inside deformed car with visible bleeding on arm and chest.",
        confidence=0.58,
        is_simulation=True,
        raw_payload={"simulation_label": "SIMULATION", "has_photo": True},
    )
    db.add_all([ev_cctv, ev_iot, ev_witness])
    db.commit()

    ids = [ev_cctv.evidence_id, ev_iot.evidence_id, ev_witness.evidence_id]
    _, groups, proposals = run_fusion_pipeline(db, evidence_ids=ids)
    best_prop = max(proposals, key=lambda p: p.match_score)
    _, _, incident, _ = approve_fusion_proposal(
        db=db,
        proposal_id=best_prop.id,
        actor="simulation_reviewer",
        reason="Scenario B correlated multi-trauma review",
    )
    inc, intel, rec, handover, _, _ = get_or_build_incident_bundle(db, incident.id)

    return {
        "scenario": "SCENARIO_B_POSSIBLE_MULTIPLE_TRAUMA",
        "simulation_notice": SIMULATION_NOTICE,
        "fusion_group_classification": groups[0].classification,
        "incident_id": inc.id,
        "urgency_flag": intel.urgency_flag,
        "injury_concern_categories": [c["category"] for c in intel.injury_concerns],
        "missing_information": intel.missing_information,
        "recommended_actions": rec.recommended_actions,
        "suggested_hospital_specialties": rec.suggested_hospital_specialties,
        "handover_id": handover.handover_id,
    }


def run_scenario_c_false_match_prevention(db: Session) -> Dict[str, Any]:
    """SCENARIO C: Two separate events nearby in space but separated by time & description stay separate."""
    t0 = _base_time() - timedelta(hours=3)
    ev_one = Evidence(
        source_type="WITNESS",
        latitude=12.9500,
        longitude=77.6000,
        location_accuracy=15.0,
        event_timestamp=t0,
        event_category="motorcycle_fall",
        description="[SIMULATION] Minor motorcycle skid near junction, rider conscious.",
        confidence=0.50,
        is_simulation=True,
        raw_payload={"simulation_label": "SIMULATION"},
    )
    ev_two = Evidence(
        source_type="CCTV",
        source_reference="SIM-CAM-C2:cand-001",
        device_id="SIM-CAM-C2",
        latitude=12.9504,  # ~50m away
        longitude=77.6003,
        location_accuracy=10.0,
        event_timestamp=t0 + timedelta(minutes=45),  # 45 minutes later
        event_category="cctv_potential_accident",
        description="[SIMULATION] Severe bus collision with multi-frame halt.",
        confidence=0.75,
        is_simulation=True,
        raw_payload={
            "simulation_label": "SIMULATION",
            "classification": "POTENTIAL_ACCIDENT",
            "tracked_objects": [{"track_id": 1, "class_name": "bus"}],
        },
    )
    db.add_all([ev_one, ev_two])
    db.commit()

    ids = [ev_one.evidence_id, ev_two.evidence_id]
    _, groups, proposals = run_fusion_pipeline(db, evidence_ids=ids)
    prop_read = serialize_proposal(db, proposals[0])

    return {
        "scenario": "SCENARIO_C_FALSE_MATCH_PREVENTION",
        "simulation_notice": SIMULATION_NOTICE,
        "groups_count": len(groups),
        "proposal_classification": prop_read.classification,
        "match_score": prop_read.match_score,
        "explanation": prop_read.matching_explanation,
    }


def run_scenario_d_insufficient_information(db: Session) -> Dict[str, Any]:
    """SCENARIO D: Uncorroborated CCTV-only candidate -> uncertainty & no invented injuries."""
    t0 = _base_time() - timedelta(minutes=10)
    ev_cctv = Evidence(
        source_type="CCTV",
        source_reference="SIM-CAM-D1:cand-001",
        device_id="SIM-CAM-D1",
        latitude=12.9810,
        longitude=77.5900,
        location_accuracy=15.0,
        event_timestamp=t0,
        event_category="cctv_uncertain",
        description="[SIMULATION] Single vehicle stopped abruptly in lane; no IoT or witness data.",
        confidence=0.42,
        is_simulation=True,
        raw_payload={
            "simulation_label": "SIMULATION",
            "video_id": "SIM-VID-D1",
            "candidate_id": "cand-001",
            "classification": "UNCERTAIN",
            "tracked_objects": [{"track_id": 4, "class_name": "car"}],
            "evidence_observations": ["Single vehicle stopped abruptly without visible collision partner."],
        },
    )
    db.add(ev_cctv)
    db.commit()

    _, groups, _ = run_fusion_pipeline(db, evidence_ids=[ev_cctv.evidence_id])
    incident, _ = manual_link_evidences(
        db=db,
        evidence_ids=[ev_cctv.evidence_id],
        actor="simulation_reviewer",
        reason="Scenario D uncorroborated CCTV-only review",
    )
    inc, intel, rec, handover, _, _ = get_or_build_incident_bundle(db, incident.id)

    return {
        "scenario": "SCENARIO_D_INSUFFICIENT_INFORMATION",
        "simulation_notice": SIMULATION_NOTICE,
        "fusion_group_classification": groups[0].classification,
        "incident_id": inc.id,
        "incident_status": inc.status,
        "urgency_flag": intel.urgency_flag,
        "injury_concerns": intel.injury_concerns,
        "missing_information": intel.missing_information,
        "uncertainty_notes": rec.uncertainty_notes,
        "recommended_actions": rec.recommended_actions,
        "handover_id": handover.handover_id,
    }


def run_all_demo_scenarios() -> Dict[str, Any]:
    """Execute all four seeded scenarios against an isolated in-memory SQLite database."""
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(bind=engine)
    session_local = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)

    with session_local() as db:
        results = {
            "simulation_notice": SIMULATION_NOTICE,
            "scenarios": {
                "scenario_a": run_scenario_a_head_injury(db),
                "scenario_b": run_scenario_b_multiple_trauma(db),
                "scenario_c": run_scenario_c_false_match_prevention(db),
                "scenario_d": run_scenario_d_insufficient_information(db),
            },
        }
    engine.dispose()
    return results


if __name__ == "__main__":
    print(json.dumps(run_all_demo_scenarios(), indent=2, default=str))
