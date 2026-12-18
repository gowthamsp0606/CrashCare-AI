"""OSM Overpass road context (maxspeed, lanes, lit, surface, junction) and nearby POIs (police, fuel)."""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional, Tuple

import httpx
from sqlalchemy.orm import Session

from backend.app.config import Settings, get_settings
from backend.app.data_sources.base import BaseDataSourceAdapter, NormalizedResult
from backend.app.services.routing_service import haversine_km

logger = logging.getLogger(__name__)


def build_road_and_poi_overpass_ql(lat: float, lon: float, radius_m: int = 1200) -> str:
    """Build a bounded Overpass QL query for nearby road geometry + police/fuel amenities."""
    r = max(300, min(3000, radius_m))
    return (
        f"[out:json][timeout:12];"
        f"("
        f"  way(around:250,{lat:.5f},{lon:.5f})[highway];"
        f"  node(around:{r},{lat:.5f},{lon:.5f})[amenity=police];"
        f"  way(around:{r},{lat:.5f},{lon:.5f})[amenity=police];"
        f"  node(around:{r},{lat:.5f},{lon:.5f})[amenity=fuel];"
        f"  way(around:{r},{lat:.5f},{lon:.5f})[amenity=fuel];"
        f");"
        f"out center tags 60;"
    )


def parse_road_and_poi_elements(
    elements: List[Dict[str, Any]],
    origin_lat: float,
    origin_lon: float,
) -> Dict[str, Any]:
    """Parse bounded Overpass road tags and police/fuel station POIs cleanly."""
    roads: List[Dict[str, Any]] = []
    police_stations: List[Dict[str, Any]] = []
    fuel_stations: List[Dict[str, Any]] = []

    for el in elements:
        if not isinstance(el, dict):
            continue
        tags = el.get("tags") or {}
        if not isinstance(tags, dict):
            continue

        center = el.get("center") if isinstance(el.get("center"), dict) else {}
        lat = el.get("lat") if el.get("lat") is not None else center.get("lat")
        lon = el.get("lon") if el.get("lon") is not None else center.get("lon")

        if "highway" in tags and len(roads) < 10:
            roads.append(
                {
                    "osm_id": f"{el.get('type', 'way')}/{el.get('id')}",
                    "name": tags.get("name") or tags.get("ref") or "Mapped corridor",
                    "highway_class": tags.get("highway"),
                    "maxspeed": tags.get("maxspeed"),
                    "lanes": tags.get("lanes"),
                    "lit": tags.get("lit"),
                    "surface": tags.get("surface"),
                    "junction": tags.get("junction"),
                }
            )
            continue

        amenity = str(tags.get("amenity", "")).lower()
        if amenity in {"police", "fuel"} and lat is not None and lon is not None:
            try:
                f_lat, f_lon = float(lat), float(lon)
            except (TypeError, ValueError):
                continue
            item = {
                "source_id": f"{el.get('type', 'node')}/{el.get('id')}",
                "name": tags.get("name") or (
                    "Police Station (OSM)" if amenity == "police" else "Fuel Station (OSM)"
                ),
                "amenity": amenity,
                "latitude": f_lat,
                "longitude": f_lon,
                "distance_km": round(haversine_km(origin_lat, origin_lon, f_lat, f_lon), 2),
            }
            if amenity == "police":
                police_stations.append(item)
            else:
                fuel_stations.append(item)

    police_stations.sort(key=lambda x: x["distance_km"])
    fuel_stations.sort(key=lambda x: x["distance_km"])

    primary = next((r for r in roads if r.get("maxspeed") or r.get("highway_class") in {"trunk", "primary", "secondary", "motorway"}), None) or (
        roads[0] if roads else None
    )

    return {
        "road_attributes": primary
        or {
            "osm_id": None,
            "name": "UNKNOWN corridor",
            "highway_class": "UNKNOWN",
            "maxspeed": None,
            "lanes": None,
            "lit": None,
            "surface": None,
            "junction": None,
        },
        "police_stations": police_stations[:8],
        "fuel_stations": fuel_stations[:8],
    }


class OverpassContextAdapter(BaseDataSourceAdapter):
    """Bounded Overpass QL road-attributes & nearby emergency support POI adapter."""

    provider_name = "OPENSTREETMAP_ROAD_CONTEXT"
    display_name = "OSM Overpass Road & POI"
    attribution = "© OpenStreetMap contributors via Overpass API (ODbL)"
    attribution_url = "https://www.openstreetmap.org/copyright"
    requires_key = False
    rate_limit_policy = "Geohash-tile cached 24h; never queries un-bounded areas"

    def __init__(self, settings: Optional[Settings] = None) -> None:
        cfg = settings or get_settings()
        super().__init__(
            ttl_seconds=cfg.overpass_poi_cache_ttl_seconds,
            timeout_seconds=min(5.0, cfg.overpass_timeout_seconds),
            max_retries=1,
            backoff_seconds=cfg.external_backoff_seconds,
        )
        self.endpoints = [cfg.overpass_api_url, *cfg.overpass_fallback_urls]

    def fetch(
        self,
        latitude: float,
        longitude: float,
        *,
        db: Optional[Session] = None,
        force_refresh: bool = False,
    ) -> NormalizedResult:
        cache_key = f"tile:{round(latitude, 2)}:{round(longitude, 2)}"

        def _live() -> Tuple[Dict[str, Any], Optional[float]]:
            ql = build_road_and_poi_overpass_ql(latitude, longitude)
            last_err: Optional[str] = None
            import time

            for url in self.endpoints:
                t0 = time.perf_counter()
                try:
                    with httpx.Client(
                        timeout=self.timeout_seconds,
                        headers={"User-Agent": self.user_agent},
                    ) as client:
                        resp = client.post(url, data={"data": ql})
                    resp.raise_for_status()
                    data = resp.json()
                    latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                    elements = data.get("elements")
                    if not isinstance(elements, list):
                        raise ValueError("Malformed Overpass road context response: missing elements list.")
                    parsed = parse_road_and_poi_elements(elements, latitude, longitude)
                    return parsed, latency_ms
                except Exception as exc:
                    last_err = f"{url}: {exc}"
            raise RuntimeError(last_err or "Overpass road context query failed")

        def _fallback() -> Dict[str, Any]:
            return {
                "road_attributes": {
                    "osm_id": None,
                    "name": "Road metadata unavailable offline",
                    "highway_class": "UNKNOWN",
                    "maxspeed": None,
                    "lanes": None,
                    "lit": None,
                    "surface": None,
                    "junction": None,
                },
                "police_stations": [],
                "fuel_stations": [],
            }

        return self.execute_with_cache(
            db,
            cache_key=cache_key,
            endpoint_url=self.endpoints[0],
            method="POST Overpass QL bounded corridor (250m ways + 1.2km police/fuel)",
            fetcher=_live,
            fallback_builder=_fallback,
            force_refresh=force_refresh,
        )
