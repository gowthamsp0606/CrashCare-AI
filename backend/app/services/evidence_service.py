"""Unified evidence querying, access-controlled inspection, and status audit service."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import List, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.models.audit_log import AuditLog
from backend.app.models.evidence import Evidence


def _to_utc(dt: Optional[datetime]) -> Optional[datetime]:
    """Normalize optional filter datetime to UTC."""
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def list_evidence(
    db: Session,
    *,
    source_type: Optional[str] = None,
    processing_status: Optional[str] = None,
    start_time: Optional[datetime] = None,
    end_time: Optional[datetime] = None,
    limit: int = 100,
    offset: int = 0,
) -> Tuple[List[Evidence], int]:
    """Query Evidence records with filtering by source type, status, time range, and pagination."""
    filters = []
    if source_type:
        filters.append(Evidence.source_type == source_type.strip().upper())
    if processing_status:
        filters.append(Evidence.processing_status == processing_status.strip().upper())

    start_utc = _to_utc(start_time)
    end_utc = _to_utc(end_time)
    if start_utc and end_utc and start_utc > end_utc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="start_time must be earlier than or equal to end_time.",
        )
    if start_utc:
        filters.append(Evidence.event_timestamp >= start_utc)
    if end_utc:
        filters.append(Evidence.event_timestamp <= end_utc)

    bounded_limit = max(1, min(limit, 500))
    bounded_offset = max(0, offset)

    total = db.scalar(select(func.count(Evidence.id)).where(*filters)) or 0
    stmt = (
        select(Evidence)
        .where(*filters)
        .order_by(Evidence.event_timestamp.desc(), Evidence.id.desc())
        .offset(bounded_offset)
        .limit(bounded_limit)
    )
    items = list(db.scalars(stmt).all())
    return items, total


def get_evidence_by_identifier(db: Session, evidence_id: str) -> Evidence:
    """Locate an Evidence record by UUID evidence_id or numeric primary key."""
    if evidence_id.isdigit():
        stmt = select(Evidence).where(
            (Evidence.evidence_id == evidence_id) | (Evidence.id == int(evidence_id))
        )
    else:
        stmt = select(Evidence).where(Evidence.evidence_id == evidence_id)

    record = db.scalar(stmt)
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Evidence '{evidence_id}' not found.",
        )
    return record


def update_evidence_status(
    db: Session,
    *,
    evidence_id: str,
    new_status: str,
    reason: Optional[str] = None,
    actor: str = "authorized_reviewer",
) -> Evidence:
    """Update an Evidence record's processing_status and record an AuditLog entry."""
    evidence = get_evidence_by_identifier(db, evidence_id)
    previous_status = evidence.processing_status
    normalized_new = new_status.strip().upper()

    evidence.processing_status = normalized_new
    db.add(
        AuditLog(
            entity_type="evidence",
            entity_id=evidence.id,
            action="EVIDENCE_STATUS_UPDATED",
            details={
                "evidence_id": evidence.evidence_id,
                "previous_status": previous_status,
                "new_status": normalized_new,
                "reason": reason,
                "actor": actor,
            },
        )
    )
    db.commit()
    db.refresh(evidence)
    return evidence
