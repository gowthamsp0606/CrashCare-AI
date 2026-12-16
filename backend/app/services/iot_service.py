"""IoT sensor evidence ingestion, classification, and device query service."""

from __future__ import annotations

import math
from typing import List, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from backend.app.config import Settings, get_settings
from backend.app.models.audit_log import AuditLog
from backend.app.models.evidence import Evidence
from backend.app.schemas.evidence import IoTDeviceSummary, IoTSensorPayload
from backend.app.services.duplicate_service import compute_dedup_hash, find_duplicate_evidence


def classify_iot_packet(payload: IoTSensorPayload) -> Tuple[str, float, str]:
    """Derive preliminary event category and conservative confidence from IoT telemetry."""
    sim_prefix = "[SIMULATION] " if payload.is_simulation else ""

    accel_norm = math.sqrt(
        payload.accelerometer.x ** 2
        + payload.accelerometer.y ** 2
        + payload.accelerometer.z ** 2
    )
    gyro_norm = math.sqrt(
        payload.gyroscope.x ** 2
        + payload.gyroscope.y ** 2
        + payload.gyroscope.z ** 2
    )

    # Detect non-responsive / dead sensor readings before impact classification
    if (
        accel_norm == 0.0
        and gyro_norm == 0.0
        and payload.impact_magnitude == 0.0
        and (payload.battery_level <= 10.0 or payload.signal_strength <= -110.0)
    ):
        return (
            "sensor_malfunction",
            0.15,
            f"{sim_prefix}Device {payload.device_id} reported zeroed IMU readings with low battery/signal.",
        )

    if payload.emergency_button:
        return (
            "emergency_button_triggered",
            0.85,
            f"{sim_prefix}Manual SOS/emergency button activated on device {payload.device_id}.",
        )

    if payload.impact_magnitude >= 4.0 or accel_norm >= 5.0:
        confidence = min(0.85, round(0.55 + (payload.impact_magnitude - 4.0) * 0.05, 3))
        gps_note = (
            " (GPS unavailable)"
            if payload.latitude is None or payload.longitude is None
            else ""
        )
        return (
            "possible_collision_impact",
            confidence,
            (
                f"{sim_prefix}High impact magnitude ({payload.impact_magnitude:.2f}g) "
                f"and angular rate ({gyro_norm:.1f} deg/s) from device {payload.device_id}{gps_note}."
            ),
        )

    if payload.impact_magnitude >= 1.5 or abs(payload.accelerometer.x) >= 1.5:
        return (
            "sudden_braking_or_jolt",
            0.45,
            (
                f"{sim_prefix}Abrupt longitudinal/impact deceleration ({payload.impact_magnitude:.2f}g) "
                f"from device {payload.device_id}."
            ),
        )

    if payload.latitude is None or (payload.location_accuracy is not None and payload.location_accuracy >= 100.0):
        return (
            "weak_gps_telemetry",
            0.25,
            f"{sim_prefix}Telemetry from device {payload.device_id} with missing or degraded GPS fix.",
        )

    return (
        "normal_movement",
        0.1,
        f"{sim_prefix}Routine telemetry packet from device {payload.device_id}.",
    )


def ingest_iot_event(
    db: Session,
    payload: IoTSensorPayload,
    settings: Optional[Settings] = None,
) -> Tuple[Evidence, bool]:
    """Validate, deduplicate, and store an IoT telemetry event as standardized Evidence."""
    active_settings = settings or get_settings()
    source_ref = (
        f"{payload.device_id}:{payload.packet_id}"
        if payload.packet_id
        else None
    )

    dedup_hash = compute_dedup_hash(
        {
            "device_id": payload.device_id,
            "event_timestamp": payload.event_timestamp.isoformat(),
            "impact_magnitude": round(payload.impact_magnitude, 3),
            "emergency_button": payload.emergency_button,
            "latitude": payload.latitude,
            "longitude": payload.longitude,
            "packet_id": payload.packet_id,
        }
    )

    existing = find_duplicate_evidence(
        db=db,
        source_type="IOT",
        dedup_hash=dedup_hash,
        reference_time=payload.event_timestamp,
        window_seconds=active_settings.duplicate_window_seconds,
        source_reference=source_ref,
    )
    if existing is not None:
        db.add(
            AuditLog(
                entity_type="evidence",
                entity_id=existing.id,
                action="DUPLICATE_IOT_SUBMISSION_DETECTED",
                details={
                    "existing_evidence_id": existing.evidence_id,
                    "device_id": payload.device_id,
                    "source_reference": source_ref,
                },
            )
        )
        db.commit()
        return existing, True

    event_category, confidence, description = classify_iot_packet(payload)
    raw_dict = payload.model_dump(mode="json")

    evidence = Evidence(
        incident_id=None,
        source="iot",
        source_type="IOT",
        source_reference=source_ref,
        latitude=payload.latitude,
        longitude=payload.longitude,
        location_accuracy=payload.location_accuracy,
        event_timestamp=payload.event_timestamp,
        event_category=event_category,
        description=description,
        confidence=confidence,
        raw_payload=raw_dict,
        payload=raw_dict,
        device_id=payload.device_id,
        processing_status="UNVERIFIED",
        dedup_hash=dedup_hash,
        is_simulation=payload.is_simulation,
    )
    db.add(evidence)
    db.flush()

    db.add(
        AuditLog(
            entity_type="evidence",
            entity_id=evidence.id,
            action="IOT_EVIDENCE_INGESTED",
            details={
                "evidence_id": evidence.evidence_id,
                "device_id": payload.device_id,
                "event_category": event_category,
                "is_simulation": payload.is_simulation,
            },
        )
    )
    db.commit()
    db.refresh(evidence)
    return evidence, False


def list_iot_devices(db: Session, limit: int = 100, offset: int = 0) -> List[IoTDeviceSummary]:
    """Return distinct IoT devices with latest observed event metadata."""
    # Query aggregated counts per device_id
    agg_stmt = (
        select(
            Evidence.device_id,
            func.count(Evidence.id).label("total_events"),
            func.max(Evidence.id).label("latest_id"),
        )
        .where(Evidence.source_type == "IOT", Evidence.device_id.is_not(None))
        .group_by(Evidence.device_id)
        .order_by(desc("latest_id"))
        .offset(offset)
        .limit(min(limit, 200))
    )
    rows = db.execute(agg_stmt).all()
    if not rows:
        return []

    latest_ids = [row.latest_id for row in rows]
    latest_records = {
        ev.id: ev
        for ev in db.scalars(select(Evidence).where(Evidence.id.in_(latest_ids))).all()
    }

    summaries: List[IoTDeviceSummary] = []
    for row in rows:
        latest = latest_records.get(row.latest_id)
        if latest is None or row.device_id is None:
            continue
        summaries.append(
            IoTDeviceSummary(
                device_id=row.device_id,
                total_events=row.total_events,
                last_event_timestamp=latest.event_timestamp,
                last_event_category=latest.event_category,
                last_processing_status=latest.processing_status,
                last_latitude=latest.latitude,
                last_longitude=latest.longitude,
                is_simulation=latest.is_simulation,
            )
        )
    return summaries


def get_iot_evidence(db: Session, evidence_id: str) -> Evidence:
    """Retrieve a single IoT Evidence record by UUID evidence_id or numeric ID."""
    stmt = select(Evidence).where(Evidence.source_type == "IOT")
    if evidence_id.isdigit():
        stmt = stmt.where((Evidence.evidence_id == evidence_id) | (Evidence.id == int(evidence_id)))
    else:
        stmt = stmt.where(Evidence.evidence_id == evidence_id)

    record = db.scalar(stmt)
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"IoT evidence '{evidence_id}' not found.",
        )
    return record
