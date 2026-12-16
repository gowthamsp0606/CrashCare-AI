"""Common multi-source Evidence ORM model supporting CCTV, IoT, and Witness reports."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Dict, Optional

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship, synonym

from backend.app.database import Base

if TYPE_CHECKING:
    from backend.app.models.incident import Incident


def _utc_now() -> datetime:
    """Return current timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


def _ensure_utc(dt: Optional[datetime]) -> Optional[datetime]:
    """Normalize datetimes to timezone-aware UTC."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class Evidence(Base):
    """Unified evidence record for CCTV, IoT sensor, and human witness reports."""

    __tablename__ = "evidences"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True, index=True)
    evidence_id: Mapped[str] = mapped_column(
        String(36),
        unique=True,
        nullable=False,
        index=True,
        default=lambda: str(uuid.uuid4()),
    )

    # Nullable link to an Incident (maintained alongside linked_incident_id synonym)
    incident_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("incidents.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    linked_incident_id = synonym("incident_id")

    # Source metadata (keep lowercase `source` for Module 1/2 compatibility + uppercase `source_type`)
    source: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    source_type: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    source_reference: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, index=True)

    # Event classification & timestamps (UTC)
    event_type: Mapped[str] = mapped_column(String(100), nullable=False)
    event_category: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
    )
    event_timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
        index=True,
    )
    received_timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
        index=True,
    )

    # Geospatial coordinates (nullable to support reports/sensors without GPS fix)
    latitude: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    longitude: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    location_accuracy: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    location_description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Content, scoring, and provenance
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.5)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    payload: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)
    raw_payload: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)
    media_path: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    device_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True, index=True)

    # Lifecycle, deduplication, simulation flag & protected witness contact
    processing_status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="UNVERIFIED",
        index=True,
    )
    dedup_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    is_simulation: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    contact_info: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)

    incident: Mapped[Optional["Incident"]] = relationship(
        "Incident",
        back_populates="evidences",
    )

    def __init__(self, **kwargs: Any) -> None:
        # Synchronize Module 1/2 legacy field names and Module 3 canonical names seamlessly.
        source_val = kwargs.get("source")
        source_type_val = kwargs.get("source_type")
        if source_type_val and not source_val:
            kwargs["source"] = str(source_type_val).strip().lower()
            kwargs["source_type"] = str(source_type_val).strip().upper()
        elif source_val and not source_type_val:
            kwargs["source_type"] = str(source_val).strip().upper()
            kwargs["source"] = str(source_val).strip().lower()
        elif source_val and source_type_val:
            kwargs["source"] = str(source_val).strip().lower()
            kwargs["source_type"] = str(source_type_val).strip().upper()

        ev_type = kwargs.get("event_type")
        ev_cat = kwargs.get("event_category")
        if ev_cat and not ev_type:
            kwargs["event_type"] = ev_cat
        elif ev_type and not ev_cat:
            kwargs["event_category"] = ev_type

        ts = _ensure_utc(kwargs.get("timestamp"))
        ev_ts = _ensure_utc(kwargs.get("event_timestamp"))
        now = _utc_now()
        if ev_ts and not ts:
            kwargs["timestamp"] = ev_ts
            kwargs["event_timestamp"] = ev_ts
        elif ts and not ev_ts:
            kwargs["timestamp"] = ts
            kwargs["event_timestamp"] = ts
        elif ts and ev_ts:
            kwargs["timestamp"] = ts
            kwargs["event_timestamp"] = ev_ts
        else:
            kwargs["timestamp"] = now
            kwargs["event_timestamp"] = now

        if "received_timestamp" not in kwargs or kwargs["received_timestamp"] is None:
            kwargs["received_timestamp"] = now
        else:
            kwargs["received_timestamp"] = _ensure_utc(kwargs["received_timestamp"])

        payload_val = kwargs.get("payload")
        raw_val = kwargs.get("raw_payload")
        if raw_val is not None and payload_val is None:
            kwargs["payload"] = raw_val
        elif payload_val is not None and raw_val is None:
            kwargs["raw_payload"] = payload_val

        if not kwargs.get("evidence_id"):
            kwargs["evidence_id"] = str(uuid.uuid4())

        if not kwargs.get("processing_status"):
            kwargs["processing_status"] = "UNVERIFIED"

        super().__init__(**kwargs)
