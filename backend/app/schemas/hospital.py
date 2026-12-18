"""Pydantic schemas for hospital registry, specialties, facilities, and availability."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, model_validator


class SpecialtyCategory(str, Enum):
    """Supported hospital clinical specialty categories."""

    GENERAL_EMERGENCY = "GENERAL_EMERGENCY"
    TRAUMA_CARE = "TRAUMA_CARE"
    NEUROSURGERY = "NEUROSURGERY"
    NEUROLOGY = "NEUROLOGY"
    CARDIAC_CARE = "CARDIAC_CARE"
    CARDIOTHORACIC_SURGERY = "CARDIOTHORACIC_SURGERY"
    ORTHOPEDIC_TRAUMA = "ORTHOPEDIC_TRAUMA"
    SPINAL_SURGERY = "SPINAL_SURGERY"
    BURNS_CARE = "BURNS_CARE"
    PEDIATRIC_TRAUMA = "PEDIATRIC_TRAUMA"
    INTENSIVE_CARE = "INTENSIVE_CARE"
    EMERGENCY_SURGERY = "EMERGENCY_SURGERY"
    BLOOD_BANK = "BLOOD_BANK"


class CapabilityState(str, Enum):
    """Verification/availability states for hospital capabilities."""

    VERIFIED_AVAILABLE = "VERIFIED_AVAILABLE"
    VERIFIED_UNAVAILABLE = "VERIFIED_UNAVAILABLE"
    UNKNOWN = "UNKNOWN"
    STALE_INFORMATION = "STALE_INFORMATION"


class HospitalSpecialtyInput(BaseModel):
    """Input entry for a hospital clinical specialty."""

    specialty_code: SpecialtyCategory
    verification_status: CapabilityState = CapabilityState.UNKNOWN
    availability_status: CapabilityState = CapabilityState.UNKNOWN
    specialist_available: CapabilityState = CapabilityState.UNKNOWN
    last_verified_at: Optional[datetime] = None
    data_source: str = Field(default="MANUAL_REGISTRY", max_length=100)
    notes: Optional[str] = Field(default=None, max_length=500)


class HospitalSpecialtyRead(BaseModel):
    """Persisted hospital specialty capability."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    specialty_code: str
    verification_status: str
    availability_status: str
    specialist_available: str
    last_verified_at: Optional[datetime] = None
    data_source: str
    notes: Optional[str] = None


class HospitalFacilityInput(BaseModel):
    """Input entry for a hospital facility or equipment item."""

    facility_code: str = Field(..., min_length=2, max_length=80)
    facility_name: str = Field(..., min_length=2, max_length=150)
    verification_status: CapabilityState = CapabilityState.UNKNOWN
    availability_status: CapabilityState = CapabilityState.UNKNOWN
    last_verified_at: Optional[datetime] = None
    data_source: str = Field(default="MANUAL_REGISTRY", max_length=100)
    notes: Optional[str] = Field(default=None, max_length=500)


class HospitalFacilityRead(BaseModel):
    """Persisted hospital facility capability."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    facility_code: str
    facility_name: str
    verification_status: str
    availability_status: str
    last_verified_at: Optional[datetime] = None
    data_source: str
    notes: Optional[str] = None


class HospitalAvailabilityInput(BaseModel):
    """Input to update hospital readiness and bed/theatre availability."""

    ed_readiness: CapabilityState = CapabilityState.UNKNOWN
    icu_availability: CapabilityState = CapabilityState.UNKNOWN
    neuro_icu_availability: CapabilityState = CapabilityState.UNKNOWN
    cardiac_icu_availability: CapabilityState = CapabilityState.UNKNOWN
    operating_theatre_readiness: CapabilityState = CapabilityState.UNKNOWN
    specialist_availability: CapabilityState = CapabilityState.UNKNOWN
    blood_bank_readiness: CapabilityState = CapabilityState.UNKNOWN
    incoming_acceptance_status: str = Field(
        default="UNKNOWN",
        pattern="^(ACCEPTING|CONDITIONAL|DIVERTING|NOT_ACCEPTING|UNKNOWN)$",
    )
    icu_beds_available: Optional[int] = Field(default=None, ge=0, le=500)
    last_updated_at: Optional[datetime] = None
    expires_at: Optional[datetime] = None
    source: str = Field(default="MANUAL_UPDATE", max_length=100)
    verification_state: CapabilityState = CapabilityState.UNKNOWN


class HospitalAvailabilityRead(BaseModel):
    """Persisted hospital availability record."""

    model_config = ConfigDict(from_attributes=True)

    ed_readiness: str
    icu_availability: str
    neuro_icu_availability: str
    cardiac_icu_availability: str
    operating_theatre_readiness: str
    specialist_availability: str
    blood_bank_readiness: str
    incoming_acceptance_status: str
    icu_beds_available: Optional[int] = None
    last_updated_at: datetime
    expires_at: Optional[datetime] = None
    source: str
    verification_state: str


class HospitalCreateRequest(BaseModel):
    """Payload to register a hospital with explicit specialties, facilities, and availability."""

    name: str = Field(..., min_length=3, max_length=150)
    address: str = Field(..., min_length=3, max_length=255)
    latitude: float = Field(..., ge=-90.0, le=90.0)
    longitude: float = Field(..., ge=-180.0, le=180.0)
    hospital_type: str = Field(default="GENERAL_EMERGENCY", max_length=60)
    ed_status: str = Field(default="UNKNOWN", pattern="^(OPEN|LIMITED|DIVERTING|CLOSED|UNKNOWN)$")
    operating_status: str = Field(default="OPERATIONAL", pattern="^(OPERATIONAL|LIMITED|CLOSED)$")
    contact_details: Optional[Dict[str, Any]] = None
    operating_hours: str = Field(default="24x7", max_length=100)
    data_source: str = Field(default="MANUAL_REGISTRY", max_length=100)
    is_simulation: bool = False
    specialties: List[HospitalSpecialtyInput] = Field(default_factory=list)
    facilities: List[HospitalFacilityInput] = Field(default_factory=list)
    availability: Optional[HospitalAvailabilityInput] = None

    @model_validator(mode="after")
    def validate_coordinates(self) -> "HospitalCreateRequest":
        """Reject null-island (0.0, 0.0) hospital coordinates."""
        if self.latitude == 0.0 and self.longitude == 0.0:
            raise ValueError("Null-island (0.0, 0.0) GPS coordinate is not valid for a hospital.")
        return self


class HospitalUpdateRequest(BaseModel):
    """Partial update payload for hospital registry metadata."""

    address: Optional[str] = Field(default=None, min_length=3, max_length=255)
    hospital_type: Optional[str] = Field(default=None, max_length=60)
    ed_status: Optional[str] = Field(default=None, pattern="^(OPEN|LIMITED|DIVERTING|CLOSED|UNKNOWN)$")
    operating_status: Optional[str] = Field(default=None, pattern="^(OPERATIONAL|LIMITED|CLOSED)$")
    contact_details: Optional[Dict[str, Any]] = None
    operating_hours: Optional[str] = Field(default=None, max_length=100)


class HospitalCapabilitiesUpdateRequest(BaseModel):
    """Payload to add or update verified hospital specialties and facilities."""

    specialties: List[HospitalSpecialtyInput] = Field(default_factory=list)
    facilities: List[HospitalFacilityInput] = Field(default_factory=list)


class HospitalReadinessResponse(BaseModel):
    """Current readiness and data-freshness assessment for a hospital."""

    hospital_id: int
    hospital_uuid: str
    name: str
    operating_status: str
    ed_status: str
    freshness_state: str
    age_seconds: Optional[float] = None
    ttl_seconds: Optional[int] = None
    is_simulation: bool
    availability: Optional[HospitalAvailabilityRead] = None
    freshness_note: str


class HospitalRead(BaseModel):
    """Detailed Hospital record (compatible with Module 1 + extended Module 6 registry)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    hospital_id: str
    name: str
    address: str
    latitude: float
    longitude: float
    hospital_type: str
    ed_status: str
    operating_status: str
    contact_details: Optional[Dict[str, Any]] = None
    operating_hours: str
    last_verified_at: Optional[datetime] = None
    data_source: str
    is_simulation: bool = False
    capabilities: Union[List[str], Dict[str, Any]]
    readiness_status: str
    specialties: List[HospitalSpecialtyRead] = Field(default_factory=list)
    facilities: List[HospitalFacilityRead] = Field(default_factory=list)
    availability: Optional[HospitalAvailabilityRead] = None
