"""Road-network routing service using OpenStreetMap OSRM with transparent fallback."""

from __future__ import annotations

import logging
import math
import threading
import time
from dataclasses import dataclass
from typing import Any, Dict, Optional, Tuple

import httpx

from backend.app.config import Settings, get_settings

logger = logging.getLogger(__name__)


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Compute great-circle distance in kilometers."""
    radius_km = 6371.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = (
        math.sin(dphi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    )
    return 2.0 * radius_km * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


@dataclass
class RouteEstimate:
    """Structured road-distance and estimated travel time output."""

    distance_km: float
    estimated_travel_time_min: float
    source: str  # "OSRM" or "FALLBACK_ESTIMATE"
    is_live_traffic: bool
    confidence: float
    geometry: Optional[Dict[str, Any]] = None
    note: Optional[str] = None


class RouteCache:
    """Thread-safe TTL cache for OSRM route queries."""

    def __init__(self, ttl_seconds: int = 180) -> None:
        self.ttl_seconds = ttl_seconds
        self._store: Dict[Tuple[float, float, float, float], Tuple[float, RouteEstimate]] = {}
        self._lock = threading.Lock()

    @staticmethod
    def _key(lat1: float, lon1: float, lat2: float, lon2: float) -> Tuple[float, float, float, float]:
        return (round(lat1, 4), round(lon1, 4), round(lat2, 4), round(lon2, 4))

    def get(self, lat1: float, lon1: float, lat2: float, lon2: float) -> Optional[RouteEstimate]:
        """Return cached route if fresh."""
        key = self._key(lat1, lon1, lat2, lon2)
        now = time.monotonic()
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                return None
            ts, estimate = entry
            if now - ts > self.ttl_seconds:
                self._store.pop(key, None)
                return None
            return estimate

    def set(self, lat1: float, lon1: float, lat2: float, lon2: float, estimate: RouteEstimate) -> None:
        """Cache a computed RouteEstimate."""
        key = self._key(lat1, lon1, lat2, lon2)
        with self._lock:
            self._store[key] = (time.monotonic(), estimate)

    def clear(self) -> None:
        """Clear all cached routes."""
        with self._lock:
            self._store.clear()


route_cache = RouteCache(ttl_seconds=180)


def estimate_road_route(
    origin_lat: float,
    origin_lon: float,
    dest_lat: float,
    dest_lon: float,
    settings: Optional[Settings] = None,
    use_cache: bool = True,
) -> RouteEstimate:
    """Compute road distance and estimated travel time via OSRM, or clearly labeled fallback."""
    active_settings = settings or get_settings()

    if use_cache:
        cached = route_cache.get(origin_lat, origin_lon, dest_lat, dest_lon)
        if cached is not None:
            return cached

    if active_settings.osrm_enabled and active_settings.osrm_base_url:
        try:
            url = (
                f"{active_settings.osrm_base_url.rstrip('/')}/route/v1/driving/"
                f"{origin_lon},{origin_lat};{dest_lon},{dest_lat}"
            )
            params = {
                "overview": "simplified",
                "geometries": "geojson",
            }
            response = httpx.get(
                url,
                params=params,
                timeout=active_settings.osrm_timeout_seconds,
            )
            response.raise_for_status()
            data = response.json()
            routes = data.get("routes") or []
            if data.get("code") == "Ok" and routes:
                best = routes[0]
                dist_km = round(float(best["distance"]) / 1000.0, 3)
                duration_min = round(float(best["duration"]) / 60.0, 2)
                estimate = RouteEstimate(
                    distance_km=dist_km,
                    estimated_travel_time_min=max(0.5, duration_min),
                    source="OSRM",
                    is_live_traffic=False,
                    confidence=0.80,
                    geometry=best.get("geometry"),
                    note=(
                        "Estimated using OpenStreetMap OSRM road network; "
                        "does not reflect live traffic conditions."
                    ),
                )
                if use_cache:
                    route_cache.set(origin_lat, origin_lon, dest_lat, dest_lon, estimate)
                return estimate
            fallback_reason = f"OSRM returned no route (code={data.get('code')})."
        except Exception as exc:
            logger.warning("OSRM routing failed (%s); falling back to road-detour estimate.", exc)
            fallback_reason = f"OSRM routing service unavailable ({exc.__class__.__name__})."
    else:
        fallback_reason = "External OSRM routing is disabled by configuration."

    # Transparent fallback: apply conservative 1.35x road-network detour factor over great-circle distance
    # and conservative 30 km/h urban emergency transit speed (never pretending straight-line is road time).
    straight_km = haversine_km(origin_lat, origin_lon, dest_lat, dest_lon)
    road_est_km = round(straight_km * 1.35, 3)
    travel_est_min = round(max(1.0, (road_est_km / 30.0) * 60.0), 2)
    fallback = RouteEstimate(
        distance_km=road_est_km,
        estimated_travel_time_min=travel_est_min,
        source="FALLBACK_ESTIMATE",
        is_live_traffic=False,
        confidence=0.35,
        geometry=None,
        note=(
            f"{fallback_reason} Fallback applies a 1.35x road-detour factor at 30 km/h "
            "(reduced confidence; not live-traffic or true turn-by-turn routing)."
        ),
    )
    return fallback
