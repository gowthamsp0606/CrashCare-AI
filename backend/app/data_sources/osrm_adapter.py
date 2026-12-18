"""OSRM routing adapter wrapping existing osrm_service with NormalizedResult provenance."""

from __future__ import annotations

import time
from typing import Any, Dict, Optional

from sqlalchemy.orm import Session

from backend.app.config import Settings, get_settings
from backend.app.data_sources.base import AdapterStatus, BaseDataSourceAdapter, NormalizedResult, utc_now
from backend.app.services.osrm_service import OSRM_ATTRIBUTION, compute_osrm_route_strict


class OSRMAdapter(BaseDataSourceAdapter):
    """Configurable OSRM road-network routing adapter (public demo or self-hosted OSRM)."""

    provider_name = "OSRM_ROUTING"
    display_name = "OSRM Routing"
    attribution = OSRM_ATTRIBUTION
    attribution_url = "https://project-osrm.org/"
    requires_key = False
    rate_limit_policy = "Public demo server is best-effort; self-host OSRM for production SLA"

    def __init__(self, settings: Optional[Settings] = None) -> None:
        cfg = settings or get_settings()
        super().__init__(
            ttl_seconds=300,
            timeout_seconds=cfg.osrm_timeout_seconds,
            max_retries=cfg.external_max_retries,
            backoff_seconds=cfg.external_backoff_seconds,
        )
        self.cfg = cfg

    def fetch_route(
        self,
        origin_lat: float,
        origin_lon: float,
        dest_lat: float,
        dest_lon: float,
        *,
        db: Optional[Session] = None,
        allow_fallback: bool = True,
    ) -> NormalizedResult:
        t0 = time.perf_counter()
        raw = compute_osrm_route_strict(
            origin_lat,
            origin_lon,
            dest_lat,
            dest_lon,
            db=db,
            settings=self.cfg,
            allow_fallback_estimate=allow_fallback,
        )
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        calc_status = raw.get("route_calculation_status", "UNAVAILABLE")
        st: AdapterStatus = (
            "CACHED"
            if raw.get("from_cache")
            else ("LIVE" if calc_status == "OSRM_OK" else "FALLBACK")
        )
        return NormalizedResult(
            data=raw,
            source=self.display_name,
            provider_name=self.provider_name,
            fetched_at=utc_now(),
            ttl=self.ttl_seconds,
            status=st,
            latency_ms=latency_ms,
            from_cache=bool(raw.get("from_cache")),
            cache_age_seconds=0.0 if raw.get("from_cache") else None,
            attribution=f"{self.attribution} (Endpoint: {self.cfg.osrm_base_url})",
            attribution_url=self.attribution_url,
            method="GET /route/v1/driving/{lon},{lat};{lon},{lat}?overview=full&geometries=geojson",
            error=raw.get("error"),
        )
