"""Hardened real-device / webhook / phone / ESP32 ingest endpoints with API-key, HMAC, and idempotency support."""

from __future__ import annotations

import hashlib
import hmac
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.config import Settings, get_settings
from backend.app.database import get_db
from backend.app.models.external_data import IngestIdempotencyRecord
from backend.app.schemas.evidence import IoTSensorPayload, Vector3D
from backend.app.services.iot_service import ingest_iot_event
from backend.app.services.security import enforce_ingestion_rate_limit

router = APIRouter(prefix="/ingest", tags=["Hardened Real-Device Ingest"])


class WebhookIoTTelemetry(BaseModel):
    """Flexible MQTT/webhook/ESP32/phone JSON payload translated to validated IoTSensorPayload."""

    device_id: str = Field(..., min_length=2, max_length=100)
    event_timestamp: Optional[datetime] = None
    latitude: Optional[float] = Field(default=None, ge=-90.0, le=90.0)
    longitude: Optional[float] = Field(default=None, ge=-180.0, le=180.0)
    location_accuracy: Optional[float] = Field(default=None, ge=0.0, le=50000.0)
    acc_x: float = 0.0
    acc_y: float = 0.0
    acc_z: float = 1.0
    gyro_x: float = 0.0
    gyro_y: float = 0.0
    gyro_z: float = 0.0
    impact_magnitude: float = Field(..., ge=0.0, le=200.0)
    emergency_button: bool = False
    battery_level: float = Field(default=95.0, ge=0.0, le=100.0)
    signal_strength: float = Field(default=-65.0, ge=-140.0, le=100.0)
    packet_id: Optional[str] = Field(default=None, max_length=100)
    source_protocol: str = Field(default="HTTPS_WEBHOOK", max_length=40)
    is_simulation: bool = False
    metadata: Optional[Dict[str, Any]] = None


def _verify_ingest_security(
    raw_body: bytes,
    *,
    x_ingest_key: Optional[str],
    x_signature: Optional[str],
    settings: Settings,
) -> None:
    """Enforce optional API key allow-list and optional HMAC-SHA256 body signature."""
    configured_keys = settings.ingest_api_keys
    if settings.ingest_require_key:
        if not configured_keys:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="INGEST_REQUIRE_KEY=true but INGEST_API_KEYS is empty.",
            )
        if not x_ingest_key or not any(hmac.compare_digest(x_ingest_key.strip(), k) for k in configured_keys):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or missing X-Ingest-Key header.",
            )
    elif configured_keys and x_ingest_key:
        if not any(hmac.compare_digest(x_ingest_key.strip(), k) for k in configured_keys):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid X-Ingest-Key credential.",
            )

    secret = (settings.iot_hmac_secret or "").strip()
    if secret:
        if not x_signature:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Missing X-CrashCare-Signature HMAC-SHA256 header.",
            )
        expected = "sha256=" + hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
        sig_norm = x_signature.strip()
        if not sig_norm.startswith("sha256="):
            sig_norm = f"sha256={sig_norm}"
        if not hmac.compare_digest(sig_norm.lower(), expected.lower()):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid X-CrashCare-Signature HMAC digest.",
            )


@router.post(
    "/webhook/iot",
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(enforce_ingestion_rate_limit)],
    summary="Ingest real-format ESP32 / MQTT bridge / Phone webhook crash telemetry",
)
async def ingest_iot_webhook(
    request: Request,
    payload: WebhookIoTTelemetry,
    x_ingest_key: Optional[str] = Header(default=None, alias="X-Ingest-Key"),
    x_signature: Optional[str] = Header(default=None, alias="X-CrashCare-Signature"),
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Validate optional X-Ingest-Key, HMAC-SHA256 signature, and Idempotency-Key before persisting IoT evidence."""
    settings = get_settings()
    raw_body = await request.body()
    _verify_ingest_security(
        raw_body,
        x_ingest_key=x_ingest_key,
        x_signature=x_signature,
        settings=settings,
    )

    if idempotency_key:
        clean_key = idempotency_key.strip()[:160]
        existing = db.scalar(
            select(IngestIdempotencyRecord).where(
                IngestIdempotencyRecord.idempotency_key == clean_key
            )
        )
        if existing is not None:
            return {
                **existing.response_payload,
                "idempotent_replay": True,
                "idempotency_key": clean_key,
            }

    iot_payload = IoTSensorPayload(
        device_id=payload.device_id,
        event_timestamp=payload.event_timestamp or datetime.now(timezone.utc),
        latitude=payload.latitude,
        longitude=payload.longitude,
        location_accuracy=payload.location_accuracy,
        accelerometer=Vector3D(x=payload.acc_x, y=payload.acc_y, z=payload.acc_z),
        gyroscope=Vector3D(x=payload.gyro_x, y=payload.gyro_y, z=payload.gyro_z),
        impact_magnitude=payload.impact_magnitude,
        emergency_button=payload.emergency_button,
        battery_level=payload.battery_level,
        signal_strength=payload.signal_strength,
        packet_id=payload.packet_id or idempotency_key,
        scenario=None,
        is_simulation=payload.is_simulation,
        metadata={
            **(payload.metadata or {}),
            "source_protocol": payload.source_protocol,
            "ingest_channel": "HARDENED_WEBHOOK",
        },
    )
    ev, is_dup = ingest_iot_event(db=db, payload=iot_payload, settings=settings)

    result = {
        "status": "DUPLICATE" if is_dup else "ACCEPTED",
        "evidence_id": ev.evidence_id,
        "db_id": ev.id,
        "device_id": ev.device_id,
        "event_category": ev.event_category,
        "confidence": ev.confidence,
        "processing_status": "DUPLICATE" if is_dup else ev.processing_status,
        "duplicate_detected": is_dup,
        "idempotent_replay": False,
        "is_simulation": ev.is_simulation,
    }
    if idempotency_key:
        db.add(
            IngestIdempotencyRecord(
                idempotency_key=idempotency_key.strip()[:160],
                source_type="IOT_WEBHOOK",
                endpoint=str(request.url.path),
                evidence_id=ev.evidence_id,
                response_payload=result,
            )
        )
        db.commit()
    return result


@router.post(
    "/test",
    dependencies=[Depends(enforce_ingestion_rate_limit)],
    summary="Validate and dry-run real-device JSON format without mutating operational incidents",
)
async def ingest_format_test(
    request: Request,
    payload: WebhookIoTTelemetry,
    x_ingest_key: Optional[str] = Header(default=None, alias="X-Ingest-Key"),
    x_signature: Optional[str] = Header(default=None, alias="X-CrashCare-Signature"),
) -> Dict[str, Any]:
    """Echo schema validation and auth/HMAC check cleanly for ESP32, mobile apps, or curl testing."""
    settings = get_settings()
    raw_body = await request.body()
    _verify_ingest_security(
        raw_body,
        x_ingest_key=x_ingest_key,
        x_signature=x_signature,
        settings=settings,
    )
    return {
        "validated": True,
        "device_id": payload.device_id,
        "impact_magnitude": payload.impact_magnitude,
        "hmac_verified": bool(settings.iot_hmac_secret.strip()),
        "api_key_checked": bool(settings.ingest_api_keys or settings.ingest_require_key),
        "is_simulation": payload.is_simulation,
        "message": "Real-device telemetry payload valid and accepted by ingest gateway.",
    }
