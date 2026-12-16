"""Repeatable Module 6 simulation hospital network & coordination scenarios A-H.

NOTE:
All hospitals and scenarios here are explicitly labeled SIMULATION. They do not
represent real hospitals, live bed counts, or real emergency service integrations.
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

from ai.hospital_matching import HospitalMatchingEngine, HospitalRankingConfig
from backend.app.config import Settings
from backend.app.database import Base
from backend.app.models import Hospital, Incident
from backend.app.schemas.intelligence import PatientAssessmentInput
from backend.app.schemas.hospital import (
    CapabilityState,
    HospitalAvailabilityInput,
    HospitalCreateRequest,
    HospitalFacilityInput,
    HospitalSpecialtyInput,
    SpecialtyCategory,
)
from backend.app.services.hospital_coordination_service import (
    change_destination,
    confirm_hospital_arrival,
    get_hospital_handover_packet,
    recommend_hospitals_for_incident,
    respond_to_pre_alert,
    select_destination_and_create_alert,
    send_pre_alert,
)
from backend.app.services.hospital_service import register_hospital
from backend.app.services.intelligence_service import submit_patient_assessment
from backend.app.services.routing_service import estimate_road_route
from simulation.ambulance_scenarios import seed_demo_ambulance_fleet
from simulation.seed_data import run_scenario_a_head_injury, run_scenario_b_multiple_trauma

SIMULATION_NOTICE = "SIMULATION HOSPITAL NETWORK — Not real hospitals, live bed availability, or real pre-alert connections."


def _spec(code: SpecialtyCategory, avail: CapabilityState = CapabilityState.VERIFIED_AVAILABLE) -> HospitalSpecialtyInput:
    return HospitalSpecialtyInput(
        specialty_code=code,
        verification_status=avail,
        availability_status=avail,
        specialist_available=avail,
        data_source="SIMULATION_REGISTRY",
    )


def _fac(code: str, name: str, avail: CapabilityState = CapabilityState.VERIFIED_AVAILABLE) -> HospitalFacilityInput:
    return HospitalFacilityInput(
        facility_code=code,
        facility_name=name,
        verification_status=avail,
        availability_status=avail,
        data_source="SIMULATION_REGISTRY",
    )


def seed_demo_hospital_network(db: Session) -> List[Hospital]:
    """Register six clearly labeled SIMULATION hospitals with distinct capabilities & readiness."""
    now = datetime.now(timezone.utc)
    specs = [
        # 1. General emergency hospital (very close to central incident, no neurosurgery/CT/ICU)
        HospitalCreateRequest(
            name="SIM-HOSP-01 General Emergency Hospital",
            address="100 Sim Central Ave",
            latitude=12.9725,
            longitude=77.5955,
            hospital_type="GENERAL_EMERGENCY",
            ed_status="OPEN",
            operating_status="OPERATIONAL",
            data_source="SIMULATION",
            is_simulation=True,
            specialties=[_spec(SpecialtyCategory.GENERAL_EMERGENCY), _spec(SpecialtyCategory.TRAUMA_CARE)],
            facilities=[_fac("xray", "X-Ray"), _fac("emergency_laboratory", "Emergency Laboratory")],
            availability=HospitalAvailabilityInput(
                ed_readiness=CapabilityState.VERIFIED_AVAILABLE,
                icu_availability=CapabilityState.VERIFIED_UNAVAILABLE,
                operating_theatre_readiness=CapabilityState.VERIFIED_UNAVAILABLE,
                incoming_acceptance_status="ACCEPTING",
                last_updated_at=now - timedelta(minutes=2),
                source="SIMULATION",
                verification_state=CapabilityState.VERIFIED_AVAILABLE,
            ),
        ),
        # 2. Neuro trauma centre (farther away, full neuro + CT + Neuro ICU)
        HospitalCreateRequest(
            name="SIM-HOSP-02 Neuro Trauma Centre",
            address="220 Sim North Corridor",
            latitude=12.9950,
            longitude=77.6150,
            hospital_type="NEURO_TRAUMA",
            ed_status="OPEN",
            operating_status="OPERATIONAL",
            data_source="SIMULATION",
            is_simulation=True,
            specialties=[
                _spec(SpecialtyCategory.GENERAL_EMERGENCY),
                _spec(SpecialtyCategory.TRAUMA_CARE),
                _spec(SpecialtyCategory.NEUROSURGERY),
                _spec(SpecialtyCategory.NEUROLOGY),
                _spec(SpecialtyCategory.INTENSIVE_CARE),
            ],
            facilities=[
                _fac("ct_imaging", "CT Imaging"),
                _fac("mri_imaging", "MRI Imaging"),
                _fac("neurosurgery_operating_theatre", "Neurosurgery Operating Theatre"),
                _fac("neuro_icu", "Neuro ICU"),
                _fac("icu", "ICU"),
                _fac("ventilator_support", "Ventilator Support"),
            ],
            availability=HospitalAvailabilityInput(
                ed_readiness=CapabilityState.VERIFIED_AVAILABLE,
                icu_availability=CapabilityState.VERIFIED_AVAILABLE,
                neuro_icu_availability=CapabilityState.VERIFIED_AVAILABLE,
                operating_theatre_readiness=CapabilityState.VERIFIED_AVAILABLE,
                specialist_availability=CapabilityState.VERIFIED_AVAILABLE,
                incoming_acceptance_status="ACCEPTING",
                icu_beds_available=3,
                last_updated_at=now - timedelta(minutes=1),
                source="SIMULATION",
                verification_state=CapabilityState.VERIFIED_AVAILABLE,
            ),
        ),
        # 3. Cardiac specialty hospital
        HospitalCreateRequest(
            name="SIM-HOSP-03 Cardiac Specialty Hospital",
            address="310 Sim East Heart Blvd",
            latitude=12.9820,
            longitude=77.6300,
            hospital_type="CARDIAC_SPECIALTY",
            ed_status="OPEN",
            operating_status="OPERATIONAL",
            data_source="SIMULATION",
            is_simulation=True,
            specialties=[
                _spec(SpecialtyCategory.GENERAL_EMERGENCY),
                _spec(SpecialtyCategory.CARDIAC_CARE),
                _spec(SpecialtyCategory.CARDIOTHORACIC_SURGERY),
                _spec(SpecialtyCategory.INTENSIVE_CARE),
            ],
            facilities=[
                _fac("cardiac_icu", "Cardiac ICU"),
                _fac("icu", "ICU"),
                _fac("emergency_laboratory", "Emergency Laboratory"),
                _fac("xray", "X-Ray"),
            ],
            availability=HospitalAvailabilityInput(
                ed_readiness=CapabilityState.VERIFIED_AVAILABLE,
                icu_availability=CapabilityState.VERIFIED_AVAILABLE,
                cardiac_icu_availability=CapabilityState.VERIFIED_AVAILABLE,
                specialist_availability=CapabilityState.VERIFIED_AVAILABLE,
                incoming_acceptance_status="ACCEPTING",
                icu_beds_available=2,
                last_updated_at=now - timedelta(minutes=3),
                source="SIMULATION",
                verification_state=CapabilityState.VERIFIED_AVAILABLE,
            ),
        ),
        # 4. Multispecialty trauma hospital
        HospitalCreateRequest(
            name="SIM-HOSP-04 Multispecialty Trauma Hospital",
            address="450 Sim Ring Road South",
            latitude=12.9500,
            longitude=77.6350,
            hospital_type="LEVEL_1_TRAUMA",
            ed_status="OPEN",
            operating_status="OPERATIONAL",
            data_source="SIMULATION",
            is_simulation=True,
            specialties=[
                _spec(SpecialtyCategory.GENERAL_EMERGENCY),
                _spec(SpecialtyCategory.TRAUMA_CARE),
                _spec(SpecialtyCategory.NEUROSURGERY),
                _spec(SpecialtyCategory.EMERGENCY_SURGERY),
                _spec(SpecialtyCategory.ORTHOPEDIC_TRAUMA),
                _spec(SpecialtyCategory.SPINAL_SURGERY),
                _spec(SpecialtyCategory.INTENSIVE_CARE),
                _spec(SpecialtyCategory.BLOOD_BANK),
            ],
            facilities=[
                _fac("ct_imaging", "CT Imaging"),
                _fac("xray", "X-Ray"),
                _fac("emergency_operating_theatre", "Emergency Operating Theatre"),
                _fac("icu", "ICU"),
                _fac("neuro_icu", "Neuro ICU"),
                _fac("blood_bank", "Blood Bank"),
                _fac("emergency_surgery", "Emergency Surgery"),
                _fac("ventilator_support", "Ventilator Support"),
            ],
            availability=HospitalAvailabilityInput(
                ed_readiness=CapabilityState.VERIFIED_AVAILABLE,
                icu_availability=CapabilityState.VERIFIED_AVAILABLE,
                neuro_icu_availability=CapabilityState.VERIFIED_AVAILABLE,
                operating_theatre_readiness=CapabilityState.VERIFIED_AVAILABLE,
                specialist_availability=CapabilityState.VERIFIED_AVAILABLE,
                blood_bank_readiness=CapabilityState.VERIFIED_AVAILABLE,
                incoming_acceptance_status="ACCEPTING",
                icu_beds_available=5,
                last_updated_at=now - timedelta(minutes=2),
                source="SIMULATION",
                verification_state=CapabilityState.VERIFIED_AVAILABLE,
            ),
        ),
        # 5. Orthopedic trauma centre with UNKNOWN ICU / specialist availability
        HospitalCreateRequest(
            name="SIM-HOSP-05 Orthopedic Trauma Centre",
            address="500 Sim West Bypass",
            latitude=12.9780,
            longitude=77.5750,
            hospital_type="ORTHOPEDIC_TRAUMA",
            ed_status="OPEN",
            operating_status="OPERATIONAL",
            data_source="SIMULATION",
            is_simulation=True,
            specialties=[
                _spec(SpecialtyCategory.GENERAL_EMERGENCY),
                _spec(SpecialtyCategory.TRAUMA_CARE),
                _spec(SpecialtyCategory.ORTHOPEDIC_TRAUMA),
            ],
            facilities=[_fac("xray", "X-Ray"), _fac("ct_imaging", "CT Imaging")],
            availability=HospitalAvailabilityInput(
                ed_readiness=CapabilityState.VERIFIED_AVAILABLE,
                icu_availability=CapabilityState.UNKNOWN,
                specialist_availability=CapabilityState.UNKNOWN,
                incoming_acceptance_status="UNKNOWN",
                icu_beds_available=None,
                last_updated_at=now - timedelta(minutes=4),
                source="SIMULATION",
                verification_state=CapabilityState.UNKNOWN,
            ),
        ),
        # 6. Hospital with limited/unavailable facilities & stale readiness in Scenario H
        HospitalCreateRequest(
            name="SIM-HOSP-06 Limited Readiness Hospital",
            address="610 Sim Outer Sector",
            latitude=12.9650,
            longitude=77.5880,
            hospital_type="COMMUNITY_LIMITED",
            ed_status="LIMITED",
            operating_status="OPERATIONAL",
            data_source="SIMULATION",
            is_simulation=True,
            specialties=[_spec(SpecialtyCategory.GENERAL_EMERGENCY)],
            facilities=[_fac("xray", "X-Ray", CapabilityState.VERIFIED_UNAVAILABLE)],
            availability=HospitalAvailabilityInput(
                ed_readiness=CapabilityState.VERIFIED_AVAILABLE,
                icu_availability=CapabilityState.VERIFIED_UNAVAILABLE,
                operating_theatre_readiness=CapabilityState.VERIFIED_UNAVAILABLE,
                incoming_acceptance_status="CONDITIONAL",
                last_updated_at=now - timedelta(hours=2),  # Stale!
                source="SIMULATION",
                verification_state=CapabilityState.VERIFIED_AVAILABLE,
            ),
        ),
    ]
    return [register_hospital(db, spec, actor="simulation_seeder") for spec in specs]


def _offline_hospital_matcher() -> HospitalMatchingEngine:
    """Deterministic offline matcher using fallback detour estimates."""
    offline_settings = Settings(osrm_enabled=False, hospital_availability_stale_seconds=900)
    return HospitalMatchingEngine(
        config=HospitalRankingConfig(stale_availability_seconds=900),
        route_estimator=lambda lat1, lon1, lat2, lon2: estimate_road_route(
            lat1, lon1, lat2, lon2, settings=offline_settings, use_cache=False
        ),
    )


def run_all_hospital_scenarios() -> Dict[str, Any]:
    """Execute Module 6 simulation scenarios A-H deterministically on an isolated SQLite DB."""
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(bind=engine)
    session_local = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)
    offline_settings = Settings(osrm_enabled=False, hospital_availability_stale_seconds=900)
    matcher = _offline_hospital_matcher()

    with session_local() as db:
        seed_demo_ambulance_fleet(db)
        hospitals = seed_demo_hospital_network(db)

        # SCENARIO A — POSSIBLE HEAD INJURY (confirmed responder neuro concern -> Neuro Trauma Centre)
        sc_a = run_scenario_a_head_injury(db)
        submit_patient_assessment(
            db,
            incident_id=sc_a["incident_id"],
            payload=PatientAssessmentInput(
                patient_reference="SIM-PAT-A1",
                consciousness_status="UNRESPONSIVE",
                breathing_status="LABORED",
                suspected_injury_areas=["Head"],
                vital_signs={"spo2": 89, "hr": 110},
                assessment_source="SIM_PARAMEDIC_1",
                clinical_review_status="CLINICAL_REVIEW_RECORDED",
            ),
            actor="sim_paramedic_1",
        )
        rec_a = recommend_hospitals_for_incident(
            db,
            incident_id=sc_a["incident_id"],
            requested_by="sim_dispatcher",
            settings=offline_settings,
            matching_engine=matcher,
        )
        alert_a = select_destination_and_create_alert(
            db,
            incident_id=sc_a["incident_id"],
            hospital_id=rec_a["recommended_hospital"]["hospital_id"],
            actor="sim_dispatcher",
            reason="Scenario A confirmed head injury neuro-trauma selection",
            settings=offline_settings,
        )
        send_pre_alert(db, alert_id=alert_a.id, actor="sim_dispatcher")

        # SCENARIO B — POSSIBLE CARDIAC EMERGENCY (explicit supplied assessment on dedicated hypothetical incident)
        sc_b_incident = Incident(
            incident_type="HYPOTHETICAL_CARDIAC_EMERGENCY_SIMULATION",
            latitude=12.97165,
            longitude=77.59465,
            priority="HIGH",
            status="OPEN",
            simulation_mode=True,
        )
        db.add(sc_b_incident)
        db.commit()
        db.refresh(sc_b_incident)
        submit_patient_assessment(
            db,
            incident_id=sc_b_incident.id,
            payload=PatientAssessmentInput(
                patient_reference="SIM-PAT-B-CARDIAC",
                consciousness_status="ALERT",
                breathing_status="ABNORMAL",
                reported_symptoms=["chest pain", "cardiac distress"],
                vital_signs={"spo2": 88, "hr": 135},
                assessment_source="SIM_CARDIAC_ASSESSMENT",
                clinical_review_status="CLINICAL_REVIEW_RECORDED",
                notes="Hypothetical cardiac concern supplied for simulation matching only.",
            ),
            actor="sim_cardiac_responder",
        )
        rec_b = recommend_hospitals_for_incident(
            db,
            incident_id=sc_b_incident.id,
            override_specialties=["CARDIAC_CARE"],
            override_facilities=["cardiac_icu"],
            override_require_icu=True,
            override_reason="Hypothetical cardiac emergency assessment scenario",
            settings=offline_settings,
            matching_engine=matcher,
        )

        # SCENARIO C — MULTIPLE TRAUMA (Module 4 Scenario B + confirmed trauma assessment)
        sc_c = run_scenario_b_multiple_trauma(db)
        submit_patient_assessment(
            db,
            incident_id=sc_c["incident_id"],
            payload=PatientAssessmentInput(
                patient_reference="SIM-PAT-C1",
                consciousness_status="CONFUSED",
                breathing_status="LABORED",
                major_visible_bleeding="SEVERE",
                entrapment_status="TRAPPED",
                vital_signs={"sbp": 86, "hr": 124},
                assessment_source="SIM_TRAUMA_TEAM",
                clinical_review_status="CLINICAL_REVIEW_RECORDED",
            ),
            actor="sim_trauma_team",
        )
        rec_c = recommend_hospitals_for_incident(
            db,
            incident_id=sc_c["incident_id"],
            settings=offline_settings,
            matching_engine=matcher,
        )

        # SCENARIO D — NEAREST HOSPITAL IS NOT SUITABLE
        # In Scenario A (lat=12.97165, lon=77.59465), SIM-HOSP-01 is closest (~0.17 km) but excluded
        # while farther SIM-HOSP-02 Neuro Trauma Centre wins!
        nearest_excluded_d = next(
            (e for e in rec_a["excluded_hospitals"] if "SIM-HOSP-01" in e["name"]),
            None,
        )

        # SCENARIO E — UNKNOWN AVAILABILITY (SIM-HOSP-05 shows UNKNOWN ICU & never claims available)
        hosp_05_eval = next(
            (e for e in rec_a["excluded_hospitals"] if "SIM-HOSP-05" in e["name"]),
            None,
        )

        # SCENARIO F — NO SUITABLE HOSPITAL (burn care requirement with no burn unit in network)
        rec_f = recommend_hospitals_for_incident(
            db,
            incident_id=sc_c["incident_id"],
            override_specialties=["BURNS_CARE"],
            override_facilities=["burn_treatment_facilities"],
            override_require_icu=True,
            override_reason="Burn trauma scenario with no burn facility available",
            settings=offline_settings,
            matching_engine=matcher,
        )

        # SCENARIO G — HOSPITAL REJECTS PRE-ALERT -> reconsider alternatives & change destination
        respond_to_pre_alert(
            db,
            alert_id=alert_a.id,
            response_status="REJECTED",
            actor="sim_neuro_coordinator",
            reason="Neuro ICU beds suddenly occupied by incoming emergency surgery.",
            settings=offline_settings,
        )
        # Re-run recommendation with offline matcher after rejection
        rec_g_reconsidered = recommend_hospitals_for_incident(
            db,
            incident_id=sc_a["incident_id"],
            settings=offline_settings,
            matching_engine=matcher,
        )
        alt_hosp_id = rec_g_reconsidered["recommended_hospital"]["hospital_id"]
        new_alert_g = change_destination(
            db,
            incident_id=sc_a["incident_id"],
            new_hospital_id=alt_hosp_id,
            reason="Redirecting after SIM-HOSP-02 rejected pre-alert",
            actor="sim_dispatcher",
            settings=offline_settings,
        )
        send_pre_alert(db, alert_id=new_alert_g.id, actor="sim_dispatcher")
        respond_to_pre_alert(
            db,
            alert_id=new_alert_g.id,
            response_status="ACCEPTED",
            actor="sim_multispecialty_coordinator",
            settings=offline_settings,
        )
        arrival_g = confirm_hospital_arrival(db, incident_id=sc_a["incident_id"], actor="sim_dispatcher")
        handover_g = get_hospital_handover_packet(db, sc_a["incident_id"])

        # SCENARIO H — STALE HOSPITAL INFORMATION (SIM-HOSP-06 has 2-hour-old availability)
        rec_h = recommend_hospitals_for_incident(
            db,
            incident_id=sc_c["incident_id"],
            override_specialties=["GENERAL_EMERGENCY"],
            override_facilities=[],
            override_require_icu=False,
            override_reason="Baseline general emergency check showing stale readiness penalty",
            settings=offline_settings,
            matching_engine=matcher,
        )
        stale_cand_h = next(
            (
                c for c in ([rec_h["recommended_hospital"]] + rec_h["alternative_hospitals"])
                if c and "SIM-HOSP-06" in c["name"]
            ),
            None,
        )

        return {
            "simulation_notice": SIMULATION_NOTICE,
            "seeded_hospitals_count": len(hospitals),
            "scenarios": {
                "scenario_a_head_injury": {
                    "recommended_hospital": rec_a["recommended_hospital"]["name"] if rec_a["recommended_hospital"] else None,
                    "required_specialties": rec_a["required_specialties"],
                    "pre_alert_status": alert_a.status,
                },
                "scenario_b_cardiac": {
                    "recommended_hospital": rec_b["recommended_hospital"]["name"] if rec_b["recommended_hospital"] else None,
                    "required_specialties": rec_b["required_specialties"],
                },
                "scenario_c_multiple_trauma": {
                    "recommended_hospital": rec_c["recommended_hospital"]["name"] if rec_c["recommended_hospital"] else None,
                    "required_specialties": rec_c["required_specialties"],
                    "required_facilities": rec_c["required_facilities"],
                },
                "scenario_d_nearest_unsuitable": {
                    "nearest_excluded": nearest_excluded_d["name"] if nearest_excluded_d else None,
                    "nearest_exclusion_reasons": nearest_excluded_d["exclusion_reasons"] if nearest_excluded_d else [],
                    "selected_farther": rec_a["recommended_hospital"]["name"] if rec_a["recommended_hospital"] else None,
                },
                "scenario_e_unknown_availability": {
                    "hospital": hosp_05_eval["name"] if hosp_05_eval else None,
                    "availability_status": hosp_05_eval["availability_status"] if hosp_05_eval else {},
                    "freshness_state": hosp_05_eval["freshness_state"] if hosp_05_eval else None,
                },
                "scenario_f_no_suitable_hospital": {
                    "status": rec_f["status"],
                    "recommended_hospital": rec_f["recommended_hospital"],
                    "explanation_summary": rec_f["explanation_summary"],
                },
                "scenario_g_rejection_and_reroute": {
                    "reconsidered_hospital": rec_g_reconsidered["recommended_hospital"]["name"] if rec_g_reconsidered["recommended_hospital"] else None,
                    "new_alert_status": new_alert_g.status,
                    "arrival_status": arrival_g["status"],
                    "handover_hospital": handover_g["hospital_coordination"]["selected_hospital_name"],
                },
                "scenario_h_stale_information": {
                    "stale_hospital": stale_cand_h["name"] if stale_cand_h else None,
                    "freshness_state": stale_cand_h["freshness_state"] if stale_cand_h else None,
                    "availability_confidence": stale_cand_h["availability_confidence"] if stale_cand_h else None,
                    "freshness_score": stale_cand_h["freshness_score"] if stale_cand_h else None,
                    "availability_status": stale_cand_h["availability_status"] if stale_cand_h else {},
                },
            },
        }


if __name__ == "__main__":
    print(json.dumps(run_all_hospital_scenarios(), indent=2, default=str))
