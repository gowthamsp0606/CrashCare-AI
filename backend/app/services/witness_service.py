"""Human witness reporting ingestion, image validation, and privacy-safe query service."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np
from fastapi import HTTPException, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.config import Settings, get_settings
from backend.app.models.audit_log import AuditLog
from backend.app.models.evidence import Evidence
from backend.app.services.duplicate_service import compute_dedup_hash, find_duplicate_evidence


def _ensure_utc(dt: datetime) -> datetime:
    """Normalize datetime to timezone-aware UTC and validate it is not far in the future."""
    utc_dt = dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    now = datetime.now(timezone.utc)
    if (utc_dt - now).total_seconds() > 300:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="event_time cannot be more than 5 minutes in the future.",
        )
    return utc_dt


def validate_and_store_witness_image(
    upload: UploadFile,
    settings: Optional[Settings] = None,
) -> Path:
    """Validate uploaded witness image type, size, and decodability; store under UUID path."""
    active_settings = settings or get_settings()
    raw_name = Path(upload.filename or "").name.strip()
    if not raw_name:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded image filename is missing.",
        )

    ext = Path(raw_name).suffix.lower()
    if ext not in active_settings.witness_allowed_extensions:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=(
                f"Unsupported witness image type '{ext or 'unknown'}'. "
                f"Allowed types: {', '.join(active_settings.witness_allowed_extensions)}"
            ),
        )

    max_bytes = active_settings.witness_max_upload_mb * 1024 * 1024
    raw_bytes = upload.file.read(max_bytes + 1)
    if len(raw_bytes) == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded witness image is empty (0 bytes).",
        )
    if len(raw_bytes) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"Witness image exceeds maximum allowed size of {active_settings.witness_max_upload_mb} MB.",
        )

    # Decode image bytes with OpenCV to ensure the file is genuinely a valid image
    buffer = np.frombuffer(raw_bytes, dtype=np.uint8)
    decoded = cv2.imdecode(buffer, cv2.IMREAD_COLOR)
    if decoded is None or decoded.size == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is not a valid or readable image.",
        )

    target_dir = (active_settings.upload_dir / "witness").resolve()
    target_dir.mkdir(parents=True, exist_ok=True)
    safe_filename = f"{uuid.uuid4()}{ext}"
    safe_path = (target_dir / safe_filename).resolve()
    if safe_path.parent != target_dir:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid image storage path.",
        )

    safe_path.write_bytes(raw_bytes)
    return safe_path


def ingest_witness_report(
    db: Session,
    *,
    description: str,
    event_category: str,
    event_time: datetime,
    latitude: Optional[float] = None,
    longitude: Optional[float] = None,
    location_accuracy: Optional[float] = None,
    location_description: Optional[str] = None,
    contact_name: Optional[str] = None,
    contact_phone: Optional[str] = None,
    contact_email: Optional[str] = None,
    photo: Optional[UploadFile] = None,
    settings: Optional[Settings] = None,
) -> Tuple[Evidence, bool]:
    """Validate and persist a human witness report as UNVERIFIED Evidence."""
    active_settings = settings or get_settings()

    clean_desc = description.strip()
    if len(clean_desc) < 3:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="description must contain at least 3 characters.",
        )

    clean_category = event_category.strip().lower().replace(" ", "_")
    if not clean_category:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="event_category cannot be blank.",
        )

    if (latitude is None) != (longitude is None):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="latitude and longitude must both be provided together or both omitted.",
        )

    if latitude is not None and not (-90.0 <= latitude <= 90.0):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="latitude must be between -90.0 and 90.0.",
        )
    if longitude is not None and not (-180.0 <= longitude <= 180.0):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="longitude must be between -180.0 and 180.0.",
        )

    if latitude is None and not (location_description and location_description.strip()):
        # Missing GPS is explicitly supported, even without text location, though we allow both
        pass

    normalized_ts = _ensure_utc(event_time)

    # Build private contact payload separately (never stored inside public raw_payload/payload)
    contact_payload: Optional[Dict[str, str]] = None
    contact_entries = {
        k: v.strip()
        for k, v in {
            "name": contact_name,
            "phone": contact_phone,
            "email": contact_email,
        }.items()
        if v and v.strip()
    }
    if contact_entries:
        contact_payload = contact_entries

    # Check duplicate BEFORE writing image file to disk if possible, or clean up if duplicate
    ts_bucket = int(normalized_ts.timestamp() // 60)
    dedup_hash = compute_dedup_hash(
        {
            "event_category": clean_category,
            "description": clean_desc.lower(),
            "ts_bucket": ts_bucket,
            "latitude": round(latitude, 4) if latitude is not None else None,
            "longitude": round(longitude, 4) if longitude is not None else None,
            "location_description": (location_description or "").strip().lower(),
        }
    )

    existing = find_duplicate_evidence(
        db=db,
        source_type="WITNESS",
        dedup_hash=dedup_hash,
        reference_time=normalized_ts,
        window_seconds=active_settings.duplicate_window_seconds,
    )
    if existing is not None:
        db.add(
            AuditLog(
                entity_type="evidence",
                entity_id=existing.id,
                action="DUPLICATE_WITNESS_REPORT_DETECTED",
                details={"existing_evidence_id": existing.evidence_id},
            )
        )
        db.commit()
        return existing, True

    media_path_str: Optional[str] = None
    if photo is not None and photo.filename:
        saved_path = validate_and_store_witness_image(photo, settings=active_settings)
        # Store relative path when inside project/upload root to avoid leaking host filesystem layout
        try:
            media_path_str = str(saved_path.relative_to(active_settings.upload_dir.parent))
        except ValueError:
            media_path_str = str(saved_path)

    # Preserve original non-private report content in raw_payload
    report_payload: Dict[str, Any] = {
        "event_category": clean_category,
        "description": clean_desc,
        "event_timestamp": normalized_ts.isoformat(),
        "latitude": latitude,
        "longitude": longitude,
        "location_accuracy": location_accuracy,
        "location_description": location_description.strip() if location_description else None,
        "has_photo": media_path_str is not None,
        "has_contact_info": contact_payload is not None,
    }

    evidence = Evidence(
        incident_id=None,
        source="witness",
        source_type="WITNESS",
        source_reference=None,
        latitude=latitude,
        longitude=longitude,
        location_accuracy=location_accuracy,
        location_description=location_description.strip() if location_description else None,
        event_timestamp=normalized_ts,
        event_category=clean_category,
        description=clean_desc,
        # Witness reports carry conservative unverified confidence pending corroboration
        confidence=0.45 if media_path_str is None else 0.55,
        raw_payload=report_payload,
        payload=report_payload,
        media_path=media_path_str,
        device_id=None,
        processing_status="UNVERIFIED",
        dedup_hash=dedup_hash,
        is_simulation=False,
        contact_info=contact_payload,
    )
    db.add(evidence)
    db.flush()

    db.add(
        AuditLog(
            entity_type="evidence",
            entity_id=evidence.id,
            action="WITNESS_REPORT_INGESTED",
            details={
                "evidence_id": evidence.evidence_id,
                "event_category": clean_category,
                "has_gps": latitude is not None and longitude is not None,
                "has_media": media_path_str is not None,
            },
        )
    )
    db.commit()
    db.refresh(evidence)
    return evidence, False


def list_witness_reports(
    db: Session,
    limit: int = 50,
    offset: int = 0,
) -> Tuple[List[Evidence], int]:
    """Return paginated witness Evidence records and total count."""
    bounded_limit = max(1, min(limit, 200))
    bounded_offset = max(0, offset)

    total = db.scalar(
        select(func.count(Evidence.id)).where(Evidence.source_type == "WITNESS")
    ) or 0

    stmt = (
        select(Evidence)
        .where(Evidence.source_type == "WITNESS")
        .order_by(Evidence.received_timestamp.desc(), Evidence.id.desc())
        .offset(bounded_offset)
        .limit(bounded_limit)
    )
    items = list(db.scalars(stmt).all())
    return items, total
