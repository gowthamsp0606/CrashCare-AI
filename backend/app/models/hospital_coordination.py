"""ORM models for hospital capabilities, availability snapshots, matching, pre-alerts, and destination decisions."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Dict, List, Optional

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.database import Base

if TYPE_CHECKING:
    from backend.app.models.hospital import Hospital


def _utc_now() -> datetime:
    """Return current timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


class HospitalSpecialty(Base):
    """Registered clinical specialty for a hospital with verification & availability status."""

    __tablename__ = "hospital_specialties"
    __table_args__ = (
        UniqueConstraint("hospital_id", "specialty_code", name="uq_hospital_specialty_code"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    hospital_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("hospitals.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    specialty_code: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    verification_status: Mapped[str] = mapped_column(String(30), nullable=False, default="UNKNOWN")
    availability_status: Mapped[str] = mapped_column(String(30), nullable=False, default="UNKNOWN")
    specialist_available: Mapped[str] = mapped_column(String(30), nullable=False, default="UNKNOWN")
    last_verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    data_source: Mapped[str] = mapped_column(String(100), nullable=False, default="MANUAL_REGISTRY")
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    hospital: Mapped["Hospital"] = relationship("Hospital", back_populates="specialties")


class HospitalFacility(Base):
    """Registered diagnostic/treatment facility or equipment capability for a hospital."""

    __tablename__ = "hospital_facilities"
    __table_args__ = (
        UniqueConstraint("hospital_id", "facility_code", name="uq_hospital_facility_code"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    hospital_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("hospitals.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    facility_code: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    facility_name: Mapped[str] = mapped_column(String(150), nullable=False)
    verification_status: Mapped[str] = mapped_column(String(30), nullable=False, default="UNKNOWN")
    availability_status: Mapped[str] = mapped_column(String(30), nullable=False, default="UNKNOWN")
    last_verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    data_source: Mapped[str] = mapped_column(String(100), nullable=False, default="MANUAL_REGISTRY")
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    hospital: Mapped["Hospital"] = relationship("Hospital", back_populates="facilities")


class HospitalCapability(Base):
    """Unified capability index row combining hospital specialties and facilities."""

    __tablename__ = "hospital_capabilities"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    hospital_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("hospitals.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    capability_kind: Mapped[str] = mapped_column(String(30), nullable=False)  # SPECIALTY or FACILITY
    capability_code: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    verification_status: Mapped[str] = mapped_column(String(30), nullable=False, default="UNKNOWN")
    availability_status: Mapped[str] = mapped_column(String(30), nullable=False, default="UNKNOWN")
    last_verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    data_source: Mapped[str] = mapped_column(String(100), nullable=False, default="MANUAL_REGISTRY")
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    hospital: Mapped["Hospital"] = relationship("Hospital", back_populates="capability_entries")


class HospitalAvailability(Base):
    """Current readiness & bed/theatre availability record with freshness metadata."""

    __tablename__ = "hospital_availability"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    hospital_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("hospitals.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        index=True,
    )
    ed_readiness: Mapped[str] = mapped_column(String(30), nullable=False, default="UNKNOWN")
    icu_availability: Mapped[str] = mapped_column(String(30), nullable=False, default="UNKNOWN")
    neuro_icu_availability: Mapped[str] = mapped_column(String(30), nullable=False, default="UNKNOWN")
    cardiac_icu_availability: Mapped[str] = mapped_column(String(30), nullable=False, default="UNKNOWN")
    operating_theatre_readiness: Mapped[str] = mapped_column(String(30), nullable=False, default="UNKNOWN")
    specialist_availability: Mapped[str] = mapped_column(String(30), nullable=False, default="UNKNOWN")
    blood_bank_readiness: Mapped[str] = mapped_column(String(30), nullable=False, default="UNKNOWN")
    incoming_acceptance_status: Mapped[str] = mapped_column(String(30), nullable=False, default="UNKNOWN")
    icu_beds_available: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    last_updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utc_now)
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    source: Mapped[str] = mapped_column(String(100), nullable=False, default="UNVERIFIED")
    verification_state: Mapped[str] = mapped_column(String(30), nullable=False, default="UNKNOWN")

    hospital: Mapped["Hospital"] = relationship("Hospital", back_populates="availability")


class HospitalReadinessSnapshot(Base):
    """Historical readiness snapshot log for hospital availability changes."""

    __tablename__ = "hospital_readiness_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    hospital_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("hospitals.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    ed_readiness: Mapped[str] = mapped_column(String(30), nullable=False)
    icu_availability: Mapped[str] = mapped_column(String(30), nullable=False)
    neuro_icu_availability: Mapped[str] = mapped_column(String(30), nullable=False)
    cardiac_icu_availability: Mapped[str] = mapped_column(String(30), nullable=False)
    operating_theatre_readiness: Mapped[str] = mapped_column(String(30), nullable=False)
    blood_bank_readiness: Mapped[str] = mapped_column(String(30), nullable=False)
    incoming_acceptance_status: Mapped[str] = mapped_column(String(30), nullable=False)
    verification_state: Mapped[str] = mapped_column(String(30), nullable=False)
    source: Mapped[str] = mapped_column(String(100), nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utc_now, index=True)

    hospital: Mapped["Hospital"] = relationship("Hospital", back_populates="readiness_snapshots")


class HospitalMatchResult(Base):
    """Per-hospital eligibility and ranking result for an incident."""

    __tablename__ = "hospital_match_results"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("incidents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    hospital_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("hospitals.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    eligible: Mapped[bool] = mapped_column(Boolean, nullable=False, index=True)
    rank_order: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    overall_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    capability_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    facility_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    acceptance_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    travel_time_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    freshness_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    readiness_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    route_distance_km: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    estimated_travel_time_min: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    travel_time_source: Mapped[str] = mapped_column(String(40), nullable=False, default="FALLBACK_ESTIMATE")
    is_live_traffic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    availability_confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    freshness_state: Mapped[str] = mapped_column(String(30), nullable=False, default="UNKNOWN")
    exclusion_reasons: Mapped[List[str]] = mapped_column(JSON, nullable=False, default=list)
    missing_information: Mapped[List[str]] = mapped_column(JSON, nullable=False, default=list)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    route_geometry: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utc_now)


class HospitalRecommendation(Base):
    """Top-level hospital matching recommendation & destination coordination status for an incident."""

    __tablename__ = "hospital_recommendations"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
        index=True,
    )
    incident_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("incidents.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        index=True,
    )
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="DESTINATION_PENDING_APPROVAL", index=True)
    recommended_hospital_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("hospitals.id", ondelete="SET NULL"),
        nullable=True,
    )
    selected_hospital_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("hospitals.id", ondelete="SET NULL"),
        nullable=True,
    )
    required_specialties: Mapped[List[str]] = mapped_column(JSON, nullable=False, default=list)
    required_facilities: Mapped[List[str]] = mapped_column(JSON, nullable=False, default=list)
    recommendation_payload: Mapped[Dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
        onupdate=_utc_now,
    )


class HospitalPreAlert(Base):
    """Structured hospital pre-arrival notification with explicit acceptance workflow."""

    __tablename__ = "hospital_pre_alerts"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
        index=True,
    )
    incident_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("incidents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    hospital_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("hospitals.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    dispatch_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    ambulance_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="NOT_SENT", index=True)
    estimated_arrival_min: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    payload: Mapped[Dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    sent_by: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    sent_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
        onupdate=_utc_now,
    )


class HospitalResponse(Base):
    """Authorized hospital acknowledgement, acceptance, or rejection response."""

    __tablename__ = "hospital_responses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    alert_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("hospital_pre_alerts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    hospital_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("hospitals.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    response_status: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    responded_by: Mapped[str] = mapped_column(String(100), nullable=False)
    conditions: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    responded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utc_now)


class HospitalDestinationDecision(Base):
    """Audit record of destination selections, destination changes, and arrival confirmations."""

    __tablename__ = "hospital_destination_decisions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("incidents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    hospital_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("hospitals.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    previous_hospital_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    decision_type: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    decided_by: Mapped[str] = mapped_column(String(100), nullable=False)
    route_distance_km: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    estimated_arrival_min: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utc_now)


class HospitalAuditHistory(Base):
    """Immutable audit trail for hospital readiness, pre-alerts, and destination changes."""

    __tablename__ = "hospital_audit_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    hospital_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("hospitals.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    incident_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("incidents.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    alert_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True, index=True)
    action: Mapped[str] = mapped_column(String(60), nullable=False)
    previous_status: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    new_status: Mapped[str] = mapped_column(String(40), nullable=False)
    actor: Mapped[str] = mapped_column(String(100), nullable=False)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utc_now)
