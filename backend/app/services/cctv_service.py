"""Service layer for safe CCTV upload validation, processing, and controlled evidence promotion."""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from fastapi import HTTPException, UploadFile, status
from sqlalchemy.orm import Session, sessionmaker

from ai.accident_analysis import EXPERIMENTAL_NOTICE
from ai.detection import YOLODetector
from ai.video_processor import VideoProcessingError, VideoProcessor, extract_video_metadata
from backend.app.config import Settings, get_settings
from backend.app.database import SessionLocal
from backend.app.models import (
    AccidentCandidateRecord,
    AuditLog,
    CCTVJob,
    DetectionResultRecord,
    Evidence,
    VideoMetadataRecord,
)
from backend.app.services.duplicate_service import compute_dedup_hash, find_duplicate_evidence

logger = logging.getLogger(__name__)

# Cache loaded YOLO model weights per (model_path, device) so weights are not reloaded per request/frame.
_MODEL_CACHE: Dict[Tuple[str, str], YOLODetector] = {}


def _utc_now() -> datetime:
    """Return current UTC timestamp."""
    return datetime.now(timezone.utc)


def get_cctv_directories(settings: Optional[Settings] = None) -> Dict[str, Path]:
    """Ensure isolated upload and output directories exist under UPLOAD_DIR/cctv."""
    active_settings = settings or get_settings()
    base = active_settings.upload_dir / "cctv"
    dirs = {
        "raw": base / "raw",
        "annotated": base / "annotated",
        "results": base / "results",
    }
    for path in dirs.values():
        path.mkdir(parents=True, exist_ok=True)
    return dirs


def get_shared_detector(
    model_path: str,
    confidence_threshold: float,
    device: str,
) -> YOLODetector:
    """Return a YOLODetector reusing cached model weights when already loaded."""
    key = (model_path, device)
    cached = _MODEL_CACHE.get(key)
    if cached is not None:
        cached.confidence_threshold = float(confidence_threshold)
        return cached

    detector = YOLODetector(
        model_path=model_path,
        confidence_threshold=confidence_threshold,
        device=device,
    )
    _MODEL_CACHE[key] = detector
    return detector


def validate_and_store_upload(
    upload: UploadFile,
    settings: Optional[Settings] = None,
) -> Tuple[str, str, Path]:
    """Validate file extension, size, and OpenCV readability; store safely under a UUID name."""
    active_settings = settings or get_settings()
    raw_name = Path(upload.filename or "").name.strip()
    if not raw_name:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded filename is missing.",
        )

    ext = Path(raw_name).suffix.lower()
    if ext not in active_settings.cctv_allowed_extensions:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=(
                f"Unsupported video file type '{ext or 'unknown'}'. "
                f"Allowed types: {', '.join(active_settings.cctv_allowed_extensions)}"
            ),
        )

    dirs = get_cctv_directories(active_settings)
    job_id = str(uuid.uuid4())
    # Never use client-supplied path segments when writing to disk.
    safe_target = (dirs["raw"] / f"{job_id}{ext}").resolve()
    if safe_target.parent != dirs["raw"].resolve():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid upload target path.",
        )

    max_bytes = active_settings.cctv_max_upload_mb * 1024 * 1024
    total_bytes = 0
    chunk_size = 1024 * 1024

    try:
        with safe_target.open("wb") as out_file:
            while True:
                chunk = upload.file.read(chunk_size)
                if not chunk:
                    break
                total_bytes += len(chunk)
                if total_bytes > max_bytes:
                    out_file.close()
                    safe_target.unlink(missing_ok=True)
                    raise HTTPException(
                        status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                        detail=(
                            f"Uploaded video exceeds maximum allowed size of "
                            f"{active_settings.cctv_max_upload_mb} MB."
                        ),
                    )
                out_file.write(chunk)
    except HTTPException:
        raise
    except Exception as exc:
        safe_target.unlink(missing_ok=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to store uploaded video: {exc}",
        ) from exc

    if total_bytes == 0:
        safe_target.unlink(missing_ok=True)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded video file is empty (0 bytes).",
        )

    # Validate container & decodable frames immediately so corrupted files fail cleanly
    try:
        extract_video_metadata(safe_target)
    except VideoProcessingError as exc:
        safe_target.unlink(missing_ok=True)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid or corrupted video file: {exc}",
        ) from exc

    return job_id, raw_name, safe_target


def create_cctv_job(
    db: Session,
    job_id: str,
    original_filename: str,
    stored_video_path: Path,
    sample_interval_seconds: float,
    confidence_threshold: float,
) -> CCTVJob:
    """Create a persistent CCTVJob + VideoMetadataRecord in PENDING state."""
    metadata = extract_video_metadata(stored_video_path)

    job = CCTVJob(
        id=job_id,
        original_filename=original_filename,
        stored_video_path=str(stored_video_path),
        status="PENDING",
        progress=0.0,
        sample_interval_seconds=sample_interval_seconds,
        confidence_threshold=confidence_threshold,
    )
    meta_record = VideoMetadataRecord(
        job_id=job_id,
        fps=metadata.fps,
        duration_seconds=metadata.duration_seconds,
        width=metadata.width,
        height=metadata.height,
        frame_count=metadata.frame_count,
        file_size_bytes=metadata.file_size_bytes,
        codec=metadata.codec,
    )
    audit = AuditLog(
        entity_type="cctv_job",
        entity_id=None,
        action="CREATED",
        details={"job_id": job_id, "filename": original_filename},
    )
    db.add_all([job, meta_record, audit])
    db.commit()
    db.refresh(job)
    return job


def process_cctv_job(
    job_id: str,
    session_factory: sessionmaker = SessionLocal,
    settings: Optional[Settings] = None,
    processor: Optional[VideoProcessor] = None,
) -> None:
    """Execute video analysis in background and persist detections + experimental candidates."""
    active_settings = settings or get_settings()
    dirs = get_cctv_directories(active_settings)
    db: Session = session_factory()

    try:
        job = db.get(CCTVJob, job_id)
        if job is None:
            logger.error("CCTVJob %s not found for background processing.", job_id)
            return

        job.status = "PROCESSING"
        job.progress = 5.0
        db.commit()

        annotated_path = (dirs["annotated"] / f"{job_id}_annotated.mp4").resolve()
        results_json_path = (dirs["results"] / f"{job_id}_results.json").resolve()

        if processor is None:
            detector = get_shared_detector(
                model_path=active_settings.yolo_model_path,
                confidence_threshold=job.confidence_threshold,
                device=active_settings.yolo_device,
            )
            active_processor = VideoProcessor(
                detector=detector,
                sample_interval_seconds=job.sample_interval_seconds,
            )
        else:
            active_processor = processor

        last_reported_pct = 5.0

        def _on_progress(pct: float, _processed: int, _total: int) -> None:
            nonlocal last_reported_pct
            if pct - last_reported_pct >= 10.0 or pct >= 100.0:
                last_reported_pct = pct
                job.progress = pct
                db.commit()

        output = active_processor.process_video(
            video_path=job.stored_video_path,
            annotated_output_path=annotated_path,
            results_json_path=results_json_path,
            progress_callback=_on_progress,
        )

        # Persist detection rows
        detection_rows = [
            DetectionResultRecord(
                job_id=job.id,
                frame_index=obs.frame_index,
                timestamp_sec=round(obs.timestamp_sec, 3),
                track_id=det.track_id,
                class_name=det.class_name,
                confidence=det.confidence,
                bbox=det.bbox,
            )
            for obs in output.frame_observations
            for det in obs.detections
        ]
        if detection_rows:
            db.add_all(detection_rows)

        # Persist experimental accident candidate rows (never auto-creating Incident/Evidence)
        candidate_rows = [
            AccidentCandidateRecord(
                job_id=job.id,
                candidate_id=cand.candidate_id,
                classification=cand.classification,
                confidence=cand.confidence,
                start_timestamp=cand.start_timestamp,
                end_timestamp=cand.end_timestamp,
                tracked_objects=cand.tracked_objects,
                evidence_observations=cand.evidence_observations,
                explanation=cand.explanation,
                is_experimental=cand.is_experimental,
            )
            for cand in output.accident_candidates
        ]
        if candidate_rows:
            db.add_all(candidate_rows)

        job.annotated_video_path = output.annotated_video_path
        job.results_json_path = output.results_json_path
        job.status = "COMPLETED"
        job.progress = 100.0
        job.completed_at = _utc_now()

        db.add(
            AuditLog(
                entity_type="cctv_job",
                entity_id=None,
                action="COMPLETED",
                details={
                    "job_id": job.id,
                    "detections": output.total_detections,
                    "candidates": len(output.accident_candidates),
                },
            )
        )
        db.commit()
    except Exception as exc:
        logger.exception("CCTVJob %s processing failed", job_id, exc_info=exc)
        db.rollback()
        failed_job = db.get(CCTVJob, job_id)
        if failed_job is not None:
            failed_job.status = "FAILED"
            failed_job.error_message = str(exc)
            db.add(
                AuditLog(
                    entity_type="cctv_job",
                    entity_id=None,
                    action="FAILED",
                    details={"job_id": job_id, "error": str(exc)},
                )
            )
            db.commit()
    finally:
        db.close()


def promote_candidate_to_evidence(
    db: Session,
    candidate_record_id: int,
    latitude: Optional[float] = None,
    longitude: Optional[float] = None,
    location_accuracy: Optional[float] = None,
    camera_id: Optional[str] = None,
) -> Evidence:
    """Controlled service converting a CCTV candidate into unlinked Evidence with duplicate protection."""
    candidate = db.get(AccidentCandidateRecord, candidate_record_id)
    if candidate is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Accident candidate {candidate_record_id} not found.",
        )

    if (latitude is None) != (longitude is None):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="latitude and longitude must both be provided together or both omitted.",
        )

    if candidate.classification == "NO_CLEAR_EVENT":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot promote a NO_CLEAR_EVENT candidate into crash evidence.",
        )

    source_ref = f"{candidate.job_id}:{candidate.candidate_id}"
    dedup_hash = compute_dedup_hash(
        {
            "job_id": candidate.job_id,
            "candidate_id": candidate.candidate_id,
            "classification": candidate.classification,
            "start_timestamp": candidate.start_timestamp,
            "end_timestamp": candidate.end_timestamp,
        }
    )

    if candidate.promoted_evidence_id is not None:
        existing = db.get(Evidence, candidate.promoted_evidence_id)
        if existing is not None:
            db.add(
                AuditLog(
                    entity_type="evidence",
                    entity_id=existing.id,
                    action="DUPLICATE_CCTV_INGESTION_PREVENTED",
                    details={"job_id": candidate.job_id, "candidate_id": candidate.candidate_id},
                )
            )
            db.commit()
            return existing

    dup_existing = find_duplicate_evidence(
        db=db,
        source_type="CCTV",
        dedup_hash=dedup_hash,
        window_seconds=0,
        source_reference=source_ref,
    )
    if dup_existing is not None:
        candidate.promoted_evidence_id = dup_existing.id
        db.add(
            AuditLog(
                entity_type="evidence",
                entity_id=dup_existing.id,
                action="DUPLICATE_CCTV_INGESTION_PREVENTED",
                details={"job_id": candidate.job_id, "candidate_id": candidate.candidate_id},
            )
        )
        db.commit()
        return dup_existing

    job = db.get(CCTVJob, candidate.job_id)
    base_time = (job.created_at if job is not None else _utc_now())
    if base_time.tzinfo is None:
        base_time = base_time.replace(tzinfo=timezone.utc)
    event_ts = base_time + timedelta(seconds=float(candidate.start_timestamp))

    media_path: Optional[str] = None
    if job is not None and job.annotated_video_path:
        settings = get_settings()
        try:
            media_path = str(Path(job.annotated_video_path).relative_to(settings.upload_dir.parent))
        except ValueError:
            media_path = job.annotated_video_path

    payload = {
        "video_id": candidate.job_id,
        "job_id": candidate.job_id,
        "candidate_id": candidate.candidate_id,
        "classification": candidate.classification,
        "start_timestamp": candidate.start_timestamp,
        "end_timestamp": candidate.end_timestamp,
        "tracked_objects": candidate.tracked_objects,
        "evidence_observations": candidate.evidence_observations,
        "is_experimental": candidate.is_experimental,
        "experimental_notice": EXPERIMENTAL_NOTICE,
    }

    evidence = Evidence(
        incident_id=None,
        source="cctv",
        source_type="CCTV",
        source_reference=source_ref,
        latitude=latitude,
        longitude=longitude,
        location_accuracy=location_accuracy,
        event_timestamp=event_ts,
        event_category=f"cctv_{candidate.classification.lower()}",
        description=candidate.explanation,
        confidence=candidate.confidence,
        raw_payload=payload,
        payload=payload,
        media_path=media_path,
        device_id=camera_id,
        processing_status="UNVERIFIED",
        dedup_hash=dedup_hash,
        is_simulation=False,
    )
    db.add(evidence)
    db.flush()

    candidate.promoted_evidence_id = evidence.id
    db.add(
        AuditLog(
            entity_type="evidence",
            entity_id=evidence.id,
            action="PROMOTED_FROM_CCTV_CANDIDATE",
            details={
                "evidence_id": evidence.evidence_id,
                "candidate_record_id": candidate.id,
                "job_id": candidate.job_id,
                "classification": candidate.classification,
            },
        )
    )
    db.commit()
    db.refresh(evidence)
    return evidence


def ingest_cctv_job_candidates(
    db: Session,
    job_id: str,
    latitude: Optional[float] = None,
    longitude: Optional[float] = None,
    location_accuracy: Optional[float] = None,
    camera_id: Optional[str] = None,
) -> Tuple[List[Evidence], int]:
    """Ingest all POTENTIAL_ACCIDENT/UNCERTAIN candidates from a completed CCTV job without duplicates."""
    job = db.get(CCTVJob, job_id)
    if job is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"CCTV job '{job_id}' not found.",
        )
    if job.status != "COMPLETED":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"CCTV job '{job_id}' must be COMPLETED before ingesting evidence (status={job.status}).",
        )

    ingested: List[Evidence] = []
    skipped_duplicates = 0
    for candidate in job.candidates:
        if candidate.classification == "NO_CLEAR_EVENT":
            continue
        was_already_promoted = candidate.promoted_evidence_id is not None
        evidence = promote_candidate_to_evidence(
            db=db,
            candidate_record_id=candidate.id,
            latitude=latitude,
            longitude=longitude,
            location_accuracy=location_accuracy,
            camera_id=camera_id,
        )
        if was_already_promoted:
            skipped_duplicates += 1
        ingested.append(evidence)

    return ingested, skipped_duplicates
