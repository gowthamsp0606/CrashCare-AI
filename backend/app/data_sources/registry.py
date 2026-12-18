"""Unified DataSourceRegistry orchestrating all adapters, context risk evaluation, and status telemetry."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.config import Settings, get_settings
from backend.app.data_sources.abdm_hfr import ABDMHFRAdapter
from backend.app.data_sources.base import NormalizedResult, ensure_utc, utc_now
from backend.app.data_sources.morth_blackspot import MoRTHBlackspotAdapter
from backend.app.data_sources.nominatim_adapter import NominatimAdapter
from backend.app.data_sources.open_meteo import OpenMeteoWeatherAdapter
from backend.app.data_sources.osrm_adapter import OSRMAdapter
from backend.app.data_sources.overpass_context import OverpassContextAdapter
from backend.app.data_sources.traffic_adapter import TrafficFlowAdapter
from backend.app.models.external_data import ExternalDataSourceState


class DataSourceRegistry:
    """Central registry owning shared adapter instances, circuit breakers, and context assembly."""

    def __init__(self, settings: Optional[Settings] = None) -> None:
        cfg = settings or get_settings()
        self.settings = cfg
        self.weather = OpenMeteoWeatherAdapter(cfg)
        self.osrm = OSRMAdapter(cfg)
        self.nominatim = NominatimAdapter(cfg)
        self.road_poi = OverpassContextAdapter(cfg)
        self.traffic = TrafficFlowAdapter(cfg)
        self.blackspot = MoRTHBlackspotAdapter()
        self.abdm = ABDMHFRAdapter(cfg)

    def clear_all_caches(self) -> None:
        """Reset all in-memory caches and circuit breakers cleanly."""
        for adapter in (self.weather, self.osrm, self.nominatim, self.road_poi, self.traffic, self.blackspot, self.abdm):
            adapter.clear_runtime_state()

    def build_location_context(
        self,
        db: Session,
        *,
        latitude: float,
        longitude: float,
        incident_id: Optional[int] = None,
        incident_timestamp: Optional[datetime] = None,
        force_refresh: bool = False,
    ) -> Dict[str, Any]:
        """Assemble normalized real external context without mutating clinical triage or dispatch decisions."""
        now = utc_now()
        weather_res = self.weather.fetch(latitude, longitude, db=db, force_refresh=force_refresh)
        road_res = self.road_poi.fetch(latitude, longitude, db=db, force_refresh=force_refresh)
        traffic_res = self.traffic.fetch(latitude, longitude, db=db, force_refresh=force_refresh)
        geo_res = self.nominatim.fetch_reverse(latitude, longitude, db=db, force_refresh=force_refresh)

        road_attrs = (road_res.data or {}).get("road_attributes", {})
        geo_data = geo_res.data or {}
        blackspot_res = self.blackspot.estimate_location_risk(
            db,
            latitude=latitude,
            longitude=longitude,
            address_components=geo_data.get("address", {}),
            display_name=str(geo_data.get("display_name", "")),
            road_attributes=road_attrs,
        )

        # Compute time-of-day window in IST (+05:30) as local Indian road context
        ref_dt = ensure_utc(incident_timestamp) or now
        ist_hour = (ref_dt.hour + 5 + (1 if ref_dt.minute >= 30 else 0)) % 24
        if ist_hour >= 21 or ist_hour < 5:
            time_window = "NIGHT_LOW_LIGHT"
        elif (8 <= ist_hour <= 10) or (17 <= ist_hour <= 20):
            time_window = "RUSH_HOUR"
        else:
            time_window = "DAYTIME"

        # Explainable Situational Context Risk (LOW / ELEVATED / HIGH) — never changes medical triage
        risk_points = 0
        risk_factors: List[str] = []

        w_data = weather_res.data or {}
        w_risk = str(w_data.get("road_condition_risk", "UNKNOWN"))
        if w_risk == "HIGH":
            risk_points += 2
            risk_factors.extend(w_data.get("risk_factors", []))
        elif w_risk == "ELEVATED":
            risk_points += 1
            risk_factors.extend(w_data.get("risk_factors", []))

        t_data = traffic_res.data or {}
        t_level = str(t_data.get("congestion_level", "UNKNOWN"))
        if t_level in {"HEAVY", "SEVERE"}:
            risk_points += 2
            risk_factors.append(f"Traffic congestion: {t_level}")
        elif t_level == "MODERATE":
            risk_points += 1
            risk_factors.append("Traffic congestion: MODERATE")

        if time_window == "NIGHT_LOW_LIGHT":
            risk_points += 1
            risk_factors.append("Night-time / low-light visibility window (IST)")
            if str(road_attrs.get("lit") or "").lower() == "no":
                risk_points += 1
                risk_factors.append("Corridor tagged unlit (lit=no)")
        elif time_window == "RUSH_HOUR":
            risk_points += 1
            risk_factors.append("Peak rush-hour corridor window (IST)")

        bs_data = blackspot_res.data or {}
        if bs_data.get("historical_risk_tier") == "HIGH":
            risk_points += 1
            risk_factors.append(f"Historical MoRTH/road risk HIGH ({bs_data.get('state_ut')})")

        context_risk_level = "HIGH" if risk_points >= 3 else ("ELEVATED" if risk_points >= 1 else "LOW")

        results_map: Dict[str, NormalizedResult] = {
            "weather": weather_res,
            "address": geo_res,
            "road_and_poi": road_res,
            "traffic": traffic_res,
            "area_risk": blackspot_res,
        }
        stale_sources = [k for k, r in results_map.items() if r.status == "STALE"]

        return {
            "incident_id": incident_id,
            "coordinates": {"latitude": latitude, "longitude": longitude},
            "assembled_at": now.isoformat(),
            "address": geo_res.model_dump(mode="json"),
            "weather": weather_res.model_dump(mode="json"),
            "road_attributes": road_attrs,
            "nearby_police": (road_res.data or {}).get("police_stations", []),
            "nearby_fuel": (road_res.data or {}).get("fuel_stations", []),
            "road_and_poi_meta": road_res.model_dump(mode="json", exclude={"data"}),
            "traffic": traffic_res.model_dump(mode="json"),
            "area_risk": blackspot_res.model_dump(mode="json"),
            "time_of_day": {
                "ist_hour": ist_hour,
                "window": time_window,
            },
            "context_risk": {
                "level": context_risk_level,
                "score_points": risk_points,
                "factors": risk_factors or ["Baseline corridor conditions"],
                "clinical_isolation_notice": (
                    "Situational responder context only — never alters clinical triage diagnosis "
                    "boundaries, capability-first ambulance matching, or verified hospital rules."
                ),
            },
            "stale_sources": stale_sources,
        }

    def get_status_report(self, db: Session) -> Dict[str, Any]:
        """Return per-adapter health, last_success, latency, cache_age, circuit_state, and rate-limit state."""
        # Ensure optional ABDM state is recorded cleanly if absent
        if db.scalar(
            select(ExternalDataSourceState).where(
                ExternalDataSourceState.provider_name == self.abdm.provider_name
            )
        ) is None:
            self.abdm.check_or_lookup(db=db)
        if db.scalar(
            select(ExternalDataSourceState).where(
                ExternalDataSourceState.provider_name == self.traffic.provider_name
            )
        ) is None:
            has_t = bool(self.settings.tomtom_api_key.strip() or self.settings.here_api_key.strip())
            if not has_t:
                self.traffic._record_state(
                    db,
                    endpoint_url=self.settings.tomtom_base_url,
                    status_str="NOT_CONFIGURED",
                    succeeded=False,
                    latency_ms=None,
                    cache_age_seconds=None,
                    error_msg="TOMTOM_API_KEY / HERE_API_KEY not configured",
                )

        rows = {
            row.provider_name: row
            for row in db.scalars(select(ExternalDataSourceState)).all()
        }
        now = utc_now()

        specs = [
            (self.weather.provider_name, self.weather.display_name, self.weather.attribution, self.weather.attribution_url, self.weather.requires_key, self.settings.open_meteo_base_url, self.weather.ttl_seconds, self.weather._breaker.state_name(), self.weather.rate_limit_policy),
            (self.osrm.provider_name, self.osrm.display_name, self.osrm.attribution, self.osrm.attribution_url, False, self.settings.osrm_base_url, 300, self.osrm._breaker.state_name(), self.osrm.rate_limit_policy),
            (self.nominatim.provider_name, self.nominatim.display_name, self.nominatim.attribution, self.nominatim.attribution_url, False, self.settings.nominatim_base_url, 86400, self.nominatim._breaker.state_name(), self.nominatim.rate_limit_policy),
            ("OPENSTREETMAP_OVERPASS", "OSM Overpass Hospitals", "OpenStreetMap contributors (ODbL)", "https://www.openstreetmap.org/copyright", False, self.settings.overpass_api_url, self.settings.overpass_cache_ttl_seconds, "CLOSED", "Bounded bbox <=0.25 deg"),
            (self.road_poi.provider_name, self.road_poi.display_name, self.road_poi.attribution, self.road_poi.attribution_url, False, self.settings.overpass_api_url, self.road_poi.ttl_seconds, self.road_poi._breaker.state_name(), self.road_poi.rate_limit_policy),
            (self.traffic.provider_name, self.traffic.display_name, self.traffic.attribution, self.traffic.attribution_url, True, self.settings.tomtom_base_url, self.traffic.ttl_seconds, self.traffic._breaker.state_name(), self.traffic.rate_limit_policy),
            (self.blackspot.provider_name, self.blackspot.display_name, self.blackspot.attribution, self.blackspot.attribution_url, False, "CSV + optional data.gov.in", 86400, "CLOSED", self.blackspot.rate_limit_policy),
            (self.abdm.provider_name, self.abdm.display_name, self.abdm.attribution, self.abdm.attribution_url, True, self.settings.abdm_sandbox_base_url, 86400, "CLOSED", self.abdm.rate_limit_policy),
        ]

        adapters_out: List[Dict[str, Any]] = []
        for pname, disp, attr, attr_url, req_key, ep, ttl, cb_state, rl_policy in specs:
            row = rows.get(pname)
            meta = (row.extra_metadata or {}) if row else {}
            last_succ = ensure_utc(row.last_success_at) if row else None
            cache_age = round((now - last_succ).total_seconds(), 1) if last_succ else meta.get("cache_age_seconds")
            adapters_out.append(
                {
                    "provider_name": pname,
                    "display_name": disp,
                    "status": row.status if row else ("NOT_CONFIGURED" if req_key else "READY"),
                    "last_success": last_succ.isoformat() if last_succ else None,
                    "last_attempt": ensure_utc(row.last_attempt_at).isoformat() if row and row.last_attempt_at else None,
                    "latency_ms": meta.get("latency_ms"),
                    "cache_age_seconds": cache_age,
                    "ttl_seconds": ttl,
                    "rate_limit_state": meta.get("rate_limit_state", rl_policy),
                    "circuit_state": meta.get("circuit_state", cb_state),
                    "requires_key": req_key,
                    "attribution": row.attribution if row else attr,
                    "attribution_url": attr_url,
                    "endpoint_url": row.endpoint_url if row else ep,
                    "last_error": row.last_error if row else None,
                }
            )

        return {
            "checked_at": now.isoformat(),
            "default_data_mode": self.settings.default_data_mode,
            "adapters": adapters_out,
        }


_shared_registry: Optional[DataSourceRegistry] = None


def get_data_source_registry(settings: Optional[Settings] = None) -> DataSourceRegistry:
    """Return process-wide shared DataSourceRegistry singleton."""
    global _shared_registry
    if _shared_registry is None:
        _shared_registry = DataSourceRegistry(settings=settings)
    return _shared_registry
