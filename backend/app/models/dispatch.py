"""ORM models for ambulance capability registry, transport requirements, matching, reservations, and dispatch."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Dict, List, Optional

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.database import Base

if TYPE_CHECKING:
    from backend.app.models.ambulance import Ambulance


def _utc_now() -> datetime:
    """Return current timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


class AmbulanceCapabilityProfile(Base):
    """Stores verified operational category and certification validity for an ambulance."""

    __tablename__ = "ambulance_capability_profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ambulance_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("ambulances.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        index=True,
    )
    category: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    certification_status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="VERIFIED",
        index=True,
    )
    certification_expires_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    verified_by: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
        onupdate=_utc_now,
    )

    ambulance: Mapped["Ambulance"] = relationship("Ambulance", back_populates="capability_profile")


class AmbulanceEquipment(Base):
    """Registered medical equipment item carried by a specific ambulance."""

    __tablename__ = "ambulance_equipment"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ambulance_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("ambulances.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    equipment_code: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    display_name: Mapped[str] = mapped_column(String(150), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    is_operational: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utc_now)

    ambulance: Mapped["Ambulance"] = relationship("Ambulance", back_populates="equipment_items")


class CrewQualification(Base):
    """Registered and qualified medical staff assigned to an ambulance."""

    __tablename__ = "crew_qualifications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ambulance_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("ambulances.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    staff_name: Mapped[str] = mapped_column(String(120), nullable=False)
    role_code: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    qualification_label: Mapped[str] = mapped_column(String(150), nullable=False)
    is_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_on_duty: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    ambulance: Mapped["Ambulance"] = relationship("Ambulance", back_populates="crew_members")


class AmbulanceLocationHistory(Base):
    """Chronological GPS telemetry log for an ambulance unit."""

    __tablename__ = "ambulance_location_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ambulance_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("ambulances.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utc_now, index=True)
    source: Mapped[str] = mapped_column(String(40), nullable=False, default="GPS_UPDATE")

    ambulance: Mapped["Ambulance"] = relationship("Ambulance", back_populates="location_history")


class TransportRequirementRecord(Base):
    """Structured patient transport requirement derived from Module 4 outputs."""

    __tablename__ = "transport_requirements"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("incidents.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        index=True,
    )
    required_category: Mapped[str] = mapped_column(String(30), nullable=False)
    preferred_category: Mapped[str] = mapped_column(String(30), nullable=False)
    clinical_review_priority: Mapped[str] = mapped_column(String(30), nullable=False)
    patient_condition_status: Mapped[str] = mapped_column(String(40), nullable=False)
    mandatory_equipment: Mapped[List[str]] = mapped_column(JSON, nullable=False, default=list)
    recommended_equipment: Mapped[List[str]] = mapped_column(JSON, nullable=False, default=list)
    mandatory_crew_roles: Mapped[List[str]] = mapped_column(JSON, nullable=False, default=list)
    potential_concerns: Mapped[List[str]] = mapped_column(JSON, nullable=False, default=list)
    missing_information: Mapped[List[str]] = mapped_column(JSON, nullable=False, default=list)
    uncertainty_notes: Mapped[List[str]] = mapped_column(JSON, nullable=False, default=list)
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
        onupdate=_utc_now,
    )


class AmbulanceMatchResult(Base):
    """Evaluated eligibility and ranking breakdown for a single ambulance against an incident."""

    __tablename__ = "ambulance_match_results"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("incidents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    requirement_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("transport_requirements.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    ambulance_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("ambulances.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    eligible: Mapped[bool] = mapped_column(Boolean, nullable=False, index=True)
    rank_order: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    overall_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    capability_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    equipment_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    crew_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    travel_time_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    freshness_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    route_distance_km: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    estimated_travel_time_min: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    travel_time_source: Mapped[str] = mapped_column(String(40), nullable=False, default="FALLBACK_ESTIMATE")
    is_live_traffic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    location_fresh: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    location_age_seconds: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    exclusion_reasons: Mapped[List[str]] = mapped_column(JSON, nullable=False, default=list)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    route_geometry: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utc_now)


class DispatchRecord(Base):
    """Controlled dispatch workflow record requiring authorized dispatcher approval."""

    __tablename__ = "dispatch_records"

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
    ambulance_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("ambulances.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    recommended_ambulance_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(
        String(40),
        nullable=False,
        default="DISPATCH_PENDING_APPROVAL",
        index=True,
    )
    previous_ambulance_status: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    recommendation_payload: Mapped[Dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    requested_by: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    approved_by: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_by: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    cancelled_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    cancellation_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
        onupdate=_utc_now,
    )


class AmbulanceReservation(Base):
    """Concurrency-safe ambulance reservation lock (unique non-null active_ambulance_id)."""

    __tablename__ = "ambulance_reservations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    dispatch_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("dispatch_records.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        index=True,
    )
    ambulance_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("ambulances.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # Enforces DB-level exclusivity while active; set to NULL when released.
    active_ambulance_id: Mapped[Optional[int]] = mapped_column(Integer, unique=True, nullable=True)
    incident_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("incidents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="RESERVED", index=True)
    reserved_by: Mapped[str] = mapped_column(String(100), nullable=False)
    reserved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utc_now)
    released_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class DispatchAuditHistory(Base):
    """Immutable audit log of dispatch lifecycle transitions and approvals."""

    __tablename__ = "dispatch_audit_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    dispatch_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("dispatch_records.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    ambulance_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("ambulances.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    incident_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("incidents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    action: Mapped[str] = mapped_column(String(60), nullable=False)
    previous_status: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    new_status: Mapped[str] = mapped_column(String(40), nullable=False)
    actor: Mapped[str] = mapped_column(String(100), nullable=False)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utc_now)
