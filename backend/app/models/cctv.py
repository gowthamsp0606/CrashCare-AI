"""CCTV video processing, detection, and accident candidate ORM models."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Dict, List, Optional

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.database import Base

if TYPE_CHECKING:
    from backend.app.models.evidence import Evidence


def _utc_now() -> datetime:
    """Return current UTC timestamp."""
    return datetime.now(timezone.utc)


class CCTVJob(Base):
    """Represents an asynchronous CCTV video analysis job."""

    __tablename__ = "cctv_jobs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, index=True)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    stored_video_path: Mapped[str] = mapped_column(String(500), nullable=False)
    annotated_video_path: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    results_json_path: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="PENDING", index=True)
    progress: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    sample_interval_seconds: Mapped[float] = mapped_column(Float, nullable=False, default=0.25)
    confidence_threshold: Mapped[float] = mapped_column(Float, nullable=False, default=0.35)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
        onupdate=_utc_now,
    )
    completed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    video_metadata: Mapped[Optional["VideoMetadataRecord"]] = relationship(
        "VideoMetadataRecord",
        back_populates="job",
        uselist=False,
        cascade="all, delete-orphan",
    )
    detections: Mapped[List["DetectionResultRecord"]] = relationship(
        "DetectionResultRecord",
        back_populates="job",
        cascade="all, delete-orphan",
    )
    candidates: Mapped[List["AccidentCandidateRecord"]] = relationship(
        "AccidentCandidateRecord",
        back_populates="job",
        cascade="all, delete-orphan",
    )


class VideoMetadataRecord(Base):
    """Stores extracted technical metadata for an uploaded CCTV video."""

    __tablename__ = "video_metadata"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("cctv_jobs.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        index=True,
    )
    fps: Mapped[float] = mapped_column(Float, nullable=False)
    duration_seconds: Mapped[float] = mapped_column(Float, nullable=False)
    width: Mapped[int] = mapped_column(Integer, nullable=False)
    height: Mapped[int] = mapped_column(Integer, nullable=False)
    frame_count: Mapped[int] = mapped_column(Integer, nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    codec: Mapped[str] = mapped_column(String(32), nullable=False, default="unknown")

    job: Mapped["CCTVJob"] = relationship("CCTVJob", back_populates="video_metadata")


class DetectionResultRecord(Base):
    """Stores individual object detections sampled from a CCTV video."""

    __tablename__ = "detection_results"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("cctv_jobs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    frame_index: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    timestamp_sec: Mapped[float] = mapped_column(Float, nullable=False)
    track_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    class_name: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    bbox: Mapped[List[float]] = mapped_column(JSON, nullable=False)

    job: Mapped["CCTVJob"] = relationship("CCTVJob", back_populates="detections")


class AccidentCandidateRecord(Base):
    """Stores experimental accident candidate assessments produced by CV analysis."""

    __tablename__ = "accident_candidates"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("cctv_jobs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    candidate_id: Mapped[str] = mapped_column(String(64), nullable=False)
    classification: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    start_timestamp: Mapped[float] = mapped_column(Float, nullable=False)
    end_timestamp: Mapped[float] = mapped_column(Float, nullable=False)
    tracked_objects: Mapped[List[Dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    evidence_observations: Mapped[List[str]] = mapped_column(JSON, nullable=False, default=list)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    is_experimental: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    promoted_evidence_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("evidences.id", ondelete="SET NULL"),
        nullable=True,
    )

    job: Mapped["CCTVJob"] = relationship("CCTVJob", back_populates="candidates")
    promoted_evidence: Mapped[Optional["Evidence"]] = relationship("Evidence")
