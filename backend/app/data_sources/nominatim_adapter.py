"""Nominatim reverse-geocoding adapter enforcing 1 req/sec policy, custom User-Agent, and DB caching."""

from __future__ import annotations

import time
from typing import Optional

from sqlalchemy.orm import Session

from backend.app.config import Settings, get_settings
from backend.app.data_sources.base import AdapterStatus, BaseDataSourceAdapter, NormalizedResult, utc_now
from backend.app.services.geocoding_service import NOMINATIM_ATTRIBUTION, reverse_geocode_coordinates


class NominatimAdapter(BaseDataSourceAdapter):
    """Privacy-safe Nominatim reverse-geocoding adapter obeying OSM Nominatim Usage Policy."""

    provider_name = "NOMINATIM_GEOCODER"
    display_name = "Nominatim (OSM)"
    attribution = NOMINATIM_ATTRIBUTION
    attribution_url = "https://operations.osmfoundation.org/policies/nominatim/"
    requires_key = False
    rate_limit_policy = "Strict max 1 req/sec + aggressive SQLite cache; zero PII transmitted"

    def __init__(self, settings: Optional[Settings] = None) -> None:
        cfg = settings or get_settings()
        super().__init__(
            ttl_seconds=86400,
            timeout_seconds=cfg.nominatim_timeout_seconds,
            max_retries=cfg.external_max_retries,
            backoff_seconds=cfg.external_backoff_seconds,
            min_request_interval_seconds=cfg.nominatim_min_interval_seconds,
        )
        self.cfg = cfg

    def fetch_reverse(
        self,
        latitude: float,
        longitude: float,
        *,
        db: Session,
        force_refresh: bool = False,
    ) -> NormalizedResult:
        t0 = time.perf_counter()
        res = reverse_geocode_coordinates(
            db,
            latitude=latitude,
            longitude=longitude,
            force_refresh=force_refresh,
            settings=self.cfg,
        )
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        raw_status = str(res.get("status", "UNKNOWN"))
        if res.get("is_stale"):
            st: AdapterStatus = "STALE"
        elif res.get("from_cache"):
            st = "CACHED"
        elif raw_status in {"OK", "LIVE", "NOMINATIM_OK"}:
            st = "LIVE"
        else:
            st = "FALLBACK"

        return NormalizedResult(
            data=res,
            source=self.display_name,
            provider_name=self.provider_name,
            fetched_at=utc_now(),
            ttl=self.ttl_seconds,
            status=st,
            latency_ms=latency_ms,
            from_cache=bool(res.get("from_cache")),
            cache_age_seconds=0.0 if res.get("from_cache") else None,
            attribution=self.attribution,
            attribution_url=self.attribution_url,
            method="GET /reverse?format=jsonv2 (coordinates rounded/cached, 1 req/s mutex)",
            error=res.get("warning"),
        )
