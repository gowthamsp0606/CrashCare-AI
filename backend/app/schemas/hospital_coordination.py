"""Pydantic schemas for hospital requirement derivation, matching, pre-alerts, and coordination."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class HospitalRecommendRequest(BaseModel):
    """Optional authorized clinical override when running hospital matching."""

    override_specialties: Optional[List[str]] = None
    override_facilities: Optional[List[str]] = None
    require_icu: Optional[bool] = None
    override_reason: Optional[str] = Field(default=None, max_length=500)


class HospitalRequirementRead(BaseModel):
    """Structured hospital clinical requirement profile."""

    incident_id: int
    patient_condition_status: str
    clinical_confirmation_required: bool
    require_icu: bool
    mandatory_specialties: List[str]
    preferred_specialties: List[str]
    mandatory_facilities: List[str]
    preferred_facilities: List[str]
    potential_concerns: List[str]
    missing_clinical_information: List[str]
    uncertainty_notes: List[str]
    rationale: str


class HospitalCandidateRead(BaseModel):
    """Evaluated hospital candidate (eligible or excluded) for frontend coordination UI."""

    hospital_id: int
    hospital_uuid: str
    name: str
    hospital_type: str
    operating_status: str
    ed_status: str
    latitude: float
    longitude: float
    is_simulation: bool
    data_source_label: str  # "SIMULATED" or "REGISTERED"
    eligible: bool
    rank_order: Optional[int] = None
    overall_score: float
    capability_score: float
    facility_score: float
    acceptance_score: float
    travel_time_score: float
    freshness_score: float
    readiness_score: float
    route_distance_km: Optional[float] = None
    estimated_travel_time_min: Optional[float] = None
    travel_time_source: str
    is_live_traffic: bool = False
    availability_confidence: float
    freshness_state: str
    last_update_timestamp: Optional[datetime] = None
    facility_verification: Dict[str, Any]
    specialty_verification: Dict[str, Any]
    availability_status: Dict[str, Any]
    exclusion_reasons: List[str]
    missing_information: List[str]
    explanation: str
    route_geometry: Optional[Dict[str, Any]] = None


class HospitalRecommendationResponse(BaseModel):
    """Frontend-ready hospital matching recommendation payload."""

    recommendation_id: str
    incident_id: int
    status: str
    incident_summary: str
    injury_concern_summary: List[str]
    required_specialties: List[str]
    required_facilities: List[str]
    requirement_details: HospitalRequirementRead
    recommended_hospital: Optional[HospitalCandidateRead] = None
    alternative_hospitals: List[HospitalCandidateRead]
    excluded_hospitals: List[HospitalCandidateRead]
    routing_origin_note: str
    confidence_and_limitations: List[str]
    destination_approval_status: str
    hospital_response_status: str
    selected_hospital_id: Optional[int] = None
    active_alert_id: Optional[str] = None
    availability_ttl_seconds: Optional[int] = None
    explanation_summary: str


class SelectDestinationRequest(BaseModel):
    """Authorized dispatcher destination selection request."""

    hospital_id: int
    reason: Optional[str] = Field(default=None, max_length=500)


class ChangeDestinationRequest(BaseModel):
    """Authorized destination change request requiring an explicit audit reason."""

    new_hospital_id: int
    reason: str = Field(..., min_length=3, max_length=500)


class HospitalAlertRespondRequest(BaseModel):
    """Authorized hospital response to a pre-arrival notification."""

    response_status: Literal[
        "ACKNOWLEDGED",
        "ACCEPTED",
        "CONDITIONALLY_ACCEPTED",
        "REJECTED",
    ]
    conditions: Optional[str] = Field(default=None, max_length=500)
    reason: Optional[str] = Field(default=None, max_length=500)


class HospitalArrivalRequest(BaseModel):
    """Authorized confirmation that ambulance arrived at the accepted hospital."""

    notes: Optional[str] = Field(default=None, max_length=500)


class HospitalPreAlertRead(BaseModel):
    """Persisted pre-arrival notification and response status."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    incident_id: int
    hospital_id: int
    dispatch_id: Optional[str] = None
    ambulance_id: Optional[int] = None
    status: str
    estimated_arrival_min: Optional[float] = None
    payload: Dict[str, Any]
    sent_by: Optional[str] = None
    sent_at: Optional[datetime] = None
    expires_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime
