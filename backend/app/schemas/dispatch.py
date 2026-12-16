"""Pydantic schemas for transport requirements, ambulance matching, and dispatch workflow."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class TransportRequirementRead(BaseModel):
    """Structured patient transport requirement derived from Module 4 outputs."""

    incident_id: int
    required_category: str
    preferred_category: str
    clinical_review_priority: str
    patient_condition_status: str
    mandatory_equipment: List[str]
    recommended_equipment: List[str]
    mandatory_crew_roles: List[str]
    potential_concerns: List[str]
    missing_information: List[str]
    uncertainty_notes: List[str]
    rationale: str


class AmbulanceCandidateRead(BaseModel):
    """Evaluated ambulance match candidate (eligible or excluded) with transparent explanation."""

    ambulance_id: int
    vehicle_id: str
    vehicle_registration: str
    category: str
    availability: str
    operating_region: str
    latitude: float
    longitude: float
    is_simulation: bool
    eligible: bool
    rank_order: Optional[int] = None
    overall_score: float
    capability_score: float
    equipment_score: float
    crew_score: float
    travel_time_score: float
    freshness_score: float
    route_distance_km: Optional[float] = None
    estimated_travel_time_min: Optional[float] = None
    travel_time_source: str
    is_live_traffic: bool = False
    location_fresh: bool
    location_age_seconds: float
    equipment_compatibility: Dict[str, Any]
    crew_compatibility: Dict[str, Any]
    exclusion_reasons: List[str]
    explanation: str
    route_geometry: Optional[Dict[str, Any]] = None
    data_origin: str = "SIMULATION"
    location_source_label: str = "Simulation — not a live ambulance feed."


class DispatchRecommendationResponse(BaseModel):
    """Frontend-ready dispatch recommendation payload."""

    dispatch_id: str
    incident_id: int
    status: str
    incident_summary: str
    patient_requirement: TransportRequirementRead
    potential_injury_concerns: List[str]
    missing_clinical_information: List[str]
    required_ambulance_type: str
    recommended_ambulance: Optional[AmbulanceCandidateRead] = None
    alternative_eligible_ambulances: List[AmbulanceCandidateRead]
    excluded_ambulances: List[AmbulanceCandidateRead]
    available_fleet_count: int
    confidence_and_limitations: List[str]
    human_approval_status: str
    explanation_summary: str


class DispatchApproveRequest(BaseModel):
    """Authorized dispatcher approval payload."""

    ambulance_id: Optional[int] = Field(
        default=None,
        description="Optional override to approve an eligible alternative ambulance; defaults to recommended_ambulance.",
    )
    notes: Optional[str] = Field(default=None, max_length=500)


class DispatchCancelRequest(BaseModel):
    """Authorized dispatch cancellation payload."""

    reason: str = Field(..., min_length=3, max_length=500)


class DispatchStatusUpdateRequest(BaseModel):
    """Authorized operational status progression for an approved dispatch."""

    status: Literal[
        "DISPATCHED",
        "EN_ROUTE",
        "ARRIVED_AT_SCENE",
        "PATIENT_ONBOARD",
        "TRANSPORTING",
        "COMPLETED",
    ]
    notes: Optional[str] = Field(default=None, max_length=500)


class DispatchRecordRead(BaseModel):
    """Persisted dispatch record summary."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    incident_id: int
    ambulance_id: Optional[int] = None
    recommended_ambulance_id: Optional[int] = None
    status: str
    previous_ambulance_status: Optional[str] = None
    requested_by: Optional[str] = None
    approved_by: Optional[str] = None
    approved_at: Optional[datetime] = None
    cancelled_by: Optional[str] = None
    cancelled_at: Optional[datetime] = None
    cancellation_reason: Optional[str] = None
    completed_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime
