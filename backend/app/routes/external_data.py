"""API router for OpenStreetMap Overpass, OSRM routing, Nominatim geocoding, MoRTH data & provenance."""

from __future__ import annotations

from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from backend.app.config import get_settings
from backend.app.database import get_db
from backend.app.schemas.external_data import (
    AccidentStatImportRequest,
    AccidentStatisticsResponse,
    ExternalRefreshRequest,
    MappedFacilityRead,
    OSMHospitalsResponse,
    ReverseGeocodeResponse,
    RouteQueryResponse,
)
from backend.app.schemas.hospital import HospitalRead
from backend.app.services.accident_dataset_service import (
    import_morth_csv_text,
    import_morth_rows,
    query_accident_statistics,
)
from backend.app.services.external_data_manager import (
    build_data_provenance_report,
    get_external_data_status,
    refresh_external_data,
)
from backend.app.services.geocoding_service import reverse_geocode_coordinates
from backend.app.services.osrm_service import compute_osrm_route_strict
from backend.app.services.overpass_service import (
    build_bbox_around_point,
    fetch_and_cache_osm_hospitals,
    sync_mapped_facility_to_hospital_registry,
)
from backend.app.services.region_config import list_supported_regions
from backend.app.services.security import require_authorized_reviewer

router = APIRouter(tags=["Real External Open-Data & Provenance"])


@router.get(
    "/external-data/status",
    summary="Inspect live health, cache counts, and API key status across external data providers",
)
def read_external_data_status(db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Return status, attribution, and freshness metrics for Overpass, OSRM, Nominatim, and MoRTH."""
    return get_external_data_status(db, settings=get_settings())


@router.post(
    "/external-data/refresh",
    summary="Refresh cached OpenStreetMap facilities and/or configured data.gov.in feeds",
)
def trigger_external_data_refresh(
    payload: Optional[ExternalRefreshRequest] = None,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Trigger bounded refresh of external open-data providers with stale-cache fallback."""
    req = payload or ExternalRefreshRequest()
    return refresh_external_data(
        db,
        latitude=req.latitude,
        longitude=req.longitude,
        delta_deg=req.delta_deg,
        refresh_overpass=req.refresh_overpass,
        refresh_data_gov_in=req.refresh_data_gov_in,
        settings=get_settings(),
    )


@router.get(
    "/geo/regions",
    summary="List configurable Indian demonstration & deployment regions (Salem default)",
)
def get_geo_regions() -> Dict[str, Any]:
    """Return configured regional coordinates (Salem, Coimbatore, Chennai, etc.) and active defaults."""
    cfg = get_settings()
    return {
        "default_region_name": cfg.default_region_name,
        "default_center": {
            "latitude": cfg.default_center_latitude,
            "longitude": cfg.default_center_longitude,
        },
        "default_delta_deg": cfg.default_hospital_search_delta_deg,
        "default_result_limit": cfg.default_hospital_result_limit,
        "regions": list_supported_regions(),
    }


@router.get(
    "/geo/hospitals",
    response_model=OSMHospitalsResponse,
    summary="Discover and cache real hospitals/clinics via OpenStreetMap Overpass API",
)
def discover_osm_hospitals(
    lat: Optional[float] = Query(default=None, ge=-90.0, le=90.0),
    lon: Optional[float] = Query(default=None, ge=-180.0, le=180.0),
    delta_deg: Optional[float] = Query(default=None, gt=0.0, le=0.25),
    limit: int = Query(default=25, ge=1, le=100),
    south: Optional[float] = Query(default=None, ge=-90.0, le=90.0),
    west: Optional[float] = Query(default=None, ge=-180.0, le=180.0),
    north: Optional[float] = Query(default=None, ge=-90.0, le=90.0),
    east: Optional[float] = Query(default=None, ge=-180.0, le=180.0),
    force_refresh: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> OSMHospitalsResponse:
    """Query bounded Overpass hospitals, persist to SQLite, and surface unknown clinical readiness honestly."""
    cfg = get_settings()
    if None not in (south, west, north, east):
        s, w, n, e = float(south), float(west), float(north), float(east)
    else:
        clat = lat if lat is not None else cfg.default_center_latitude
        clon = lon if lon is not None else cfg.default_center_longitude
        cdelta = delta_deg if delta_deg is not None else cfg.default_hospital_search_delta_deg
        s, w, n, e, _ = build_bbox_around_point(clat, clon, delta_deg=cdelta)

    res = fetch_and_cache_osm_hospitals(
        db,
        south=s,
        west=w,
        north=n,
        east=e,
        force_refresh=force_refresh,
        settings=cfg,
    )
    limited = res["facilities"][:limit]
    return OSMHospitalsResponse(
        bbox=res["bbox"],
        from_cache=res["from_cache"],
        is_stale=res["is_stale"],
        provider_used=res["provider_used"],
        last_fetched_at=res["last_fetched_at"],
        warning=res["warning"],
        count=len(limited),
        facilities=[MappedFacilityRead.model_validate(f) for f in limited],
    )


@router.post(
    "/geo/hospitals/{facility_id}/import",
    response_model=HospitalRead,
    status_code=status.HTTP_201_CREATED,
    summary="Import an OSM mapped facility into the Hospital matching registry as UNVERIFIED (authorized)",
)
def import_osm_facility_to_registry(
    facility_id: int,
    actor: str = Depends(require_authorized_reviewer),
    db: Session = Depends(get_db),
) -> HospitalRead:
    """Link an OpenStreetMap facility into the matching registry without inventing ICU/trauma capabilities."""
    hosp = sync_mapped_facility_to_hospital_registry(db, facility_id, actor=actor)
    return HospitalRead.model_validate(hosp)


@router.get(
    "/geo/route",
    response_model=RouteQueryResponse,
    summary="Compute road-network route distance, duration, and GeoJSON geometry via OSRM",
)
def query_osrm_route(
    origin_lat: float = Query(..., ge=-90.0, le=90.0),
    origin_lon: float = Query(..., ge=-180.0, le=180.0),
    dest_lat: float = Query(..., ge=-90.0, le=90.0),
    dest_lon: float = Query(..., ge=-180.0, le=180.0),
    allow_fallback: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> RouteQueryResponse:
    """Calculate road-network route via OSRM without claiming live traffic."""
    res = compute_osrm_route_strict(
        origin_lat,
        origin_lon,
        dest_lat,
        dest_lon,
        db=db,
        settings=get_settings(),
        allow_fallback_estimate=allow_fallback,
    )
    return RouteQueryResponse(**res)


@router.get(
    "/geo/reverse-geocode",
    response_model=ReverseGeocodeResponse,
    summary="User-triggered reverse geocoding via Nominatim (1 req/sec rate limit + DB cache)",
)
def reverse_geocode(
    lat: float = Query(..., ge=-90.0, le=90.0),
    lon: float = Query(..., ge=-180.0, le=180.0),
    force_refresh: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> ReverseGeocodeResponse:
    """Lookup street/locality context for coordinates without sending PII."""
    res = reverse_geocode_coordinates(
        db,
        latitude=lat,
        longitude=lon,
        force_refresh=force_refresh,
        settings=get_settings(),
    )
    return ReverseGeocodeResponse(**res)


@router.get(
    "/accident-statistics",
    response_model=AccidentStatisticsResponse,
    summary="Retrieve historical Indian road accident statistics (MoRTH / data.gov.in)",
)
def get_accident_statistics(
    state_ut: Optional[str] = Query(default=None),
    year: Optional[int] = Query(default=None),
    db: Session = Depends(get_db),
) -> AccidentStatisticsResponse:
    """Return validated historical road accident records clearly marked as historical datasets."""
    return AccidentStatisticsResponse(**query_accident_statistics(db, state_ut=state_ut, year=year))


@router.post(
    "/accident-statistics/import",
    summary="Import validated MoRTH / data.gov.in CSV or JSON road accident statistics",
)
def import_accident_statistics(
    payload: AccidentStatImportRequest,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Import historical MoRTH records via validated JSON rows or CSV text."""
    if payload.csv_text:
        res = import_morth_csv_text(db, payload.csv_text, source_name=payload.source_name)
    elif payload.records:
        res = import_morth_rows(
            db,
            payload.records,
            default_source=payload.source_name,
            default_pub_date=payload.publication_date,
        )
    else:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Provide either 'records' or 'csv_text' to import historical statistics.",
        )
    return {"status": "IMPORTED", "source_name": payload.source_name, **res}


@router.get(
    "/data-provenance",
    summary="Inspect provenance, freshness, and simulation vs real-data status across all subsystems",
)
def get_data_provenance(db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Return full transparency report distinguishing real external, DB, historical, and simulation records."""
    return build_data_provenance_report(db, settings=get_settings())
