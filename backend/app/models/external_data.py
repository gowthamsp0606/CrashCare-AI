"""ORM models for real external open-data caches, mapped OSM facilities, and MoRTH historical statistics."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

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
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.database import Base


def _utc_now() -> datetime:
    """Return current timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


class MappedFacility(Base):
    """Real OpenStreetMap / Overpass healthcare facility cached in SQLite."""

    __tablename__ = "mapped_facilities"
    __table_args__ = (
        UniqueConstraint("source", "source_id", name="uq_mapped_facility_source_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source: Mapped[str] = mapped_column(String(60), nullable=False, default="OPENSTREETMAP_OVERPASS")
    source_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    facility_type: Mapped[str] = mapped_column(String(60), nullable=False, default="hospital")
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    address: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    bbox_key: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    verification_status: Mapped[str] = mapped_column(
        String(40), nullable=False, default="UNVERIFIED_EXTERNAL"
    )
    mapped_attributes: Mapped[Dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    unknown_attributes: Mapped[List[str]] = mapped_column(JSON, nullable=False, default=list)
    linked_hospital_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("hospitals.id", ondelete="SET NULL"), nullable=True, index=True
    )
    source_attribution: Mapped[str] = mapped_column(
        String(200),
        nullable=False,
        default="Mapped hospital — OpenStreetMap (ODbL)",
    )
    last_fetched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )
    is_stale: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, onupdate=_utc_now
    )


class GeocodingCache(Base):
    """Persistent Nominatim geocoding / reverse-geocoding cache."""

    __tablename__ = "geocoding_cache"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    query_key: Mapped[str] = mapped_column(String(180), unique=True, nullable=False, index=True)
    query_type: Mapped[str] = mapped_column(String(30), nullable=False, default="REVERSE")
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    display_name: Mapped[str] = mapped_column(Text, nullable=False)
    address_components: Mapped[Dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    source: Mapped[str] = mapped_column(String(60), nullable=False, default="NOMINATIM_OSM")
    source_attribution: Mapped[str] = mapped_column(
        String(200), nullable=False, default="© OpenStreetMap contributors (Nominatim)"
    )
    last_fetched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )
    is_stale: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class ExternalDataSourceState(Base):
    """Health, attribution, and cache status tracker for each external provider."""

    __tablename__ = "external_data_source_states"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    provider_name: Mapped[str] = mapped_column(String(80), unique=True, nullable=False, index=True)
    endpoint_url: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="UNKNOWN")
    attribution: Mapped[str] = mapped_column(String(255), nullable=False)
    last_attempt_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_success_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    cached_records_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    extra_metadata: Mapped[Dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class AccidentStatisticRecord(Base):
    """Historical Indian road accident statistics (MoRTH / data.gov.in)."""

    __tablename__ = "accident_statistics"
    __table_args__ = (
        UniqueConstraint("state_ut", "district", "year", "source_name", name="uq_morth_state_dist_year_src"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    state_ut: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    district: Mapped[str] = mapped_column(String(120), nullable=False, default="ALL_DISTRICTS", index=True)
    year: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    total_accidents: Mapped[int] = mapped_column(Integer, nullable=False)
    persons_killed: Mapped[int] = mapped_column(Integer, nullable=False)
    persons_injured: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    severity_per_100: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    road_category: Mapped[str] = mapped_column(String(80), nullable=False, default="ALL_ROADS")
    primary_cause: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    source_name: Mapped[str] = mapped_column(String(180), nullable=False)
    publication_date: Mapped[str] = mapped_column(String(40), nullable=False)
    dataset_resource_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    data_provenance: Mapped[str] = mapped_column(
        String(80), nullable=False, default="HISTORICAL_DATASET"
    )
    imported_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )


class ExternalContextCache(Base):
    """Persistent TTL cache backing DataSourceAdapters (weather, road context, traffic, black-spot)."""

    __tablename__ = "external_context_cache"
    __table_args__ = (
        UniqueConstraint("provider_name", "cache_key", name="uq_ext_context_provider_key"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    provider_name: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    cache_key: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="CACHED")
    payload: Mapped[Dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    attribution: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    ttl_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=600)
    latency_ms: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, index=True
    )


class IngestIdempotencyRecord(Base):
    """Idempotency key registry for hardened external IoT, witness, and webhook ingestion."""

    __tablename__ = "ingest_idempotency_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    idempotency_key: Mapped[str] = mapped_column(String(160), unique=True, nullable=False, index=True)
    source_type: Mapped[str] = mapped_column(String(30), nullable=False)
    endpoint: Mapped[str] = mapped_column(String(120), nullable=False)
    evidence_id: Mapped[str] = mapped_column(String(64), nullable=False)
    response_payload: Mapped[Dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )
