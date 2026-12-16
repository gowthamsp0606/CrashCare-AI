"""Foundation verification tests for CrashCare AI backend."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from backend.app.database import check_database_connection, init_db
from backend.app.main import app
from backend.app.models import Ambulance, AuditLog, Evidence, Hospital, Incident


def test_root_endpoint(client: TestClient) -> None:
    """GET / should return project name and running status."""
    response = client.get("/")
    assert response.status_code == 200
    assert response.json() == {
        "project": "CrashCare AI",
        "status": "running",
    }


def test_health_endpoint_connected(client: TestClient) -> None:
    """GET /health should verify live database connectivity."""
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "healthy",
        "database": "connected",
    }


def test_health_endpoint_detects_disconnected_database(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """GET /health must report unhealthy/503 if database check fails (not hardcoded)."""
    monkeypatch.setattr(
        "backend.app.main.check_database_connection",
        lambda target_engine=None: (False, "Simulated connection failure"),
    )
    response = client.get("/health")
    assert response.status_code == 503
    assert response.json() == {
        "status": "unhealthy",
        "database": "disconnected",
    }


def test_database_connection_probe(temp_db_engine: Engine) -> None:
    """check_database_connection should return True on a working engine and False on failure."""
    ok, error = check_database_connection(target_engine=temp_db_engine)
    assert ok is True
    assert error is None

    # Point to a non-existent directory so SQLite fails to open the file.
    bad_path = Path("Z:/non_existent_crashcare_dir_12345/bad.db")
    bad_engine = create_engine(f"sqlite:///{bad_path}")
    try:
        bad_ok, bad_error = check_database_connection(target_engine=bad_engine)
        assert bad_ok is False
        assert bad_error is not None
    finally:
        bad_engine.dispose()


def test_database_initialization_tables_and_idempotency(
    temp_db_engine: Engine,
    db_session: Session,
) -> None:
    """init_db should create all core tables and remain idempotent without duplicating rows."""
    inspector = inspect(temp_db_engine)
    table_names = set(inspector.get_table_names())
    expected_tables = {
        "incidents",
        "evidences",
        "ambulances",
        "hospitals",
        "audit_logs",
    }
    assert expected_tables.issubset(table_names)

    # Verify ORM relationships and persistence work cleanly.
    incident = Incident(
        incident_type="collision",
        latitude=12.9716,
        longitude=77.5946,
        priority="HIGH",
        status="REPORTED",
        simulation_mode=True,
    )
    db_session.add(incident)
    db_session.flush()

    evidence = Evidence(
        incident_id=incident.id,
        source="iot",
        event_type="airbag_deployment",
        latitude=12.9716,
        longitude=77.5946,
        confidence=0.95,
        description="Airbag trigger telemetry",
        payload={"g_force": 6.4},
    )
    ambulance = Ambulance(
        vehicle_number="KA-01-EM-108",
        latitude=12.9750,
        longitude=77.5990,
        availability="DISPATCHED",
        capability="ALS",
        current_incident_id=incident.id,
    )
    hospital = Hospital(
        name="City Trauma Center",
        latitude=12.9800,
        longitude=77.6010,
        capabilities=["trauma_level_1", "icu"],
        readiness_status="READY",
    )
    audit_log = AuditLog(
        entity_type="incident",
        entity_id=incident.id,
        action="CREATED",
        details={"source": "test"},
    )
    db_session.add_all([evidence, ambulance, hospital, audit_log])
    db_session.commit()

    # Re-running init_db must not duplicate rows or fail.
    init_db(target_engine=temp_db_engine)
    row_count = db_session.execute(text("SELECT COUNT(*) FROM incidents")).scalar_one()
    assert row_count == 1
    assert len(incident.evidences) == 1
    assert len(incident.assigned_ambulances) == 1


@pytest.mark.parametrize(
    "endpoint",
    [
        "/api/v1/incidents",
        "/api/v1/events",
        "/api/v1/ambulances",
        "/api/v1/hospitals",
        "/api/v1/analytics/summary",
        "/docs",
        "/openapi.json",
    ],
)
def test_api_endpoints_status_and_openapi(client: TestClient, endpoint: str) -> None:
    """Modular routers and Swagger/OpenAPI endpoints should respond with HTTP 200."""
    response = client.get(endpoint)
    assert response.status_code == 200

    if endpoint == "/openapi.json":
        schema = response.json()
        assert schema["info"]["title"] == "CrashCare AI API"
        assert schema["info"]["version"] == "1.0.0"


def test_analytics_summary_reflects_database_counts(
    client: TestClient,
    db_session: Session,
) -> None:
    """Analytics summary should return real counts from SQLite."""
    empty_resp = client.get("/api/v1/analytics/summary")
    assert empty_resp.status_code == 200
    assert empty_resp.json()["total_incidents"] == 0

    db_session.add(
        Incident(
            incident_type="rollover",
            latitude=13.0,
            longitude=77.6,
            priority="CRITICAL",
            status="REPORTED",
            simulation_mode=False,
        )
    )
    db_session.commit()

    updated_resp = client.get("/api/v1/analytics/summary")
    assert updated_resp.status_code == 200
    assert updated_resp.json()["total_incidents"] == 1


def test_cors_configuration(client: TestClient) -> None:
    """CORS headers should allow configured frontend origins and reject unknown ones."""
    allowed_origin = "http://localhost:5173"
    preflight = client.options(
        "/health",
        headers={
            "Origin": allowed_origin,
            "Access-Control-Request-Method": "GET",
        },
    )
    assert preflight.status_code == 200
    assert preflight.headers.get("access-control-allow-origin") == allowed_origin

    blocked = client.get(
        "/health",
        headers={"Origin": "https://untrusted-origin.example.com"},
    )
    assert blocked.status_code == 200
    assert blocked.headers.get("access-control-allow-origin") is None


def test_centralized_error_handling(client: TestClient) -> None:
    """Invalid query parameters should return standardized ValidationError JSON."""
    response = client.get("/api/v1/incidents?limit=not_an_integer")
    assert response.status_code == 422
    body = response.json()
    assert body["error"] == "ValidationError"
    assert body["status_code"] == 422
    assert body["path"] == "/api/v1/incidents"
