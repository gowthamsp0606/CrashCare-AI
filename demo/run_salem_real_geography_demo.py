"""Reproducible CrashCare AI Module 9 End-to-End Real-Geography Demo (Salem, Tamil Nadu).

Demonstrates the complete coordination pipeline using REAL OpenStreetMap Overpass,
Nominatim reverse geocoding, and OSRM road routing around Salem, TN (11.6643, 78.1460)
combined with clearly labeled SIMULATION ambulances, hospital registry capability profiles,
and multi-source IoT/Witness/CCTV evidence.

Usage:
    python demo/run_salem_real_geography_demo.py --base-url http://127.0.0.1:8009 --admin-token <token>
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List

import httpx

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from ai.capability_registry import DEFAULT_CAPABILITY_PROFILES, EQUIPMENT_CATALOG

SALEM_LAT = 11.6643
SALEM_LON = 78.1460
LOG_PATH = PROJECT_ROOT / "reports" / "salem_e2e_demo_log.json"


def _eq_payload(cat: str) -> List[Dict[str, Any]]:
    prof = DEFAULT_CAPABILITY_PROFILES[cat]
    return [
        {
            "equipment_code": code,
            "display_name": EQUIPMENT_CATALOG.get(code, code),
            "quantity": 1,
            "is_operational": True,
            "is_verified": True,
        }
        for code in list(prof.mandatory_equipment) + list(prof.recommended_equipment)
    ]


def _crew_payload(cat: str) -> List[Dict[str, Any]]:
    if cat == "BLS":
        roles = [("Salem EMT-1 (SIM)", "EMT", "Certified EMT")]
    elif cat == "ALS":
        roles = [
            ("Salem Paramedic-1 (SIM)", "PARAMEDIC", "Registered Paramedic"),
            ("Salem ALS-Tech-1 (SIM)", "ALS_TRAINED", "ALS Certified Technician"),
        ]
    else:
        roles = [
            ("Salem CCT-MD (SIM)", "CCT_SPECIALIST", "Critical Care Physician"),
            ("Salem Paramedic-2 (SIM)", "PARAMEDIC", "Registered Paramedic"),
        ]
    return [
        {
            "staff_name": name,
            "role_code": role,
            "qualification_label": label,
            "is_verified": True,
            "is_on_duty": True,
        }
        for name, role, label in roles
    ]


def ensure_salem_fleet(client: httpx.Client) -> Dict[str, Any]:
    existing = client.get("/api/v1/ambulances").json()
    by_reg = {a.get("vehicle_registration") or a.get("vehicle_number"): a for a in existing}

    desired = [
        ("TN-30-SIM-BLS", "BLS", 11.6649, 78.1466),   # Very near Salem incident, lacks ALS
        ("TN-30-SIM-ALS", "ALS", 11.6790, 78.1320),   # Slightly farther (~2.5 km), ALS capable
    ]
    created_or_reused = []
    for reg, cat, lat, lon in desired:
        if reg in by_reg:
            created_or_reused.append(by_reg[reg])
            continue
        r = client.post(
            "/api/v1/ambulances",
            json={
                "vehicle_registration": reg,
                "category": cat,
                "latitude": lat,
                "longitude": lon,
                "operating_region": "Salem, Tamil Nadu",
                "availability": "AVAILABLE",
                "is_simulation": True,
                "equipment_items": _eq_payload(cat),
                "crew_members": _crew_payload(cat),
            },
        )
        r.raise_for_status()
        created_or_reused.append(r.json())
    return {"units": [u.get("vehicle_registration") or u.get("vehicle_number") for u in created_or_reused]}


def ensure_salem_verified_hospital(client: httpx.Client, headers: Dict[str, str]) -> Dict[str, Any]:
    existing = client.get("/api/v1/hospitals").json()
    target_name = "Salem Verified Neuro Trauma Centre (SIMULATION)"
    match = next((h for h in existing if h.get("name") == target_name), None)
    if match:
        # Refresh availability timestamp so stale check passes honestly in demo
        client.post(
            f"/api/v1/hospitals/{match['id']}/availability",
            json={
                "ed_readiness": "VERIFIED_AVAILABLE",
                "icu_availability": "VERIFIED_AVAILABLE",
                "neuro_icu_availability": "VERIFIED_AVAILABLE",
                "cardiac_icu_availability": "VERIFIED_AVAILABLE",
                "operating_theatre_readiness": "VERIFIED_AVAILABLE",
                "specialist_availability": "VERIFIED_AVAILABLE",
                "blood_bank_readiness": "VERIFIED_AVAILABLE",
                "incoming_acceptance_status": "ACCEPTING",
                "verification_state": "VERIFIED_AVAILABLE",
                "source": "SIMULATION_REGISTRY",
            },
            headers=headers,
        ).raise_for_status()
        return match

    payload = {
        "name": target_name,
        "address": "Omalur Main Road, Five Roads, Salem, Tamil Nadu 636004",
        "latitude": 11.6745,
        "longitude": 78.1355,
        "hospital_type": "NEURO_TRAUMA_CENTRE",
        "ed_status": "OPEN",
        "operating_status": "OPERATIONAL",
        "is_simulation": True,
        "specialties": [
            {
                "specialty_code": s,
                "verification_status": "VERIFIED_AVAILABLE",
                "availability_status": "VERIFIED_AVAILABLE",
                "specialist_available": "VERIFIED_AVAILABLE",
            }
            for s in ("GENERAL_EMERGENCY", "TRAUMA_CARE", "NEUROSURGERY", "INTENSIVE_CARE")
        ],
        "facilities": [
            {
                "facility_code": fc,
                "facility_name": fn,
                "verification_status": "VERIFIED_AVAILABLE",
                "availability_status": "VERIFIED_AVAILABLE",
            }
            for fc, fn in (
                ("ct_imaging", "CT Imaging"),
                ("neuro_icu", "Neuro ICU"),
                ("icu", "General ICU"),
                ("emergency_operating_theatre", "Emergency Operating Theatre"),
            )
        ],
        "availability": {
            "ed_readiness": "VERIFIED_AVAILABLE",
            "icu_availability": "VERIFIED_AVAILABLE",
            "neuro_icu_availability": "VERIFIED_AVAILABLE",
            "cardiac_icu_availability": "VERIFIED_AVAILABLE",
            "operating_theatre_readiness": "VERIFIED_AVAILABLE",
            "specialist_availability": "VERIFIED_AVAILABLE",
            "blood_bank_readiness": "VERIFIED_AVAILABLE",
            "incoming_acceptance_status": "ACCEPTING",
            "verification_state": "VERIFIED_AVAILABLE",
            "source": "SIMULATION_REGISTRY",
        },
    }
    res = client.post("/api/v1/hospitals", json=payload)
    res.raise_for_status()
    return res.json()


def run_demo(base_url: str, admin_token: str) -> None:
    headers = {"X-Admin-Token": admin_token}
    tag = uuid.uuid4().hex[:6]
    t0 = (datetime.now(timezone.utc) - timedelta(seconds=30)).isoformat()
    out: Dict[str, Any] = {"base_url": base_url, "scenario_tag": tag, "stages": {}}

    with httpx.Client(base_url=base_url, timeout=45.0) as client:
        out["stages"]["1_health"] = client.get("/health").json()
        out["stages"]["2_regions"] = client.get("/api/v1/geo/regions").json()
        out["stages"]["3_salem_fleet"] = ensure_salem_fleet(client)
        verified_hosp = ensure_salem_verified_hospital(client, headers)
        out["stages"]["4_salem_verified_hospital_id"] = verified_hosp["id"]

        # 5. Ingest Salem IoT + Witness evidence cleanly (never bypassing ingestion)
        iot = client.post(
            "/api/v1/events/iot",
            json={
                "device_id": f"SALEM-IOT-{tag}",
                "scenario": "POSSIBLE_COLLISION",
                "event_timestamp": t0,
                "latitude": SALEM_LAT,
                "longitude": SALEM_LON,
                "location_accuracy_meters": 8.0,
                "accelerometer": {"x": -6.1, "y": 2.9, "z": 1.6},
                "gyroscope": {"x": 38.0, "y": -45.0, "z": 62.0},
                "impact_magnitude": 6.9,
                "emergency_button": False,
                "battery_level": 91.0,
                "signal_strength": -67.0,
                "is_simulation": True,
            },
        )
        iot.raise_for_status()

        wit = client.post(
            "/api/v1/events/witness",
            data={
                "description": (
                    f"[SIMULATION {tag}] Two-wheeler and car crash near Salem Arisipalayam flyover; "
                    "rider unconscious with minor head laceration."
                ),
                "event_category": "POSSIBLE_COLLISION",
                "event_time": t0,
                "latitude": str(SALEM_LAT + 0.0002),
                "longitude": str(SALEM_LON + 0.0002),
                "location_description": "Salem Arisipalayam NH-44 Flyover (SIMULATION)",
            },
        )
        wit.raise_for_status()
        out["stages"]["5_evidence"] = {"iot": iot.json(), "witness": wit.json()}

        # 6. Evidence Fusion & Human Approval -> creates Incident with Injury Intelligence
        iot_ev_id = out["stages"]["5_evidence"]["iot"]["evidence_id"]
        wit_ev_id = out["stages"]["5_evidence"]["witness"]["evidence_id"]
        fusion = client.post(
            "/api/v1/intelligence/fusion/run",
            json={"evidence_ids": [iot_ev_id, wit_ev_id]},
        ).json()
        proposals = fusion.get("proposals") or client.get("/api/v1/intelligence/fusion/proposals?status=PENDING_REVIEW").json()
        target_prop = proposals[0] if proposals else None
        assert target_prop is not None, "Expected a pending Salem fusion proposal"

        approved = client.post(
            f"/api/v1/intelligence/fusion/proposals/{target_prop['proposal_id']}/approve",
            json={"reason": "Approved Salem NH-44 demo multi-source correlation"},
            headers=headers,
        )
        approved.raise_for_status()
        inc_id = approved.json()["incident_id"]
        out["stages"]["6_fusion_approved_incident_id"] = inc_id

        # 7. Authorized responder clinical assessment (confirms head injury & need for CT/Neuro ICU)
        assess = client.post(
            f"/api/v1/intelligence/incidents/{inc_id}/assess",
            json={
                "patient_reference": f"SALEM-PAT-{tag}",
                "consciousness_status": "UNRESPONSIVE",
                "breathing_status": "LABORED",
                "major_visible_bleeding": "NONE",
                "suspected_injury_areas": ["Head"],
                "entrapment_status": "NOT_TRAPPED",
                "reported_symptoms": ["unresponsive on scene", "suspected head strike"],
                "assessment_source": "SIM_PARAMEDIC_ON_SCENE",
                "clinical_review_status": "CLINICAL_REVIEW_RECORDED",
            },
            headers=headers,
        )
        assess.raise_for_status()
        intel = client.get(f"/api/v1/intelligence/incidents/{inc_id}").json()
        out["stages"]["7_injury_intelligence"] = {
            "urgency_flag": intel.get("urgency_flag"),
            "injury_concerns": intel.get("injury_concerns"),
            "missing_information": intel.get("missing_information"),
        }

        # 8. Ambulance capability-first recommendation & dispatcher approval
        amb_rec = client.post(f"/api/v1/dispatch/incidents/{inc_id}/recommend")
        amb_rec.raise_for_status()
        amb_json = amb_rec.json()
        out["stages"]["8_ambulance_matching"] = {
            "status": amb_json.get("status"),
            "recommended": amb_json.get("recommended_ambulance"),
            "excluded_reasons": [
                {"unit": e.get("vehicle_registration"), "origin": e.get("data_origin"), "reasons": e.get("exclusion_reasons")}
                for e in amb_json.get("excluded_ambulances", [])
            ],
        }
        rec_unit = amb_json.get("recommended_ambulance")
        if rec_unit and amb_json.get("dispatch_id"):
            disp_app = client.post(
                f"/api/v1/dispatch/{amb_json['dispatch_id']}/approve",
                json={
                    "ambulance_id": rec_unit["ambulance_id"],
                    "notes": "Approved ALS over nearer BLS in Salem demo",
                },
                headers=headers,
            )
            disp_app.raise_for_status()
            out["stages"]["8_dispatch_approved"] = disp_app.json()

        # 9. Real-Geography Coordination (OSM cached Salem hospitals + live OSRM routes + Nominatim)
        geo = client.get(
            f"/api/v1/hospital-matching/incidents/{inc_id}/real-geography",
            params={
                "delta_deg": 0.05,
                "limit": 12,
                "refresh_osm": False,
                "reverse_geocode_incident": True,
                "include_osrm_routes": True,
            },
        )
        geo.raise_for_status()
        geo_json = geo.json()
        out["stages"]["9_real_geography"] = {
            "status": geo_json.get("status"),
            "bbox": geo_json.get("bbox"),
            "osm_mapped_count": geo_json.get("osm_mapped_count"),
            "eligible_verified_count": geo_json.get("eligible_verified_count"),
            "location_context": geo_json.get("location_context"),
            "top_candidates": [
                {
                    "name": c["name"],
                    "osm_source_id": c["osm_source_id"],
                    "eligible": c["eligible"],
                    "readiness_status": c["readiness_status"],
                    "osrm_distance_km": c["osrm_distance_km"],
                    "osrm_estimated_travel_time_min": c["osrm_estimated_travel_time_min"],
                    "route_calculation_status": c["route_calculation_status"],
                    "unknown_specialties": c["unknown_specialties"],
                }
                for c in geo_json.get("candidates", [])[:6]
            ],
        }

        # 10. Hospital recommendation -> Dispatcher rejection audit -> Dispatcher selection -> Handover
        hrec = client.post(f"/api/v1/hospital-matching/incidents/{inc_id}/recommend")
        hrec.raise_for_status()
        rej = client.post(
            f"/api/v1/hospital-matching/incidents/{inc_id}/reject",
            json={"hospital_id": verified_hosp["id"], "reason": "Verifying Neuro ICU bed slot before lock-in"},
            headers=headers,
        )
        rej.raise_for_status()
        sel = client.post(
            f"/api/v1/hospital-matching/incidents/{inc_id}/select",
            json={"hospital_id": verified_hosp["id"], "reason": "Confirmed Salem Neuro Trauma Centre (SIMULATION) readiness"},
            headers=headers,
        )
        sel.raise_for_status()

        handover = client.get(f"/api/v1/hospital-matching/incidents/{inc_id}/handover")
        handover.raise_for_status()
        hjson = handover.json()
        out["stages"]["10_handover"] = {
            "location_context": hjson.get("location_context"),
            "ambulance_coordination": hjson.get("ambulance_coordination"),
            "hospital_coordination": hjson.get("hospital_coordination"),
        }

    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    LOG_PATH.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"Salem Real-Geography E2E Demo completed cleanly! Incident ID = {out['stages']['6_fusion_approved_incident_id']}")
    print(f"Address: {(out['stages']['9_real_geography']['location_context'] or {}).get('address')}")
    print(f"OSM mapped hospitals evaluated: {out['stages']['9_real_geography']['osm_mapped_count']}")
    print(f"Eligible verified hospitals: {out['stages']['9_real_geography']['eligible_verified_count']}")
    print(f"Handover selected hospital: {(out['stages']['10_handover']['hospital_coordination'] or {}).get('selected_hospital_name')}")
    print(f"Log saved to {LOG_PATH}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8009")
    parser.add_argument("--admin-token", default=os.getenv("ADMIN_ACCESS_TOKEN", ""))
    args = parser.parse_args()
    if not args.admin_token:
        raise SystemExit("Pass --admin-token or set ADMIN_ACCESS_TOKEN for authorized dispatcher steps.")
    run_demo(args.base_url.rstrip("/"), args.admin_token)
