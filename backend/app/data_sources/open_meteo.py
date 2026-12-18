"""Open-Meteo keyless weather, precipitation, visibility, and wind adapter."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from backend.app.config import Settings, get_settings
from backend.app.data_sources.base import BaseDataSourceAdapter, NormalizedResult

WMO_CODE_MAP: Dict[int, str] = {
    0: "Clear sky",
    1: "Mainly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Fog",
    48: "Depositing rime fog",
    51: "Light drizzle",
    53: "Moderate drizzle",
    55: "Dense drizzle",
    61: "Slight rain",
    63: "Moderate rain",
    65: "Heavy rain",
    71: "Slight snow",
    80: "Rain showers",
    81: "Moderate rain showers",
    82: "Violent rain showers",
    95: "Thunderstorm",
    96: "Thunderstorm with hail",
    99: "Severe thunderstorm with hail",
}


def assess_weather_road_risk(
    *,
    weather_code: Optional[int],
    precipitation_mm: Optional[float],
    visibility_m: Optional[float],
    wind_speed_kmh: Optional[float],
) -> Tuple[str, List[str], bool]:
    """Translate observed weather measurements into an explainable Road Condition Risk."""
    factors: List[str] = []
    severe = False
    elevated = False

    if visibility_m is not None:
        if visibility_m < 1000:
            severe = True
            factors.append(f"Low horizontal visibility ({visibility_m:.0f} m < 1000 m)")
        elif visibility_m < 4000:
            elevated = True
            factors.append(f"Reduced visibility ({visibility_m:.0f} m)")

    if precipitation_mm is not None and precipitation_mm > 0:
        if precipitation_mm >= 7.5:
            severe = True
            factors.append(f"Heavy precipitation ({precipitation_mm:.1f} mm/h)")
        elif precipitation_mm >= 1.0:
            elevated = True
            factors.append(f"Active rainfall ({precipitation_mm:.1f} mm/h)")

    if weather_code is not None and weather_code in {45, 48, 65, 81, 82, 95, 96, 99}:
        severe = True
        factors.append(f"Severe weather code WMO-{weather_code} ({WMO_CODE_MAP.get(weather_code, 'Adverse weather')})")

    if wind_speed_kmh is not None and wind_speed_kmh >= 45:
        elevated = True
        factors.append(f"High crosswind ({wind_speed_kmh:.1f} km/h)")

    if severe:
        return "HIGH", factors, True
    if elevated:
        return "ELEVATED", factors, False
    return "LOW", factors or ["Clear or mild weather reported"], False


class OpenMeteoWeatherAdapter(BaseDataSourceAdapter):
    """Keyless Open-Meteo Forecast adapter (https://open-meteo.com/en/docs)."""

    provider_name = "OPEN_METEO_WEATHER"
    display_name = "Open-Meteo"
    attribution = "Weather data by Open-Meteo.com (CC BY 4.0, non-commercial free tier)"
    attribution_url = "https://open-meteo.com/en/docs"
    requires_key = False
    rate_limit_policy = "Keyless CC-BY 4.0; cached 10 min per location tile"

    def __init__(self, settings: Optional[Settings] = None) -> None:
        cfg = settings or get_settings()
        super().__init__(
            ttl_seconds=cfg.open_meteo_cache_ttl_seconds,
            timeout_seconds=cfg.open_meteo_timeout_seconds,
            max_retries=cfg.external_max_retries,
            backoff_seconds=cfg.external_backoff_seconds,
        )
        self.base_url = cfg.open_meteo_base_url

    def fetch(
        self,
        latitude: float,
        longitude: float,
        *,
        db: Optional[Session] = None,
        force_refresh: bool = False,
    ) -> NormalizedResult:
        cache_key = f"{round(latitude, 2)}:{round(longitude, 2)}"

        def _live() -> Tuple[Dict[str, Any], Optional[float]]:
            raw, latency_ms = self._http_get_json(
                self.base_url,
                params={
                    "latitude": round(latitude, 4),
                    "longitude": round(longitude, 4),
                    "current": "temperature_2m,precipitation,rain,weather_code,wind_speed_10m,wind_gusts_10m,visibility",
                    "timezone": "auto",
                },
            )
            cur = raw.get("current") if isinstance(raw, dict) else None
            if not isinstance(cur, dict):
                raise ValueError("Malformed Open-Meteo response: missing 'current' object.")

            code = cur.get("weather_code")
            code_int = int(code) if code is not None else None
            precip = float(cur["precipitation"]) if cur.get("precipitation") is not None else None
            vis = float(cur["visibility"]) if cur.get("visibility") is not None else None
            wind = float(cur["wind_speed_10m"]) if cur.get("wind_speed_10m") is not None else None
            temp = float(cur["temperature_2m"]) if cur.get("temperature_2m") is not None else None
            risk_level, risk_factors, is_severe = assess_weather_road_risk(
                weather_code=code_int,
                precipitation_mm=precip,
                visibility_m=vis,
                wind_speed_kmh=wind,
            )
            return {
                "temperature_c": temp,
                "precipitation_mm": precip,
                "visibility_m": vis,
                "wind_speed_kmh": wind,
                "weather_code": code_int,
                "condition_label": WMO_CODE_MAP.get(code_int, "Observed conditions") if code_int is not None else "UNKNOWN",
                "road_condition_risk": risk_level,
                "risk_factors": risk_factors,
                "severe_weather_alert": is_severe,
            }, latency_ms

        def _fallback() -> Dict[str, Any]:
            return {
                "temperature_c": None,
                "precipitation_mm": None,
                "visibility_m": None,
                "wind_speed_kmh": None,
                "weather_code": None,
                "condition_label": "UNKNOWN (weather provider unreachable)",
                "road_condition_risk": "UNKNOWN",
                "risk_factors": ["Weather telemetry unavailable — verify scene visibility manually."],
                "severe_weather_alert": False,
            }

        return self.execute_with_cache(
            db,
            cache_key=cache_key,
            endpoint_url=self.base_url,
            method="GET /v1/forecast current weather + WMO hazard scoring",
            fetcher=_live,
            fallback_builder=_fallback,
            force_refresh=force_refresh,
        )
