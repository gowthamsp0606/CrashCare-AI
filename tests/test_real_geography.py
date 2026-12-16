"""Automated tests for Module 9: Real-Geography Emergency Coordination (Salem, Coimbatore, etc.)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict
from unittest.mock import MagicMock, patch

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from backend.app.config import get_settings
from backend.app.models import (
    Ambulance,
    Hospital,
    HospitalAvailability,
    HospitalFacility,
    HospitalSpecialty,
    Incident,
    IncidentIntelligence,
    PatientAssessment,
)
from backend.app.services.routing_service import route_cache


def _mock_json_response(status_code: int, payload: Dict[str, Any]) -> MagicMock:
    resp = MagicMock()
    resp.status_code = status_code
    resp.headers = {"content-type": "application/json"}
    resp.text = str(payload)
    resp.json.return_value = payload
    if status_code >= 400:
        req = httpx.Request("GET", "https://example.test")
        resp.raise_for_status.side_effect = httpx.HTTPStatusError(
            f"HTTP {status_code}", request=req, response=resp
        )
    else:
        resp.raise_for_status.return_value = None
    return resp


def _seed_incident(db_session: Session, lat: float, lon: float, icd_type: str = "HEAD_INJURY_CRASH") -> Incident:
    inc = Incident(
        incident_type=icd_type,
        latitude=lat,
        longitude=lon,
        priority="HIGH",
        status="OPEN",
        simulation_mode=True,
    )
    db_session.add(inc)
    db_session.flush()
    db_session.add(
        IncidentIntelligence(
            incident_id=inc.id,
            urgency_flag="HIGH_PRIORITY_CLINICAL_REVIEW",
            urgency_reasons=["Confirmed head trauma concern"],
            injury_concerns=[{"category": "POSSIBLE_HEAD_INJURY"}],
            missing_information=[],
            conflicting_observations=[],
            confirmed_observations=["Head strike confirmed by paramedic"],
            reported_observations=[],
            inferred_observations=[],
            clinical_review_status="CLINICAL_REVIEW_RECORDED",
            medical_safety_disclaimer="Not diagnostic.",
        )
    )
    db_session.add(
        PatientAssessment(
            incident_id=inc.id,
            patient_reference=f"PAT-{inc.id}",
            consciousness_status="UNRESPONSIVE",
            breathing_status="LABORED",
            suspected_injury_areas=["Head"],
            assessment_source="SIM_PARAMEDIC",
            clinical_review_status="CLINICAL_REVIEW_RECORDED",
        )
    )
    db_session.commit()
    db_session.refresh(inc)
    return inc


def test_salem_default_regions_missing_coords_and_no_hospitals(
    client: TestClient,
    db_session: Session,
) -> None:
    """Test Salem default region config, Coimbatore/Chennai presets, invalid coords, and empty discovery."""
    reg = client.get("/api/v1/geo/regions")
    assert reg.status_code == 200
    rdata = reg.json()
    assert "Salem" in rdata["default_region_name"]
    assert rdata["default_center"]["latitude"] == pytest.approx(11.6643, abs=1e-4)
    codes = {r["region_code"] for r in rdata["regions"]}
    assert {"SALEM", "COIMBATORE", "CHENNAI"}.issubset(codes)

    # Incident with missing/invalid coordinates (0.0, 0.0) -> LOCATION_UNAVAILABLE without inventing coords
    bad_inc = _seed_incident(db_session, 0.0, 0.0, "NO_COORDS_INCIDENT")
    bad_geo = client.get(f"/api/v1/hospital-matching/incidents/{bad_inc.id}/real-geography")
    assert bad_geo.status_code == 200
    assert bad_geo.json()["status"] == "LOCATION_UNAVAILABLE"
    assert bad_geo.json()["location_context"]["valid"] is False
    assert bad_geo.json()["candidates"] == []

    # Valid Salem incident with 0 hospitals returned by Overpass
    salem_inc = _seed_incident(db_session, 11.6643, 78.1460)
    with patch("backend.app.services.overpass_service.httpx.post") as mock_post:
        mock_post.return_value = _mock_json_response(200, {"elements": []})
        empty_res = client.get(
            f"/api/v1/hospital-matching/incidents/{salem_inc.id}/real-geography?refresh_osm=true"
        )
        assert empty_res.status_code == 200
        body = empty_res.json()
        assert body["status"] == "NO_VERIFIED_ELIGIBLE_HOSPITAL"
        assert body["location_context"]["valid"] is True
        assert body["osm_mapped_count"] == 0


def test_salem_verified_trauma_beats_nearer_unknown_osm_plus_dispatch_reject_approve_handover(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Full Module 9 flow: Salem incident, unknown OSM hospital vs farther verified trauma hospital, dispatch approval/rejection, handover."""
    monkeypatch.setenv("ADMIN_ACCESS_TOKEN", "mod9-token")
    get_settings.cache_clear()
    headers = {"X-Admin-Token": "mod9-token"}
    route_cache.clear()

    salem_inc = _seed_incident(db_session, 11.6643, 78.1460)

    # Verified trauma hospital farther away in Salem
    verified_hosp = Hospital(
        hospital_id="SALEM-VERIFIED-NEURO-1",
        name="Salem Verified Neuro Trauma Centre (SIMULATION)",
        address="Omalur Main Road, Salem, TN",
        latitude=11.6820,
        longitude=78.1280,
        hospital_type="NEURO_TRAUMA",
        ed_status="OPEN",
        operating_status="OPERATIONAL",
        data_source="SIMULATION",
        is_simulation=True,
        capabilities=["GENERAL_EMERGENCY", "TRAUMA_CARE", "NEUROSURGERY"],
        readiness_status="VERIFIED_AVAILABLE",
    )
    db_session.add(verified_hosp)
    db_session.flush()
    for code in ("GENERAL_EMERGENCY", "TRAUMA_CARE", "NEUROSURGERY", "INTENSIVE_CARE"):
        db_session.add(
            HospitalSpecialty(
                hospital_id=verified_hosp.id,
                specialty_code=code,
                verification_status="VERIFIED_AVAILABLE",
                availability_status="VERIFIED_AVAILABLE",
                specialist_available="VERIFIED_AVAILABLE",
            )
        )
    for fac in ("ct_imaging", "neuro_icu", "icu", "emergency_operating_theatre"):
        db_session.add(
            HospitalFacility(
                hospital_id=verified_hosp.id,
                facility_code=fac,
                facility_name=fac.replace("_", " ").title(),
                verification_status="VERIFIED_AVAILABLE",
                availability_status="VERIFIED_AVAILABLE",
            )
        )
    db_session.add(
        HospitalAvailability(
            hospital_id=verified_hosp.id,
            ed_readiness="VERIFIED_AVAILABLE",
            icu_availability="VERIFIED_AVAILABLE",
            neuro_icu_availability="VERIFIED_AVAILABLE",
            operating_theatre_readiness="VERIFIED_AVAILABLE",
            specialist_availability="VERIFIED_AVAILABLE",
            incoming_acceptance_status="ACCEPTING",
            icu_beds_available=3,
            last_updated_at=datetime.now(timezone.utc),
            source="SIMULATION",
            verification_state="VERIFIED_AVAILABLE",
        )
    )
    # Nearby ineligible BLS-only ambulance -> NO_SUITABLE_AMBULANCE check
    db_session.add(
        Ambulance(
            vehicle_id="SALEM-BLS-1",
            vehicle_number="TN-30-SIM-BLS",
            vehicle_registration="TN-30-SIM-BLS",
            latitude=11.6650,
            longitude=78.1465,
            availability="AVAILABLE",
            capability="BLS",
            category="BLS",
            operating_region="Salem",
            is_simulation=True,
        )
    )
    db_session.commit()

    # Overpass returns a very close OSM hospital ("Salem General Trauma Name" — must NOT infer trauma from name!)
    salem_osm_payload = {
        "elements": [
            {
                "type": "node",
                "id": 333001,
                "lat": 11.6655,
                "lon": 78.1470,
                "tags": {"name": "OSM Salem Speciality Trauma Clinic", "amenity": "hospital", "emergency": "yes"},
            }
        ]
    }
    osrm_payload = {
        "code": "Ok",
        "routes": [
            {
                "distance": 3450.0,
                "duration": 310.0,
                "geometry": {"type": "LineString", "coordinates": [[78.1460, 11.6643], [78.1280, 11.6820]]},
            }
        ],
    }

    with patch("backend.app.services.overpass_service.httpx.post") as mock_post, patch(
        "backend.app.services.osrm_service.httpx.get"
    ) as mock_get, patch("backend.app.services.routing_service.httpx.get") as mock_route_get:
        mock_post.return_value = _mock_json_response(200, salem_osm_payload)
        mock_get.return_value = _mock_json_response(200, osrm_payload)
        mock_route_get.return_value = _mock_json_response(200, osrm_payload)

        # Duplicate refresh produces clean idempotent count
        geo1 = client.get(
            f"/api/v1/hospital-matching/incidents/{salem_inc.id}/real-geography?refresh_osm=true"
        )
        geo2 = client.get(
            f"/api/v1/hospital-matching/incidents/{salem_inc.id}/real-geography?refresh_osm=true"
        )
        assert geo1.status_code == 200
        assert geo2.status_code == 200
        data = geo2.json()
        assert data["eligible_verified_count"] == 1
        assert data["osm_mapped_count"] == 1
        cands = data["candidates"]
        # Verified trauma hospital MUST outrank closer unverified OSM facility despite name containing "Trauma"
        assert cands[0]["hospital_id"] == verified_hosp.id
        assert cands[0]["eligible"] is True
        assert cands[1]["osm_source_id"] == "node/333001"
        assert cands[1]["eligible"] is False
        assert cands[1]["readiness_status"] == "UNKNOWN"
        assert "NEUROSURGERY" in cands[1]["unknown_specialties"]

        # No eligible ALS/CCT ambulance -> returns NO_SUITABLE_AMBULANCE & SIMULATION data_origin on excluded BLS
        disp_rec = client.post(f"/api/v1/dispatch/incidents/{salem_inc.id}/recommend")
        assert disp_rec.status_code == 200
        djson = disp_rec.json()
        assert djson["status"] == "NO_SUITABLE_AMBULANCE"
        assert djson["excluded_ambulances"][0]["data_origin"] == "SIMULATION"

        # Dispatcher rejects recommendation first -> persists decision
        rej = client.post(
            f"/api/v1/hospital-matching/incidents/{salem_inc.id}/reject",
            json={"hospital_id": verified_hosp.id, "reason": "Checking secondary divert status"},
            headers=headers,
        )
        assert rej.status_code == 200
        assert rej.json()["status"] == "DISPATCHER_REJECTED"

        # Dispatcher then selects/approves verified trauma hospital -> reflects in handover packet
        sel = client.post(
            f"/api/v1/hospital-matching/incidents/{salem_inc.id}/select",
            json={"hospital_id": verified_hosp.id, "reason": "Confirmed Neuro ICU available"},
            headers=headers,
        )
        assert sel.status_code == 201

        handover = client.get(f"/api/v1/hospital-matching/incidents/{salem_inc.id}/handover")
        assert handover.status_code == 200
        hdata = handover.json()
        assert hdata["location_context"]["valid"] is True
        assert hdata["location_context"]["latitude"] == pytest.approx(11.6643, abs=1e-4)
        assert hdata["hospital_coordination"]["selected_hospital_name"] == verified_hosp.name
        assert len(hdata["hospital_coordination"]["dispatcher_decisions"]) >= 2


def test_coimbatore_outages_osrm_and_overpass_stale_cache(
    client: TestClient,
    db_session: Session,
) -> None:
    """Verify Coimbatore incident, Overpass failure retaining stale cache, and OSRM outage returning ROUTING_UNAVAILABLE."""
    route_cache.clear()
    cbe_inc = _seed_incident(db_session, 11.0168, 76.9558, "COIMBATORE_CRASH")

    cbe_osm = {
        "elements": [
            {
                "type": "node",
                "id": 777001,
                "lat": 11.0185,
                "lon": 76.9600,
                "tags": {"name": "OSM Coimbatore KMCH Hub", "amenity": "hospital"},
            }
        ]
    }
    with patch("backend.app.services.overpass_service.httpx.post") as mock_post, patch(
        "backend.app.services.osrm_service.httpx.get",
        side_effect=httpx.ReadTimeout("OSRM offline"),
    ):
        mock_post.return_value = _mock_json_response(200, cbe_osm)
        first = client.get(f"/api/v1/hospital-matching/incidents/{cbe_inc.id}/real-geography")
        assert first.status_code == 200
        fdata = first.json()
        assert fdata["osm_mapped_count"] == 1
        assert fdata["candidates"][0]["route_calculation_status"] == "ROUTING_UNAVAILABLE"
        assert fdata["candidates"][0]["osrm_distance_km"] is None

        # Overpass fails on refresh -> cached Coimbatore facility kept cleanly as STALE
        mock_post.side_effect = httpx.ConnectError("Overpass unreachable")
        stale = client.get(
            f"/api/v1/hospital-matching/incidents/{cbe_inc.id}/real-geography?refresh_osm=true"
        )
        assert stale.status_code == 200
        sdata = stale.json()
        assert sdata["osm_is_stale"] is True
        assert sdata["osm_mapped_count"] == 1
        assert sdata["candidates"][0]["readiness_status"] == "STALE"


def test_eligibility_parity_and_ineligible_pre_alert_send_blocked(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ensure /real-geography and /recommend agree 100% on stale availability and block sending draft alerts to ineligible hospitals."""
    monkeypatch.setenv("ADMIN_ACCESS_TOKEN", "mod9-parity-token")
    get_settings.cache_clear()
    headers = {"X-Admin-Token": "mod9-parity-token"}

    inc = _seed_incident(db_session, 11.6643, 78.1460, "SALEM_PARITY_TEST")
    hosp = Hospital(
        hospital_id="SALEM-PARITY-1",
        name="Salem Parity Trauma Centre (SIMULATION)",
        address="Five Roads, Salem, TN",
        latitude=11.6750,
        longitude=78.1360,
        hospital_type="NEURO_TRAUMA",
        ed_status="OPEN",
        operating_status="OPERATIONAL",
        data_source="SIMULATION",
        is_simulation=True,
        readiness_status="VERIFIED_AVAILABLE",
    )
    db_session.add(hosp)
    db_session.flush()
    for code in ("GENERAL_EMERGENCY", "TRAUMA_CARE", "NEUROSURGERY", "INTENSIVE_CARE"):
        db_session.add(
            HospitalSpecialty(
                hospital_id=hosp.id,
                specialty_code=code,
                verification_status="VERIFIED_AVAILABLE",
                availability_status="VERIFIED_AVAILABLE",
                specialist_available="VERIFIED_AVAILABLE",
            )
        )
    for fac in ("ct_imaging", "neuro_icu", "icu"):
        db_session.add(
            HospitalFacility(
                hospital_id=hosp.id,
                facility_code=fac,
                facility_name=fac.replace("_", " ").title(),
                verification_status="VERIFIED_AVAILABLE",
                availability_status="VERIFIED_AVAILABLE",
            )
        )
    avail = HospitalAvailability(
        hospital_id=hosp.id,
        ed_readiness="VERIFIED_AVAILABLE",
        icu_availability="VERIFIED_AVAILABLE",
        neuro_icu_availability="VERIFIED_AVAILABLE",
        operating_theatre_readiness="VERIFIED_AVAILABLE",
        specialist_availability="VERIFIED_AVAILABLE",
        incoming_acceptance_status="ACCEPTING",
        last_updated_at=datetime.now(timezone.utc),
        source="SIMULATION",
        verification_state="VERIFIED_AVAILABLE",
    )
    db_session.add(avail)
    db_session.commit()

    with patch("backend.app.services.overpass_service.httpx.post") as mock_post:
        mock_post.return_value = _mock_json_response(200, {"elements": []})
        # 1. When fresh -> both real-geography and recommend report 1 eligible
        geo_fresh = client.get(
            f"/api/v1/hospital-matching/incidents/{inc.id}/real-geography?include_osrm_routes=false"
        ).json()
        rec_fresh = client.post(f"/api/v1/hospital-matching/incidents/{inc.id}/recommend").json()
        assert geo_fresh["eligible_verified_count"] == 1
        assert rec_fresh["recommended_hospital"]["hospital_id"] == hosp.id

        # Select destination -> prepares NOT_SENT draft
        sel = client.post(
            f"/api/v1/hospital-matching/incidents/{inc.id}/select",
            json={"hospital_id": hosp.id, "reason": "Draft selected while fresh"},
            headers=headers,
        )
        assert sel.status_code == 201
        alert_id = sel.json()["id"]
        assert sel.json()["status"] == "NOT_SENT"

        # 2. Expire availability (> 900s stale) -> /real-geography AND /recommend BOTH return 0 eligible
        avail.last_updated_at = datetime.now(timezone.utc) - timedelta(hours=1)
        db_session.commit()

        geo_stale = client.get(
            f"/api/v1/hospital-matching/incidents/{inc.id}/real-geography?include_osrm_routes=false"
        ).json()
        assert geo_stale["eligible_verified_count"] == 0
        assert geo_stale["candidates"][0]["eligible"] is False
        assert geo_stale["candidates"][0]["readiness_status"] == "STALE_INFORMATION"

        # Sending pre-alert to now-ineligible hospital MUST fail with 409
        send_blocked = client.post(f"/api/v1/hospital-alerts/{alert_id}/send", headers=headers)
        assert send_blocked.status_code == 409

        # Re-running recommend sets NO_SUITABLE_HOSPITAL and clears unsafe active_alert_id / selected_hospital_id
        rec_stale = client.post(f"/api/v1/hospital-matching/incidents/{inc.id}/recommend").json()
        assert rec_stale["status"] == "NO_SUITABLE_HOSPITAL"
        assert rec_stale["recommended_hospital"] is None
        assert rec_stale["selected_hospital_id"] is None
        assert rec_stale["active_alert_id"] is None
