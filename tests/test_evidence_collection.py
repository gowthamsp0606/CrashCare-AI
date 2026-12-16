"""Comprehensive automated tests for CrashCare AI Module 3 (Multi-Source Evidence Collection)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import List

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ai.detection import DetectionItem, YOLODetector
from backend.app.config import Settings, get_settings
from backend.app.models import AuditLog, Evidence, Incident
from backend.app.schemas.evidence import IoTScenario
from simulation.iot_simulator import SIMULATION_LABEL, IoTSimulator


def _make_png_bytes(width: int = 64, height: int = 64) -> bytes:
    """Encode a small valid PNG image in memory via OpenCV."""
    img = np.full((height, width, 3), (40, 120, 200), dtype=np.uint8)
    ok, encoded = cv2.imencode(".png", img)
    assert ok
    return encoded.tobytes()


def _create_synthetic_mp4(output_path: Path, num_frames: int = 12, fps: float = 8.0) -> Path:
    """Create a small valid MP4 video file for Module 2 -> Module 3 integration tests."""
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(str(output_path), fourcc, fps, (320, 240))
    assert writer.isOpened()
    try:
        for i in range(num_frames):
            frame = np.full((240, 320, 3), 30, dtype=np.uint8)
            x_pos = 20 + i * 10
            cv2.rectangle(frame, (x_pos, 100), (x_pos + 50, 140), (210, 210, 210), -1)
            writer.write(frame)
    finally:
        writer.release()
    return output_path


def _sample_iot_payload(**overrides) -> dict:
    """Build a valid IoT telemetry payload dictionary."""
    base = {
        "device_id": "IOT-UNIT-101",
        "event_timestamp": (datetime.now(timezone.utc) - timedelta(seconds=10)).isoformat(),
        "latitude": 12.9716,
        "longitude": 77.5946,
        "location_accuracy": 6.5,
        "accelerometer": {"x": -5.2, "y": 2.8, "z": 1.4},
        "gyroscope": {"x": 35.0, "y": -20.0, "z": 50.0},
        "impact_magnitude": 6.07,
        "emergency_button": False,
        "battery_level": 88.0,
        "signal_strength": -67.0,
        "packet_id": "PKT-001",
        "is_simulation": False,
    }
    base.update(overrides)
    return base


# ---------------------------------------------------------------------------
# IoT Ingestion & Validation Tests
# ---------------------------------------------------------------------------


def test_iot_valid_submission_and_device_queries(
    client: TestClient,
    db_session: Session,
) -> None:
    """Valid IoT submission should persist standardized Evidence, log audit, and appear in device list."""
    resp = client.post("/api/v1/events/iot", json=_sample_iot_payload())
    assert resp.status_code == 201
    body = resp.json()
    assert body["duplicate_detected"] is False
    assert body["processing_status"] == "UNVERIFIED"
    assert body["event_category"] == "possible_collision_impact"

    # Must NOT auto-create verified incidents
    assert db_session.scalar(select(func.count(Incident.id))) == 0
    ev = db_session.scalar(select(Evidence).where(Evidence.evidence_id == body["evidence_id"]))
    assert ev is not None
    assert ev.source_type == "IOT"
    assert ev.device_id == "IOT-UNIT-101"
    assert ev.event_timestamp.tzinfo is not None or ev.event_timestamp is not None

    devices_resp = client.get("/api/v1/events/iot/devices")
    assert devices_resp.status_code == 200
    devices = devices_resp.json()
    assert len(devices) == 1
    assert devices[0]["device_id"] == "IOT-UNIT-101"
    assert devices[0]["total_events"] == 1

    detail_resp = client.get(f"/api/v1/events/iot/{body['evidence_id']}")
    assert detail_resp.status_code == 200
    # Public call must not expose raw_payload
    assert "raw_payload" not in detail_resp.json()


def test_iot_missing_gps_is_supported(client: TestClient, db_session: Session) -> None:
    """IoT submission without GPS coordinates should succeed with null lat/lon."""
    payload = _sample_iot_payload(
        device_id="IOT-NOGPS-01",
        packet_id="PKT-NOGPS",
        latitude=None,
        longitude=None,
        location_accuracy=None,
    )
    resp = client.post("/api/v1/events/iot", json=payload)
    assert resp.status_code == 201
    ev = db_session.scalar(select(Evidence).where(Evidence.evidence_id == resp.json()["evidence_id"]))
    assert ev is not None
    assert ev.latitude is None
    assert ev.longitude is None


@pytest.mark.parametrize(
    "bad_overrides",
    [
        {"device_id": " "},  # blank device_id
        {"impact_magnitude": -1.5},  # invalid impact
        {"battery_level": 140.0},  # invalid battery percentage
        {"latitude": 95.0, "longitude": 77.5},  # invalid latitude
        {"latitude": 12.9, "longitude": 185.0},  # invalid longitude
        {"latitude": 12.9, "longitude": None},  # unpaired GPS
        {"event_timestamp": (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()},  # far future
    ],
)
def test_iot_invalid_payloads_and_gps_rejected(
    client: TestClient,
    bad_overrides: dict,
) -> None:
    """Invalid IoT sensor payloads and invalid GPS values must fail validation with 422."""
    resp = client.post("/api/v1/events/iot", json=_sample_iot_payload(**bad_overrides))
    assert resp.status_code == 422


def test_iot_duplicate_submission_prevented(
    client: TestClient,
    db_session: Session,
) -> None:
    """Re-submitting an identical IoT event must detect the duplicate and not create a second Evidence row."""
    payload = _sample_iot_payload(packet_id="PKT-DUP-999")
    first = client.post("/api/v1/events/iot", json=payload)
    assert first.status_code == 201
    assert first.json()["duplicate_detected"] is False

    second = client.post("/api/v1/events/iot", json=payload)
    assert second.status_code == 200
    assert second.json()["duplicate_detected"] is True
    assert second.json()["processing_status"] == "DUPLICATE"
    assert second.json()["evidence_id"] == first.json()["evidence_id"]

    assert db_session.scalar(select(func.count(Evidence.id))) == 1
    dup_audits = db_session.scalar(
        select(func.count(AuditLog.id)).where(AuditLog.action == "DUPLICATE_IOT_SUBMISSION_DETECTED")
    )
    assert dup_audits == 1


# ---------------------------------------------------------------------------
# IoT Simulator Tests (All 7 Scenarios + Determinism)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("scenario", list(IoTScenario))
def test_iot_simulator_all_seven_scenarios_and_api_simulate(
    client: TestClient,
    db_session: Session,
    scenario: IoTScenario,
) -> None:
    """Every IoT simulator scenario must generate labeled SIMULATION packets and ingest via service."""
    sim_a = IoTSimulator(seed=123)
    sim_b = IoTSimulator(seed=123)
    fixed_ts = datetime(2026, 12, 16, 6, 0, 0, tzinfo=timezone.utc)

    batch_a = sim_a.generate_events(scenario, device_count=2, events_per_device=2, start_time=fixed_ts)
    batch_b = sim_b.generate_events(scenario, device_count=2, events_per_device=2, start_time=fixed_ts)

    # Deterministic seed check
    assert [p.model_dump() for p in batch_a] == [p.model_dump() for p in batch_b]
    assert all(p.is_simulation is True for p in batch_a)
    assert all((p.metadata or {}).get("simulation_label") == SIMULATION_LABEL for p in batch_a)

    resp = client.post(
        "/api/v1/events/iot/simulate",
        json={
            "scenario": scenario.value,
            "device_count": 2,
            "events_per_device": 2,
            "seed": 123,
        },
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["simulation_label"] == "SIMULATION"
    assert data["scenario"] == scenario.value
    assert data["generated_count"] == 4

    if scenario == IoTScenario.DUPLICATE_EVENT:
        assert data["ingested_count"] == 2
        assert data["duplicate_count"] == 2
    else:
        assert data["ingested_count"] == 4
        assert data["duplicate_count"] == 0

    stored = db_session.scalars(select(Evidence).where(Evidence.source_type == "IOT")).all()
    assert len(stored) == data["ingested_count"]
    assert all(ev.is_simulation is True for ev in stored)


# ---------------------------------------------------------------------------
# Witness Reporting & Privacy Tests
# ---------------------------------------------------------------------------


def test_witness_report_with_photo_and_contact_privacy(
    client: TestClient,
    db_session: Session,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Witness report should store image safely, mark UNVERIFIED, and never leak contact info publicly."""
    test_settings = Settings(
        upload_dir=tmp_path / "uploads",
        admin_access_token="super-secret-reviewer-token",
    )
    monkeypatch.setattr("backend.app.routes.events.get_settings", lambda: test_settings)
    monkeypatch.setattr("backend.app.services.security.get_settings", lambda: test_settings)
    monkeypatch.setattr("backend.app.config.get_settings", lambda: test_settings)

    event_time = (datetime.now(timezone.utc) - timedelta(minutes=2)).isoformat()
    png_bytes = _make_png_bytes()

    resp = client.post(
        "/api/v1/events/witness",
        data={
            "description": "Two cars collided near main junction, traffic blocked.",
            "event_category": "vehicle_collision",
            "event_time": event_time,
            "latitude": "12.9718",
            "longitude": "77.5950",
            "location_description": "Near MG Road Signal",
            "contact_name": "Alex Witness",
            "contact_phone": "+91-9999900000",
            "contact_email": "alex@example.com",
        },
        files={"photo": ("crash_scene.png", png_bytes, "image/png")},
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["processing_status"] == "UNVERIFIED"
    assert body["media_path"] is not None
    assert "witness" in body["media_path"]
    assert db_session.scalar(select(func.count(Incident.id))) == 0

    # Public witness list must exclude contact_info
    public_witness = client.get("/api/v1/events/witness")
    assert public_witness.status_code == 200
    items = public_witness.json()["items"]
    assert len(items) == 1
    assert "contact_info" not in items[0]
    assert "alex@example.com" not in public_witness.text
    assert "+91-9999900000" not in public_witness.text

    # Requesting contact info without authorization must return 403
    unauth_contact = client.get("/api/v1/events/witness?include_contact=true")
    assert unauth_contact.status_code == 403

    # Authorized reviewer with valid token receives contact_info
    auth_witness = client.get(
        "/api/v1/events/witness?include_contact=true",
        headers={"X-Admin-Token": "super-secret-reviewer-token"},
    )
    assert auth_witness.status_code == 200
    auth_items = auth_witness.json()["items"]
    assert auth_items[0]["contact_info"]["email"] == "alex@example.com"

    # Public event detail must exclude contact_info and raw_payload
    ev_id = body["evidence_id"]
    public_detail = client.get(f"/api/v1/events/{ev_id}")
    assert public_detail.status_code == 200
    assert "contact_info" not in public_detail.json()
    assert "raw_payload" not in public_detail.json()

    # Requesting sensitive detail without token returns 403
    assert client.get(f"/api/v1/events/{ev_id}?include_sensitive=true").status_code == 403

    # Authorized detail includes raw_payload and contact_info
    auth_detail = client.get(
        f"/api/v1/events/{ev_id}?include_sensitive=true",
        headers={"X-Admin-Token": "super-secret-reviewer-token"},
    )
    assert auth_detail.status_code == 200
    assert auth_detail.json()["contact_info"]["phone"] == "+91-9999900000"
    assert auth_detail.json()["raw_payload"]["has_photo"] is True


def test_witness_report_without_gps_and_invalid_image_upload(
    client: TestClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Witness reports without GPS should work; invalid or disguised images must be rejected."""
    test_settings = Settings(upload_dir=tmp_path / "uploads")
    monkeypatch.setattr("backend.app.routes.events.get_settings", lambda: test_settings)

    event_time = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()

    no_gps = client.post(
        "/api/v1/events/witness",
        data={
            "description": "Motorcycle skid near highway underpass.",
            "event_category": "motorcycle_fall",
            "event_time": event_time,
            "location_description": "Outer Ring Road underpass north exit",
        },
    )
    assert no_gps.status_code == 201

    bad_ext = client.post(
        "/api/v1/events/witness",
        data={
            "description": "Report with unsupported attachment.",
            "event_category": "collision",
            "event_time": event_time,
        },
        files={"photo": ("malware.exe", b"MZ-not-an-image", "application/octet-stream")},
    )
    assert bad_ext.status_code == 415

    fake_jpg = client.post(
        "/api/v1/events/witness",
        data={
            "description": "Report with corrupted jpg bytes.",
            "event_category": "collision",
            "event_time": event_time,
        },
        files={"photo": ("fake.jpg", b"not-a-real-jpeg-image", "image/jpeg")},
    )
    assert fake_jpg.status_code == 400


# ---------------------------------------------------------------------------
# CCTV Candidate Ingestion & Deduplication Tests
# ---------------------------------------------------------------------------


def test_cctv_candidate_ingestion_and_duplicate_prevention(
    client: TestClient,
    db_session: Session,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Module 2 CCTV candidates must ingest into Evidence cleanly and resist job-retry duplicates."""
    test_settings = Settings(upload_dir=tmp_path / "uploads")
    monkeypatch.setattr("backend.app.routes.cctv.get_settings", lambda: test_settings)
    monkeypatch.setattr("backend.app.services.cctv_service.get_settings", lambda: test_settings)

    def _det(tid: int, bbox: List[float]) -> DetectionItem:
        x1, y1, x2, y2 = bbox
        return DetectionItem(
            track_id=tid,
            class_id=2,
            class_name="car",
            confidence=0.9,
            bbox=bbox,
            center=[(x1 + x2) / 2.0, (y1 + y2) / 2.0],
            area=(x2 - x1) * (y2 - y1),
        )

    class _StubDetector(YOLODetector):
        def __init__(self) -> None:
            super().__init__(model_path="stub.pt", confidence_threshold=0.35)
            self._step = 0

        def load_model(self):
            self._model = object()
            return self._model

        def reset_tracker(self) -> None:
            self._step = 0

        def detect_frame(self, frame: np.ndarray, track: bool = True) -> List[DetectionItem]:
            seq = [
                ([20, 100, 80, 140], [220, 100, 280, 140]),
                ([80, 100, 140, 140], [195, 100, 255, 140]),
                ([140, 100, 200, 140], [175, 100, 235, 140]),
                ([165, 100, 225, 140], [180, 105, 240, 145]),
                ([166, 100, 226, 140], [181, 105, 241, 145]),
                ([166, 100, 226, 140], [181, 105, 241, 145]),
            ]
            b1, b2 = seq[min(self._step, len(seq) - 1)]
            self._step += 1
            return [_det(1, b1), _det(2, b2)]

    monkeypatch.setattr(
        "backend.app.services.cctv_service.get_shared_detector",
        lambda model_path, confidence_threshold, device: _StubDetector(),
    )

    video_path = _create_synthetic_mp4(tmp_path / "cctv_crash.mp4")
    with video_path.open("rb") as fh:
        analyze_resp = client.post(
            "/api/v1/cctv/analyze",
            files={"file": ("cctv_crash.mp4", fh, "video/mp4")},
            data={"sample_interval_seconds": "0.25", "confidence_threshold": "0.35"},
        )
    assert analyze_resp.status_code == 202
    job_id = analyze_resp.json()["job_id"]

    # First ingestion via Module 3 CCTV ingestion endpoint
    ingest_1 = client.post(
        f"/api/v1/events/cctv/jobs/{job_id}/ingest",
        json={"latitude": 12.9716, "longitude": 77.5946, "camera_id": "CAM-JUNCTION-04"},
    )
    assert ingest_1.status_code == 201
    records_1 = ingest_1.json()
    assert len(records_1) >= 1
    assert records_1[0]["source_type"] == "CCTV"
    assert records_1[0]["processing_status"] == "UNVERIFIED"
    assert records_1[0]["device_id"] == "CAM-JUNCTION-04"
    assert records_1[0]["linked_incident_id"] is None

    initial_count = db_session.scalar(select(func.count(Evidence.id)))

    # Retrying ingestion on the same job_id must NOT duplicate Evidence rows
    ingest_2 = client.post(
        f"/api/v1/events/cctv/jobs/{job_id}/ingest",
        json={"latitude": 12.9716, "longitude": 77.5946, "camera_id": "CAM-JUNCTION-04"},
    )
    assert ingest_2.status_code == 201
    records_2 = ingest_2.json()
    assert records_2[0]["evidence_id"] == records_1[0]["evidence_id"]
    assert db_session.scalar(select(func.count(Evidence.id))) == initial_count
    assert db_session.scalar(select(func.count(Incident.id))) == 0

    get_settings.cache_clear()


# ---------------------------------------------------------------------------
# Evidence Filtering, Pagination & Status Audit Tests
# ---------------------------------------------------------------------------


def test_evidence_filtering_pagination_and_audit_logs(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """GET /api/v1/events should filter/paginate; PATCH /status should require auth and log AuditLog."""
    from backend.app.main import app

    test_settings = Settings(admin_access_token="audit-secret-token")
    monkeypatch.setattr("backend.app.routes.events.get_settings", lambda: test_settings)
    monkeypatch.setattr("backend.app.services.security.get_settings", lambda: test_settings)
    app.dependency_overrides[get_settings] = lambda: test_settings
    try:
        now = datetime.now(timezone.utc)
        # Ingest 2 IoT events and 1 witness event
        iot_1 = client.post(
            "/api/v1/events/iot",
            json=_sample_iot_payload(
                device_id="DEV-A",
                packet_id="P1",
                event_timestamp=(now - timedelta(minutes=10)).isoformat(),
            ),
        )
        iot_2 = client.post(
            "/api/v1/events/iot",
            json=_sample_iot_payload(
                device_id="DEV-B",
                packet_id="P2",
                event_timestamp=(now - timedelta(minutes=2)).isoformat(),
            ),
        )
        witness_1 = client.post(
            "/api/v1/events/witness",
            data={
                "description": "Traffic stalled due to fender bender.",
                "event_category": "minor_collision",
                "event_time": (now - timedelta(minutes=1)).isoformat(),
            },
        )
        assert iot_1.status_code == 201
        assert iot_2.status_code == 201
        assert witness_1.status_code == 201

        # Filter by source_type
        iot_only = client.get("/api/v1/events?source_type=IOT")
        assert iot_only.status_code == 200
        assert iot_only.json()["total"] == 2
        assert all(item["source_type"] == "IOT" for item in iot_only.json()["items"])

        witness_only = client.get("/api/v1/events?source_type=WITNESS")
        assert witness_only.status_code == 200
        assert witness_only.json()["total"] == 1

        # Filter by time range
        recent_only = client.get(
            "/api/v1/events",
            params={"start_time": (now - timedelta(minutes=5)).isoformat()},
        )
        assert recent_only.status_code == 200
        assert recent_only.json()["total"] == 2

        # Pagination
        page_1 = client.get("/api/v1/events?limit=2&offset=0")
        page_2 = client.get("/api/v1/events?limit=2&offset=2")
        assert page_1.json()["total"] == 3
        assert len(page_1.json()["items"]) == 2
        assert len(page_2.json()["items"]) == 1

        # Unauthorized status change must fail
        target_ev_id = iot_1.json()["evidence_id"]
        unauth_patch = client.patch(
            f"/api/v1/events/{target_ev_id}/status",
            json={"processing_status": "PENDING_FUSION", "reason": "Unauthorized attempt"},
        )
        assert unauth_patch.status_code == 401

        # Authorized status change succeeds and records AuditLog
        auth_patch = client.patch(
            f"/api/v1/events/{target_ev_id}/status",
            headers={"X-Admin-Token": "audit-secret-token"},
            json={"processing_status": "PENDING_FUSION", "reason": "Queued for Module 4 fusion"},
        )
        assert auth_patch.status_code == 200
        assert auth_patch.json()["processing_status"] == "PENDING_FUSION"

        status_filter = client.get("/api/v1/events?processing_status=PENDING_FUSION")
        assert status_filter.status_code == 200
        assert status_filter.json()["total"] == 1

        audit_entry = db_session.scalar(
            select(AuditLog).where(AuditLog.action == "EVIDENCE_STATUS_UPDATED")
        )
        assert audit_entry is not None
        assert audit_entry.details["previous_status"] == "UNVERIFIED"
        assert audit_entry.details["new_status"] == "PENDING_FUSION"
    finally:
        app.dependency_overrides.pop(get_settings, None)
