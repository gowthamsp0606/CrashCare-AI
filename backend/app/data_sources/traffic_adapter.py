"""Optional keyed Traffic Flow adapter supporting TomTom v4 Flow Segment and HERE Traffic Flow v7."""

from __future__ import annotations

from typing import Any, Dict, Optional, Tuple

from sqlalchemy.orm import Session

from backend.app.config import Settings, get_settings
from backend.app.data_sources.base import BaseDataSourceAdapter, NormalizedResult, utc_now


def _classify_congestion(current_speed: float, free_flow_speed: float) -> Tuple[str, float]:
    """Compute human-readable congestion level and ETA multiplier from speed ratio."""
    ratio = current_speed / max(free_flow_speed, 1.0)
    if ratio >= 0.85:
        return "FREE_FLOW", 1.0
    if ratio >= 0.60:
        return "MODERATE", round(min(1.45, 1.0 / max(ratio, 0.5)), 2)
    if ratio >= 0.35:
        return "HEAVY", round(min(2.1, 1.0 / max(ratio, 0.35)), 2)
    return "SEVERE", 2.2


class TrafficFlowAdapter(BaseDataSourceAdapter):
    """Keyed TomTom or HERE Traffic Flow adapter; reports NOT_CONFIGURED cleanly when keyless."""

    provider_name = "TRAFFIC_FLOW"
    display_name = "Traffic Flow (TomTom / HERE)"
    attribution = "Traffic speed via TomTom / HERE developer tiers (requires API key)"
    attribution_url = "https://developer.tomtom.com/traffic-api/documentation/traffic-flow/flow-segment-data"
    requires_key = True
    rate_limit_policy = "Free evaluation tier quota; cached 3 min"

    def __init__(self, settings: Optional[Settings] = None) -> None:
        cfg = settings or get_settings()
        super().__init__(
            ttl_seconds=cfg.traffic_cache_ttl_seconds,
            timeout_seconds=cfg.traffic_timeout_seconds,
            max_retries=cfg.external_max_retries,
            backoff_seconds=cfg.external_backoff_seconds,
        )
        self.cfg = cfg

    def fetch(
        self,
        latitude: float,
        longitude: float,
        *,
        db: Optional[Session] = None,
        force_refresh: bool = False,
    ) -> NormalizedResult:
        has_tomtom = bool(self.cfg.tomtom_api_key.strip())
        has_here = bool(self.cfg.here_api_key.strip())

        if not has_tomtom and not has_here:
            now = utc_now()
            self._record_state(
                db,
                endpoint_url=self.cfg.tomtom_base_url,
                status_str="NOT_CONFIGURED",
                succeeded=False,
                latency_ms=None,
                cache_age_seconds=None,
                error_msg="TOMTOM_API_KEY / HERE_API_KEY not configured",
            )
            return NormalizedResult(
                data={
                    "configured": False,
                    "congestion_level": "UNKNOWN",
                    "current_speed_kmh": None,
                    "free_flow_speed_kmh": None,
                    "eta_multiplier": 1.0,
                    "note": "Traffic API key not configured — routing uses plain OSRM estimates (no live traffic).",
                },
                source="Traffic Flow",
                provider_name=self.provider_name,
                fetched_at=now,
                ttl=self.ttl_seconds,
                status="NOT_CONFIGURED",
                attribution=self.attribution,
                attribution_url=self.attribution_url,
                method="Optional TOMTOM_API_KEY or HERE_API_KEY environment configuration",
            )

        cache_key = f"traffic:{round(latitude, 3)}:{round(longitude, 3)}"
        endpoint_used = self.cfg.tomtom_base_url if has_tomtom else self.cfg.here_traffic_url

        def _live() -> Tuple[Dict[str, Any], Optional[float]]:
            if has_tomtom:
                raw, lat_ms = self._http_get_json(
                    self.cfg.tomtom_base_url,
                    params={
                        "key": self.cfg.tomtom_api_key.strip(),
                        "point": f"{latitude:.5f},{longitude:.5f}",
                        "unit": "KMPH",
                    },
                )
                seg = raw.get("flowSegmentData") if isinstance(raw, dict) else None
                if not isinstance(seg, dict):
                    raise ValueError("Malformed TomTom response: missing flowSegmentData.")
                cur_spd = float(seg["currentSpeed"])
                ff_spd = float(seg["freeFlowSpeed"])
                conf = float(seg.get("confidence", 0.8))
                level, mult = _classify_congestion(cur_spd, ff_spd)
                return {
                    "configured": True,
                    "vendor": "TOMTOM",
                    "congestion_level": level,
                    "current_speed_kmh": cur_spd,
                    "free_flow_speed_kmh": ff_spd,
                    "confidence": conf,
                    "eta_multiplier": mult,
                    "road_closure": bool(seg.get("roadClosure", False)),
                }, lat_ms

            raw, lat_ms = self._http_get_json(
                self.cfg.here_traffic_url,
                params={
                    "apiKey": self.cfg.here_api_key.strip(),
                    "in": f"circle:{latitude:.5f},{longitude:.5f};r=350",
                    "locationReferencing": "none",
                },
            )
            results = raw.get("results") if isinstance(raw, dict) else None
            if not isinstance(results, list) or not results:
                raise ValueError("Malformed HERE Traffic v7 response: missing results list.")
            cur = results[0].get("currentFlow", {})
            cur_spd = float(cur.get("speed", 40.0))
            ff_spd = float(cur.get("freeFlow", 50.0))
            level, mult = _classify_congestion(cur_spd, ff_spd)
            return {
                "configured": True,
                "vendor": "HERE",
                "congestion_level": level,
                "current_speed_kmh": cur_spd,
                "free_flow_speed_kmh": ff_spd,
                "confidence": float(cur.get("confidence", 0.8)),
                "eta_multiplier": mult,
                "road_closure": False,
            }, lat_ms

        def _fallback() -> Dict[str, Any]:
            return {
                "configured": True,
                "congestion_level": "UNKNOWN",
                "current_speed_kmh": None,
                "free_flow_speed_kmh": None,
                "eta_multiplier": 1.0,
                "note": "Live traffic feed temporarily unavailable; ETA reflects OSRM free-flow road network.",
            }

        return self.execute_with_cache(
            db,
            cache_key=cache_key,
            endpoint_url=endpoint_used,
            method="GET Traffic Flow Segment speed ratio",
            fetcher=_live,
            fallback_builder=_fallback,
            force_refresh=force_refresh,
        )
