"""Real-geography incident location validation, OSM hospital discovery, OSRM routing, and capability comparison."""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ai.hospital_requirement import HospitalRequirementEngine
from backend.app.config import Settings, get_settings
from backend.app.models import (
    AuditLog,
    Evidence,
    GeocodingCache,
    Hospital,
    Incident,
    MappedFacility,
)
from backend.app.services.geocoding_service import reverse_geocode_coordinates
from backend.app.services.intelligence_service import get_or_build_incident_bundle
from backend.app.services.osrm_service import OSRM_ATTRIBUTION, compute_osrm_route_strict
from backend.app.services.overpass_service import (
    build_bbox_around_point,
    fetch_and_cache_osm_hospitals,
)
from backend.app.services.routing_service import haversine_km


def _is_valid_lat_lon(lat: Any, lon: Any) -> bool:
    try:
        flat = float(lat)
        flon = float(lon)
    except (TypeError, ValueError):
        return False
    if math.isnan(flat) or math.isnan(flon):
        return False
    return -90.0 <= flat <= 90.0 and -180.0 <= flon <= 180.0 and not (flat == 0.0 and flon == 0.0)


def validate_and_describe_incident_location(
    db: Session,
    incident: Incident,
    *,
    reverse_geocode: bool = False,
    settings: Optional[Settings] = None,
) -> Dict[str, Any]:
    """Validate real incident coordinates and summarize location source, accuracy, and optional Nominatim address."""
    cfg = settings or get_settings()
    valid = _is_valid_lat_lon(incident.latitude, incident.longitude)
    if not valid:
        return {
            "valid": False,
            "status": "INVALID_OR_MISSING_COORDINATES",
            "latitude": None,
            "longitude": None,
            "location_source": "MISSING",
            "coordinate_accuracy_meters": None,
            "address": None,
            "address_attribution": None,
            "last_updated_at": incident.updated_at.isoformat() if incident.updated_at else None,
            "warning": (
                "Incident has missing or invalid coordinates; CrashCare AI does not invent coordinates."
            ),
        }

    evidences = list(
        db.scalars(
            select(Evidence).where(Evidence.incident_id == incident.id)
        ).all()
    )
    gps_evidences = [e for e in evidences if _is_valid_lat_lon(e.latitude, e.longitude)]
    source_types = sorted({e.source_type for e in gps_evidences})
    if source_types:
        loc_source = f"EVIDENCE_GPS ({', '.join(source_types)})"
    else:
        loc_source = "INCIDENT_RECORD"

    accuracies = [float(e.location_accuracy) for e in gps_evidences if e.location_accuracy is not None]
    best_accuracy = min(accuracies) if accuracies else None

    address_text: Optional[str] = None
    address_attr: Optional[str] = None

    if reverse_geocode:
        geo_res = reverse_geocode_coordinates(
            db,
            latitude=float(incident.latitude),
            longitude=float(incident.longitude),
            settings=cfg,
        )
        if geo_res.get("status") in {"OK", "STALE_CACHE"}:
            address_text = geo_res.get("display_name")
            address_attr = geo_res.get("attribution")
    else:
        rlat = round(float(incident.latitude), 5)
        rlon = round(float(incident.longitude), 5)
        cached_geo = db.scalar(
            select(GeocodingCache).where(GeocodingCache.query_key == f"REV:{rlat}:{rlon}")
        )
        if cached_geo is not None:
            address_text = cached_geo.display_name
            address_attr = cached_geo.source_attribution
        else:
            desc = next((e.location_description for e in evidences if e.location_description), None)
            if desc:
                address_text = desc
                address_attr = "Witness-reported location description (unverified)"

    return {
        "valid": True,
        "status": "VALID",
        "latitude": float(incident.latitude),
        "longitude": float(incident.longitude),
        "location_source": loc_source,
        "coordinate_accuracy_meters": best_accuracy,
        "address": address_text,
        "address_attribution": address_attr,
        "last_updated_at": incident.updated_at.isoformat() if incident.updated_at else None,
        "warning": None,
    }


def coordinate_incident_real_geography(
    db: Session,
    *,
    incident_id: int,
    delta_deg: Optional[float] = None,
    limit: Optional[int] = None,
    refresh_osm: bool = False,
    reverse_geocode_incident: bool = False,
    include_osrm_routes: bool = True,
    settings: Optional[Settings] = None,
) -> Dict[str, Any]:
    """Execute the Module 9 incident -> real nearby OSM hospitals -> OSRM routes -> capability ranking flow."""
    cfg = settings or get_settings()
    incident = db.get(Incident, incident_id)
    if incident is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Incident {incident_id} not found.",
        )

    loc_ctx = validate_and_describe_incident_location(
        db,
        incident,
        reverse_geocode=reverse_geocode_incident,
        settings=cfg,
    )
    if not loc_ctx["valid"]:
        return {
            "incident_id": incident.id,
            "status": "LOCATION_UNAVAILABLE",
            "location_context": loc_ctx,
            "bbox": None,
            "osm_from_cache": False,
            "osm_is_stale": False,
            "osm_warning": loc_ctx["warning"],
            "requirement": None,
            "candidates": [],
            "excluded_count": 0,
            "eligible_verified_count": 0,
            "osm_mapped_count": 0,
        }

    inc_lat = float(loc_ctx["latitude"])
    inc_lon = float(loc_ctx["longitude"])
    eff_delta = delta_deg if delta_deg is not None else cfg.default_hospital_search_delta_deg
    eff_limit = limit if limit is not None else cfg.default_hospital_result_limit

    _inc, intel, _rec, _handover, assessments, _evs = get_or_build_incident_bundle(db, incident.id)
    requirement = HospitalRequirementEngine().derive_requirement(
        incident_id=incident.id,
        urgency_flag=intel.urgency_flag,
        injury_concerns=intel.injury_concerns,
        missing_information=intel.missing_information,
        clinical_review_status=intel.clinical_review_status,
        patient_assessments=assessments,
    )

    s, w, n, e, bbox_key = build_bbox_around_point(inc_lat, inc_lon, delta_deg=eff_delta)
    osm_res = fetch_and_cache_osm_hospitals(
        db,
        south=s,
        west=w,
        north=n,
        east=e,
        force_refresh=refresh_osm,
        settings=cfg,
    )
    nearby_osm: List[MappedFacility] = sorted(
        osm_res["facilities"],
        key=lambda f: haversine_km(inc_lat, inc_lon, f.latitude, f.longitude),
    )[:eff_limit]

    # Load registry hospitals (verified/operational or linked) within wider local context
    registry_hospitals = list(db.scalars(select(Hospital).order_by(Hospital.id.asc())).all())
    linked_osm_ids = {f.linked_hospital_id for f in nearby_osm if f.linked_hospital_id is not None}
    osm_by_hosp_id = {f.linked_hospital_id: f for f in nearby_osm if f.linked_hospital_id is not None}

    unified_rows: List[Dict[str, Any]] = []
    seen_hosp_ids: set[int] = set()

    # 1. Evaluate verified/registered hospitals using exact Stage-A parity with HospitalMatchingEngine
    from backend.app.models import HospitalPreAlert
    from backend.app.services.hospital_coordination_service import _build_hospital_matcher

    rejected_hospital_ids = {
        int(x)
        for x in db.scalars(
            select(HospitalPreAlert.hospital_id).where(
                HospitalPreAlert.incident_id == incident.id,
                HospitalPreAlert.status == "REJECTED",
            )
        ).all()
    }
    matcher = _build_hospital_matcher(cfg)
    local_registry = []
    for hosp in registry_hospitals:
        if not _is_valid_lat_lon(hosp.latitude, hosp.longitude):
            continue
        dist_approx = haversine_km(inc_lat, inc_lon, hosp.latitude, hosp.longitude)
        if dist_approx > max(40.0, eff_delta * 111.0 * 2.5) and hosp.id not in linked_osm_ids:
            continue
        seen_hosp_ids.add(hosp.id)
        local_registry.append(hosp)

    stage_summary = matcher.match(
        origin_lat=inc_lat,
        origin_lon=inc_lon,
        requirement=requirement,
        hospitals=local_registry,
        rejected_hospital_ids=rejected_hospital_ids,
    )
    eval_by_hosp_id = {
        ev.hospital_id: ev
        for ev in (
            ([stage_summary.recommended_hospital] if stage_summary.recommended_hospital else [])
            + stage_summary.alternative_hospitals
            + stage_summary.excluded_hospitals
        )
    }

    for hosp in local_registry:
        linked_fac = osm_by_hosp_id.get(hosp.id)
        ev = eval_by_hosp_id.get(hosp.id)
        avail_obj = hosp.availability

        verified_specs = (
            [
                k
                for k, v in ev.specialty_verification.items()
                if str(v).upper() == "VERIFIED_AVAILABLE"
            ]
            if ev
            else []
        )
        # Also include extra verified specialties beyond requirement list
        for sp in hosp.specialties:
            if (
                str(sp.verification_status).upper() == "VERIFIED_AVAILABLE"
                and str(sp.availability_status).upper() == "VERIFIED_AVAILABLE"
                and sp.specialty_code not in verified_specs
            ):
                verified_specs.append(sp.specialty_code)

        unknown_specs = [
            req
            for req in requirement.mandatory_specialties + requirement.preferred_specialties
            if req not in verified_specs
        ]
        readiness_state = ev.freshness_state if ev else str(hosp.readiness_status or "UNKNOWN").upper()
        exclusions = list(ev.exclusion_reasons) if ev else []
        eligible = bool(ev.eligible) if ev else False

        route_info = (
            compute_osrm_route_strict(
                inc_lat, inc_lon, hosp.latitude, hosp.longitude,
                db=db, settings=cfg, allow_fallback_estimate=False,
            )
            if include_osrm_routes
            else {"route_calculation_status": "SKIPPED", "distance_km": None, "estimated_travel_time_min": None, "geometry": None, "source": "NONE", "attribution": OSRM_ATTRIBUTION, "is_live_traffic": False, "error": None}
        )

        unified_rows.append(
            {
                "entity_key": f"HOSP-{hosp.id}",
                "hospital_id": hosp.id,
                "mapped_facility_id": linked_fac.id if linked_fac else None,
                "osm_source_id": linked_fac.source_id if linked_fac else None,
                "name": hosp.name,
                "hospital_type": hosp.hospital_type,
                "latitude": hosp.latitude,
                "longitude": hosp.longitude,
                "is_simulation": hosp.is_simulation,
                "data_source": hosp.data_source,
                "mapped_attributes": linked_fac.mapped_attributes if linked_fac else (hosp.capabilities if isinstance(hosp.capabilities, dict) else {}),
                "verified_specialties": verified_specs,
                "unknown_specialties": unknown_specs,
                "readiness_status": readiness_state,
                "eligible": eligible,
                "osrm_distance_km": route_info["distance_km"],
                "osrm_estimated_travel_time_min": route_info["estimated_travel_time_min"],
                "osrm_route_geometry": route_info["geometry"],
                "route_calculation_status": route_info["route_calculation_status"],
                "route_attribution": route_info["attribution"],
                "is_live_traffic": False,
                "last_updated_at": (
                    avail_obj.last_updated_at.isoformat()
                    if avail_obj and avail_obj.last_updated_at
                    else (hosp.last_verified_at.isoformat() if hosp.last_verified_at else None)
                ),
                "is_stale": bool(linked_fac.is_stale) if linked_fac else (readiness_state == "STALE_INFORMATION"),
                "ranking_reason": (
                    f"Verified eligible trauma/capability match ({', '.join(verified_specs)})"
                    if eligible
                    else "Excluded by mandatory clinical capability or readiness check"
                ),
                "exclusion_reasons": exclusions,
            }
        )

    # 2. Evaluate remaining real unlinked OSM facilities transparently (NEVER inventing capabilities!)
    for fac in nearby_osm:
        if fac.linked_hospital_id in seen_hosp_ids:
            continue
        route_info = (
            compute_osrm_route_strict(
                inc_lat, inc_lon, fac.latitude, fac.longitude,
                db=db, settings=cfg, allow_fallback_estimate=False,
            )
            if include_osrm_routes
            else {"route_calculation_status": "SKIPPED", "distance_km": None, "estimated_travel_time_min": None, "geometry": None, "source": "NONE", "attribution": OSRM_ATTRIBUTION, "is_live_traffic": False, "error": None}
        )
        exclusions = [
            "OpenStreetMap mapped facility has UNVERIFIED clinical specialties & ICU readiness (cannot be assumed trauma-capable)."
        ]
        unified_rows.append(
            {
                "entity_key": f"OSM-{fac.id}",
                "hospital_id": fac.linked_hospital_id,
                "mapped_facility_id": fac.id,
                "osm_source_id": fac.source_id,
                "name": fac.name,
                "hospital_type": f"OSM_{fac.facility_type.upper()}",
                "latitude": fac.latitude,
                "longitude": fac.longitude,
                "is_simulation": False,
                "data_source": fac.source,
                "mapped_attributes": fac.mapped_attributes,
                "verified_specialties": [],
                "unknown_specialties": list(dict.fromkeys(requirement.mandatory_specialties + requirement.preferred_specialties)),
                "readiness_status": "STALE" if fac.is_stale else "UNKNOWN",
                "eligible": False,
                "osrm_distance_km": route_info["distance_km"],
                "osrm_estimated_travel_time_min": route_info["estimated_travel_time_min"],
                "osrm_route_geometry": route_info["geometry"],
                "route_calculation_status": route_info["route_calculation_status"],
                "route_attribution": route_info["attribution"],
                "is_live_traffic": False,
                "last_updated_at": fac.last_fetched_at.isoformat() if fac.last_fetched_at else None,
                "is_stale": fac.is_stale,
                "ranking_reason": (
                    "Real OpenStreetMap mapped hospital sorted by OSRM road travel; clinical capabilities UNKNOWN."
                ),
                "exclusion_reasons": exclusions,
            }
        )

    # Capability-first sort: verified eligible hospitals ALWAYS rank above excluded / unknown OSM facilities!
    unified_rows.sort(
        key=lambda row: (
            0 if row["eligible"] else (1 if row["verified_specialties"] else 2),
            row["osrm_estimated_travel_time_min"] if row["osrm_estimated_travel_time_min"] is not None else 9999.0,
            haversine_km(inc_lat, inc_lon, row["latitude"], row["longitude"]),
        )
    )

    eligible_count = sum(1 for r in unified_rows if r["eligible"])
    db.add(
        AuditLog(
            entity_type="hospital_coordination",
            entity_id=incident.id,
            action="REAL_GEOGRAPHY_EVALUATED",
            details={
                "bbox": bbox_key,
                "osm_count": len(nearby_osm),
                "verified_eligible_count": eligible_count,
                "osm_is_stale": osm_res["is_stale"],
            },
        )
    )
    db.commit()

    return {
        "incident_id": incident.id,
        "status": "NO_VERIFIED_ELIGIBLE_HOSPITAL" if eligible_count == 0 else "CANDIDATES_EVALUATED",
        "location_context": loc_ctx,
        "bbox": bbox_key,
        "osm_from_cache": osm_res["from_cache"],
        "osm_is_stale": osm_res["is_stale"],
        "osm_warning": osm_res["warning"],
        "requirement": requirement.to_dict(),
        "candidates": unified_rows,
        "excluded_count": len(unified_rows) - eligible_count,
        "eligible_verified_count": eligible_count,
        "osm_mapped_count": len(nearby_osm),
    }
