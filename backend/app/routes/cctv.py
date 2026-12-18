"""CCTV video analysis API router."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from ai.accident_analysis import EXPERIMENTAL_NOTICE
from backend.app.config import get_settings
from backend.app.database import SessionLocal, get_db
from backend.app.models import CCTVJob
from backend.app.schemas.cctv import (
    AccidentCandidateRead,
    CCTVAnalyzeResponse,
    CCTVJobResultsResponse,
    CCTVJobStatusResponse,
    DetectionResultRead,
    PromoteCandidateRequest,
    VideoMetadataRead,
)
from backend.app.schemas.evidence import EvidenceRead
from backend.app.services.cctv_service import (
    create_cctv_job,
    get_cctv_directories,
    process_cctv_job,
    promote_candidate_to_evidence,
    validate_and_store_upload,
)
from backend.app.services.security import enforce_ingestion_rate_limit

router = APIRouter(prefix="/cctv", tags=["CCTV Analysis"])


def _has_annotated_video(job: CCTVJob) -> bool:
    """Return True if an annotated video exists safely on disk."""
    if not job.annotated_video_path:
        return False
    return Path(job.annotated_video_path).is_file()


@router.post(
    "/analyze",
    response_model=CCTVAnalyzeResponse,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(enforce_ingestion_rate_limit)],
    summary="Upload a road CCTV video and start analysis",
)
def analyze_cctv_video(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    sample_interval_seconds: float | None = Form(default=None),
    confidence_threshold: float | None = Form(default=None),
    db: Session = Depends(get_db),
) -> CCTVAnalyzeResponse:
    """Validate and store an uploaded CCTV video, then queue asynchronous analysis."""
    settings = get_settings()
    interval = (
        sample_interval_seconds
        if sample_interval_seconds is not None
        else settings.cctv_sample_interval_seconds
    )
    conf = (
        confidence_threshold
        if confidence_threshold is not None
        else settings.yolo_confidence_threshold
    )

    if interval <= 0.0 or interval > 10.0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="sample_interval_seconds must be within (0.0, 10.0].",
        )
    if not 0.05 <= conf <= 1.0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="confidence_threshold must be within [0.05, 1.0].",
        )

    job_id, raw_name, safe_path = validate_and_store_upload(file, settings=settings)
    job = create_cctv_job(
        db=db,
        job_id=job_id,
        original_filename=raw_name,
        stored_video_path=safe_path,
        sample_interval_seconds=interval,
        confidence_threshold=conf,
    )

    # Derive background session factory from the active request DB bind so test overrides work too.
    active_bind = db.get_bind()
    bg_session_factory = (
        sessionmaker_for_bind(active_bind) if active_bind is not None else SessionLocal
    )
    background_tasks.add_task(
        process_cctv_job,
        job_id=job.id,
        session_factory=bg_session_factory,
        settings=settings,
    )

    return CCTVAnalyzeResponse(
        job_id=job.id,
        status=job.status,
        original_filename=job.original_filename,
        message="CCTV video uploaded and queued for experimental analysis.",
    )


def sessionmaker_for_bind(bind):
    """Create a sessionmaker bound to the active SQLAlchemy engine/connection."""
    from sqlalchemy.orm import sessionmaker

    return sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=bind,
        expire_on_commit=False,
    )


@router.get(
    "/jobs/{job_id}",
    response_model=CCTVJobStatusResponse,
    summary="Get CCTV processing job status and progress",
)
def get_cctv_job_status(
    job_id: str,
    db: Session = Depends(get_db),
) -> CCTVJobStatusResponse:
    """Return current processing status, progress percentage, and extracted video metadata."""
    job = db.get(CCTVJob, job_id)
    if job is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"CCTV job '{job_id}' not found.",
        )

    metadata = (
        VideoMetadataRead.model_validate(job.video_metadata)
        if job.video_metadata is not None
        else None
    )
    return CCTVJobStatusResponse(
        job_id=job.id,
        status=job.status,
        progress=job.progress,
        original_filename=job.original_filename,
        sample_interval_seconds=job.sample_interval_seconds,
        confidence_threshold=job.confidence_threshold,
        error_message=job.error_message,
        annotated_video_available=_has_annotated_video(job),
        video_metadata=metadata,
        created_at=job.created_at,
        updated_at=job.updated_at,
        completed_at=job.completed_at,
    )


@router.get(
    "/jobs/{job_id}/results",
    response_model=CCTVJobResultsResponse,
    summary="Get object detections and experimental accident candidates",
)
def get_cctv_job_results(
    job_id: str,
    db: Session = Depends(get_db),
) -> CCTVJobResultsResponse:
    """Return detections and experimental accident candidates for a completed job."""
    job = db.get(CCTVJob, job_id)
    if job is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"CCTV job '{job_id}' not found.",
        )

    if job.status in {"PENDING", "PROCESSING"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"CCTV job '{job_id}' is still {job.status} ({job.progress:.1f}%).",
        )

    if job.status == "FAILED":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"CCTV job '{job_id}' failed: {job.error_message or 'Unknown error'}",
        )

    metadata = (
        VideoMetadataRead.model_validate(job.video_metadata)
        if job.video_metadata is not None
        else None
    )
    detections = [DetectionResultRead.model_validate(d) for d in job.detections]
    candidates = [AccidentCandidateRead.model_validate(c) for c in job.candidates]

    return CCTVJobResultsResponse(
        job_id=job.id,
        status=job.status,
        experimental_notice=EXPERIMENTAL_NOTICE,
        video_metadata=metadata,
        detection_count=len(detections),
        detections=detections,
        accident_candidates=candidates,
        results_json_path=job.results_json_path,
        annotated_video_available=_has_annotated_video(job),
    )


@router.get(
    "/jobs/{job_id}/annotated-video",
    summary="Download the annotated output video",
)
def get_annotated_video(
    job_id: str,
    db: Session = Depends(get_db),
) -> FileResponse:
    """Stream the annotated MP4 output video once processing is complete."""
    job = db.get(CCTVJob, job_id)
    if job is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"CCTV job '{job_id}' not found.",
        )

    if job.status != "COMPLETED":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Annotated video is unavailable while job status is '{job.status}'.",
        )

    if not job.annotated_video_path:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Annotated video was not generated for this job.",
        )

    settings = get_settings()
    safe_dir = get_cctv_directories(settings)["annotated"].resolve()
    target = Path(job.annotated_video_path).resolve()
    if not target.is_file() or safe_dir not in target.parents:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Annotated video file could not be located safely.",
        )

    return FileResponse(
        path=str(target),
        media_type="video/mp4",
        filename=f"{job.id}_annotated.mp4",
    )


@router.post(
    "/candidates/{candidate_id}/promote-evidence",
    response_model=EvidenceRead,
    status_code=status.HTTP_201_CREATED,
    summary="Controlled promotion of a CCTV candidate into unlinked Evidence",
)
def promote_cctv_candidate(
    candidate_id: int,
    payload: PromoteCandidateRequest,
    db: Session = Depends(get_db),
) -> EvidenceRead:
    """Convert an experimental CCTV candidate into an Evidence record without auto-creating an Incident."""
    evidence = promote_candidate_to_evidence(
        db=db,
        candidate_record_id=candidate_id,
        latitude=payload.latitude,
        longitude=payload.longitude,
        location_accuracy=payload.location_accuracy,
        camera_id=payload.camera_id,
    )
    return EvidenceRead.model_validate(evidence)
