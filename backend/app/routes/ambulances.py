"""Ambulances registration, capability registry, and GPS telemetry API router."""

from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.models.ambulance import Ambulance
from backend.app.schemas.ambulance import (
    AmbulanceCreateRequest,
    AmbulanceHistoryResponse,
    AmbulanceLocationUpdateRequest,
    AmbulanceRead,
    AmbulanceUpdateRequest,
    CapabilitiesUpdateRequest,
)
from backend.app.services.ambulance_service import (
    get_ambulance_history,
    get_ambulance_or_404,
    register_ambulance,
    update_ambulance_capabilities,
    update_ambulance_details,
    update_ambulance_location,
)
from backend.app.services.security import require_authorized_reviewer

router = APIRouter(prefix="/ambulances", tags=["Ambulances"])


@router.post(
    "",
    response_model=AmbulanceRead,
    status_code=status.HTTP_201_CREATED,
    summary="Register a BLS, ALS, or CCT ambulance with capabilities",
)
def create_ambulance(
    payload: AmbulanceCreateRequest,
    db: Session = Depends(get_db),
) -> Ambulance:
    """Register an ambulance unit, its equipment items, and qualified crew."""
    return register_ambulance(db=db, payload=payload)


@router.get("", response_model=List[AmbulanceRead], summary="List registered ambulances")
def list_ambulances(
    category: Optional[str] = Query(default=None, description="Filter by BLS, ALS, or CCT"),
    availability: Optional[str] = Query(default=None, description="Filter by availability status"),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> List[Ambulance]:
    """Return registered ambulances ordered by ID."""
    stmt = select(Ambulance)
    if category:
        stmt = stmt.where(Ambulance.category == category.strip().upper())
    if availability:
        stmt = stmt.where(Ambulance.availability == availability.strip().upper())
    stmt = stmt.order_by(Ambulance.id.asc()).offset(offset).limit(limit)
    return list(db.scalars(stmt).all())


@router.get(
    "/{ambulance_id}",
    response_model=AmbulanceRead,
    summary="Get ambulance details and registered capabilities",
)
def read_ambulance(
    ambulance_id: int,
    db: Session = Depends(get_db),
) -> Ambulance:
    """Retrieve a single ambulance with equipment and crew qualifications."""
    return get_ambulance_or_404(db=db, ambulance_id=ambulance_id)


@router.patch(
    "/{ambulance_id}",
    response_model=AmbulanceRead,
    summary="Update ambulance region, category, or availability (authorized)",
)
def patch_ambulance(
    ambulance_id: int,
    payload: AmbulanceUpdateRequest,
    actor: str = Depends(require_authorized_reviewer),
    db: Session = Depends(get_db),
) -> Ambulance:
    """Update ambulance metadata or operational availability."""
    return update_ambulance_details(
        db=db,
        ambulance_id=ambulance_id,
        payload=payload,
        actor=actor,
    )


@router.post(
    "/{ambulance_id}/location",
    response_model=AmbulanceRead,
    summary="Submit a GPS location update for an ambulance",
)
def post_ambulance_location(
    ambulance_id: int,
    payload: AmbulanceLocationUpdateRequest,
    db: Session = Depends(get_db),
) -> Ambulance:
    """Update coordinates, timestamp, and append to location history."""
    return update_ambulance_location(
        db=db,
        ambulance_id=ambulance_id,
        payload=payload,
    )


@router.post(
    "/{ambulance_id}/capabilities",
    response_model=AmbulanceRead,
    summary="Register or update verified equipment and crew capabilities (authorized)",
)
def post_ambulance_capabilities(
    ambulance_id: int,
    payload: CapabilitiesUpdateRequest,
    actor: str = Depends(require_authorized_reviewer),
    db: Session = Depends(get_db),
) -> Ambulance:
    """Update verified certification, equipment items, and crew qualifications."""
    return update_ambulance_capabilities(
        db=db,
        ambulance_id=ambulance_id,
        payload=payload,
        actor=actor,
    )


@router.get(
    "/{ambulance_id}/history",
    response_model=AmbulanceHistoryResponse,
    summary="View ambulance GPS and dispatch audit history",
)
def read_ambulance_history(
    ambulance_id: int,
    db: Session = Depends(get_db),
) -> AmbulanceHistoryResponse:
    """Return location telemetry and dispatch lifecycle audit logs for an ambulance."""
    data = get_ambulance_history(db=db, ambulance_id=ambulance_id)
    return AmbulanceHistoryResponse(**data)
