"""ORM models for multi-source evidence fusion, injury intelligence, and emergency handovers."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.database import Base


def _utc_now() -> datetime:
    """Return current timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


class FusionGroup(Base):
    """Proposed or reviewed grouping of correlated evidence records."""

    __tablename__ = "fusion_groups"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
        index=True,
    )
    incident_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("incidents.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="PROPOSED", index=True)
    classification: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    overall_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    contributing_evidence_ids: Mapped[List[str]] = mapped_column(JSON, nullable=False, default=list)
    conflicting_observations: Mapped[List[str]] = mapped_column(JSON, nullable=False, default=list)
    missing_information: Mapped[List[str]] = mapped_column(JSON, nullable=False, default=list)
    explanation: Mapped[Dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    is_simulation: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    reviewed_by: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    review_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
        onupdate=_utc_now,
    )

    proposals: Mapped[List["FusionProposal"]] = relationship(
        "FusionProposal",
        back_populates="fusion_group",
        cascade="all, delete-orphan",
    )


class FusionProposal(Base):
    """Pairwise evidence correlation proposal with structured explanation."""

    __tablename__ = "fusion_proposals"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
        index=True,
    )
    fusion_group_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("fusion_groups.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    evidence_a_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("evidences.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    evidence_b_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("evidences.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    match_score: Mapped[float] = mapped_column(Float, nullable=False)
    classification: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    geographic_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    temporal_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    category_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    quality_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    corroboration_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    distance_meters: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    time_diff_seconds: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    explanation: Mapped[Dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    conflicting_observations: Mapped[List[str]] = mapped_column(JSON, nullable=False, default=list)
    missing_information: Mapped[List[str]] = mapped_column(JSON, nullable=False, default=list)
    approval_status: Mapped[str] = mapped_column(String(30), nullable=False, default="PENDING", index=True)
    is_simulation: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utc_now)

    fusion_group: Mapped[Optional["FusionGroup"]] = relationship("FusionGroup", back_populates="proposals")
    decisions: Mapped[List["FusionDecision"]] = relationship(
        "FusionDecision",
        back_populates="proposal",
        cascade="all, delete-orphan",
    )


class FusionDecision(Base):
    """Tracks human reviewer approvals, rejections, manual links, and unmerges."""

    __tablename__ = "fusion_decisions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    proposal_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("fusion_proposals.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    fusion_group_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("fusion_groups.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    decision: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    decided_by: Mapped[str] = mapped_column(String(100), nullable=False)
    reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    resulting_incident_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("incidents.id", ondelete="SET NULL"),
        nullable=True,
    )
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utc_now)

    proposal: Mapped[Optional["FusionProposal"]] = relationship("FusionProposal", back_populates="decisions")


class IncidentIntelligence(Base):
    """Stores preliminary injury concerns and epistemic observation summary for an Incident."""

    __tablename__ = "incident_intelligence"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("incidents.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        index=True,
    )
    fusion_group_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("fusion_groups.id", ondelete="SET NULL"),
        nullable=True,
    )
    urgency_flag: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    urgency_reasons: Mapped[List[str]] = mapped_column(JSON, nullable=False, default=list)
    injury_concerns: Mapped[List[Dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    missing_information: Mapped[List[str]] = mapped_column(JSON, nullable=False, default=list)
    conflicting_observations: Mapped[List[str]] = mapped_column(JSON, nullable=False, default=list)
    confirmed_observations: Mapped[List[str]] = mapped_column(JSON, nullable=False, default=list)
    reported_observations: Mapped[List[str]] = mapped_column(JSON, nullable=False, default=list)
    inferred_observations: Mapped[List[str]] = mapped_column(JSON, nullable=False, default=list)
    clinical_review_status: Mapped[str] = mapped_column(String(60), nullable=False, default="PENDING_CLINICAL_ASSESSMENT")
    medical_safety_disclaimer: Mapped[str] = mapped_column(Text, nullable=False)
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
        onupdate=_utc_now,
    )


class PatientAssessment(Base):
    """Authorized clinical/responder patient assessment record (allows UNKNOWN values)."""

    __tablename__ = "patient_assessments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("incidents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    patient_reference: Mapped[str] = mapped_column(String(100), nullable=False)
    consciousness_status: Mapped[str] = mapped_column(String(60), nullable=False, default="UNKNOWN")
    breathing_status: Mapped[str] = mapped_column(String(60), nullable=False, default="UNKNOWN")
    major_visible_bleeding: Mapped[str] = mapped_column(String(60), nullable=False, default="UNKNOWN")
    suspected_injury_areas: Mapped[List[str]] = mapped_column(JSON, nullable=False, default=list)
    entrapment_status: Mapped[str] = mapped_column(String(60), nullable=False, default="UNKNOWN")
    reported_symptoms: Mapped[List[str]] = mapped_column(JSON, nullable=False, default=list)
    vital_signs: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)
    assessment_source: Mapped[str] = mapped_column(String(100), nullable=False)
    assessment_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utc_now)
    missing_information: Mapped[List[str]] = mapped_column(JSON, nullable=False, default=list)
    clinical_review_status: Mapped[str] = mapped_column(String(60), nullable=False, default="CLINICAL_REVIEW_RECORDED")
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class EmergencyRecommendationRecord(Base):
    """Persisted explainable emergency recommendation for an Incident."""

    __tablename__ = "emergency_recommendations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("incidents.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        index=True,
    )
    incident_summary: Mapped[str] = mapped_column(Text, nullable=False)
    urgency_flag: Mapped[str] = mapped_column(String(60), nullable=False)
    observed_information: Mapped[List[str]] = mapped_column(JSON, nullable=False, default=list)
    potential_concerns: Mapped[List[str]] = mapped_column(JSON, nullable=False, default=list)
    missing_information: Mapped[List[str]] = mapped_column(JSON, nullable=False, default=list)
    uncertainty_notes: Mapped[List[str]] = mapped_column(JSON, nullable=False, default=list)
    recommended_actions: Mapped[List[Dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    suggested_ambulance_capability: Mapped[str] = mapped_column(String(150), nullable=False)
    suggested_hospital_specialties: Mapped[List[str]] = mapped_column(JSON, nullable=False, default=list)
    medical_safety_disclaimer: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
        onupdate=_utc_now,
    )


class EmergencyHandoverRecord(Base):
    """Persisted reusable structured emergency handover packet for an Incident."""

    __tablename__ = "emergency_handovers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    handover_id: Mapped[str] = mapped_column(String(36), unique=True, nullable=False, index=True)
    incident_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("incidents.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        index=True,
    )
    payload: Mapped[Dict[str, Any]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
        onupdate=_utc_now,
    )
