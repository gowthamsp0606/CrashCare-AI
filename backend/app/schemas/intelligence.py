"""Pydantic schemas for Module 4 evidence fusion, injury intelligence, recommendations, and handovers."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field


class FusionRunRequest(BaseModel):
    """Optional request body to run evidence correlation on all or selected evidence IDs."""

    evidence_ids: Optional[List[str]] = None


class FusionReviewRequest(BaseModel):
    """Authorized reviewer decision request for approving or rejecting a proposal."""

    reason: Optional[str] = Field(default=None, max_length=500)
    latitude: Optional[float] = Field(default=None, ge=-90.0, le=90.0)
    longitude: Optional[float] = Field(default=None, ge=-180.0, le=180.0)


class ManualLinkRequest(BaseModel):
    """Authorized manual linking of evidence IDs into an incident."""

    evidence_ids: List[str] = Field(..., min_length=1)
    incident_id: Optional[int] = None
    reason: Optional[str] = Field(default=None, max_length=500)
    latitude: Optional[float] = Field(default=None, ge=-90.0, le=90.0)
    longitude: Optional[float] = Field(default=None, ge=-180.0, le=180.0)


class UnmergeRequest(BaseModel):
    """Authorized request to unmerge evidence records from an incident."""

    evidence_ids: Optional[List[str]] = None
    reason: Optional[str] = Field(default=None, max_length=500)


class FusionReplayEvidenceItem(BaseModel):
    """Public-safe contributing evidence summary for Fusion Replay UI."""

    evidence_id: str
    db_id: int
    source_type: str
    source_timestamp: Optional[datetime] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    location_accuracy: Optional[float] = None
    event_category: str
    description: Optional[str] = None
    confidence: float
    processing_status: str
    is_simulation: bool


class FusionDecisionRead(BaseModel):
    """Human reviewer decision record."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    decision: str
    decided_by: str
    reason: Optional[str] = None
    resulting_incident_id: Optional[int] = None
    timestamp: datetime


class FusionProposalRead(BaseModel):
    """Pairwise evidence fusion proposal with structured explanation and replay context."""

    proposal_id: str
    fusion_group_id: Optional[str] = None
    match_score: float
    classification: str
    geographic_score: float
    temporal_score: float
    category_score: float
    quality_score: float
    corroboration_score: float
    distance_meters: Optional[float] = None
    time_diff_seconds: Optional[float] = None
    approval_status: str
    matching_explanation: Dict[str, Any]
    conflicting_observations: List[str]
    missing_information: List[str]
    contributing_evidences: List[FusionReplayEvidenceItem]
    human_reviewer_decision: Optional[FusionDecisionRead] = None
    is_simulation: bool
    created_at: datetime


class FusionGroupSummary(BaseModel):
    """Proposed multi-evidence fusion group summary."""

    group_id: str
    incident_id: Optional[int] = None
    status: str
    classification: str
    overall_score: float
    contributing_evidence_ids: List[str]
    conflicting_observations: List[str]
    missing_information: List[str]
    explanation: Dict[str, Any]
    is_simulation: bool


class FusionRunResponse(BaseModel):
    """Result returned by POST /api/v1/intelligence/fusion/run."""

    eligible_evidence_count: int
    proposals_count: int
    groups_count: int
    groups: List[FusionGroupSummary]
    proposals: List[FusionProposalRead]


class FusionReplayResponse(BaseModel):
    """Structured Fusion Replay payload for frontend timeline and decision inspection."""

    total_groups: int
    total_proposals: int
    groups: List[FusionGroupSummary]
    proposals: List[FusionProposalRead]


class FusionActionResponse(BaseModel):
    """Result returned after approving, rejecting, manually linking, or unmerging evidence."""

    status: str
    decision: str
    proposal_id: Optional[str] = None
    fusion_group_id: Optional[str] = None
    incident_id: Optional[int] = None
    affected_evidence_ids: List[str]
    message: str


class PatientAssessmentInput(BaseModel):
    """Authorized clinical/responder assessment input (unknown values allowed; vitals optional)."""

    patient_reference: str = Field(default="PATIENT-1", min_length=1, max_length=100)
    consciousness_status: str = Field(default="UNKNOWN", max_length=60)
    breathing_status: str = Field(default="UNKNOWN", max_length=60)
    major_visible_bleeding: str = Field(default="UNKNOWN", max_length=60)
    suspected_injury_areas: List[str] = Field(default_factory=list)
    entrapment_status: str = Field(default="UNKNOWN", max_length=60)
    reported_symptoms: List[str] = Field(default_factory=list)
    vital_signs: Optional[Dict[str, Any]] = None
    assessment_source: str = Field(default="AUTHORIZED_RESPONDER", min_length=2, max_length=100)
    clinical_review_status: str = Field(default="CLINICAL_REVIEW_RECORDED", max_length=60)
    notes: Optional[str] = Field(default=None, max_length=1000)


class PatientAssessmentRead(BaseModel):
    """Persisted patient assessment record."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    incident_id: int
    patient_reference: str
    consciousness_status: str
    breathing_status: str
    major_visible_bleeding: str
    suspected_injury_areas: List[str]
    entrapment_status: str
    reported_symptoms: List[str]
    vital_signs: Optional[Dict[str, Any]] = None
    assessment_source: str
    assessment_timestamp: datetime
    missing_information: List[str]
    clinical_review_status: str
    notes: Optional[str] = None


class IncidentIntelligenceResponse(BaseModel):
    """Complete structured incident intelligence output."""

    incident_id: int
    incident_type: str
    status: str
    priority: str
    latitude: float
    longitude: float
    simulation_mode: bool
    urgency_flag: str
    urgency_reasons: List[str]
    injury_concerns: List[Dict[str, Any]]
    missing_information: List[str]
    conflicting_observations: List[str]
    confirmed_observations: List[str]
    reported_observations: List[str]
    inferred_observations: List[str]
    clinical_review_status: str
    patient_assessments: List[PatientAssessmentRead]
    contributing_evidences: List[FusionReplayEvidenceItem]
    medical_safety_disclaimer: str


class EmergencyRecommendationResponse(BaseModel):
    """Explainable emergency recommendation API response."""

    incident_id: int
    incident_summary: str
    urgency_flag: str
    observed_information: List[str]
    potential_concerns: List[str]
    missing_information: List[str]
    uncertainty_notes: List[str]
    recommended_actions: List[Dict[str, Any]]
    suggested_ambulance_capability: str
    suggested_hospital_specialties: List[str]
    medical_safety_disclaimer: str


class EmergencyHandoverResponse(BaseModel):
    """Structured handover packet response."""

    handover_id: str
    incident_id: int
    payload: Dict[str, Any]
    created_at: datetime
    updated_at: datetime
