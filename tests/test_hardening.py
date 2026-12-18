"""Tests for backend hardening: canonical fusion dedupe and extended dependency health."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models import Evidence, FusionProposal
from backend.app.services.intelligence_service import run_fusion_pipeline


def test_fusion_canonicalizes_pairs_and_skips_cross_city_noise(db_session: Session) -> None:
    """Global fusion run stores canonical (min_id, max_id) pairs and skips cross-city KEEP_SEPARATE noise."""
    now = datetime.now(timezone.utc)
    # Two evidences in Salem + one in Chennai (~280 km away)
    e1 = Evidence(
        source_type="IOT",
        source_reference="CANON-1",
        latitude=11.6643,
        longitude=78.1460,
        event_timestamp=now,
        event_category="possible_collision_impact",
        description="Impact in Salem",
        confidence=0.8,
        is_simulation=True,
        raw_payload={"impact_magnitude": 6.5},
    )
    e2 = Evidence(
        source_type="WITNESS",
        source_reference="CANON-2",
        latitude=11.6644,
        longitude=78.1461,
        event_timestamp=now,
        event_category="possible_collision",
        description="Crash in Salem",
        confidence=0.7,
        is_simulation=True,
        raw_payload={},
    )
    e3 = Evidence(
        source_type="IOT",
        source_reference="CANON-3",
        latitude=13.0827,
        longitude=80.2707,
        event_timestamp=now,
        event_category="possible_collision_impact",
        description="Event in Chennai",
        confidence=0.8,
        is_simulation=True,
        raw_payload={"impact_magnitude": 6.0},
    )
    db_session.add_all([e1, e2, e3])
    db_session.commit()

    run_fusion_pipeline(db_session)
    # Re-running globally remains idempotent and never creates duplicate mirrored pairs
    run_fusion_pipeline(db_session)

    proposals = list(db_session.scalars(select(FusionProposal)).all())
    assert len(proposals) == 1
    p = proposals[0]
    assert p.evidence_a_id < p.evidence_b_id
    assert {p.evidence_a_id, p.evidence_b_id} == {e1.id, e2.id}


def test_health_and_health_details(client: TestClient) -> None:
    """GET /health keeps strict schema while GET /health/details exposes external dependencies."""
    basic = client.get("/health")
    assert basic.status_code == 200
    assert basic.json() == {"status": "healthy", "database": "connected"}

    details = client.get("/health/details")
    assert details.status_code == 200
    body = details.json()
    assert body["status"] == "healthy"
    assert body["database"] == "connected"
    assert "dependencies" in body
    assert "providers" in body["dependencies"]
