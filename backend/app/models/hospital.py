"""Extended Hospital ORM model with specialty/facility registry and readiness relationships."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Union

from sqlalchemy import JSON, Boolean, DateTime, Float, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.database import Base

if TYPE_CHECKING:
    from backend.app.models.hospital_coordination import (
        HospitalAvailability,
        HospitalCapability,
        HospitalFacility,
        HospitalReadinessSnapshot,
        HospitalSpecialty,
    )


def _ensure_utc(dt: Optional[datetime]) -> Optional[datetime]:
    """Normalize optional datetime to UTC."""
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


class Hospital(Base):
    """Represents a receiving hospital, its emergency status, and verified capabilities."""

    __tablename__ = "hospitals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True, index=True)
    hospital_id: Mapped[str] = mapped_column(
        String(36),
        unique=True,
        nullable=False,
        index=True,
        default=lambda: str(uuid.uuid4()),
    )
    name: Mapped[str] = mapped_column(String(150), unique=True, nullable=False, index=True)
    address: Mapped[str] = mapped_column(String(255), nullable=False, default="Address not specified")
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    hospital_type: Mapped[str] = mapped_column(String(60), nullable=False, default="GENERAL_EMERGENCY")
    ed_status: Mapped[str] = mapped_column(String(40), nullable=False, default="UNKNOWN", index=True)
    operating_status: Mapped[str] = mapped_column(String(30), nullable=False, default="OPERATIONAL", index=True)
    contact_details: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)
    operating_hours: Mapped[str] = mapped_column(String(100), nullable=False, default="24x7")
    last_verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    data_source: Mapped[str] = mapped_column(String(100), nullable=False, default="MANUAL_REGISTRY")
    is_simulation: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)

    # Preserved Module 1 fields
    capabilities: Mapped[Union[List[str], Dict[str, Any]]] = mapped_column(
        JSON,
        nullable=False,
        default=list,
    )
    readiness_status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="READY",
        index=True,
    )

    specialties: Mapped[List["HospitalSpecialty"]] = relationship(
        "HospitalSpecialty",
        back_populates="hospital",
        cascade="all, delete-orphan",
    )
    facilities: Mapped[List["HospitalFacility"]] = relationship(
        "HospitalFacility",
        back_populates="hospital",
        cascade="all, delete-orphan",
    )
    capability_entries: Mapped[List["HospitalCapability"]] = relationship(
        "HospitalCapability",
        back_populates="hospital",
        cascade="all, delete-orphan",
    )
    availability: Mapped[Optional["HospitalAvailability"]] = relationship(
        "HospitalAvailability",
        back_populates="hospital",
        uselist=False,
        cascade="all, delete-orphan",
    )
    readiness_snapshots: Mapped[List["HospitalReadinessSnapshot"]] = relationship(
        "HospitalReadinessSnapshot",
        back_populates="hospital",
        cascade="all, delete-orphan",
    )

    def __init__(self, **kwargs: Any) -> None:
        if not kwargs.get("hospital_id"):
            kwargs["hospital_id"] = str(uuid.uuid4())
        if "last_verified_at" in kwargs:
            kwargs["last_verified_at"] = _ensure_utc(kwargs["last_verified_at"])
        super().__init__(**kwargs)
