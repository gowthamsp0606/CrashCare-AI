"""Shared response and error schemas."""

from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel


class RootResponse(BaseModel):
    """Response model for GET /."""

    project: str
    status: str


class HealthResponse(BaseModel):
    """Response model for GET /health."""

    status: str
    database: str


class AnalyticsSummaryResponse(BaseModel):
    """Real-time database counts for platform entities."""

    total_incidents: int
    total_evidences: int
    total_ambulances: int
    total_hospitals: int
    total_audit_logs: int
    simulation_mode: bool


class ErrorResponse(BaseModel):
    """Standardized API error payload."""

    error: str
    detail: Any
    status_code: int
    path: Optional[str] = None
