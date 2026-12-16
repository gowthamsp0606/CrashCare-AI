"""Pydantic schemas for ambulances, capability registry, equipment, crew, and location updates."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator


class AmbulanceCategory(str, Enum):
    """Supported ambulance operational capability categories."""

    BLS = "BLS"
    ALS = "ALS"
    CCT = "CCT"


class AmbulanceAvailability(str, Enum):
    """Operational availability states for ambulance units."""

    AVAILABLE = "AVAILABLE"
    RESERVED = "RESERVED"
    DISPATCH_PENDING_APPROVAL = "DISPATCH_PENDING_APPROVAL"
    DISPATCHED = "DISPATCHED"
    EN_ROUTE = "EN_ROUTE"
    ARRIVED_AT_SCENE = "ARRIVED_AT_SCENE"
    PATIENT_ONBOARD = "PATIENT_ONBOARD"
    TRANSPORTING = "TRANSPORTING"
    COMPLETED = "COMPLETED"
    OUT_OF_SERVICE = "OUT_OF_SERVICE"
    CANCELLED = "CANCELLED"


class EquipmentItemInput(BaseModel):
    """Equipment registration entry for an ambulance."""

    equipment_code: str = Field(..., min_length=2, max_length=80)
    display_name: str = Field(..., min_length=2, max_length=150)
    quantity: int = Field(default=1, ge=1, le=50)
    is_operational: bool = True
    is_verified: bool = True
    expires_at: Optional[datetime] = None


class EquipmentItemRead(BaseModel):
    """Persisted equipment record."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    equipment_code: str
    display_name: str
    quantity: int
    is_operational: bool
    is_verified: bool
    expires_at: Optional[datetime] = None
    last_checked_at: datetime


class CrewMemberInput(BaseModel):
    """Qualified crew assignment entry for an ambulance."""

    staff_name: str = Field(..., min_length=2, max_length=120)
    role_code: str = Field(..., min_length=2, max_length=60)
    qualification_label: str = Field(..., min_length=2, max_length=150)
    is_verified: bool = True
    is_on_duty: bool = True
    expires_at: Optional[datetime] = None


class CrewMemberRead(BaseModel):
    """Persisted crew qualification record."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    staff_name: str
    role_code: str
    qualification_label: str
    is_verified: bool
    is_on_duty: bool
    expires_at: Optional[datetime] = None


class CapabilityProfileRead(BaseModel):
    """Persisted capability certification profile."""

    model_config = ConfigDict(from_attributes=True)

    category: str
    certification_status: str
    certification_expires_at: Optional[datetime] = None
    verified_by: Optional[str] = None
    verified_at: Optional[datetime] = None
    notes: Optional[str] = None


class CapabilitiesUpdateRequest(BaseModel):
    """Payload to register or update verified ambulance equipment, crew, and certification."""

    category: Optional[AmbulanceCategory] = None
    certification_status: str = Field(default="VERIFIED", max_length=30)
    certification_expires_at: Optional[datetime] = None
    verified_by: Optional[str] = Field(default=None, max_length=100)
    notes: Optional[str] = Field(default=None, max_length=500)
    equipment_items: List[EquipmentItemInput] = Field(default_factory=list)
    crew_members: List[CrewMemberInput] = Field(default_factory=list)


class AmbulanceCreateRequest(BaseModel):
    """Payload to register a BLS, ALS, or CCT ambulance."""

    vehicle_registration: str = Field(..., min_length=3, max_length=50)
    category: AmbulanceCategory
    latitude: float = Field(..., ge=-90.0, le=90.0)
    longitude: float = Field(..., ge=-180.0, le=180.0)
    operating_region: str = Field(default="DEFAULT", min_length=2, max_length=100)
    availability: AmbulanceAvailability = AmbulanceAvailability.AVAILABLE
    last_location_update: Optional[datetime] = None
    is_simulation: bool = False
    certification_status: str = Field(default="VERIFIED", max_length=30)
    certification_expires_at: Optional[datetime] = None
    equipment_items: List[EquipmentItemInput] = Field(default_factory=list)
    crew_members: List[CrewMemberInput] = Field(default_factory=list)


class AmbulanceUpdateRequest(BaseModel):
    """Partial update payload for ambulance details and operational availability."""

    operating_region: Optional[str] = Field(default=None, min_length=2, max_length=100)
    availability: Optional[AmbulanceAvailability] = None
    category: Optional[AmbulanceCategory] = None


class AmbulanceLocationUpdateRequest(BaseModel):
    """GPS telemetry update for an ambulance unit."""

    latitude: float = Field(..., ge=-90.0, le=90.0)
    longitude: float = Field(..., ge=-180.0, le=180.0)
    recorded_at: Optional[datetime] = None
    source: str = Field(default="GPS_DEVICE", max_length=40)

    @model_validator(mode="after")
    def validate_coordinates_and_time(self) -> "AmbulanceLocationUpdateRequest":
        """Reject null-island (0,0) and far-future timestamps."""
        if self.latitude == 0.0 and self.longitude == 0.0:
            raise ValueError("Null-island (0.0, 0.0) GPS coordinate is not a valid ambulance location.")
        if self.recorded_at is not None:
            dt = self.recorded_at.replace(tzinfo=timezone.utc) if self.recorded_at.tzinfo is None else self.recorded_at.astimezone(timezone.utc)
            if (dt - datetime.now(timezone.utc)).total_seconds() > 300:
                raise ValueError("recorded_at cannot be more than 5 minutes in the future.")
            self.recorded_at = dt
        return self


class AmbulanceLocationHistoryRead(BaseModel):
    """Persisted GPS telemetry entry."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    latitude: float
    longitude: float
    recorded_at: datetime
    source: str


class AmbulanceRead(BaseModel):
    """Detailed representation of an Ambulance record (compatible with Module 1 + Module 5)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    vehicle_id: str
    vehicle_number: str
    vehicle_registration: str
    latitude: float
    longitude: float
    availability: str
    capability: str
    category: str
    operating_region: str
    last_location_update: datetime
    is_simulation: bool = False
    current_incident_id: Optional[int] = None
    capability_profile: Optional[CapabilityProfileRead] = None
    equipment_items: List[EquipmentItemRead] = Field(default_factory=list)
    crew_members: List[CrewMemberRead] = Field(default_factory=list)


class AmbulanceHistoryResponse(BaseModel):
    """Location and dispatch history for a registered ambulance."""

    ambulance_id: int
    vehicle_registration: str
    current_availability: str
    location_history: List[AmbulanceLocationHistoryRead]
    dispatch_audit_history: List[Dict[str, Any]]
