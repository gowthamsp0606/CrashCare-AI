"""Hospitals registry, capability verification, and readiness API router."""

from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from backend.app.config import get_settings
from backend.app.database import get_db
from backend.app.models.hospital import Hospital
from backend.app.schemas.hospital import (
    HospitalAvailabilityInput,
    HospitalCapabilitiesUpdateRequest,
    HospitalCreateRequest,
    HospitalRead,
    HospitalReadinessResponse,
    HospitalUpdateRequest,
)
from backend.app.services.demo_service import reverify_hospital_readiness
from backend.app.services.hospital_service import (
    get_hospital_or_404,
    get_hospital_readiness,
    list_hospitals,
    register_hospital,
    update_hospital_availability_record,
    update_hospital_metadata,
    upsert_hospital_capabilities,
)
from backend.app.services.security import require_authorized_reviewer

router = APIRouter(prefix="/hospitals", tags=["Hospitals"])


@router.post(
    "",
    response_model=HospitalRead,
    status_code=status.HTTP_201_CREATED,
    summary="Register a hospital with explicit specialties and facilities",
)
def create_hospital(
    payload: HospitalCreateRequest,
    db: Session = Depends(get_db),
) -> Hospital:
    """Register a hospital unit, clinical specialties, facilities, and optional availability."""
    return register_hospital(db=db, payload=payload)


@router.get("", response_model=List[HospitalRead], summary="List registered hospitals with filters")
def read_hospitals(
    specialty: Optional[str] = Query(default=None, description="Filter by specialty code"),
    operating_status: Optional[str] = Query(default=None),
    ed_status: Optional[str] = Query(default=None),
    is_simulation: Optional[bool] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> List[Hospital]:
    """Return registered hospitals ordered by ID."""
    return list_hospitals(
        db=db,
        specialty=specialty,
        operating_status=operating_status,
        ed_status=ed_status,
        is_simulation=is_simulation,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{hospital_id}",
    response_model=HospitalRead,
    summary="Retrieve hospital details and capabilities",
)
def read_hospital_detail(
    hospital_id: int,
    db: Session = Depends(get_db),
) -> Hospital:
    """Retrieve a single hospital with registered specialties, facilities, and availability."""
    return get_hospital_or_404(db=db, hospital_id=hospital_id)


@router.patch(
    "/{hospital_id}",
    response_model=HospitalRead,
    summary="Update hospital registry metadata (authorized)",
)
def patch_hospital(
    hospital_id: int,
    payload: HospitalUpdateRequest,
    actor: str = Depends(require_authorized_reviewer),
    db: Session = Depends(get_db),
) -> Hospital:
    """Update hospital address, type, ED status, or operating status."""
    return update_hospital_metadata(
        db=db,
        hospital_id=hospital_id,
        payload=payload,
        actor=actor,
    )


@router.post(
    "/{hospital_id}/capabilities",
    response_model=HospitalRead,
    summary="Add or update verified hospital specialties and facilities (authorized)",
)
def post_hospital_capabilities(
    hospital_id: int,
    payload: HospitalCapabilitiesUpdateRequest,
    actor: str = Depends(require_authorized_reviewer),
    db: Session = Depends(get_db),
) -> Hospital:
    """Register or update verified specialties and facilities."""
    return upsert_hospital_capabilities(
        db=db,
        hospital_id=hospital_id,
        payload=payload,
        actor=actor,
    )


@router.post(
    "/{hospital_id}/availability",
    response_model=HospitalRead,
    summary="Update hospital readiness and availability information (authorized)",
)
def post_hospital_availability(
    hospital_id: int,
    payload: HospitalAvailabilityInput,
    actor: str = Depends(require_authorized_reviewer),
    db: Session = Depends(get_db),
) -> Hospital:
    """Record updated ED/ICU/OT readiness and acceptance status."""
    return update_hospital_availability_record(
        db=db,
        hospital_id=hospital_id,
        payload=payload,
        actor=actor,
    )


@router.post(
    "/reverify-simulation",
    response_model=List[HospitalRead],
    summary="Re-verify simulation hospital readiness timestamps cleanly",
)
def post_reverify_simulation_hospitals(
    db: Session = Depends(get_db),
) -> List[Hospital]:
    """Refresh verified timestamps for simulation hospitals so demo readiness stays fresh."""
    return reverify_hospital_readiness(db=db, hospital_id=None, actor="simulation_reverify", simulation_only=True)


@router.post(
    "/{hospital_id}/reverify",
    response_model=HospitalRead,
    summary="Re-verify a hospital's clinical readiness timestamp (authorized)",
)
def post_reverify_single_hospital(
    hospital_id: int,
    actor: str = Depends(require_authorized_reviewer),
    db: Session = Depends(get_db),
) -> Hospital:
    """Refresh readiness freshness timestamp for a single verified hospital."""
    return reverify_hospital_readiness(db=db, hospital_id=hospital_id, actor=actor, simulation_only=False)[0]


@router.get(
    "/{hospital_id}/readiness",
    response_model=HospitalReadinessResponse,
    summary="Retrieve current readiness and data freshness",
)
def read_hospital_readiness(
    hospital_id: int,
    db: Session = Depends(get_db),
) -> HospitalReadinessResponse:
    """Check current hospital readiness and flag stale or unknown availability."""
    settings = get_settings()
    data = get_hospital_readiness(db=db, hospital_id=hospital_id, settings=settings)
    return HospitalReadinessResponse(**data)
