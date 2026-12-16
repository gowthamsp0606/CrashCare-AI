"""Comprehensive automated tests for CrashCare AI Module 5 (Ambulance Allocation & Dispatch)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Dict, List

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ai.ambulance_matching import PatientTransportRequirementEngine
from ai.capability_registry import DEFAULT_CAPABILITY_PROFILES, EQUIPMENT_CATALOG
from backend.app.config import Settings, get_settings
from backend.app.main import app
from backend.app.models import (
    Ambulance,
    AmbulanceReservation,
    AuditLog,
    DispatchAuditHistory,
    DispatchRecord,
    Evidence,
    Incident,
)
from backend.app.services.dispatch_service import approve_dispatch, recommend_ambulance_for_incident
from backend.app.services.routing_service import estimate_road_route, route_cache
from simulation.ambulance_scenarios import run_all_ambulance_scenarios


def _eq_list(cat: str, exclude: tuple[str, ...] = (), expired: tuple[str, ...] = ()) -> List[dict]:
    """Build equipment payload list for API registration."""
    prof = DEFAULT_CAPABILITY_PROFILES[cat]
    items = []
    past = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
    for code in list(prof.mandatory_equipment) + list(prof.recommended_equipment):
        if code in exclude:
            continue
        items.append(
            {
                "equipment_code": code,
                "display_name": EQUIPMENT_CATALOG.get(code, code),
                "quantity": 1,
                "is_operational": True,
                "is_verified": True,
                "expires_at": past if code in expired else None,
            }
        )
    return items


def _crew_list(cat: str, expired_roles: tuple[str, ...] = ()) -> List[dict]:
    """Build crew qualification payload list for API registration."""
    past = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
    if cat == "BLS":
        roles = [("EMT-1", "EMT", "Certified EMT")]
    elif cat == "ALS":
        roles = [("PARA-1", "PARAMEDIC", "Paramedic"), ("ALS-1", "ALS_TRAINED", "ALS Tech")]
    else:
        roles = [("CCT-1", "CCT_SPECIALIST", "Critical Care Specialist"), ("PARA-2", "PARAMEDIC", "Paramedic")]

    return [
        {
            "staff_name": name,
            "role_code": role,
            "qualification_label": label,
            "is_verified": True,
            "is_on_duty": True,
            "expires_at": past if role in expired_roles else None,
        }
        for name, role, label in roles
    ]


def _register_unit(
    client: TestClient,
    reg: str,
    cat: str,
    lat: float,
    lon: float,
    *,
    availability: str = "AVAILABLE",
    last_location_update: str | None = None,
    exclude_eq: tuple[str, ...] = (),
    expired_eq: tuple[str, ...] = (),
    expired_crew: tuple[str, ...] = (),
) -> dict:
    """Register an ambulance unit via POST /api/v1/ambulances."""
    payload = {
        "vehicle_registration": reg,
        "category": cat,
        "latitude": lat,
        "longitude": lon,
        "operating_region": "METRO",
        "availability": availability,
        "equipment_items": _eq_list(cat, exclude=exclude_eq, expired=expired_eq),
        "crew_members": _crew_list(cat, expired_roles=expired_crew),
    }
    if last_location_update is not None:
        payload["last_location_update"] = last_location_update
    resp = client.post("/api/v1/ambulances", json=payload)
    assert resp.status_code == 201, resp.text
    return resp.json()


def _create_incident_with_witness(
    db: Session,
    *,
    lat: float = 12.9716,
    lon: float = 77.5946,
    description: str = "Driver is unconscious inside car after crash.",
    include_witness: bool = True,
) -> Incident:
    """Persist an Incident with optional witness/CCTV/IoT evidence."""
    t0 = datetime.now(timezone.utc) - timedelta(minutes=2)
    inc = Incident(
        incident_type="vehicle_collision",
        latitude=lat,
        longitude=lon,
        priority="HIGH",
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
            confidence=0.78,
            raw_payload={"classification": "POTENTIAL_ACCIDENT"},
        )
    )
    db.add(
        Evidence(
            incident_id=inc.id,
            source_type="IOT",
            device_id="IOT-TEST-01",
            latitude=lat,
            longitude=lon,
            event_timestamp=t0 + timedelta(seconds=2),
            event_category="possible_collision_impact",
            confidence=0.75,
            raw_payload={"impact_magnitude": 7.5},
        )
    )
    if include_witness:
        db.add(
            Evidence(
                incident_id=inc.id,
                source_type="WITNESS",
                latitude=lat,
                longitude=lon,
                event_timestamp=t0 + timedelta(seconds=20),
                event_category="collision",
                description=description,
                confidence=0.55,
                raw_payload={},
            )
        )
    db.commit()
    return inc


# ---------------------------------------------------------------------------
# REGISTRATION, CAPABILITIES & TELEMETRY TESTS
# ---------------------------------------------------------------------------


def test_register_bls_als_cct_and_invalid_location_updates(
    client: TestClient,
) -> None:
    """Register BLS, ALS, and CCT units and validate location update constraints."""
    bls = _register_unit(client, "KA-01-BLS-1", "BLS", 12.97, 77.59)
    als = _register_unit(client, "KA-01-ALS-1", "ALS", 12.98, 77.60)
    cct = _register_unit(client, "KA-01-CCT-1", "CCT", 12.99, 77.61)

    assert bls["category"] == "BLS"
    assert als["category"] == "ALS"
    assert cct["category"] == "CCT"
    assert len(cct["equipment_items"]) >= 8
    assert len(cct["crew_members"]) == 2

    # Invalid locations must be rejected
    assert client.post(
        f"/api/v1/ambulances/{bls['id']}/location",
        json={"latitude": 95.0, "longitude": 77.5},
    ).status_code == 422
    assert client.post(
        f"/api/v1/ambulances/{bls['id']}/location",
        json={"latitude": 0.0, "longitude": 0.0},
    ).status_code == 422
    assert client.post(
        f"/api/v1/ambulances/{bls['id']}/location",
        json={
            "latitude": 12.971,
            "longitude": 77.591,
            "recorded_at": (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
        },
    ).status_code == 422

    # Valid location update succeeds and logs history
    loc_ok = client.post(
        f"/api/v1/ambulances/{bls['id']}/location",
        json={"latitude": 12.972, "longitude": 77.592, "source": "GPS_DEVICE"},
    )
    assert loc_ok.status_code == 200
    hist = client.get(f"/api/v1/ambulances/{bls['id']}/history").json()
    assert len(hist["location_history"]) == 2


# ---------------------------------------------------------------------------
# ROUTING & FALLBACK TESTS
# ---------------------------------------------------------------------------


def test_routing_osrm_success_cache_and_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    """Routing service should handle OSRM responses, caching, and honest fallback on failure."""
    route_cache.clear()
    calls = {"count": 0}

    class _FakeResp:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {
                "code": "Ok",
                "routes": [{"distance": 4500.0, "duration": 420.0, "geometry": {"type": "LineString", "coordinates": []}}],
            }

    def _fake_get(*args, **kwargs):
        calls["count"] += 1
        return _FakeResp()

    monkeypatch.setattr(httpx, "get", _fake_get)
    settings_on = Settings(osrm_enabled=True)

    r1 = estimate_road_route(12.97, 77.59, 12.99, 77.61, settings=settings_on)
    r2 = estimate_road_route(12.97, 77.59, 12.99, 77.61, settings=settings_on)
    assert r1.source == "OSRM"
    assert r1.distance_km == 4.5
    assert r1.estimated_travel_time_min == 7.0
    assert r1.is_live_traffic is False
    assert calls["count"] == 1  # Second call served from cache
    assert r2.distance_km == r1.distance_km

    # Simulate OSRM failure -> must fall back honestly with reduced confidence
    route_cache.clear()
    monkeypatch.setattr(httpx, "get", lambda *a, **kw: (_ for _ in ()).throw(httpx.ConnectError("offline")))
    fallback = estimate_road_route(12.97, 77.59, 12.99, 77.61, settings=settings_on, use_cache=False)
    assert fallback.source == "FALLBACK_ESTIMATE"
    assert fallback.is_live_traffic is False
    assert fallback.confidence < 0.5
    assert "Fallback" in (fallback.note or "")


# ---------------------------------------------------------------------------
# REQUIREMENT INTERPRETATION & CAPABILITY-FIRST MATCHING TESTS
# ---------------------------------------------------------------------------


def test_requirement_interpretation_missing_info_and_unverified_observations() -> None:
    """High IoT impact alone must not trigger CCT; missing/unverified patient info must stay clearly labeled."""
    engine = PatientTransportRequirementEngine()

    # Unverified witness report -> ALS advisory, NOT CLINICALLY CONFIRMED
    req_unverified = engine.derive_requirement(
        incident_id=1,
        urgency_flag="HIGH_PRIORITY_CLINICAL_REVIEW",
        injury_concerns=[{"category": "POSSIBLE_HEAD_INJURY"}],
        missing_information=["Vital signs", "Responder clinical assessment"],
        clinical_review_status="PENDING_CLINICAL_ASSESSMENT",
        patient_assessments=[],
    )
    assert req_unverified.required_category == "ALS"
    assert req_unverified.patient_condition_status == "NOT_CLINICALLY_CONFIRMED"
    assert "NOT clinically confirmed" in " ".join(req_unverified.uncertainty_notes)

    # Insufficient info (CCTV/IoT only with NO_INJURY_INFORMATION) -> never jumps to CCT
    req_insuff = engine.derive_requirement(
        incident_id=2,
        urgency_flag="INSUFFICIENT_INFORMATION",
        injury_concerns=[{"category": "NO_INJURY_INFORMATION"}],
        missing_information=["Consciousness status", "Breathing status", "Vital signs"],
        clinical_review_status="PENDING_CLINICAL_ASSESSMENT",
        patient_assessments=[],
    )
    assert req_insuff.required_category == "BLS"
    assert req_insuff.patient_condition_status == "NOT_CLINICALLY_CONFIRMED"
    assert any("Insufficient" in n for n in req_insuff.uncertainty_notes)


def test_capability_first_matching_excludes_nearest_bls_expired_and_unavailable(
    client: TestClient,
    db_session: Session,
) -> None:
    """Farther eligible ALS must beat closer BLS, unavailable units, and expired-equipment ALS."""
    test_settings = Settings(osrm_enabled=False, admin_access_token="dispatch-secret")
    app.dependency_overrides[get_settings] = lambda: test_settings
    try:
        inc = _create_incident_with_witness(db_session, lat=12.9716, lon=77.5946)

        # 1. Very close BLS (~80m away) -> must be EXCLUDED for ALS requirement
        _register_unit(client, "NEAR-BLS", "BLS", 12.9720, 77.5950)
        # 2. Close ALS with EXPIRED defibrillator -> must be EXCLUDED
        _register_unit(client, "EXP-EQ-ALS", "ALS", 12.9730, 77.5960, expired_eq=("defibrillator",))
        # 3. Close ALS with EXPIRED paramedic -> must be EXCLUDED
        _register_unit(client, "EXP-CREW-ALS", "ALS", 12.9740, 77.5970, expired_crew=("PARAMEDIC",))
        # 4. Out-of-service ALS -> must be EXCLUDED
        _register_unit(client, "OOS-ALS", "ALS", 12.9745, 77.5975, availability="OUT_OF_SERVICE")
        # 5. Farther fully verified AVAILABLE ALS (~2.5 km away) -> MUST WIN!
        _register_unit(client, "GOOD-ALS", "ALS", 12.9900, 77.6100)

        resp = client.post(f"/api/v1/dispatch/incidents/{inc.id}/recommend")
        assert resp.status_code == 200
        data = resp.json()

        assert data["status"] == "DISPATCH_PENDING_APPROVAL"
        assert data["required_ambulance_type"] == "ALS"
        assert data["recommended_ambulance"]["vehicle_registration"] == "GOOD-ALS"
        assert len(data["excluded_ambulances"]) == 4

        excl_map = {e["vehicle_registration"]: e["exclusion_reasons"] for e in data["excluded_ambulances"]}
        assert any("BLS" in r for r in excl_map["NEAR-BLS"])
        assert any("defibrillator" in r for r in excl_map["EXP-EQ-ALS"])
        assert any("PARAMEDIC" in r for r in excl_map["EXP-CREW-ALS"])
        assert any("OUT_OF_SERVICE" in r for r in excl_map["OOS-ALS"])
    finally:
        app.dependency_overrides.pop(get_settings, None)


def test_stale_gps_flags_and_reduces_confidence(
    client: TestClient,
    db_session: Session,
) -> None:
    """Stale GPS unit must be flagged location_fresh=False and rank below fresh equal-tier unit."""
    test_settings = Settings(osrm_enabled=False, ambulance_location_stale_seconds=300)
    app.dependency_overrides[get_settings] = lambda: test_settings
    try:
        inc = _create_incident_with_witness(db_session, lat=12.9716, lon=77.5946)
        stale_ts = (datetime.now(timezone.utc) - timedelta(minutes=30)).isoformat()

        # Closer ALS but stale GPS (30 min old)
        _register_unit(client, "STALE-ALS", "ALS", 12.9720, 77.5950, last_location_update=stale_ts)
        # Slightly farther ALS with fresh GPS
        _register_unit(client, "FRESH-ALS", "ALS", 12.9740, 77.5970)

        rec = client.post(f"/api/v1/dispatch/incidents/{inc.id}/recommend").json()
        assert rec["recommended_ambulance"]["vehicle_registration"] == "FRESH-ALS"
        alt = rec["alternative_eligible_ambulances"][0]
        assert alt["vehicle_registration"] == "STALE-ALS"
        assert alt["location_fresh"] is False
        assert "STALE" in alt["explanation"]
        assert any("stale GPS" in note for note in rec["confidence_and_limitations"])
    finally:
        app.dependency_overrides.pop(get_settings, None)


def test_no_suitable_ambulance_escalation(
    client: TestClient,
    db_session: Session,
) -> None:
    """When no vehicle satisfies mandatory requirements, report NO_SUITABLE_AMBULANCE and refuse approval."""
    test_settings = Settings(osrm_enabled=False, admin_access_token="dispatch-secret")
    app.dependency_overrides[get_settings] = lambda: test_settings
    try:
        inc = _create_incident_with_witness(db_session)
        # Only BLS units exist, while ALS is required
        _register_unit(client, "ONLY-BLS", "BLS", 12.9720, 77.5950)

        rec = client.post(f"/api/v1/dispatch/incidents/{inc.id}/recommend").json()
        assert rec["status"] == "NO_SUITABLE_AMBULANCE"
        assert rec["recommended_ambulance"] is None
        assert rec["human_approval_status"] == "ESCALATED_NO_SUITABLE_AMBULANCE"

        # Attempting to approve a NO_SUITABLE_AMBULANCE dispatch must fail with 409
        approve_fail = client.post(
            f"/api/v1/dispatch/{rec['dispatch_id']}/approve",
            headers={"X-Admin-Token": "dispatch-secret"},
        )
        assert approve_fail.status_code == 409
    finally:
        app.dependency_overrides.pop(get_settings, None)


# ---------------------------------------------------------------------------
# DISPATCH WORKFLOW, CONCURRENCY, AUTHORIZATION & AUDIT TESTS
# ---------------------------------------------------------------------------


def test_dispatch_approval_concurrency_cancellation_status_and_release(
    client: TestClient,
    db_session: Session,
) -> None:
    """Verify auth checks, reservation lock against concurrent/duplicate dispatch, cancel/complete release, and audits."""
    test_settings = Settings(osrm_enabled=False, admin_access_token="dispatch-secret")
    app.dependency_overrides[get_settings] = lambda: test_settings
    try:
        inc_1 = _create_incident_with_witness(db_session, lat=12.9716, lon=77.5946)
        inc_2 = _create_incident_with_witness(db_session, lat=12.9725, lon=77.5955)
        als = _register_unit(client, "SHARED-ALS-1", "ALS", 12.9800, 77.6000)

        rec_1 = client.post(f"/api/v1/dispatch/incidents/{inc_1.id}/recommend").json()
        rec_2 = client.post(f"/api/v1/dispatch/incidents/{inc_2.id}/recommend").json()
        d1_id = rec_1["dispatch_id"]
        d2_id = rec_2["dispatch_id"]

        # Unauthorized approval/cancel/status/capabilities must return 401
        assert client.post(f"/api/v1/dispatch/{d1_id}/approve").status_code == 401
        assert client.post(f"/api/v1/dispatch/{d1_id}/cancel", json={"reason": "No auth"}).status_code == 401
        assert client.patch(f"/api/v1/dispatch/{d1_id}/status", json={"status": "DISPATCHED"}).status_code == 401
        assert client.post(
            f"/api/v1/ambulances/{als['id']}/capabilities",
            json={"certification_status": "VERIFIED"},
        ).status_code == 401

        headers = {"X-Admin-Token": "dispatch-secret"}

        # Approve d1 -> locks SHARED-ALS-1
        app_1 = client.post(f"/api/v1/dispatch/{d1_id}/approve", headers=headers, json={"notes": "Approved d1"})
        assert app_1.status_code == 200
        assert app_1.json()["status"] == "RESERVED"
        assert app_1.json()["previous_ambulance_status"] == "AVAILABLE"

        # Concurrent/duplicate attempt: d2 trying to reserve the SAME ambulance must fail with 409!
        app_2_conflict = client.post(
            f"/api/v1/dispatch/{d2_id}/approve",
            headers=headers,
            json={"ambulance_id": als["id"]},
        )
        assert app_2_conflict.status_code == 409

        # Duplicate dispatch for inc_1 must also fail with 409
        rec_1_again = client.post(f"/api/v1/dispatch/incidents/{inc_1.id}/recommend").json()
        dup_inc_approve = client.post(
            f"/api/v1/dispatch/{rec_1_again['dispatch_id']}/approve",
            headers=headers,
        )
        assert dup_inc_approve.status_code == 409

        # Cancel d1 -> releases ambulance back to AVAILABLE
        cancel_1 = client.post(
            f"/api/v1/dispatch/{d1_id}/cancel",
            headers=headers,
            json={"reason": "Reassigned to closer standby unit"},
        )
        assert cancel_1.status_code == 200
        assert cancel_1.json()["status"] == "CANCELLED"
        amb_after_cancel = client.get(f"/api/v1/ambulances/{als['id']}").json()
        assert amb_after_cancel["availability"] == "AVAILABLE"
        assert amb_after_cancel["current_incident_id"] is None

        # Now d2 can approve SHARED-ALS-1 and progress through COMPLETED -> releases again
        app_2_ok = client.post(
            f"/api/v1/dispatch/{d2_id}/approve",
            headers=headers,
            json={"ambulance_id": als["id"]},
        )
        assert app_2_ok.status_code == 200

        for next_status in ["DISPATCHED", "EN_ROUTE", "ARRIVED_AT_SCENE", "PATIENT_ONBOARD", "TRANSPORTING", "COMPLETED"]:
            st_resp = client.patch(
                f"/api/v1/dispatch/{d2_id}/status",
                headers=headers,
                json={"status": next_status},
            )
            assert st_resp.status_code == 200
            assert st_resp.json()["status"] == next_status

        amb_after_done = client.get(f"/api/v1/ambulances/{als['id']}").json()
        assert amb_after_done["availability"] == "AVAILABLE"
        assert amb_after_done["current_incident_id"] is None

        # Verify audit logs & ambulance history
        hist = client.get(f"/api/v1/ambulances/{als['id']}/history").json()
        assert len(hist["dispatch_audit_history"]) >= 4
        assert db_session.scalar(select(func.count(DispatchAuditHistory.id))) >= 6
        assert db_session.scalar(select(func.count(AuditLog.id))) >= 6
    finally:
        app.dependency_overrides.pop(get_settings, None)


# ---------------------------------------------------------------------------
# SIMULATION SCENARIOS A-E VERIFICATION
# ---------------------------------------------------------------------------


def test_ambulance_simulation_scenarios_a_through_e() -> None:
    """All five Module 5 simulation scenarios A-E must execute deterministically and pass checks."""
    out = run_all_ambulance_scenarios()
    assert out["seeded_fleet_count"] == 6
    sc = out["scenarios"]

    # Scenario A: Head injury -> ALS/CCT capable unit recommended, pending approval
    assert sc["scenario_a_head_injury"]["required_type"] == "ALS"
    assert sc["scenario_a_head_injury"]["recommended"] == "SIM-ALS-01"
    assert sc["scenario_a_head_injury"]["human_approval_status"] == "PENDING_DISPATCHER_APPROVAL"

    # Scenario B: Multiple trauma -> incomplete ALS-02 & BLS excluded
    excl_names = {e["vehicle"] for e in sc["scenario_b_multiple_trauma"]["excluded"]}
    assert "SIM-BLS-01" in excl_names
    assert "SIM-ALS-02" in excl_names

    # Scenario C: Nearest BLS excluded, farther ALS wins & approves cleanly
    assert sc["scenario_c_nearest_unsuitable"]["nearest_excluded_bls"]["vehicle_registration"] == "SIM-BLS-01"
    assert sc["scenario_c_nearest_unsuitable"]["selected_farther_als"]["vehicle_registration"] == "SIM-ALS-01"
    assert sc["scenario_c_nearest_unsuitable"]["approved_dispatch_status"] == "RESERVED"

    # Scenario D: No suitable CCT ambulance -> NO_SUITABLE_AMBULANCE
    assert sc["scenario_d_no_suitable_ambulance"]["required_type"] == "CCT"
    assert sc["scenario_d_no_suitable_ambulance"]["status"] == "NO_SUITABLE_AMBULANCE"
    assert sc["scenario_d_no_suitable_ambulance"]["recommended"] is None

    # Scenario E: Stale GPS flagged with warning
    assert sc["scenario_e_stale_location"]["recommended"]["vehicle_registration"] == "SIM-CCT-02"
    assert sc["scenario_e_stale_location"]["recommended"]["location_fresh"] is False
    assert any("stale GPS" in note for note in sc["scenario_e_stale_location"]["confidence_and_limitations"])
