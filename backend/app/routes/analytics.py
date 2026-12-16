"""Analytics API router."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.config import get_settings
from backend.app.database import get_db
from backend.app.models import Ambulance, AuditLog, Evidence, Hospital, Incident
from backend.app.schemas.common import AnalyticsSummaryResponse

router = APIRouter(prefix="/analytics", tags=["Analytics"])


@router.get(
    "/summary",
    response_model=AnalyticsSummaryResponse,
    summary="Get real-time platform entity counts",
)
def get_analytics_summary(db: Session = Depends(get_db)) -> AnalyticsSummaryResponse:
    """Compute live record counts directly from the SQLite database."""
    settings = get_settings()
    return AnalyticsSummaryResponse(
        total_incidents=db.scalar(select(func.count(Incident.id))) or 0,
        total_evidences=db.scalar(select(func.count(Evidence.id))) or 0,
        total_ambulances=db.scalar(select(func.count(Ambulance.id))) or 0,
        total_hospitals=db.scalar(select(func.count(Hospital.id))) or 0,
        total_audit_logs=db.scalar(select(func.count(AuditLog.id))) or 0,
        simulation_mode=settings.simulation_mode,
    )
