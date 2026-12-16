"""Pydantic schemas for incidents."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class IncidentRead(BaseModel):
    """Read-only representation of an Incident record."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    incident_type: str
    latitude: float
    longitude: float
    priority: str
    status: str
    created_at: datetime
    updated_at: datetime
    simulation_mode: bool
