"""Dedicated OSRM road-network routing service with retries, validation, and provenance tracking."""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import httpx
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.config import Settings, get_settings
from backend.app.models import ExternalDataSourceState
from backend.app.services.routing_service import RouteEstimate, haversine_km, route_cache

logger = logging.getLogger(__name__)

OSRM_ATTRIBUTION = "OSRM road-network estimate — live traffic not included."


def _validate_point(lat: float, lon: float, label: str) -> None:
    if not (-90.0 <= lat <= 90.0) or not (-180.0 <= lon <= 180.0) or (lat == 0.0 and lon == 0.0):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Invalid {label} coordinates ({lat}, {lon}).",
        )


def _record_osrm_state(
    db: Optional[Session],
    *,
    endpoint_url: str,
    status_str: str,
    succeeded: bool,
    last_error: Optional[str] = None,
) -> None:
    if db is None:
        return
    now = datetime.now(timezone.utc)
    row = db.scalar(
        select(ExternalDataSourceState).where(ExternalDataSourceState.provider_name == "OSRM_ROUTING")
    )
    if row is None:
        row = ExternalDataSourceState(
            provider_name="OSRM_ROUTING",
            endpoint_url=endpoint_url,
            status=status_str,
            attribution=OSRM_ATTRIBUTION,
            last_attempt_at=now,
            last_success_at=now if succeeded else None,
            last_error=last_error,
            cached_records_count=0,
            extra_metadata={"is_live_traffic": False},
        )
        db.add(row)
    else:
        row.endpoint_url = endpoint_url
        row.status = status_str
        row.last_attempt_at = now
        if succeeded:
            row.last_success_at = now
            row.last_error = None
        else:
            row.last_error = last_error
    db.commit()


def compute_osrm_route_strict(
    origin_lat: float,
    origin_lon: float,
    dest_lat: float,
    dest_lon: float,
    *,
    db: Optional[Session] = None,
    settings: Optional[Settings] = None,
    use_cache: bool = True,
    allow_fallback_estimate: bool = False,
) -> Dict[str, Any]:
    """Query OSRM using longitude,latitude order, retrying with bounded backoff.

    Never silently substitutes straight-line distance as road distance.
    """
    _validate_point(origin_lat, origin_lon, "origin")
    _validate_point(dest_lat, dest_lon, "destination")

    cfg = settings or get_settings()

    if use_cache:
        cached = route_cache.get(origin_lat, origin_lon, dest_lat, dest_lon)
        if cached is not None and cached.source == "OSRM":
            return {
                "route_calculation_status": "OSRM_OK",
                "from_cache": True,
                "origin": {"latitude": origin_lat, "longitude": origin_lon},
                "destination": {"latitude": dest_lat, "longitude": dest_lon},
                "distance_km": cached.distance_km,
                "estimated_travel_time_min": cached.estimated_travel_time_min,
                "geometry": cached.geometry,
                "source": "OSRM",
                "attribution": OSRM_ATTRIBUTION,
                "is_live_traffic": False,
                "confidence": cached.confidence,
                "error": None,
            }

    if not cfg.osrm_enabled or not cfg.osrm_base_url:
        reason = "External OSRM routing is disabled by configuration."
        _record_osrm_state(db, endpoint_url=cfg.osrm_base_url, status_str="DISABLED", succeeded=False, last_error=reason)
        if not allow_fallback_estimate:
            return {
                "route_calculation_status": "ROUTING_UNAVAILABLE",
                "from_cache": False,
                "origin": {"latitude": origin_lat, "longitude": origin_lon},
                "destination": {"latitude": dest_lat, "longitude": dest_lon},
                "distance_km": None,
                "estimated_travel_time_min": None,
                "geometry": None,
                "source": "NONE",
                "attribution": OSRM_ATTRIBUTION,
                "is_live_traffic": False,
                "confidence": 0.0,
                "error": reason,
            }

    # IMPORTANT: OSRM expects longitude,latitude order!
    url = (
        f"{cfg.osrm_base_url.rstrip('/')}/route/v1/driving/"
        f"{origin_lon},{origin_lat};{dest_lon},{dest_lat}"
    )
    last_error = "OSRM query did not execute."
    for attempt in range(max(1, cfg.external_max_retries)):
        try:
            resp = httpx.get(
                url,
                params={"overview": "simplified", "geometries": "geojson"},
                headers={"User-Agent": cfg.nominatim_user_agent},
                timeout=cfg.osrm_timeout_seconds,
            )
            resp.raise_for_status()
            data = resp.json()
            routes = data.get("routes") or []
            if data.get("code") != "Ok" or not routes:
                raise ValueError(f"Invalid OSRM route code={data.get('code')}")

            best = routes[0]
            raw_dist = float(best["distance"])
            raw_dur = float(best["duration"])
            if raw_dist < 0 or raw_dur < 0:
                raise ValueError("Negative distance/duration returned by OSRM")

            dist_km = round(raw_dist / 1000.0, 3)
            duration_min = round(max(0.5, raw_dur / 60.0), 2)
            geom = best.get("geometry")

            estimate = RouteEstimate(
                distance_km=dist_km,
                estimated_travel_time_min=duration_min,
                source="OSRM",
                is_live_traffic=False,
                confidence=0.80,
                geometry=geom,
                note=OSRM_ATTRIBUTION,
            )
            if use_cache:
                route_cache.set(origin_lat, origin_lon, dest_lat, dest_lon, estimate)
            _record_osrm_state(db, endpoint_url=cfg.osrm_base_url, status_str="HEALTHY", succeeded=True)

            return {
                "route_calculation_status": "OSRM_OK",
                "from_cache": False,
                "origin": {"latitude": origin_lat, "longitude": origin_lon},
                "destination": {"latitude": dest_lat, "longitude": dest_lon},
                "distance_km": dist_km,
                "estimated_travel_time_min": duration_min,
                "geometry": geom,
                "source": "OSRM",
                "attribution": OSRM_ATTRIBUTION,
                "is_live_traffic": False,
                "confidence": 0.80,
                "error": None,
            }
        except Exception as exc:
            last_error = f"{exc.__class__.__name__}: {exc}"
            logger.warning("OSRM attempt %d failed: %s", attempt + 1, exc)
            if attempt + 1 < max(1, cfg.external_max_retries):
                time.sleep(min(1.5, cfg.external_backoff_seconds * (2 ** attempt)))

    _record_osrm_state(db, endpoint_url=cfg.osrm_base_url, status_str="UNAVAILABLE", succeeded=False, last_error=last_error)

    if allow_fallback_estimate:
        straight = haversine_km(origin_lat, origin_lon, dest_lat, dest_lon)
        est_km = round(straight * 1.35, 3)
        est_min = round(max(1.0, (est_km / 30.0) * 60.0), 2)
        return {
            "route_calculation_status": "ROUTING_UNAVAILABLE_FALLBACK",
            "from_cache": False,
            "origin": {"latitude": origin_lat, "longitude": origin_lon},
            "destination": {"latitude": dest_lat, "longitude": dest_lon},
            "distance_km": est_km,
            "estimated_travel_time_min": est_min,
            "geometry": None,
            "source": "FALLBACK_ESTIMATE",
            "attribution": f"Fallback detour heuristic (1.35x great-circle @ 30 km/h) because OSRM failed: {last_error}",
            "is_live_traffic": False,
            "confidence": 0.35,
            "error": last_error,
        }

    return {
        "route_calculation_status": "ROUTING_UNAVAILABLE",
        "from_cache": False,
        "origin": {"latitude": origin_lat, "longitude": origin_lon},
        "destination": {"latitude": dest_lat, "longitude": dest_lon},
        "distance_km": None,
        "estimated_travel_time_min": None,
        "geometry": None,
        "source": "NONE",
        "attribution": OSRM_ATTRIBUTION,
        "is_live_traffic": False,
        "confidence": 0.0,
        "error": last_error,
    }


def compute_multi_routes(
    origin_lat: float,
    origin_lon: float,
    targets: List[Dict[str, Any]],
    *,
    db: Optional[Session] = None,
    settings: Optional[Settings] = None,
) -> List[Dict[str, Any]]:
    """Compute OSRM routes from one origin to several destinations."""
    results: List[Dict[str, Any]] = []
    for target in targets:
        route = compute_osrm_route_strict(
            origin_lat,
            origin_lon,
            float(target["latitude"]),
            float(target["longitude"]),
            db=db,
            settings=settings,
            allow_fallback_estimate=False,
        )
        results.append({**target, "route": route})
    return results
