"""Data source health/status, refresh, and real Live Context routes."""

from __future__ import annotations

from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from backend.app.config import get_settings
from backend.app.data_sources.registry import get_data_source_registry
from backend.app.database import get_db
from backend.app.models import Incident
from backend.app.services.security import enforce_ingestion_rate_limit

# Mounted directly under /api/data-sources/* AND also reachable via /api/v1/data-sources/*
root_router = APIRouter(prefix="/api/data-sources", tags=["Live Data Sources"])
v1_router = APIRouter(tags=["Live Data Sources & Context"])


@root_router.get(
    "/status",
    summary="List status, latency, cache age, circuit breaker, and rate-limit state of all adapters",
)
def read_root_data_sources_status(db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Return adapter health & cache metrics consumed by Settings and Command Centre."""
    registry = get_data_source_registry(get_settings())
    return registry.get_status_report(db)


@root_router.post(
    "/refresh",
    dependencies=[Depends(enforce_ingestion_rate_limit)],
    summary="Refresh cached live context adapters cleanly obeying rate limits",
)
def refresh_root_data_sources(
    lat: Optional[float] = Query(default=None, ge=-90.0, le=90.0),
    lon: Optional[float] = Query(default=None, ge=-180.0, le=180.0),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Refresh weather, road/POI, traffic, and Nominatim context around default or supplied coordinates."""
    cfg = get_settings()
    registry = get_data_source_registry(cfg)
    target_lat = lat if lat is not None else cfg.default_center_latitude
    target_lon = lon if lon is not None else cfg.default_center_longitude
    ctx = registry.build_location_context(
        db,
        latitude=target_lat,
        longitude=target_lon,
        force_refresh=True,
    )
    return {
        "refreshed": True,
        "coordinates": ctx["coordinates"],
        "status_report": registry.get_status_report(db),
        "context": ctx,
    }


@v1_router.get(
    "/data-sources/status",
    summary="Alias for /api/data-sources/status under API v1 prefix",
)
def read_v1_data_sources_status(db: Session = Depends(get_db)) -> Dict[str, Any]:
    registry = get_data_source_registry(get_settings())
    return registry.get_status_report(db)


@v1_router.get(
    "/context/incidents/{incident_id}",
    summary="Assemble normalized real Live Context (weather, road, address, traffic, POIs, area risk) for an incident",
)
def read_incident_live_context(
    incident_id: int,
    force_refresh: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Enrich an incident with live weather, Nominatim address, Overpass road/POIs, traffic, and MoRTH baseline."""
    inc = db.get(Incident, incident_id)
    if inc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Incident {incident_id} not found.",
        )
    if inc.latitude is None or inc.longitude is None or (inc.latitude == 0.0 and inc.longitude == 0.0):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Incident {incident_id} lacks valid coordinates for Live Context.",
        )
    registry = get_data_source_registry(get_settings())
    return registry.build_location_context(
        db,
        latitude=inc.latitude,
        longitude=inc.longitude,
        incident_id=inc.id,
        incident_timestamp=inc.created_at,
        force_refresh=force_refresh,
    )


@v1_router.get(
    "/context/location",
    summary="Query normalized Live Context for arbitrary lat/lon coordinates",
)
def read_location_live_context(
    lat: float = Query(..., ge=-90.0, le=90.0),
    lon: float = Query(..., ge=-180.0, le=180.0),
    force_refresh: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    if lat == 0.0 and lon == 0.0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Null-island (0.0, 0.0) coordinates are invalid.",
        )
    registry = get_data_source_registry(get_settings())
    return registry.build_location_context(
        db,
        latitude=lat,
        longitude=lon,
        force_refresh=force_refresh,
    )
