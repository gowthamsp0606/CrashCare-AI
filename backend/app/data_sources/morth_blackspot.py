"""Historical Black-Spot context estimator combining MoRTH 2022 baselines + Overpass road geometry."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from backend.app.data_sources.base import BaseDataSourceAdapter, NormalizedResult, utc_now
from backend.app.services.accident_dataset_service import (
    HISTORICAL_DISCLAIMER,
    ensure_baseline_morth_loaded,
    query_accident_statistics,
)


def _infer_state_from_address_or_coords(
    address_components: Dict[str, Any],
    display_name: str,
    latitude: float,
    longitude: float,
) -> str:
    """Resolve Indian state name from reverse-geocoded address components or regional bounds."""
    state = str(address_components.get("state") or "").strip()
    if state:
        return state
    low = display_name.lower()
    for candidate in ("Tamil Nadu", "Kerala", "Karnataka", "Maharashtra", "Uttar Pradesh"):
        if candidate.lower() in low:
            return candidate
    if 8.0 <= latitude <= 13.5 and 76.2 <= longitude <= 80.5:
        return "Tamil Nadu"
    return "All India"


class MoRTHBlackspotAdapter(BaseDataSourceAdapter):
    """Combines MoRTH 2022 state statistics with OSM road tags into a labeled historical estimate."""

    provider_name = "MORTH_DATA_GOV_IN"
    display_name = "MoRTH 2022 + Road Estimate"
    attribution = HISTORICAL_DISCLAIMER
    attribution_url = "https://morth.gov.in/"
    requires_key = False
    rate_limit_policy = "Local CSV baseline + optional OGD DATA_GOV_IN_API_KEY sync"

    def __init__(self) -> None:
        super().__init__(ttl_seconds=86400)

    def estimate_location_risk(
        self,
        db: Session,
        *,
        latitude: float,
        longitude: float,
        address_components: Optional[Dict[str, Any]] = None,
        display_name: str = "",
        road_attributes: Optional[Dict[str, Any]] = None,
    ) -> NormalizedResult:
        ensure_baseline_morth_loaded(db)
        state_name = _infer_state_from_address_or_coords(
            address_components or {}, display_name, latitude, longitude
        )
        morth_res = query_accident_statistics(db, state_ut=state_name)
        records = morth_res.get("records", [])
        if not records:
            morth_res = query_accident_statistics(db, state_ut="All India")
            records = morth_res.get("records", [])

        baseline = records[0] if records else None
        road = road_attributes or {}
        highway_cls = str(road.get("highway_class") or "UNKNOWN").lower()
        lit = str(road.get("lit") or "").lower()
        junction = str(road.get("junction") or "").lower()

        factors: List[str] = []
        score = 0.25

        def _val(obj: Any, field: str, default: Any = None) -> Any:
            return obj.get(field, default) if isinstance(obj, dict) else getattr(obj, field, default)

        if baseline is not None:
            sev = float(_val(baseline, "severity_per_100", 25.0) or 25.0)
            b_year = _val(baseline, "year", 2022)
            b_state = _val(baseline, "state_ut", state_name)
            b_total = int(_val(baseline, "total_accidents", 0) or 0)
            b_killed = int(_val(baseline, "persons_killed", 0) or 0)
            factors.append(
                f"MoRTH {b_year} {b_state}: {b_total:,} crashes, {b_killed:,} fatalities (severity {sev}/100)"
            )
            if sev >= 35.0:
                score += 0.25
            elif sev >= 25.0:
                score += 0.15

        if highway_cls in {"motorway", "trunk", "primary"}:
            score += 0.25
            factors.append(f"High-speed corridor class (OSM highway={highway_cls})")
        elif highway_cls in {"secondary", "tertiary"}:
            score += 0.12
            factors.append(f"Arterial corridor class (OSM highway={highway_cls})")

        if lit == "no":
            score += 0.15
            factors.append("Corridor tagged unlit (OSM lit=no)")
        if junction:
            score += 0.10
            factors.append(f"Junction/conflict geometry (OSM junction={junction})")

        tier = "HIGH" if score >= 0.65 else ("ELEVATED" if score >= 0.45 else "LOW")
        payload = {
            "historical_risk_tier": tier,
            "historical_risk_score": round(min(score, 1.0), 2),
            "state_ut": _val(baseline, "state_ut", state_name) if baseline is not None else state_name,
            "morth_year": _val(baseline, "year", 2022) if baseline is not None else 2022,
            "morth_total_accidents": _val(baseline, "total_accidents") if baseline is not None else None,
            "morth_persons_killed": _val(baseline, "persons_killed") if baseline is not None else None,
            "morth_severity_per_100": _val(baseline, "severity_per_100") if baseline is not None else None,
            "corridor_class": highway_cls,
            "factors": factors,
            "label": "HISTORICAL / ESTIMATED — NOT LIVE CRASH TELEMETRY",
            "method": (
                "Combines MoRTH 2022 state accident severity baseline with OSM Overpass highway class, "
                "lighting (lit), and junction tags as a static historical estimate."
            ),
        }
        return NormalizedResult(
            data=payload,
            source=self.display_name,
            provider_name=self.provider_name,
            fetched_at=utc_now(),
            ttl=self.ttl_seconds,
            status="CACHED",
            from_cache=True,
            attribution=self.attribution,
            attribution_url=self.attribution_url,
            method=payload["method"],
        )
