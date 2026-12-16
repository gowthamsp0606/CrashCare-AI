"""Pydantic schemas for multi-source evidence ingestion, querying, and review."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, model_validator


class SourceType(str, Enum):
    """Supported evidence ingestion sources."""

    CCTV = "CCTV"
    IOT = "IOT"
    WITNESS = "WITNESS"


class ProcessingStatus(str, Enum):
    """Lifecycle states for collected evidence records."""

    UNVERIFIED = "UNVERIFIED"
    PENDING_FUSION = "PENDING_FUSION"
    VERIFIED = "VERIFIED"
    REJECTED = "REJECTED"
    DUPLICATE = "DUPLICATE"


class IoTScenario(str, Enum):
    """Supported software IoT simulation scenarios."""

    NORMAL_MOVEMENT = "NORMAL_MOVEMENT"
    SUDDEN_BRAKING = "SUDDEN_BRAKING"
    POSSIBLE_COLLISION = "POSSIBLE_COLLISION"
    EMERGENCY_BUTTON = "EMERGENCY_BUTTON"
    SENSOR_MALFUNCTION = "SENSOR_MALFUNCTION"
    DUPLICATE_EVENT = "DUPLICATE_EVENT"
    WEAK_GPS_SIGNAL = "WEAK_GPS_SIGNAL"


def _normalize_utc(dt: datetime) -> datetime:
    """Normalize naive or offset-aware datetimes to UTC."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class EvidenceRead(BaseModel):
    """Compatibility schema used by CCTV promotion and internal evidence lookups (no private contact)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    evidence_id: str
    incident_id: Optional[int] = None
    linked_incident_id: Optional[int] = None
    source: str
    source_type: str
    source_reference: Optional[str] = None
    event_type: str
    event_category: str
    timestamp: datetime
    event_timestamp: datetime
    received_timestamp: datetime
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    location_accuracy: Optional[float] = None
    location_description: Optional[str] = None
    confidence: float
    description: Optional[str] = None
    media_path: Optional[str] = None
    device_id: Optional[str] = None
    processing_status: str
    is_simulation: bool = False
    payload: Optional[Dict[str, Any]] = None


class EvidencePublicRead(BaseModel):
    """Public-safe standardized evidence representation (excludes raw_payload and contact_info)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    evidence_id: str
    source_type: str
    source_reference: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    location_accuracy: Optional[float] = None
    location_description: Optional[str] = None
    event_timestamp: datetime
    received_timestamp: datetime
    event_category: str
    description: Optional[str] = None
    confidence: float
    media_path: Optional[str] = None
    device_id: Optional[str] = None
    processing_status: str
    linked_incident_id: Optional[int] = None
    is_simulation: bool = False


class EvidenceFullDetailRead(EvidencePublicRead):
    """Authorized detailed view including raw_payload and optional witness contact_info."""

    raw_payload: Optional[Dict[str, Any]] = None
    contact_info: Optional[Dict[str, Any]] = None
    access_level: str = "authorized"


class EvidenceListResponse(BaseModel):
    """Paginated evidence list response."""

    items: List[EvidencePublicRead]
    total: int
    limit: int
    offset: int


class Vector3D(BaseModel):
    """Three-axis sensor reading."""

    x: float = Field(..., ge=-200.0, le=200.0)
    y: float = Field(..., ge=-200.0, le=200.0)
    z: float = Field(..., ge=-200.0, le=200.0)


class IoTSensorPayload(BaseModel):
    """Incoming IoT roadside or vehicle-mounted telemetry packet."""

    device_id: str = Field(..., min_length=2, max_length=100)
    event_timestamp: datetime
    latitude: Optional[float] = Field(default=None, ge=-90.0, le=90.0)
    longitude: Optional[float] = Field(default=None, ge=-180.0, le=180.0)
    location_accuracy: Optional[float] = Field(default=None, ge=0.0, le=50000.0)
    accelerometer: Vector3D
    gyroscope: Vector3D
    impact_magnitude: float = Field(..., ge=0.0, le=200.0)
    emergency_button: bool = False
    battery_level: float = Field(..., ge=0.0, le=100.0)
    signal_strength: float = Field(..., ge=-140.0, le=100.0)
    packet_id: Optional[str] = Field(default=None, max_length=100)
    scenario: Optional[str] = Field(default=None, max_length=60)
    is_simulation: bool = False
    metadata: Optional[Dict[str, Any]] = None

    @model_validator(mode="after")
    def validate_coordinates_and_timestamp(self) -> "IoTSensorPayload":
        """Require paired GPS coordinates when provided and normalize timestamp to UTC."""
        self.device_id = self.device_id.strip()
        if not self.device_id:
            raise ValueError("device_id cannot be blank.")

        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("latitude and longitude must both be provided together or both omitted.")

        self.event_timestamp = _normalize_utc(self.event_timestamp)
        now = datetime.now(timezone.utc)
        if (self.event_timestamp - now).total_seconds() > 300:
            raise ValueError("event_timestamp cannot be more than 5 minutes in the future.")
        return self


class IoTIngestResponse(BaseModel):
    """Response returned after processing an IoT sensor submission."""

    evidence_id: str
    db_id: int
    device_id: str
    event_category: str
    confidence: float
    processing_status: str
    duplicate_detected: bool
    is_simulation: bool
    message: str


class IoTSimulateRequest(BaseModel):
    """Configuration for generating and ingesting simulated IoT sensor events."""

    scenario: IoTScenario
    device_count: int = Field(default=1, ge=1, le=20)
    events_per_device: int = Field(default=1, ge=1, le=20)
    seed: Optional[int] = Field(default=42)
    base_latitude: float = Field(default=12.9716, ge=-90.0, le=90.0)
    base_longitude: float = Field(default=77.5946, ge=-180.0, le=180.0)


class IoTSimulateResponse(BaseModel):
    """Summary of simulated IoT events submitted through the ingestion pipeline."""

    scenario: str
    simulation_label: str = "SIMULATION"
    seed: Optional[int] = None
    generated_count: int
    ingested_count: int
    duplicate_count: int
    results: List[IoTIngestResponse]


class IoTDeviceSummary(BaseModel):
    """Aggregated view of an IoT device seen in ingested evidence."""

    device_id: str
    total_events: int
    last_event_timestamp: datetime
    last_event_category: str
    last_processing_status: str
    last_latitude: Optional[float] = None
    last_longitude: Optional[float] = None
    is_simulation: bool


class WitnessReportPublicRead(BaseModel):
    """Public-safe witness report schema (strictly excludes contact_info)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    evidence_id: str
    source_type: str
    event_category: str
    description: Optional[str] = None
    event_timestamp: datetime
    received_timestamp: datetime
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    location_accuracy: Optional[float] = None
    location_description: Optional[str] = None
    media_path: Optional[str] = None
    confidence: float
    processing_status: str
    linked_incident_id: Optional[int] = None


class WitnessReportAuthorizedRead(WitnessReportPublicRead):
    """Authorized witness report view including optional contact_info."""

    contact_info: Optional[Dict[str, Any]] = None


class WitnessListResponse(BaseModel):
    """Paginated witness reports response."""

    items: List[Union[WitnessReportPublicRead, WitnessReportAuthorizedRead]]
    total: int
    limit: int
    offset: int


class WitnessIngestResponse(BaseModel):
    """Response returned after submitting a human witness report."""

    evidence_id: str
    db_id: int
    processing_status: str
    duplicate_detected: bool
    media_path: Optional[str] = None
    message: str


class EvidenceStatusUpdateRequest(BaseModel):
    """Authorized review status update payload."""

    processing_status: Literal[
        "UNVERIFIED",
        "PENDING_FUSION",
        "VERIFIED",
        "REJECTED",
        "DUPLICATE",
    ]
    reason: Optional[str] = Field(default=None, max_length=500)


class CCTVEvidenceIngestRequest(BaseModel):
    """Optional overrides when ingesting a Module 2 CCTV candidate into Evidence."""

    latitude: Optional[float] = Field(default=None, ge=-90.0, le=90.0)
    longitude: Optional[float] = Field(default=None, ge=-180.0, le=180.0)
    location_accuracy: Optional[float] = Field(default=None, ge=0.0, le=50000.0)
    camera_id: Optional[str] = Field(default=None, max_length=100)

    @model_validator(mode="after")
    def validate_paired_gps(self) -> "CCTVEvidenceIngestRequest":
        """Ensure latitude and longitude are paired if supplied."""
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("latitude and longitude must both be provided together or both omitted.")
        return self
