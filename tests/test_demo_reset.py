"""Tests for Hero Scenario reset idempotency, Safe-Failure escalation, and readiness re-verification."""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models import Incident


def test_hero_reset_is_idempotent_and_green(
    client: TestClient,
    db_session: Session,
) -> None:
    """Running Hero Reset multiple times creates crisp Salem state with capability-first green outcome."""
    res1 = client.post("/api/v1/simulation/hero/reset")
    assert res1.status_code == 200, res1.text
    p1 = res1.json()
    assert p1["status"] == "HERO_SCENARIO_READY"
    assert p1["recommended_ambulance"] == "TN-30-SIM-ALS"
    assert p1["recommended_hospital"] == "Salem Verified Neuro Trauma Centre (SIMULATION)"
    assert p1["pre_alert_status"] == "PENDING"
    assert p1["readiness_ttl_seconds"] == 1800

    res2 = client.post("/api/v1/simulation/hero/reset")
    assert res2.status_code == 200, res2.text
    p2 = res2.json()
    assert p2["status"] == "HERO_SCENARIO_READY"
    assert p2["recommended_ambulance"] == "TN-30-SIM-ALS"
    assert p2["recommended_hospital"] == "Salem Verified Neuro Trauma Centre (SIMULATION)"

    # Verify incidents have distinct Salem coordinates (no exact overlap)
    incidents = list(db_session.scalars(select(Incident)).all())
    assert len(incidents) == 1  # Secondary pair stays pending in FusionProposal until approved
    assert abs(incidents[0].latitude - 11.6643) < 0.01
    assert abs(incidents[0].longitude - 78.1460) < 0.01

    # Verify hospital recommendation includes availability_ttl_seconds
    rec_res = client.post(f"/api/v1/hospital-matching/incidents/{p2['hero_incident_id']}/recommend", json={})
    assert rec_res.status_code == 200, rec_res.text
    rec_json = rec_res.json()
    assert rec_json["availability_ttl_seconds"] == 1800
    assert rec_json["recommended_hospital"]["name"] == "Salem Verified Neuro Trauma Centre (SIMULATION)"


def test_safe_failure_scenario_refuses_under_equipped_and_stale(
    client: TestClient,
) -> None:
    """Safe-failure scenario cleanly escalates both NO_SUITABLE_AMBULANCE and NO_SUITABLE_HOSPITAL."""
    res = client.post("/api/v1/simulation/safe-failure")
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["status"] == "SAFE_FAILURE_ESCALATION_READY"
    assert data["ambulance_status"] == "NO_SUITABLE_AMBULANCE"
    assert data["hospital_status"] == "NO_SUITABLE_HOSPITAL"

    # Re-verifying simulation hospitals restores verified hospital eligibility cleanly
    rev = client.post("/api/v1/hospitals/reverify-simulation")
    assert rev.status_code == 200, rev.text
    assert len(rev.json()) == 3

    rec_after = client.post(f"/api/v1/hospital-matching/incidents/{data['incident_id']}/recommend", json={})
    assert rec_after.status_code == 200, rec_after.text
    assert rec_after.json()["recommended_hospital"] is not None
    assert rec_after.json()["recommended_hospital"]["name"] == "Salem Verified Neuro Trauma Centre (SIMULATION)"


def test_hero_reset_preserves_non_simulation_incident(
    client: TestClient,
    db_session: Session,
) -> None:
    """Resetting simulation data must never delete non-simulation operational incidents."""
    real_inc = Incident(
        incident_type="traffic_collision",
        latitude=11.655,
        longitude=78.155,
        priority="HIGH",
        status="OPEN",
        simulation_mode=False,
    )
    db_session.add(real_inc)
    db_session.commit()
    real_id = real_inc.id

    res = client.post("/api/v1/simulation/hero/reset")
    assert res.status_code == 200, res.text

    still_there = db_session.scalar(select(Incident).where(Incident.id == real_id))
    assert still_there is not None
    assert still_there.simulation_mode is False
