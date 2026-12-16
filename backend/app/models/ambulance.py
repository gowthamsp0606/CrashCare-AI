"""Extended Ambulance ORM model with capability registry, equipment, crew, and location history."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, List, Optional

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship, synonym

from backend.app.database import Base

if TYPE_CHECKING:
    from backend.app.models.dispatch import (
        AmbulanceCapabilityProfile,
        AmbulanceEquipment,
        AmbulanceLocationHistory,
        CrewQualification,
    )
    from backend.app.models.incident import Incident


def _utc_now() -> datetime:
    """Return current timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


def _ensure_utc(dt: Optional[datetime]) -> datetime:
    """Normalize datetime to timezone-aware UTC."""
    if dt is None:
        return _utc_now()
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class Ambulance(Base):
    """Represents an emergency ambulance unit, its capability profile, and current assignment."""

    __tablename__ = "ambulances"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True, index=True)
    vehicle_id: Mapped[str] = mapped_column(
        String(36),
        unique=True,
        nullable=False,
        index=True,
        default=lambda: str(uuid.uuid4()),
    )
    vehicle_number: Mapped[str] = mapped_column(String(50), unique=True, nullable=False, index=True)
    vehicle_registration = synonym("vehicle_number")

    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    availability: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="AVAILABLE",
        index=True,
    )
    capability: Mapped[str] = mapped_column(String(100), nullable=False, default="ALS")
    category: Mapped[str] = mapped_column(String(20), nullable=False, default="ALS", index=True)
    operating_region: Mapped[str] = mapped_column(String(100), nullable=False, default="DEFAULT")
    last_location_update: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
    )
    is_simulation: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)

    current_incident_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("incidents.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    current_incident: Mapped[Optional["Incident"]] = relationship(
        "Incident",
        back_populates="assigned_ambulances",
    )
    capability_profile: Mapped[Optional["AmbulanceCapabilityProfile"]] = relationship(
        "AmbulanceCapabilityProfile",
        back_populates="ambulance",
        uselist=False,
        cascade="all, delete-orphan",
    )
    equipment_items: Mapped[List["AmbulanceEquipment"]] = relationship(
        "AmbulanceEquipment",
        back_populates="ambulance",
        cascade="all, delete-orphan",
    )
    crew_members: Mapped[List["CrewQualification"]] = relationship(
        "CrewQualification",
        back_populates="ambulance",
        cascade="all, delete-orphan",
    )
    location_history: Mapped[List["AmbulanceLocationHistory"]] = relationship(
        "AmbulanceLocationHistory",
        back_populates="ambulance",
        cascade="all, delete-orphan",
    )

    def __init__(self, **kwargs: Any) -> None:
        # Synchronize Module 1 (`vehicle_number`, `capability`) and Module 5 (`vehicle_registration`, `category`)
        reg = kwargs.pop("vehicle_registration", None)
        if reg and not kwargs.get("vehicle_number"):
            kwargs["vehicle_number"] = reg

        cat = kwargs.get("category")
        cap = kwargs.get("capability")
        if cat and not cap:
            kwargs["capability"] = str(cat).strip().upper()
            kwargs["category"] = str(cat).strip().upper()
        elif cap and not cat:
            kwargs["category"] = str(cap).strip().upper()
            kwargs["capability"] = str(cap).strip().upper()
        elif cat and cap:
            kwargs["category"] = str(cat).strip().upper()
            kwargs["capability"] = str(cap).strip().upper()

        if not kwargs.get("vehicle_id"):
            kwargs["vehicle_id"] = str(uuid.uuid4())

        kwargs["last_location_update"] = _ensure_utc(kwargs.get("last_location_update"))
        super().__init__(**kwargs)
