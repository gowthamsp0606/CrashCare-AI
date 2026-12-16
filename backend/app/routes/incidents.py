"""Incidents API router."""

from __future__ import annotations

from typing import List

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.models.incident import Incident
from backend.app.schemas.incident import IncidentRead

router = APIRouter(prefix="/incidents", tags=["Incidents"])


@router.get("", response_model=List[IncidentRead], summary="List recorded incidents")
def list_incidents(
    limit: int = 100,
    offset: int = 0,
    db: Session = Depends(get_db),
) -> List[Incident]:
    """Return recorded incidents ordered from newest to oldest."""
    stmt = (
        select(Incident)
        .order_by(Incident.created_at.desc(), Incident.id.desc())
        .offset(offset)
        .limit(min(limit, 500))
    )
    return list(db.scalars(stmt).all())
