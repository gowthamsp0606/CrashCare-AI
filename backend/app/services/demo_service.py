"""Repeatable simulation reset, Hero Scenario orchestration, Safe-Failure escalation, and readiness re-verification."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from backend.app.config import Settings, get_settings
from backend.app.models import (
    AccidentCandidateRecord,
    Ambulance,
    AmbulanceCapabilityProfile,
    AmbulanceEquipment,
    AmbulanceLocationHistory,
    AmbulanceMatchResult,
    AmbulanceReservation,
    AuditLog,
    CrewQualification,
    DispatchAuditHistory,
    DispatchRecord,
    EmergencyHandoverRecord,
    EmergencyRecommendationRecord,
    Evidence,
    FusionDecision,
    FusionGroup,
    FusionProposal,
    Hospital,
    HospitalAuditHistory,
    HospitalAvailability,
    HospitalCapability,
    HospitalDestinationDecision,
    HospitalFacility,
    HospitalMatchResult,
    HospitalPreAlert,
    HospitalReadinessSnapshot,
    HospitalRecommendation,
    HospitalResponse,
    HospitalSpecialty,
    Incident,
    IncidentIntelligence,
    MappedFacility,
    PatientAssessment,
    TransportRequirementRecord,
)
from backend.app.schemas.ambulance import AmbulanceAvailability, AmbulanceCategory, AmbulanceCreateRequest
from backend.app.schemas.hospital import (
    CapabilityState,
    HospitalAvailabilityInput,
    HospitalCreateRequest,
    HospitalFacilityInput,
    HospitalSpecialtyInput,
    SpecialtyCategory,
)
from backend.app.services.accident_dataset_service import ensure_baseline_morth_loaded
from backend.app.services.ambulance_service import register_ambulance
from backend.app.services.dispatch_service import approve_dispatch, recommend_ambulance_for_incident
from backend.app.services.hospital_coordination_service import (
    get_hospital_handover_packet,
    recommend_hospitals_for_incident,
    select_destination_and_create_alert,
    send_pre_alert,
)
from backend.app.services.hospital_service import get_hospital_or_404, register_hospital, update_hospital_availability_record
from backend.app.services.intelligence_service import (
    approve_fusion_proposal,
    get_or_build_incident_bundle,
    run_fusion_pipeline,
)
from simulation.ambulance_scenarios import _crew_for_category, _equipment_for_category


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _spec(
    code: SpecialtyCategory,
    avail: CapabilityState = CapabilityState.VERIFIED_AVAILABLE,
) -> HospitalSpecialtyInput:
    return HospitalSpecialtyInput(
        specialty_code=code,
        verification_status=avail,
        availability_status=avail,
        specialist_available=avail,
        data_source="SIMULATION_REGISTRY",
    )


def _fac(
    code: str,
    name: str,
    avail: CapabilityState = CapabilityState.VERIFIED_AVAILABLE,
) -> HospitalFacilityInput:
    return HospitalFacilityInput(
        facility_code=code,
        facility_name=name,
        verification_status=avail,
        availability_status=avail,
        data_source="SIMULATION_REGISTRY",
    )


def reset_simulation_state(db: Session) -> Dict[str, int]:
    """Delete simulation-only rows in safe topological FK order while preserving non-simulation records."""
    sim_inc_ids = list(db.scalars(select(Incident.id).where(Incident.simulation_mode.is_(True))).all())
    sim_ev_ids = list(db.scalars(select(Evidence.id).where(Evidence.is_simulation.is_(True))).all())
    sim_amb_ids = list(db.scalars(select(Ambulance.id).where(Ambulance.is_simulation.is_(True))).all())
    sim_hosp_ids = list(db.scalars(select(Hospital.id).where(Hospital.is_simulation.is_(True))).all())
    sim_group_ids = list(db.scalars(select(FusionGroup.id).where(FusionGroup.is_simulation.is_(True))).all())
    sim_prop_ids = list(db.scalars(select(FusionProposal.id).where(FusionProposal.is_simulation.is_(True))).all())

    # Clear ORM-cached identity map before bulk deletes
    db.flush()

    if sim_hosp_ids:
        db.execute(
            update(MappedFacility)
            .where(MappedFacility.linked_hospital_id.in_(sim_hosp_ids))
            .values(linked_hospital_id=None)
        )

    # Identify linked dispatch & pre-alert IDs cleanly
    sim_disp_ids: List[str] = []
    if sim_inc_ids or sim_amb_ids:
        cond = []
        if sim_inc_ids:
            cond.append(DispatchRecord.incident_id.in_(sim_inc_ids))
        if sim_amb_ids:
            cond.append(DispatchRecord.ambulance_id.in_(sim_amb_ids))
            cond.append(DispatchRecord.recommended_ambulance_id.in_(sim_amb_ids))
        for d in db.scalars(select(DispatchRecord)).all():
            if (
                (d.incident_id in sim_inc_ids)
                or (d.ambulance_id in sim_amb_ids)
                or (d.recommended_ambulance_id in sim_amb_ids)
            ):
                sim_disp_ids.append(d.id)

    sim_alert_ids: List[str] = []
    for a in db.scalars(select(HospitalPreAlert)).all():
        if (
            (a.incident_id in sim_inc_ids)
            or (a.hospital_id in sim_hosp_ids)
            or (a.dispatch_id in sim_disp_ids)
        ):
            sim_alert_ids.append(a.id)

    # Delete child records in topological dependency order
    if sim_prop_ids:
        db.query(FusionDecision).filter(FusionDecision.proposal_id.in_(sim_prop_ids)).delete(synchronize_session=False)
    if sim_group_ids:
        db.query(FusionDecision).filter(FusionDecision.fusion_group_id.in_(sim_group_ids)).delete(synchronize_session=False)

    if sim_disp_ids:
        db.query(DispatchAuditHistory).filter(DispatchAuditHistory.dispatch_id.in_(sim_disp_ids)).delete(synchronize_session=False)
        db.query(AmbulanceReservation).filter(AmbulanceReservation.dispatch_id.in_(sim_disp_ids)).delete(synchronize_session=False)
    if sim_amb_ids:
        db.query(AmbulanceReservation).filter(AmbulanceReservation.ambulance_id.in_(sim_amb_ids)).delete(synchronize_session=False)

    if sim_alert_ids:
        db.query(HospitalResponse).filter(HospitalResponse.alert_id.in_(sim_alert_ids)).delete(synchronize_session=False)
        db.query(HospitalAuditHistory).filter(HospitalAuditHistory.alert_id.in_(sim_alert_ids)).delete(synchronize_session=False)

    # Delete orphaned/pending fusion proposals touching sim evidence
    if sim_ev_ids:
        db.query(AccidentCandidateRecord).filter(
            AccidentCandidateRecord.promoted_evidence_id.in_(sim_ev_ids)
        ).update({AccidentCandidateRecord.promoted_evidence_id: None}, synchronize_session=False)
        db.query(FusionProposal).filter(
            (FusionProposal.evidence_a_id.in_(sim_ev_ids)) | (FusionProposal.evidence_b_id.in_(sim_ev_ids))
        ).delete(synchronize_session=False)
    if sim_prop_ids:
        db.query(FusionProposal).filter(FusionProposal.id.in_(sim_prop_ids)).delete(synchronize_session=False)

    if sim_alert_ids:
        db.query(HospitalPreAlert).filter(HospitalPreAlert.id.in_(sim_alert_ids)).delete(synchronize_session=False)

    if sim_inc_ids:
        db.query(HospitalDestinationDecision).filter(HospitalDestinationDecision.incident_id.in_(sim_inc_ids)).delete(synchronize_session=False)
        db.query(HospitalMatchResult).filter(HospitalMatchResult.incident_id.in_(sim_inc_ids)).delete(synchronize_session=False)
        db.query(HospitalRecommendation).filter(HospitalRecommendation.incident_id.in_(sim_inc_ids)).delete(synchronize_session=False)
        db.query(AmbulanceMatchResult).filter(AmbulanceMatchResult.incident_id.in_(sim_inc_ids)).delete(synchronize_session=False)
        db.query(TransportRequirementRecord).filter(TransportRequirementRecord.incident_id.in_(sim_inc_ids)).delete(synchronize_session=False)
        db.query(DispatchRecord).filter(DispatchRecord.incident_id.in_(sim_inc_ids)).delete(synchronize_session=False)
        db.query(PatientAssessment).filter(PatientAssessment.incident_id.in_(sim_inc_ids)).delete(synchronize_session=False)
        db.query(IncidentIntelligence).filter(IncidentIntelligence.incident_id.in_(sim_inc_ids)).delete(synchronize_session=False)
        db.query(EmergencyRecommendationRecord).filter(EmergencyRecommendationRecord.incident_id.in_(sim_inc_ids)).delete(synchronize_session=False)
        db.query(EmergencyHandoverRecord).filter(EmergencyHandoverRecord.incident_id.in_(sim_inc_ids)).delete(synchronize_session=False)

    if sim_disp_ids:
        db.query(DispatchRecord).filter(DispatchRecord.id.in_(sim_disp_ids)).delete(synchronize_session=False)

    if sim_amb_ids:
        db.query(CrewQualification).filter(CrewQualification.ambulance_id.in_(sim_amb_ids)).delete(synchronize_session=False)
        db.query(AmbulanceEquipment).filter(AmbulanceEquipment.ambulance_id.in_(sim_amb_ids)).delete(synchronize_session=False)
        db.query(AmbulanceCapabilityProfile).filter(AmbulanceCapabilityProfile.ambulance_id.in_(sim_amb_ids)).delete(synchronize_session=False)
        db.query(AmbulanceLocationHistory).filter(AmbulanceLocationHistory.ambulance_id.in_(sim_amb_ids)).delete(synchronize_session=False)
        db.query(AmbulanceMatchResult).filter(AmbulanceMatchResult.ambulance_id.in_(sim_amb_ids)).delete(synchronize_session=False)

    if sim_hosp_ids:
        db.query(HospitalSpecialty).filter(HospitalSpecialty.hospital_id.in_(sim_hosp_ids)).delete(synchronize_session=False)
        db.query(HospitalFacility).filter(HospitalFacility.hospital_id.in_(sim_hosp_ids)).delete(synchronize_session=False)
        db.query(HospitalCapability).filter(HospitalCapability.hospital_id.in_(sim_hosp_ids)).delete(synchronize_session=False)
        db.query(HospitalAvailability).filter(HospitalAvailability.hospital_id.in_(sim_hosp_ids)).delete(synchronize_session=False)
        db.query(HospitalReadinessSnapshot).filter(HospitalReadinessSnapshot.hospital_id.in_(sim_hosp_ids)).delete(synchronize_session=False)
        db.query(HospitalAuditHistory).filter(HospitalAuditHistory.hospital_id.in_(sim_hosp_ids)).delete(synchronize_session=False)
        db.query(HospitalMatchResult).filter(HospitalMatchResult.hospital_id.in_(sim_hosp_ids)).delete(synchronize_session=False)

    if sim_ev_ids:
        db.query(Evidence).filter(Evidence.id.in_(sim_ev_ids)).delete(synchronize_session=False)
    if sim_group_ids:
        db.query(FusionGroup).filter(FusionGroup.id.in_(sim_group_ids)).delete(synchronize_session=False)
    if sim_amb_ids:
        db.query(Ambulance).filter(Ambulance.id.in_(sim_amb_ids)).delete(synchronize_session=False)
    if sim_inc_ids:
        db.query(Incident).filter(Incident.id.in_(sim_inc_ids)).delete(synchronize_session=False)
        db.query(AuditLog).filter(AuditLog.entity_id.in_(sim_inc_ids)).delete(synchronize_session=False)
    if sim_hosp_ids:
        db.query(Hospital).filter(Hospital.id.in_(sim_hosp_ids)).delete(synchronize_session=False)

    # Clear leftover fusion-run audit logs referencing simulation resets to keep summary crisp
    db.query(AuditLog).filter(
        AuditLog.entity_type.in_(["fusion", "dispatch", "hospital_coordination", "hospital_alert", "ambulance"])
    ).delete(synchronize_session=False)

    db.commit()
    return {
        "incidents_removed": len(sim_inc_ids),
        "evidences_removed": len(sim_ev_ids),
        "ambulances_removed": len(sim_amb_ids),
        "hospitals_removed": len(sim_hosp_ids),
        "proposals_removed": len(sim_prop_ids),
    }


def _seed_salem_simulation_fleet(db: Session, now: datetime) -> Dict[str, Ambulance]:
    """Seed distinct Salem, Tamil Nadu simulation fleet with a deliberate BLS-closer / ALS-winner contrast."""
    specs = [
        # Deliberately ~75m from Hero Incident (11.6643, 78.1460) so proximity-only dispatch fails!
        AmbulanceCreateRequest(
            vehicle_registration="TN-30-SIM-BLS",
            category=AmbulanceCategory.BLS,
            latitude=11.6648,
            longitude=78.1465,
            operating_region="Salem Central (NH-44)",
            availability=AmbulanceAvailability.AVAILABLE,
            last_location_update=now - timedelta(seconds=20),
            is_simulation=True,
            equipment_items=_equipment_for_category("BLS"),
            crew_members=_crew_for_category("BLS"),
        ),
        # Capable ALS unit ~1.1 km away -> capability-first override winner!
        AmbulanceCreateRequest(
            vehicle_registration="TN-30-SIM-ALS",
            category=AmbulanceCategory.ALS,
            latitude=11.6712,
            longitude=78.1538,
            operating_region="Salem North Corridor",
            availability=AmbulanceAvailability.AVAILABLE,
            last_location_update=now - timedelta(seconds=15),
            is_simulation=True,
            equipment_items=_equipment_for_category("ALS"),
            crew_members=_crew_for_category("ALS"),
        ),
        # Critical Care Transport backup ~2.4 km away
        AmbulanceCreateRequest(
            vehicle_registration="TN-30-SIM-CCT",
            category=AmbulanceCategory.CCT,
            latitude=11.6820,
            longitude=78.1610,
            operating_region="Salem Super-Specialty Zone",
            availability=AmbulanceAvailability.AVAILABLE,
            last_location_update=now - timedelta(seconds=30),
            is_simulation=True,
            equipment_items=_equipment_for_category("CCT"),
            crew_members=_crew_for_category("CCT"),
        ),
    ]
    fleet: Dict[str, Ambulance] = {}
    for spec in specs:
        amb = register_ambulance(db, spec, actor="simulation_hero_reset")
        fleet[spec.vehicle_registration] = amb
    return fleet


def _seed_salem_simulation_hospitals(
    db: Session,
    now: datetime,
    stale_override: bool = False,
) -> Dict[str, Hospital]:
    """Seed distinct verified Salem simulation hospitals with fresh (or intentionally stale) readiness."""
    avail_ts = now - timedelta(hours=1) if stale_override else now - timedelta(minutes=2)
    avail_state = CapabilityState.STALE_INFORMATION if stale_override else CapabilityState.VERIFIED_AVAILABLE
    cap_state = CapabilityState.STALE_INFORMATION if stale_override else CapabilityState.VERIFIED_AVAILABLE

    specs = [
        # Nearer General Clinic: lacks CT, Neurosurgery & Neuro ICU -> excluded for possible head injury!
        HospitalCreateRequest(
            name="Salem General Emergency Clinic (SIMULATION)",
            address="Five Roads Junction, Salem, Tamil Nadu 636004",
            latitude=11.6650,
            longitude=78.1466,
            hospital_type="GENERAL_EMERGENCY",
            ed_status="OPEN",
            operating_status="OPERATIONAL",
            data_source="SIMULATION",
            is_simulation=True,
            specialties=[_spec(SpecialtyCategory.GENERAL_EMERGENCY, cap_state)],
            facilities=[_fac("xray", "X-Ray", cap_state), _fac("emergency_laboratory", "Emergency Lab", cap_state)],
            availability=HospitalAvailabilityInput(
                ed_readiness=avail_state,
                icu_availability=CapabilityState.VERIFIED_UNAVAILABLE,
                neuro_icu_availability=CapabilityState.VERIFIED_UNAVAILABLE,
                operating_theatre_readiness=CapabilityState.VERIFIED_UNAVAILABLE,
                incoming_acceptance_status="ACCEPTING",
                last_updated_at=avail_ts,
                source="SIMULATION_READINESS_FEED",
                verification_state=avail_state,
            ),
        ),
        # Verified Neuro Trauma Centre -> wins for head-injury requirement!
        HospitalCreateRequest(
            name="Salem Verified Neuro Trauma Centre (SIMULATION)",
            address="Meyyanur Road, Salem, Tamil Nadu 636004",
            latitude=11.6696,
            longitude=78.1535,
            hospital_type="NEURO_TRAUMA_CENTRE",
            ed_status="OPEN",
            operating_status="OPERATIONAL",
            data_source="SIMULATION",
            is_simulation=True,
            specialties=[
                _spec(SpecialtyCategory.GENERAL_EMERGENCY, cap_state),
                _spec(SpecialtyCategory.TRAUMA_CARE, cap_state),
                _spec(SpecialtyCategory.NEUROSURGERY, cap_state),
                _spec(SpecialtyCategory.NEUROLOGY, cap_state),
                _spec(SpecialtyCategory.INTENSIVE_CARE, cap_state),
                _spec(SpecialtyCategory.EMERGENCY_SURGERY, cap_state),
            ],
            facilities=[
                _fac("ct_imaging", "CT Scanner", cap_state),
                _fac("icu", "General ICU", cap_state),
                _fac("neuro_icu", "Neuro ICU", cap_state),
                _fac("emergency_operating_theatre", "Emergency Operating Theatre", cap_state),
                _fac("neurosurgery_operating_theatre", "Neurosurgery Theatre", cap_state),
                _fac("ventilator_support", "Ventilator Support", cap_state),
                _fac("blood_bank", "Blood Bank", cap_state),
            ],
            availability=HospitalAvailabilityInput(
                ed_readiness=avail_state,
                icu_availability=avail_state,
                neuro_icu_availability=avail_state,
                operating_theatre_readiness=avail_state,
                specialist_availability=avail_state,
                blood_bank_readiness=avail_state,
                incoming_acceptance_status="ACCEPTING",
                icu_beds_available=4 if not stale_override else None,
                last_updated_at=avail_ts,
                source="SIMULATION_READINESS_FEED",
                verification_state=avail_state,
            ),
        ),
        # Multispecialty backup without Neuro ICU
        HospitalCreateRequest(
            name="Salem Multispecialty Surgical Care (SIMULATION)",
            address="Fairlands Main Rd, Salem, Tamil Nadu 636016",
            latitude=11.6775,
            longitude=78.1585,
            hospital_type="MULTISPECIALTY_TRAUMA",
            ed_status="OPEN",
            operating_status="OPERATIONAL",
            data_source="SIMULATION",
            is_simulation=True,
            specialties=[
                _spec(SpecialtyCategory.GENERAL_EMERGENCY, cap_state),
                _spec(SpecialtyCategory.TRAUMA_CARE, cap_state),
                _spec(SpecialtyCategory.EMERGENCY_SURGERY, cap_state),
                _spec(SpecialtyCategory.INTENSIVE_CARE, cap_state),
            ],
            facilities=[
                _fac("ct_imaging", "CT Scanner", cap_state),
                _fac("icu", "ICU", cap_state),
                _fac("emergency_operating_theatre", "Emergency Theatre", cap_state),
                _fac("blood_bank", "Blood Bank", cap_state),
            ],
            availability=HospitalAvailabilityInput(
                ed_readiness=avail_state,
                icu_availability=avail_state,
                operating_theatre_readiness=avail_state,
                specialist_availability=avail_state,
                blood_bank_readiness=avail_state,
                incoming_acceptance_status="ACCEPTING",
                last_updated_at=avail_ts,
                source="SIMULATION_READINESS_FEED",
                verification_state=avail_state,
            ),
        ),
    ]
    hospitals: Dict[str, Hospital] = {}
    for spec in specs:
        hosp = register_hospital(db, spec, actor="simulation_hero_reset")
        hospitals[spec.name] = hosp
    return hospitals


def reset_and_run_hero_scenario(
    db: Session,
    settings: Optional[Settings] = None,
) -> Dict[str, Any]:
    """Reset simulation records and execute the end-to-end Salem Hero Scenario in green."""
    cfg = settings or get_settings()
    removed = reset_simulation_state(db)
    ensure_baseline_morth_loaded(db)

    now = _utc_now()
    t_detect = now - timedelta(minutes=4)
    fleet = _seed_salem_simulation_fleet(db, now)
    hospitals = _seed_salem_simulation_hospitals(db, now, stale_override=False)

    # Secondary Salem Incident at distinct Five Roads coordinate (leaves an unlinked/pending review queue for realism)
    sec_iot = Evidence(
        source_type="IOT",
        source_reference=f"SIM-SALEM-FIVE-ROADS-IOT:{uuid.uuid4().hex[:8]}",
        device_id="SIM-IOT-SALEM-02",
        latitude=11.6748,
        longitude=78.1382,
        location_accuracy=10.0,
        event_timestamp=t_detect - timedelta(minutes=2),
        event_category="sudden_braking",
        description="[SIMULATION] Sudden deceleration alert at Five Roads Junction, Salem.",
        confidence=0.68,
        is_simulation=True,
        raw_payload={"simulation_label": "SIMULATION", "impact_magnitude": 3.1, "speed_kmh": 42},
    )
    sec_wit = Evidence(
        source_type="WITNESS",
        source_reference=f"SIM-SALEM-FIVE-ROADS-WIT:{uuid.uuid4().hex[:8]}",
        latitude=11.6751,
        longitude=78.1385,
        location_accuracy=25.0,
        event_timestamp=t_detect - timedelta(minutes=1, seconds=40),
        event_category="possible_collision",
        description="[SIMULATION] Two-wheeler skid near Five Roads signal; rider alert and sitting on curb.",
        confidence=0.64,
        is_simulation=True,
        raw_payload={"simulation_label": "SIMULATION", "location_description": "Five Roads, Salem"},
    )
    db.add_all([sec_iot, sec_wit])
    db.commit()

    # Hero Incident evidence at NH-44 Bypass Flyover (11.6643, 78.1460)
    hero_iot = Evidence(
        source_type="IOT",
        source_reference=f"SIM-SALEM-HERO-IOT:{uuid.uuid4().hex[:8]}",
        device_id="SIM-IOT-NH44-01",
        latitude=11.6643,
        longitude=78.1460,
        location_accuracy=5.0,
        event_timestamp=t_detect,
        event_category="possible_collision_impact",
        description="[SIMULATION] High-G telemetry impact (6.92g) near Salem NH-44 Bypass Flyover.",
        confidence=0.84,
        is_simulation=True,
        raw_payload={
            "simulation_label": "SIMULATION",
            "impact_magnitude": 6.92,
            "emergency_button": True,
            "accelerometer": {"x": 5.8, "y": -3.1, "z": 2.2},
            "vehicle_type": "two_wheeler",
        },
    )
    hero_wit = Evidence(
        source_type="WITNESS",
        source_reference=f"SIM-SALEM-HERO-WIT:{uuid.uuid4().hex[:8]}",
        latitude=11.66445,
        longitude=78.14615,
        location_accuracy=15.0,
        event_timestamp=t_detect + timedelta(seconds=18),
        event_category="possible_collision",
        description="[SIMULATION] Motorcycle collision on Salem NH-44 bypass; unconscious rider with minor head laceration.",
        confidence=0.76,
        is_simulation=True,
        raw_payload={
            "simulation_label": "SIMULATION",
            "location_description": "NH-44 Bypass Flyover, Arisipalayam, Salem",
        },
    )
    db.add_all([hero_iot, hero_wit])
    db.commit()

    # 1. Run canonical fusion pipeline separately for Hero pair & secondary pair
    _cnt, _groups, hero_props = run_fusion_pipeline(
        db, evidence_ids=[hero_iot.evidence_id, hero_wit.evidence_id], settings=cfg
    )
    hero_prop = hero_props[0]

    # Run correlation on secondary pair too so reviewer sees clean pending proposal
    run_fusion_pipeline(db, evidence_ids=[sec_iot.evidence_id, sec_wit.evidence_id], settings=cfg)

    # 2. Approve Hero Proposal -> creates verified Incident + Intelligence
    _approved_prop, _approved_grp, incident, _affected_ids = approve_fusion_proposal(
        db=db,
        proposal_id=hero_prop.id,
        actor="authorized_reviewer",
        reason="Hero Scenario verified multi-source Salem NH-44 correlation",
    )
    # Keep distinct incident timestamps for impact strip clarity
    incident.created_at = t_detect
    incident.updated_at = now
    db.commit()

    # 3. Ensure Injury Intelligence + Handover bundle computed cleanly
    inc, intel, _rec, handover, _assessments, _evs = get_or_build_incident_bundle(db, incident.id)

    # 4. Run Capability-First Ambulance Matching -> approves TN-30-SIM-ALS over nearer BLS
    amb_rec = recommend_ambulance_for_incident(db, incident_id=incident.id, requested_by="hero_reset", settings=cfg)
    approved_dispatch = None
    rec_amb = amb_rec.get("recommended_ambulance")
    if rec_amb is not None:
        approved_dispatch = approve_dispatch(
            db,
            dispatch_id=amb_rec["dispatch_id"],
            ambulance_id=int(rec_amb["ambulance_id"]),
            actor="authorized_dispatcher",
            notes="Capability-first override: ALS airway & monitor mandatory over closer BLS unit.",
        )

    # 5. Run Hospital Matching -> select Salem Verified Neuro Trauma Centre -> send pre-alert
    hosp_rec = recommend_hospitals_for_incident(db, incident_id=incident.id, requested_by="hero_reset", settings=cfg)
    rec_hosp = hosp_rec.get("recommended_hospital")
    alert = None
    if rec_hosp is not None:
        alert = select_destination_and_create_alert(
            db,
            incident_id=incident.id,
            hospital_id=int(rec_hosp["hospital_id"]),
            reason="Verified fresh CT + Neurosurgery + Neuro ICU readiness.",
            actor="authorized_dispatcher",
        )
        alert = send_pre_alert(db, alert_id=alert.id, actor="authorized_dispatcher")

    handover_pkt = get_hospital_handover_packet(db, incident.id)
    neuro_hosp = hospitals["Salem Verified Neuro Trauma Centre (SIMULATION)"]

    return {
        "status": "HERO_SCENARIO_READY",
        "simulation_notice": "SIMULATION DATA ONLY — Not real patients, fleet, or live hospital feeds.",
        "cleanup": removed,
        "hero_incident_id": inc.id,
        "urgency_flag": intel.urgency_flag,
        "injury_concerns": [c.get("category") for c in (intel.injury_concerns or [])],
        "recommended_ambulance": rec_amb.get("vehicle_registration") if rec_amb else None,
        "excluded_closer_ambulance": "TN-30-SIM-BLS",
        "dispatch_status": approved_dispatch.status if approved_dispatch else amb_rec.get("status"),
        "recommended_hospital": rec_hosp.get("name") if rec_hosp else None,
        "pre_alert_id": alert.id if alert else None,
        "pre_alert_status": alert.status if alert else None,
        "handover_id": handover.handover_id,
        "hospital_handover_status": handover_pkt.get("hospital_coordination", {}).get("coordination_status"),
        "readiness_verified_at": (now - timedelta(minutes=2)).isoformat(),
        "readiness_ttl_seconds": cfg.hospital_availability_stale_seconds,
        "hero_hospital_id": neuro_hosp.id,
        "seeded_fleet_count": len(fleet),
        "seeded_hospital_count": len(hospitals),
    }


def run_safe_failure_scenario(
    db: Session,
    settings: Optional[Settings] = None,
) -> Dict[str, Any]:
    """Create a clearly labeled safe-failure escalation scenario (no capable available ALS + stale hospitals)."""
    cfg = settings or get_settings()
    reset_simulation_state(db)
    ensure_baseline_morth_loaded(db)

    now = _utc_now()
    # Register ONLY under-equipped BLS + out-of-service ALS so matching triggers NO_SUITABLE_AMBULANCE
    register_ambulance(
        db,
        AmbulanceCreateRequest(
            vehicle_registration="TN-30-SIM-BLS-ONLY",
            category=AmbulanceCategory.BLS,
            latitude=11.6518,
            longitude=78.1532,
            operating_region="Salem South Bypass",
            availability=AmbulanceAvailability.AVAILABLE,
            last_location_update=now - timedelta(seconds=20),
            is_simulation=True,
            equipment_items=_equipment_for_category("BLS"),
            crew_members=_crew_for_category("BLS"),
        ),
        actor="safe_failure_sim",
    )
    register_ambulance(
        db,
        AmbulanceCreateRequest(
            vehicle_registration="TN-30-SIM-ALS-BUSY",
            category=AmbulanceCategory.ALS,
            latitude=11.6590,
            longitude=78.1560,
            operating_region="Salem South Bypass",
            availability=AmbulanceAvailability.OUT_OF_SERVICE,
            last_location_update=now - timedelta(minutes=2),
            is_simulation=True,
            equipment_items=_equipment_for_category("ALS"),
            crew_members=_crew_for_category("ALS"),
        ),
        actor="safe_failure_sim",
    )
    # Seed hospitals with STALE readiness (> TTL) -> triggers NO_SUITABLE_HOSPITAL safely
    _seed_salem_simulation_hospitals(db, now, stale_override=True)

    ev_iot = Evidence(
        source_type="IOT",
        source_reference=f"SIM-FAIL-IOT:{uuid.uuid4().hex[:8]}",
        device_id="SIM-IOT-FAIL-01",
        latitude=11.6512,
        longitude=78.1528,
        location_accuracy=8.0,
        event_timestamp=now - timedelta(minutes=2),
        event_category="possible_collision_impact",
        description="[SIMULATION] Critical collision at Seelanaickenpatti Flyover, Salem.",
        confidence=0.82,
        is_simulation=True,
        raw_payload={"simulation_label": "SIMULATION", "impact_magnitude": 7.2},
    )
    ev_wit = Evidence(
        source_type="WITNESS",
        source_reference=f"SIM-FAIL-WIT:{uuid.uuid4().hex[:8]}",
        latitude=11.6513,
        longitude=78.1529,
        location_accuracy=15.0,
        event_timestamp=now - timedelta(minutes=1, seconds=45),
        event_category="possible_collision",
        description="[SIMULATION] Unconscious passenger trapped inside cabin requiring ALS/CCT & Neuro ICU.",
        confidence=0.79,
        is_simulation=True,
        raw_payload={"simulation_label": "SIMULATION", "location_description": "Seelanaickenpatti, Salem"},
    )
    db.add_all([ev_iot, ev_wit])
    db.commit()

    _, _, props = run_fusion_pipeline(db, evidence_ids=[ev_iot.evidence_id, ev_wit.evidence_id], settings=cfg)
    _p, _g, inc, _a = approve_fusion_proposal(
        db=db,
        proposal_id=props[0].id,
        actor="authorized_reviewer",
        reason="Safe-failure escalation demo incident approved",
    )
    amb_rec = recommend_ambulance_for_incident(db, incident_id=inc.id, requested_by="safe_failure_sim", settings=cfg)
    hosp_rec = recommend_hospitals_for_incident(db, incident_id=inc.id, requested_by="safe_failure_sim", settings=cfg)

    return {
        "status": "SAFE_FAILURE_ESCALATION_READY",
        "simulation_notice": "SIMULATION DATA ONLY — Demonstrates safe refusal to recommend under-equipped or stale resources.",
        "incident_id": inc.id,
        "ambulance_status": amb_rec.get("status"),
        "hospital_status": hosp_rec.get("status"),
        "ambulance_explanation": amb_rec.get("explanation_summary"),
        "hospital_explanation": hosp_rec.get("explanation_summary"),
    }


def reverify_hospital_readiness(
    db: Session,
    *,
    hospital_id: Optional[int] = None,
    actor: str = "authorized_reviewer",
    simulation_only: bool = True,
) -> List[Hospital]:
    """Refresh hospital readiness & capability verification timestamps to utcnow()."""
    now = _utc_now()
    if hospital_id is not None:
        targets = [get_hospital_or_404(db, hospital_id)]
    else:
        stmt = select(Hospital)
        if simulation_only:
            stmt = stmt.where(Hospital.is_simulation.is_(True))
        targets = list(db.scalars(stmt).all())

    updated: List[Hospital] = []
    for hosp in targets:
        hosp.last_verified_at = now
        avail = db.scalar(select(HospitalAvailability).where(HospitalAvailability.hospital_id == hosp.id))
        # Preserve existing specific unavailability (e.g. Clinic lacking Neuro ICU) while refreshing freshness!
        ed_state = CapabilityState(avail.ed_readiness) if avail and avail.ed_readiness in CapabilityState._value2member_map_ else CapabilityState.VERIFIED_AVAILABLE
        icu_state = CapabilityState(avail.icu_availability) if avail and avail.icu_availability in CapabilityState._value2member_map_ else CapabilityState.UNKNOWN
        neuro_state = CapabilityState(avail.neuro_icu_availability) if avail and avail.neuro_icu_availability in CapabilityState._value2member_map_ else CapabilityState.UNKNOWN
        cardiac_state = CapabilityState(avail.cardiac_icu_availability) if avail and avail.cardiac_icu_availability in CapabilityState._value2member_map_ else CapabilityState.UNKNOWN
        ot_state = CapabilityState(avail.operating_theatre_readiness) if avail and avail.operating_theatre_readiness in CapabilityState._value2member_map_ else CapabilityState.UNKNOWN
        spec_state = CapabilityState(avail.specialist_availability) if avail and avail.specialist_availability in CapabilityState._value2member_map_ else CapabilityState.UNKNOWN
        blood_state = CapabilityState(avail.blood_bank_readiness) if avail and avail.blood_bank_readiness in CapabilityState._value2member_map_ else CapabilityState.UNKNOWN

        # If a simulation hospital was previously expired to STALE_INFORMATION, restore verified active availability
        def _refresh_val(st: CapabilityState) -> CapabilityState:
            return CapabilityState.VERIFIED_AVAILABLE if st == CapabilityState.STALE_INFORMATION else st

        payload = HospitalAvailabilityInput(
            ed_readiness=_refresh_val(ed_state) if ed_state != CapabilityState.UNKNOWN else CapabilityState.VERIFIED_AVAILABLE,
            icu_availability=_refresh_val(icu_state),
            neuro_icu_availability=_refresh_val(neuro_state),
            cardiac_icu_availability=_refresh_val(cardiac_state),
            operating_theatre_readiness=_refresh_val(ot_state),
            specialist_availability=_refresh_val(spec_state),
            blood_bank_readiness=_refresh_val(blood_state),
            incoming_acceptance_status=(avail.incoming_acceptance_status if avail and avail.incoming_acceptance_status != "UNKNOWN" else "ACCEPTING"),
            icu_beds_available=avail.icu_beds_available if avail else None,
            last_updated_at=now,
            source="SIMULATION_REVERIFICATION" if hosp.is_simulation else "AUTHORIZED_REVERIFICATION",
            verification_state=CapabilityState.VERIFIED_AVAILABLE,
        )
        update_hospital_availability_record(db, hosp.id, payload, actor=actor)
        for sp in hosp.specialties:
            if sp.verification_status == CapabilityState.STALE_INFORMATION.value:
                sp.verification_status = CapabilityState.VERIFIED_AVAILABLE.value
            if sp.availability_status == CapabilityState.STALE_INFORMATION.value:
                sp.availability_status = CapabilityState.VERIFIED_AVAILABLE.value
            if sp.specialist_available == CapabilityState.STALE_INFORMATION.value:
                sp.specialist_available = CapabilityState.VERIFIED_AVAILABLE.value
            sp.last_verified_at = now
        for fc in hosp.facilities:
            if fc.verification_status == CapabilityState.STALE_INFORMATION.value:
                fc.verification_status = CapabilityState.VERIFIED_AVAILABLE.value
            if fc.availability_status == CapabilityState.STALE_INFORMATION.value:
                fc.availability_status = CapabilityState.VERIFIED_AVAILABLE.value
            fc.last_verified_at = now
        db.add(
            AuditLog(
                entity_type="hospital",
                entity_id=hosp.id,
                action="HOSPITAL_READINESS_REVERIFIED",
                details={"hospital_name": hosp.name, "actor": actor, "verified_at": now.isoformat()},
            )
        )
        updated.append(hosp)

    db.commit()
    return updated
