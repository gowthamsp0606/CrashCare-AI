"""Pydantic schemas for CCTV video analysis jobs, detections, and candidates."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict


class VideoMetadataRead(BaseModel):
    """Technical metadata extracted from an uploaded CCTV video."""

    model_config = ConfigDict(from_attributes=True)

    fps: float
    duration_seconds: float
    width: int
    height: int
    frame_count: int
    file_size_bytes: int
    codec: str


class DetectionResultRead(BaseModel):
    """Single sampled object detection record."""

    model_config = ConfigDict(from_attributes=True)

    frame_index: int
    timestamp_sec: float
    track_id: Optional[int] = None
    class_name: str
    confidence: float
    bbox: List[float]


class AccidentCandidateRead(BaseModel):
    """Experimental CCTV accident candidate assessment."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    candidate_id: str
    classification: str
    confidence: float
    start_timestamp: float
    end_timestamp: float
    tracked_objects: List[Dict[str, Any]]
    evidence_observations: List[str]
    explanation: str
    is_experimental: bool
    promoted_evidence_id: Optional[int] = None


class CCTVAnalyzeResponse(BaseModel):
    """Response returned when a CCTV video analysis job is accepted."""

    job_id: str
    status: str
    original_filename: str
    message: str


class CCTVJobStatusResponse(BaseModel):
    """Status and progress payload for a CCTV analysis job."""

    job_id: str
    status: str
    progress: float
    original_filename: str
    sample_interval_seconds: float
    confidence_threshold: float
    error_message: Optional[str] = None
    annotated_video_available: bool
    video_metadata: Optional[VideoMetadataRead] = None
    created_at: datetime
    updated_at: datetime
    completed_at: Optional[datetime] = None


class CCTVJobResultsResponse(BaseModel):
    """Full detections and experimental accident candidates for a completed job."""

    job_id: str
    status: str
    experimental_notice: str
    video_metadata: Optional[VideoMetadataRead] = None
    detection_count: int
    detections: List[DetectionResultRead]
    accident_candidates: List[AccidentCandidateRead]
    results_json_path: Optional[str] = None
    annotated_video_available: bool


class PromoteCandidateRequest(BaseModel):
    """Payload to explicitly promote a CCTV candidate into unlinked Evidence."""

    latitude: Optional[float] = None
    longitude: Optional[float] = None
    location_accuracy: Optional[float] = None
    camera_id: Optional[str] = None
