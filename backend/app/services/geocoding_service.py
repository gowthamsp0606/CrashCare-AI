"""Nominatim reverse-geocoding service obeying the strict 1 req/sec public usage policy."""

from __future__ import annotations

import logging
import threading
import time
from datetime import datetime, timezone
from typing import Any, Dict, Optional

import httpx
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.config import Settings, get_settings
from backend.app.models import ExternalDataSourceState, GeocodingCache

logger = logging.getLogger(__name__)

_nominatim_lock = threading.Lock()
_last_nominatim_call_monotonic: float = 0.0

NOMINATIM_ATTRIBUTION = "© OpenStreetMap contributors via Nominatim (ODbL)"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _enforce_public_rate_limit(min_interval_seconds: float) -> None:
    """Enforce maximum 1 request per second to public Nominatim endpoints."""
    global _last_nominatim_call_monotonic
    with _nominatim_lock:
        now = time.monotonic()
        elapsed = now - _last_nominatim_call_monotonic
        wait_needed = max(0.0, min_interval_seconds - elapsed)
        if wait_needed > 0:
            time.sleep(wait_needed)
        _last_nominatim_call_monotonic = time.monotonic()


def _upsert_nominatim_state(
    db: Session,
    *,
    endpoint_url: str,
    status_str: str,
    succeeded: bool,
    last_error: Optional[str],
    cached_count: int,
) -> None:
    now = _utc_now()
    row = db.scalar(
        select(ExternalDataSourceState).where(
            ExternalDataSourceState.provider_name == "NOMINATIM_GEOCODER"
        )
    )
    if row is None:
        row = ExternalDataSourceState(
            provider_name="NOMINATIM_GEOCODER",
            endpoint_url=endpoint_url,
            status=status_str,
            attribution=NOMINATIM_ATTRIBUTION,
            last_attempt_at=now,
            last_success_at=now if succeeded else None,
            last_error=last_error,
            cached_records_count=cached_count,
            extra_metadata={"rate_limit": "max 1 request/second", "no_autocomplete": True},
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
        row.cached_records_count = cached_count
    db.commit()


def reverse_geocode_coordinates(
    db: Session,
    *,
    latitude: float,
    longitude: float,
    force_refresh: bool = False,
    settings: Optional[Settings] = None,
) -> Dict[str, Any]:
    """Reverse-geocode coordinates using Nominatim with DB caching and privacy safety.

    Never sends patient-identifying details to external geocoding providers.
    """
    if not (-90.0 <= latitude <= 90.0) or not (-180.0 <= longitude <= 180.0) or (latitude == 0.0 and longitude == 0.0):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Invalid coordinates for reverse geocoding ({latitude}, {longitude}).",
        )

    cfg = settings or get_settings()
    rlat = round(latitude, 5)
    rlon = round(longitude, 5)
    query_key = f"REV:{rlat}:{rlon}"

    cached = db.scalar(select(GeocodingCache).where(GeocodingCache.query_key == query_key))
    if cached is not None and not force_refresh:
        return {
            "status": "STALE_CACHE" if cached.is_stale else "OK",
            "from_cache": True,
            "is_stale": cached.is_stale,
            "latitude": cached.latitude,
            "longitude": cached.longitude,
            "display_name": cached.display_name,
            "address": cached.address_components,
            "source": cached.source,
            "attribution": cached.source_attribution,
            "last_fetched_at": cached.last_fetched_at,
            "warning": "Retained stale cached address." if cached.is_stale else None,
        }

    if not cfg.nominatim_enabled:
        return {
            "status": "DISABLED",
            "from_cache": bool(cached),
            "is_stale": True,
            "latitude": rlat,
            "longitude": rlon,
            "display_name": cached.display_name if cached else "Reverse geocoding disabled by config",
            "address": cached.address_components if cached else {},
            "source": "NOMINATIM_OSM",
            "attribution": NOMINATIM_ATTRIBUTION,
            "last_fetched_at": cached.last_fetched_at if cached else None,
            "warning": "Nominatim geocoder disabled by configuration.",
        }

    url = f"{cfg.nominatim_base_url.rstrip('/')}/reverse"
    last_error = "Nominatim request did not execute."
    for attempt in range(max(1, cfg.external_max_retries)):
        try:
            _enforce_public_rate_limit(cfg.nominatim_min_interval_seconds)
            resp = httpx.get(
                url,
                params={"format": "jsonv2", "lat": rlat, "lon": rlon, "addressdetails": 1},
                headers={"User-Agent": cfg.nominatim_user_agent},
                timeout=cfg.nominatim_timeout_seconds,
            )
            resp.raise_for_status()
            data = resp.json()
            display_name = str(data.get("display_name") or "").strip()
            if not display_name:
                raise ValueError("Nominatim returned empty display_name")

            address_parts = data.get("address") if isinstance(data.get("address"), dict) else {}
            now = _utc_now()
            if cached is None:
                cached = GeocodingCache(
                    query_key=query_key,
                    query_type="REVERSE",
                    latitude=rlat,
                    longitude=rlon,
                    display_name=display_name,
                    address_components=address_parts,
                    source="NOMINATIM_OSM",
                    source_attribution=NOMINATIM_ATTRIBUTION,
                    last_fetched_at=now,
                    is_stale=False,
                )
                db.add(cached)
            else:
                cached.display_name = display_name
                cached.address_components = address_parts
                cached.last_fetched_at = now
                cached.is_stale = False
            db.commit()

            total_cached = db.query(GeocodingCache).count()
            _upsert_nominatim_state(
                db,
                endpoint_url=url,
                status_str="HEALTHY",
                succeeded=True,
                last_error=None,
                cached_count=total_cached,
            )
            return {
                "status": "OK",
                "from_cache": False,
                "is_stale": False,
                "latitude": rlat,
                "longitude": rlon,
                "display_name": cached.display_name,
                "address": cached.address_components,
                "source": cached.source,
                "attribution": cached.source_attribution,
                "last_fetched_at": cached.last_fetched_at,
                "warning": None,
            }
        except Exception as exc:
            last_error = f"{exc.__class__.__name__}: {exc}"
            logger.warning("Nominatim attempt %d failed: %s", attempt + 1, exc)
            if attempt + 1 < max(1, cfg.external_max_retries):
                time.sleep(min(2.0, cfg.external_backoff_seconds * (2 ** attempt)))

    total_cached = db.query(GeocodingCache).count()
    if cached is not None:
        cached.is_stale = True
        db.commit()
        _upsert_nominatim_state(
            db,
            endpoint_url=url,
            status_str="STALE_CACHE",
            succeeded=False,
            last_error=last_error,
            cached_count=total_cached,
        )
        return {
            "status": "STALE_CACHE",
            "from_cache": True,
            "is_stale": True,
            "latitude": cached.latitude,
            "longitude": cached.longitude,
            "display_name": cached.display_name,
            "address": cached.address_components,
            "source": cached.source,
            "attribution": cached.source_attribution,
            "last_fetched_at": cached.last_fetched_at,
            "warning": f"Nominatim unavailable ({last_error}); returning stale cached result.",
        }

    _upsert_nominatim_state(
        db,
        endpoint_url=url,
        status_str="UNAVAILABLE",
        succeeded=False,
        last_error=last_error,
        cached_count=total_cached,
    )
    return {
        "status": "UNAVAILABLE",
        "from_cache": False,
        "is_stale": False,
        "latitude": rlat,
        "longitude": rlon,
        "display_name": "Address lookup unavailable",
        "address": {},
        "source": "NOMINATIM_OSM",
        "attribution": NOMINATIM_ATTRIBUTION,
        "last_fetched_at": None,
        "warning": f"Nominatim reverse geocoding unavailable ({last_error}).",
    }
