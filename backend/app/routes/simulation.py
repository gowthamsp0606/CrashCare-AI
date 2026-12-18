"""Simulation Hero Reset and Safe-Failure Scenario orchestration endpoints."""

from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from backend.app.config import get_settings
from backend.app.database import get_db
from backend.app.services.demo_service import reset_and_run_hero_scenario, run_safe_failure_scenario

router = APIRouter(prefix="/simulation", tags=["Simulation"])


@router.post(
    "/hero/reset",
    status_code=status.HTTP_200_OK,
    summary="Reset simulation records and execute the Salem Hero Scenario end-to-end",
)
def post_hero_reset(
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Reset simulation state with fresh timestamps & distinct Salem coordinates, finishing green."""
    settings = get_settings()
    return reset_and_run_hero_scenario(db=db, settings=settings)


@router.post(
    "/safe-failure",
    status_code=status.HTTP_200_OK,
    summary="Run the safe-failure escalation scenario (under-equipped fleet & stale hospitals)",
)
def post_safe_failure_scenario(
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Demonstrate explicit capability-first & staleness escalation without fabricating suitability."""
    settings = get_settings()
    return run_safe_failure_scenario(db=db, settings=settings)
