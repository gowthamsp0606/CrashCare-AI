"""Unified external data orchestrator, status monitor, and data provenance builder."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.config import Settings, get_settings
from backend.app.models import (
    AccidentStatisticRecord,
    Ambulance,
    CCTVJob,
    Evidence,
    ExternalDataSourceState,
    GeocodingCache,
    Hospital,
    MappedFacility,
)
from backend.app.services.accident_dataset_service import (
    ensure_baseline_morth_loaded,
    fetch_from_data_gov_in,
)
from backend.app.services.overpass_service import build_bbox_around_point, fetch_and_cache_osm_hospitals


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def get_external_data_status(db: Session, settings: Optional[Settings] = None) -> Dict[str, Any]:
    """Inspect real health, cache counts, API key requirements, and staleness across external providers."""
    cfg = settings or get_settings()
    ensure_baseline_morth_loaded(db)

    states = {
        row.provider_name: row
        for row in db.scalars(select(ExternalDataSourceState)).all()
    }

    osm_count = db.scalar(select(func.count(MappedFacility.id))) or 0
    osm_stale = db.scalar(select(func.count(MappedFacility.id)).where(MappedFacility.is_stale.is_(True))) or 0
    geo_count = db.scalar(select(func.count(GeocodingCache.id))) or 0
    morth_count = db.scalar(select(func.count(AccidentStatisticRecord.id))) or 0

    def _fmt(name: str, default_url: str, default_attr: str, default_status: str, count: int) -> Dict[str, Any]:
        st = states.get(name)
        return {
            "provider_name": name,
            "endpoint_url": st.endpoint_url if st else default_url,
            "status": st.status if st else default_status,
            "attribution": st.attribution if st else default_attr,
            "last_attempt_at": st.last_attempt_at.isoformat() if st and st.last_attempt_at else None,
            "last_success_at": st.last_success_at.isoformat() if st and st.last_success_at else None,
            "last_error": st.last_error if st else None,
            "cached_records_count": count,
            "extra_metadata": st.extra_metadata if st else {},
        }

    has_gov_key = bool(cfg.data_gov_in_api_key.strip() and cfg.data_gov_in_morth_resource_id.strip())
    return {
        "checked_at": _utc_now().isoformat(),
        "providers": [
            {
                **_fmt(
                    "OPENSTREETMAP_OVERPASS",
                    cfg.overpass_api_url,
                    "OpenStreetMap contributors via Overpass API (ODbL)",
                    "NOT_YET_QUERIED" if osm_count == 0 else "CACHED",
                    osm_count,
                ),
                "stale_records_count": osm_stale,
                "fallback_urls": cfg.overpass_fallback_urls,
            },
            _fmt(
                "OSRM_ROUTING",
                cfg.osrm_base_url,
                "OSRM road-network estimate — live traffic not included.",
                "CONFIGURED" if cfg.osrm_enabled else "DISABLED",
                0,
            ),
            _fmt(
                "NOMINATIM_GEOCODER",
                cfg.nominatim_base_url,
                "© OpenStreetMap contributors via Nominatim (ODbL)",
                "CONFIGURED" if cfg.nominatim_enabled else "DISABLED",
                geo_count,
            ),
            _fmt(
                "MORTH_DATA_GOV_IN",
                cfg.data_gov_in_api_base,
                "Ministry of Road Transport & Highways (MoRTH) / data.gov.in OGD",
                "HISTORICAL_BASELINE_LOADED" if not has_gov_key else "CONFIGURED",
                morth_count,
            ),
        ],
        "configuration_requirements": {
            "overpass_public_access": "Open (no API key required; rate-limited; uses fallback mirrors on 502/429).",
            "osrm_public_demo": "Open (no API key required; demo server excludes live traffic).",
            "nominatim_policy": "Open (max 1 req/s, custom User-Agent required, no client autocomplete).",
            "data_gov_in_ogd_api": (
                "CONFIGURED"
                if has_gov_key
                else "DATA_GOV_IN_API_KEY and DATA_GOV_IN_MORTH_RESOURCE_ID not set — using verified local MoRTH 2022 CSV baseline."
            ),
        },
    }


def refresh_external_data(
    db: Session,
    *,
    latitude: Optional[float] = None,
    longitude: Optional[float] = None,
    delta_deg: Optional[float] = None,
    refresh_overpass: bool = True,
    refresh_data_gov_in: bool = False,
    settings: Optional[Settings] = None,
) -> Dict[str, Any]:
    """Coordinate explicit refresh of real OpenStreetMap facilities and optional data.gov.in feeds."""
    cfg = settings or get_settings()
    lat = latitude if latitude is not None else cfg.default_center_latitude
    lon = longitude if longitude is not None else cfg.default_center_longitude
    delta = delta_deg if delta_deg is not None else cfg.default_hospital_search_delta_deg
    summary: Dict[str, Any] = {"refreshed_at": _utc_now().isoformat(), "region_center": {"latitude": lat, "longitude": lon}}

    if refresh_overpass:
        s, w, n, e, _ = build_bbox_around_point(lat, lon, delta_deg=delta)
        osm_res = fetch_and_cache_osm_hospitals(
            db,
            south=s,
            west=w,
            north=n,
            east=e,
            force_refresh=True,
            settings=cfg,
        )
        summary["overpass"] = {
            "bbox": osm_res["bbox"],
            "facilities_count": len(osm_res["facilities"]),
            "is_stale": osm_res["is_stale"],
            "provider_used": osm_res["provider_used"],
            "warning": osm_res["warning"],
        }

    if refresh_data_gov_in:
        summary["data_gov_in"] = fetch_from_data_gov_in(db, settings=cfg)

    return summary


def build_data_provenance_report(db: Session, settings: Optional[Settings] = None) -> Dict[str, Any]:
    """Return transparent provenance classifying every dataset and subsystem in CrashCare AI."""
    cfg = settings or get_settings()
    ensure_baseline_morth_loaded(db)

    total_evidences = db.scalar(select(func.count(Evidence.id))) or 0
    sim_evidences = db.scalar(select(func.count(Evidence.id)).where(Evidence.is_simulation.is_(True))) or 0
    real_evidences = total_evidences - sim_evidences

    total_amb = db.scalar(select(func.count(Ambulance.id))) or 0
    sim_amb = db.scalar(select(func.count(Ambulance.id)).where(Ambulance.is_simulation.is_(True))) or 0

    total_hosp = db.scalar(select(func.count(Hospital.id))) or 0
    sim_hosp = db.scalar(select(func.count(Hospital.id)).where(Hospital.is_simulation.is_(True))) or 0
    osm_mapped = db.scalar(select(func.count(MappedFacility.id))) or 0
    morth_rows = db.scalar(select(func.count(AccidentStatisticRecord.id))) or 0
    cctv_jobs = db.scalar(select(func.count(CCTVJob.id))) or 0

    items: List[Dict[str, Any]] = [
        {
            "domain": "Mapped Hospitals & Healthcare Facilities",
            "provenance_type": "LIVE_EXTERNAL_DATA",
            "source_label": "Mapped hospital — OpenStreetMap (Overpass API)",
            "record_count": osm_mapped,
            "is_live_telemetry": False,
            "notes": "Real geographic names, coordinates & OSM tags; clinical ICU/bed/trauma readiness remains UNKNOWN unless institutionally verified.",
        },
        {
            "domain": "Road Routing & Travel Duration",
            "provenance_type": "DERIVED_EXTERNAL_ROUTING",
            "source_label": "Route estimate — OSRM",
            "record_count": None,
            "is_live_telemetry": False,
            "notes": "OSRM road-network estimate — live traffic not included. Falls back with explicit warning when offline.",
        },
        {
            "domain": "Reverse Geocoding",
            "provenance_type": "LIVE_EXTERNAL_DATA",
            "source_label": "Address lookup — Nominatim (OpenStreetMap)",
            "record_count": db.scalar(select(func.count(GeocodingCache.id))) or 0,
            "is_live_telemetry": False,
            "notes": "Rate-limited <= 1 req/s, DB-cached, no patient PII sent externally.",
        },
        {
            "domain": "Indian Road Accident Historical Context",
            "provenance_type": "HISTORICAL_DATASET",
            "source_label": "Historical statistics — MoRTH",
            "record_count": morth_rows,
            "is_live_telemetry": False,
            "notes": "Official MoRTH Transport Research Wing statistics (not real-time incident alerts).",
        },
        {
            "domain": "CCTV Video Candidate Analysis",
            "provenance_type": "LOCAL_AI_INFERENCE",
            "source_label": "Experimental YOLOv8n + OpenCV analysis",
            "record_count": cctv_jobs,
            "is_live_telemetry": False,
            "notes": "Candidates remain UNVERIFIED pending multi-source corroboration and reviewer approval.",
        },
        {
            "domain": "Multi-Source Evidence Queue",
            "provenance_type": "MIXED_DATABASE_RECORDS",
            "source_label": f"{real_evidences} real/uploaded · {sim_evidences} SIMULATION",
            "record_count": total_evidences,
            "is_live_telemetry": False,
            "notes": "Preserves CONFIRMED, WITNESS_REPORTED, SENSOR_REPORTED, AI_INFERRED, UNKNOWN, CONFLICTING separately.",
        },
        {
            "domain": "Ambulance Fleet & Availability",
            "provenance_type": "SIMULATION" if sim_amb == total_amb and total_amb > 0 else "MIXED_REGISTRY",
            "source_label": "Simulation — not a live ambulance feed.",
            "record_count": total_amb,
            "is_live_telemetry": False,
            "notes": f"{sim_amb}/{total_amb} ambulance record(s) are simulation/local registry entries without live AVL feed integration.",
        },
        {
            "domain": "Hospital Capability & Readiness Registry",
            "provenance_type": "SIMULATION_AND_UNVERIFIED_OSM",
            "source_label": "Hospital capability — unverified unless explicitly attested",
            "record_count": total_hosp,
            "is_live_telemetry": False,
            "notes": f"{sim_hosp}/{total_hosp} registry hospitals are labeled SIMULATION; real OSM imports default to UNKNOWN readiness.",
        },
    ]

    return {
        "generated_at": _utc_now().isoformat(),
        "external_status": get_external_data_status(db, settings=cfg),
        "datasets": items,
    }
