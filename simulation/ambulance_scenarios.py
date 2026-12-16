"""Repeatable Module 5 ambulance fleet seeding & allocation simulation scenarios A-E.

NOTE:
All fleet units and scenarios here are explicitly labeled SIMULATION and use
simulated locations, equipment, crew registries, and offline/fallback routing
when deterministic testing is enabled.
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

from ai.ambulance_matching import AmbulanceMatchingEngine, DispatchRankingConfig
from ai.capability_registry import DEFAULT_CAPABILITY_PROFILES, EQUIPMENT_CATALOG
from backend.app.config import Settings
from backend.app.database import Base
from backend.app.models import Ambulance, PatientAssessment
from backend.app.schemas.ambulance import (
    AmbulanceAvailability,
    AmbulanceCategory,
    AmbulanceCreateRequest,
    CrewMemberInput,
    EquipmentItemInput,
)
from backend.app.services.ambulance_service import register_ambulance
from backend.app.services.dispatch_service import (
    approve_dispatch,
    recommend_ambulance_for_incident,
)
from backend.app.services.routing_service import estimate_road_route
from simulation.seed_data import run_scenario_a_head_injury, run_scenario_b_multiple_trauma

SIMULATION_NOTICE = "SIMULATION FLEET DATA — Not real ambulances, live availability, or live traffic ETAs."


def _equipment_for_category(category: str, exclude: tuple[str, ...] = ()) -> List[EquipmentItemInput]:
    """Build EquipmentItemInput entries for a category from the registry catalog."""
    prof = DEFAULT_CAPABILITY_PROFILES[category]
    codes = list(prof.mandatory_equipment) + list(prof.recommended_equipment)
    return [
        EquipmentItemInput(
            equipment_code=code,
            display_name=EQUIPMENT_CATALOG.get(code, code),
            quantity=1,
            is_operational=True,
            is_verified=True,
        )
        for code in codes
        if code not in exclude
    ]


def _crew_for_category(category: str) -> List[CrewMemberInput]:
    """Build verified on-duty crew members for a category."""
    if category == "BLS":
        return [
            CrewMemberInput(
                staff_name="SIM-EMT-1",
                role_code="EMT",
                qualification_label="Certified Emergency Medical Technician (SIMULATION)",
            )
        ]
    if category == "ALS":
        return [
            CrewMemberInput(
                staff_name="SIM-PARAMEDIC-1",
                role_code="PARAMEDIC",
                qualification_label="Licensed Paramedic (SIMULATION)",
            ),
            CrewMemberInput(
                staff_name="SIM-ALS-TECH-1",
                role_code="ALS_TRAINED",
                qualification_label="ALS Airway & Cardiac Provider (SIMULATION)",
            ),
        ]
    return [
        CrewMemberInput(
            staff_name="SIM-CCT-DOC-1",
            role_code="CCT_SPECIALIST",
            qualification_label="Critical Care Transport Clinician (SIMULATION)",
        ),
        CrewMemberInput(
            staff_name="SIM-CCT-PARA-1",
            role_code="PARAMEDIC",
            qualification_label="Critical Care Paramedic (SIMULATION)",
        ),
    ]


def seed_demo_ambulance_fleet(db: Session) -> List[Ambulance]:
    """Seed 2 BLS, 2 ALS, and 2 CCT simulation ambulances with varied locations, crew, and states."""
    now = datetime.now(timezone.utc)
    fleet_specs = [
        # 2 BLS units
        AmbulanceCreateRequest(
            vehicle_registration="SIM-BLS-01",
            category=AmbulanceCategory.BLS,
            latitude=12.9722,
            longitude=77.5952,
            operating_region="CENTRAL-NORTH",
            availability=AmbulanceAvailability.AVAILABLE,
            last_location_update=now - timedelta(seconds=25),
            is_simulation=True,
            equipment_items=_equipment_for_category("BLS"),
            crew_members=_crew_for_category("BLS"),
        ),
        AmbulanceCreateRequest(
            vehicle_registration="SIM-BLS-02",
            category=AmbulanceCategory.BLS,
            latitude=12.9400,
            longitude=77.6200,
            operating_region="SOUTH-EAST",
            availability=AmbulanceAvailability.OUT_OF_SERVICE,
            last_location_update=now - timedelta(minutes=15),
            is_simulation=True,
            equipment_items=_equipment_for_category("BLS"),
            crew_members=_crew_for_category("BLS"),
        ),
        # 2 ALS units
        AmbulanceCreateRequest(
            vehicle_registration="SIM-ALS-01",
            category=AmbulanceCategory.ALS,
            latitude=12.9900,
            longitude=77.6100,
            operating_region="CENTRAL-NORTH",
            availability=AmbulanceAvailability.AVAILABLE,
            last_location_update=now - timedelta(seconds=40),
            is_simulation=True,
            equipment_items=_equipment_for_category("ALS"),
            crew_members=_crew_for_category("ALS"),
        ),
        AmbulanceCreateRequest(
            vehicle_registration="SIM-ALS-02",
            category=AmbulanceCategory.ALS,
            latitude=12.9520,
            longitude=77.6300,
            operating_region="SOUTH-EAST",
            availability=AmbulanceAvailability.AVAILABLE,
            # Missing defibrillator -> incomplete ALS equipment registry for demo!
            last_location_update=now - timedelta(seconds=30),
            is_simulation=True,
            equipment_items=_equipment_for_category("ALS", exclude=("defibrillator",)),
            crew_members=_crew_for_category("ALS"),
        ),
        # 2 CCT units
        AmbulanceCreateRequest(
            vehicle_registration="SIM-CCT-01",
            category=AmbulanceCategory.CCT,
            latitude=13.0050,
            longitude=77.6250,
            operating_region="METRO-HUB",
            availability=AmbulanceAvailability.AVAILABLE,
            last_location_update=now - timedelta(seconds=20),
            is_simulation=True,
            equipment_items=_equipment_for_category("CCT"),
            crew_members=_crew_for_category("CCT"),
        ),
        AmbulanceCreateRequest(
            vehicle_registration="SIM-CCT-02",
            category=AmbulanceCategory.CCT,
            latitude=12.9680,
            longitude=77.5900,
            operating_region="CENTRAL-WEST",
            availability=AmbulanceAvailability.AVAILABLE,
            # Stale GPS update (> 5 minutes old)
            last_location_update=now - timedelta(minutes=22),
            is_simulation=True,
            equipment_items=_equipment_for_category("CCT"),
            crew_members=_crew_for_category("CCT"),
        ),
    ]
    return [register_ambulance(db, spec, actor="simulation_seeder") for spec in fleet_specs]


def _offline_matching_engine() -> AmbulanceMatchingEngine:
    """Use deterministic offline routing fallback for repeatable simulation outputs."""
    offline_settings = Settings(osrm_enabled=False)
    return AmbulanceMatchingEngine(
        config=DispatchRankingConfig(),
        route_estimator=lambda lat1, lon1, lat2, lon2: estimate_road_route(
            lat1, lon1, lat2, lon2, settings=offline_settings, use_cache=False
        ),
    )


def run_all_ambulance_scenarios() -> Dict[str, Any]:
    """Execute Module 5 Scenarios A-E deterministically on an isolated SQLite DB."""
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(bind=engine)
    session_local = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)
    offline_settings = Settings(osrm_enabled=False)

    with session_local() as db:
        fleet = seed_demo_ambulance_fleet(db)
        matcher = _offline_matching_engine()

        # SCENARIO A — POSSIBLE HEAD INJURY (Module 4 Scenario A)
        sc_a_m4 = run_scenario_a_head_injury(db)
        rec_a = recommend_ambulance_for_incident(
            db,
            incident_id=sc_a_m4["incident_id"],
            requested_by="simulation_operator",
            settings=offline_settings,
            matching_engine=matcher,
        )

        # SCENARIO B — POSSIBLE MULTIPLE TRAUMA (Module 4 Scenario B)
        sc_b_m4 = run_scenario_b_multiple_trauma(db)
        rec_b = recommend_ambulance_for_incident(
            db,
            incident_id=sc_b_m4["incident_id"],
            requested_by="simulation_operator",
            settings=offline_settings,
            matching_engine=matcher,
        )

        # SCENARIO C — NEAREST AMBULANCE IS NOT SUITABLE (nearby BLS vs farther ALS)
        # Approve Scenario A first? No, keep Scenario C independent by resetting or evaluating directly!
        rec_c = recommend_ambulance_for_incident(
            db,
            incident_id=sc_a_m4["incident_id"],
            requested_by="simulation_c_check",
            settings=offline_settings,
            matching_engine=matcher,
        )
        # Now demonstrate approval requires dispatcher & reserves SIM-ALS-01
        approved_c = approve_dispatch(
            db,
            dispatch_id=rec_c["dispatch_id"],
            actor="sim_dispatcher_01",
            notes="Verified ALS requirement and approved SIM-ALS-01",
        )

        # SCENARIO D — NO SUITABLE AMBULANCE (confirmed CCT critical need when CCT units unavailable/ineligible)
        # Mark both CCT units OUT_OF_SERVICE and add confirmed critical respiratory/neuro assessment
        for amb in fleet:
            if amb.category == "CCT":
                amb.availability = "OUT_OF_SERVICE"
        db.add(
            PatientAssessment(
                incident_id=sc_b_m4["incident_id"],
                patient_reference="SIM-PAT-B1",
                consciousness_status="UNRESPONSIVE",
                breathing_status="ABNORMAL",
                major_visible_bleeding="SEVERE",
                entrapment_status="TRAPPED",
                vital_signs={"spo2": 84, "hr": 128},
                assessment_source="SIM_RESPONDER",
            )
        )
        db.commit()
        rec_d = recommend_ambulance_for_incident(
            db,
            incident_id=sc_b_m4["incident_id"],
            requested_by="simulation_d_check",
            settings=offline_settings,
            matching_engine=matcher,
        )

        # SCENARIO E — STALE LOCATION (reactivate SIM-CCT-02 with 22-minute-old GPS)
        cct_stale = next(a for a in fleet if a.vehicle_number == "SIM-CCT-02")
        cct_stale.availability = "AVAILABLE"
        db.commit()
        rec_e = recommend_ambulance_for_incident(
            db,
            incident_id=sc_b_m4["incident_id"],
            requested_by="simulation_e_check",
            settings=offline_settings,
            matching_engine=matcher,
        )

        result = {
            "simulation_notice": SIMULATION_NOTICE,
            "seeded_fleet_count": len(fleet),
            "scenarios": {
                "scenario_a_head_injury": {
                    "required_type": rec_a["required_ambulance_type"],
                    "status": rec_a["status"],
                    "recommended": rec_a["recommended_ambulance"]["vehicle_registration"] if rec_a["recommended_ambulance"] else None,
                    "alternatives": [a["vehicle_registration"] for a in rec_a["alternative_eligible_ambulances"]],
                    "excluded_count": len(rec_a["excluded_ambulances"]),
                    "human_approval_status": rec_a["human_approval_status"],
                },
                "scenario_b_multiple_trauma": {
                    "required_type": rec_b["required_ambulance_type"],
                    "recommended": rec_b["recommended_ambulance"]["vehicle_registration"] if rec_b["recommended_ambulance"] else None,
                    "excluded": [
                        {"vehicle": e["vehicle_registration"], "reasons": e["exclusion_reasons"]}
                        for e in rec_b["excluded_ambulances"]
                    ],
                },
                "scenario_c_nearest_unsuitable": {
                    "nearest_excluded_bls": next(
                        (e for e in rec_c["excluded_ambulances"] if e["vehicle_registration"] == "SIM-BLS-01"),
                        None,
                    ),
                    "selected_farther_als": rec_c["recommended_ambulance"],
                    "approved_dispatch_status": approved_c.status,
                },
                "scenario_d_no_suitable_ambulance": {
                    "required_type": rec_d["required_ambulance_type"],
                    "status": rec_d["status"],
                    "recommended": rec_d["recommended_ambulance"],
                    "human_approval_status": rec_d["human_approval_status"],
                    "explanation_summary": rec_d["explanation_summary"],
                },
                "scenario_e_stale_location": {
                    "recommended": rec_e["recommended_ambulance"],
                    "confidence_and_limitations": rec_e["confidence_and_limitations"],
                },
            },
        }
    engine.dispose()
    return result


if __name__ == "__main__":
    print(json.dumps(run_all_ambulance_scenarios(), indent=2, default=str))
