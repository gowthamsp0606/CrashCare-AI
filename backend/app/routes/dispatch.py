"""Dispatch recommendation, candidate ranking, and controlled dispatch lifecycle router."""

from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.config import get_settings
from backend.app.database import get_db
from backend.app.models import DispatchRecord
from backend.app.schemas.dispatch import (
    AmbulanceCandidateRead,
    DispatchApproveRequest,
    DispatchCancelRequest,
    DispatchRecommendationResponse,
    DispatchRecordRead,
    DispatchStatusUpdateRequest,
)
from backend.app.services.dispatch_service import (
    approve_dispatch,
    cancel_dispatch,
    get_incident_candidates,
    get_incident_dispatch_recommendation,
    recommend_ambulance_for_incident,
    update_dispatch_operational_status,
)
from backend.app.services.security import require_authorized_reviewer

router = APIRouter(prefix="/dispatch", tags=["Dispatch & Ambulance Allocation"])


@router.post(
    "/incidents/{incident_id}/recommend",
    response_model=DispatchRecommendationResponse,
    summary="Generate capability-first ambulance candidates for an incident",
)
def recommend_incident_ambulance(
    incident_id: int,
    db: Session = Depends(get_db),
) -> DispatchRecommendationResponse:
    """Interpret Module 4 outputs, evaluate fleet capabilities/routes, and create a pending recommendation."""
    settings = get_settings()
    payload = recommend_ambulance_for_incident(
        db=db,
        incident_id=incident_id,
        settings=settings,
    )
    return DispatchRecommendationResponse(**payload)


@router.get(
    "/incidents/{incident_id}/candidates",
    response_model=List[AmbulanceCandidateRead],
    summary="Retrieve ranked eligible and excluded ambulance candidates",
)
def list_incident_candidates(
    incident_id: int,
    db: Session = Depends(get_db),
) -> List[AmbulanceCandidateRead]:
    """Return evaluated ambulance candidates with compatibility details and exclusion reasons."""
    rows = get_incident_candidates(db=db, incident_id=incident_id)
    return [AmbulanceCandidateRead(**row) for row in rows]


@router.get(
    "/incidents/{incident_id}/recommendation",
    response_model=DispatchRecommendationResponse,
    summary="Retrieve complete dispatch recommendation for an incident",
)
def read_incident_recommendation(
    incident_id: int,
    db: Session = Depends(get_db),
) -> DispatchRecommendationResponse:
    """Return structured transport requirement, ranked candidates, limitations, and approval status."""
    payload = get_incident_dispatch_recommendation(db=db, incident_id=incident_id)
    return DispatchRecommendationResponse(**payload)


@router.post(
    "/{dispatch_id}/approve",
    response_model=DispatchRecordRead,
    summary="Authorize dispatcher approval and reserve an eligible ambulance",
)
def approve_dispatch_endpoint(
    dispatch_id: str,
    payload: Optional[DispatchApproveRequest] = None,
    actor: str = Depends(require_authorized_reviewer),
    db: Session = Depends(get_db),
) -> DispatchRecord:
    """Approve dispatch and atomically lock the selected ambulance."""
    req = payload or DispatchApproveRequest()
    return approve_dispatch(
        db=db,
        dispatch_id=dispatch_id,
        actor=actor,
        ambulance_id=req.ambulance_id,
        notes=req.notes,
    )


@router.post(
    "/{dispatch_id}/cancel",
    response_model=DispatchRecordRead,
    summary="Cancel a dispatch and release any reserved ambulance (authorized)",
)
def cancel_dispatch_endpoint(
    dispatch_id: str,
    payload: DispatchCancelRequest,
    actor: str = Depends(require_authorized_reviewer),
    db: Session = Depends(get_db),
) -> DispatchRecord:
    """Cancel dispatch, release reservation, and restore ambulance availability."""
    return cancel_dispatch(
        db=db,
        dispatch_id=dispatch_id,
        actor=actor,
        reason=payload.reason,
    )


@router.patch(
    "/{dispatch_id}/status",
    response_model=DispatchRecordRead,
    summary="Advance operational dispatch status (authorized)",
)
def patch_dispatch_status(
    dispatch_id: str,
    payload: DispatchStatusUpdateRequest,
    actor: str = Depends(require_authorized_reviewer),
    db: Session = Depends(get_db),
) -> DispatchRecord:
    """Progress an approved dispatch through DISPATCHED -> COMPLETED (releasing vehicle on COMPLETED)."""
    return update_dispatch_operational_status(
        db=db,
        dispatch_id=dispatch_id,
        new_status=payload.status,
        actor=actor,
        notes=payload.notes,
    )


@router.get(
    "",
    response_model=List[DispatchRecordRead],
    summary="List dispatch records",
)
def list_dispatches(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    incident_id: Optional[int] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> List[DispatchRecord]:
    """Return dispatch records ordered from newest to oldest."""
    stmt = select(DispatchRecord)
    if status_filter:
        stmt = stmt.where(DispatchRecord.status == status_filter.strip().upper())
    if incident_id is not None:
        stmt = stmt.where(DispatchRecord.incident_id == incident_id)
    stmt = stmt.order_by(DispatchRecord.created_at.desc()).offset(offset).limit(limit)
    return list(db.scalars(stmt).all())
