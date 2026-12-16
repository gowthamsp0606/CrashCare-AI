"""Overpass API service for bounded healthcare facility discovery, caching, and registry linking."""

from __future__ import annotations

import logging
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

import httpx
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.config import Settings, get_settings
from backend.app.models import (
    AuditLog,
    ExternalDataSourceState,
    Hospital,
    HospitalAvailability,
    MappedFacility,
)
from backend.app.services.osm_service import ParsedOSMFacility, parse_overpass_elements

logger = logging.getLogger(__name__)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _to_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def normalize_bbox(
    south: float,
    west: float,
    north: float,
    east: float,
) -> Tuple[float, float, float, float, str]:
    """Validate geographic coordinates and bound query size so we never query the entire planet."""
    for val in (south, north):
        if not -90.0 <= val <= 90.0:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Latitude bbox bounds must lie within [-90, 90].",
            )
    for val in (west, east):
        if not -180.0 <= val <= 180.0:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Longitude bbox bounds must lie within [-180, 180].",
            )
    if south >= north or west >= east:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Invalid bounding box: south must be < north and west must be < east.",
        )
    if (north - south) > 1.0 or (east - west) > 1.0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Bounding box too large (max span 1.0 degree lat/lon per Overpass query).",
        )
    s, w, n, e = round(south, 4), round(west, 4), round(north, 4), round(east, 4)
    return s, w, n, e, f"{s},{w},{n},{e}"


def build_bbox_around_point(
    lat: float,
    lon: float,
    delta_deg: float = 0.04,
) -> Tuple[float, float, float, float, str]:
    """Build a bounded Overpass bounding box around center coordinates."""
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0) or (lat == 0.0 and lon == 0.0):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Valid center latitude/longitude required.",
        )
    clamped_delta = max(0.005, min(0.25, delta_deg))
    return normalize_bbox(
        max(-89.9, lat - clamped_delta),
        max(-179.9, lon - clamped_delta),
        min(89.9, lat + clamped_delta),
        min(179.9, lon + clamped_delta),
    )


def _upsert_source_state(
    db: Session,
    *,
    provider_name: str,
    endpoint_url: str,
    status_str: str,
    attribution: str,
    last_error: Optional[str],
    cached_count: int,
    extra: Optional[Dict[str, Any]] = None,
    succeeded: bool,
) -> None:
    now = _utc_now()
    row = db.scalar(
        select(ExternalDataSourceState).where(
            ExternalDataSourceState.provider_name == provider_name
        )
    )
    if row is None:
        row = ExternalDataSourceState(
            provider_name=provider_name,
            endpoint_url=endpoint_url,
            status=status_str,
            attribution=attribution,
            last_attempt_at=now,
            last_success_at=now if succeeded else None,
            last_error=last_error,
            cached_records_count=cached_count,
            extra_metadata=extra or {},
        )
        db.add(row)
    else:
        row.endpoint_url = endpoint_url
        row.status = status_str
        row.attribution = attribution
        row.last_attempt_at = now
        if succeeded:
            row.last_success_at = now
            row.last_error = None
        else:
            row.last_error = last_error
        row.cached_records_count = cached_count
        if extra is not None:
            row.extra_metadata = extra
    db.commit()


def _query_overpass_endpoints(
    overpass_ql: str,
    settings: Settings,
) -> Tuple[List[Dict[str, Any]], str]:
    """Query configured primary Overpass URL + fallback mirrors with bounded exponential backoff."""
    endpoints: List[str] = [settings.overpass_api_url]
    for fb in settings.overpass_fallback_urls:
        if fb and fb not in endpoints:
            endpoints.append(fb)

    last_err = "No Overpass endpoints configured."
    for endpoint in endpoints:
        for attempt in range(max(1, settings.external_max_retries)):
            try:
                resp = httpx.post(
                    endpoint,
                    data={"data": overpass_ql},
                    headers={"User-Agent": settings.nominatim_user_agent},
                    timeout=settings.overpass_timeout_seconds,
                )
                resp.raise_for_status()
                ctype = (resp.headers.get("content-type") or "").lower()
                if "html" in ctype or resp.text.lstrip().startswith("<"):
                    raise ValueError(f"Non-JSON response received from {endpoint}")
                data = resp.json()
                elements = data.get("elements")
                if not isinstance(elements, list):
                    raise ValueError(f"Unexpected Overpass payload structure from {endpoint}")
                return elements, endpoint
            except Exception as exc:
                last_err = f"{endpoint} -> {exc.__class__.__name__}: {exc}"
                logger.warning("Overpass attempt %d failed on %s: %s", attempt + 1, endpoint, exc)
                if attempt + 1 < max(1, settings.external_max_retries):
                    time.sleep(min(2.0, settings.external_backoff_seconds * (2 ** attempt)))

    raise RuntimeError(last_err)


def fetch_and_cache_osm_hospitals(
    db: Session,
    *,
    south: float,
    west: float,
    north: float,
    east: float,
    force_refresh: bool = False,
    settings: Optional[Settings] = None,
) -> Dict[str, Any]:
    """Fetch hospitals/clinics from Overpass or return valid cached DB entries (marking stale on error)."""
    cfg = settings or get_settings()
    s, w, n, e, bbox_key = normalize_bbox(south, west, north, east)
    now = _utc_now()

    cached_rows = list(
        db.scalars(
            select(MappedFacility)
            .where(MappedFacility.bbox_key == bbox_key)
            .order_by(MappedFacility.name.asc())
        ).all()
    )
    if not cached_rows:
        # Spatial containment lookup: reuse cached OSM facilities within the requested bbox even if an incident center shifted slightly
        cached_rows = list(
            db.scalars(
                select(MappedFacility)
                .where(
                    MappedFacility.latitude >= s,
                    MappedFacility.latitude <= n,
                    MappedFacility.longitude >= w,
                    MappedFacility.longitude <= e,
                )
                .order_by(MappedFacility.name.asc())
            ).all()
        )

    if cached_rows and not force_refresh:
        newest = max(_to_utc(r.last_fetched_at) or now for r in cached_rows)
        age = (now - newest).total_seconds()
        if age <= cfg.overpass_cache_ttl_seconds:
            return {
                "facilities": cached_rows,
                "bbox": bbox_key,
                "from_cache": True,
                "is_stale": any(r.is_stale for r in cached_rows),
                "provider_used": cfg.overpass_api_url,
                "last_fetched_at": newest,
                "warning": None,
            }

    overpass_ql = (
        f"[out:json][timeout:{int(max(5, cfg.overpass_timeout_seconds))}];"
        f"("
        f'node["amenity"="hospital"]({s},{w},{n},{e});'
        f'way["amenity"="hospital"]({s},{w},{n},{e});'
        f'relation["amenity"="hospital"]({s},{w},{n},{e});'
        f'node["healthcare"="hospital"]({s},{w},{n},{e});'
        f'way["healthcare"="hospital"]({s},{w},{n},{e});'
        f");out center 100;"
    )

    try:
        elements, provider_used = _query_overpass_endpoints(overpass_ql, cfg)
        parsed: List[ParsedOSMFacility] = parse_overpass_elements(elements)

        persisted: List[MappedFacility] = []
        for item in parsed:
            existing = db.scalar(
                select(MappedFacility).where(
                    MappedFacility.source == item.source,
                    MappedFacility.source_id == item.source_id,
                )
            )
            if existing is None:
                existing = MappedFacility(
                    source=item.source,
                    source_id=item.source_id,
                    name=item.name,
                    facility_type=item.facility_type,
                    latitude=item.latitude,
                    longitude=item.longitude,
                    address=item.address,
                    bbox_key=bbox_key,
                    verification_status="UNVERIFIED_EXTERNAL",
                    mapped_attributes=item.mapped_attributes,
                    unknown_attributes=item.unknown_attributes,
                    source_attribution=item.source_attribution,
                    last_fetched_at=now,
                    is_stale=False,
                )
                db.add(existing)
            else:
                existing.name = item.name
                existing.facility_type = item.facility_type
                existing.latitude = item.latitude
                existing.longitude = item.longitude
                existing.address = item.address
                existing.bbox_key = bbox_key
                existing.mapped_attributes = item.mapped_attributes
                existing.unknown_attributes = item.unknown_attributes
                existing.last_fetched_at = now
                existing.is_stale = False
            db.flush()
            persisted.append(existing)

        db.add(
            AuditLog(
                entity_type="mapped_facility",
                entity_id=None,
                action="OVERPASS_HOSPITALS_SYNCED",
                details={"bbox": bbox_key, "count": len(persisted), "provider": provider_used},
            )
        )
        db.commit()

        _upsert_source_state(
            db,
            provider_name="OPENSTREETMAP_OVERPASS",
            endpoint_url=provider_used,
            status_str="HEALTHY",
            attribution="OpenStreetMap contributors via Overpass API (ODbL)",
            last_error=None,
            cached_count=len(persisted),
            extra={"last_bbox": bbox_key, "primary_url": cfg.overpass_api_url},
            succeeded=True,
        )
        return {
            "facilities": persisted,
            "bbox": bbox_key,
            "from_cache": False,
            "is_stale": False,
            "provider_used": provider_used,
            "last_fetched_at": now,
            "warning": None,
        }

    except Exception as exc:
        err_msg = str(exc)
        # Retain cached rows intact with their original last_fetched_at, explicitly flagged stale!
        for row in cached_rows:
            row.is_stale = True
            if row.verification_status == "UNVERIFIED_EXTERNAL":
                row.verification_status = "STALE"
        if cached_rows:
            db.commit()

        _upsert_source_state(
            db,
            provider_name="OPENSTREETMAP_OVERPASS",
            endpoint_url=cfg.overpass_api_url,
            status_str="STALE_CACHE" if cached_rows else "UNAVAILABLE",
            attribution="OpenStreetMap contributors via Overpass API (ODbL)",
            last_error=err_msg,
            cached_count=len(cached_rows),
            extra={"last_bbox": bbox_key},
            succeeded=False,
        )
        oldest_cached = min((_to_utc(r.last_fetched_at) for r in cached_rows), default=None) if cached_rows else None
        return {
            "facilities": cached_rows,
            "bbox": bbox_key,
            "from_cache": bool(cached_rows),
            "is_stale": True,
            "provider_used": None,
            "last_fetched_at": oldest_cached,
            "warning": (
                f"Overpass unavailable ({err_msg}). Retaining {len(cached_rows)} stale cached facility record(s) with original fetch timestamp."
                if cached_rows
                else f"Overpass unavailable ({err_msg}) and no cached OSM facilities exist for bbox {bbox_key}."
            ),
        }


def sync_mapped_facility_to_hospital_registry(
    db: Session,
    mapped_facility_id: int,
    actor: str = "external_osm_importer",
) -> Hospital:
    """Import an OSM mapped facility into the Hospital matching registry strictly as UNVERIFIED / UNKNOWN readiness."""
    fac = db.get(MappedFacility, mapped_facility_id)
    if fac is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Mapped facility {mapped_facility_id} not found.",
        )

    if fac.linked_hospital_id is not None:
        existing_hosp = db.get(Hospital, fac.linked_hospital_id)
        if existing_hosp is not None:
            return existing_hosp

    hosp_uuid = f"OSM-{fac.source_id.replace('/', '-')}"
    existing_by_uuid = db.scalar(select(Hospital).where(Hospital.hospital_id == hosp_uuid))
    if existing_by_uuid is not None:
        fac.linked_hospital_id = existing_by_uuid.id
        fac.verification_status = "LINKED_TO_REGISTRY"
        db.commit()
        return existing_by_uuid

    now = _utc_now()
    hosp = Hospital(
        hospital_id=hosp_uuid,
        name=fac.name,
        address=fac.address or "OSM mapped address unverified",
        latitude=fac.latitude,
        longitude=fac.longitude,
        hospital_type="OSM_MAPPED_UNVERIFIED",
        ed_status="UNKNOWN",
        operating_status="OPERATIONAL",
        contact_details={"phone": fac.mapped_attributes.get("phone")} if fac.mapped_attributes.get("phone") else None,
        operating_hours=str(fac.mapped_attributes.get("opening_hours") or "UNKNOWN"),
        last_verified_at=None,
        data_source="OPENSTREETMAP_OVERPASS",
        is_simulation=False,
        capabilities=fac.mapped_attributes,
        readiness_status="UNKNOWN",
    )
    db.add(hosp)
    db.flush()

    db.add(
        HospitalAvailability(
            hospital_id=hosp.id,
            ed_readiness="UNKNOWN",
            icu_availability="UNKNOWN",
            neuro_icu_availability="UNKNOWN",
            cardiac_icu_availability="UNKNOWN",
            operating_theatre_readiness="UNKNOWN",
            specialist_availability="UNKNOWN",
            blood_bank_readiness="UNKNOWN",
            incoming_acceptance_status="UNKNOWN",
            icu_beds_available=None,
            last_updated_at=fac.last_fetched_at or now,
            source="OPENSTREETMAP_OVERPASS (unverified availability)",
            verification_state="UNKNOWN",
        )
    )
    fac.linked_hospital_id = hosp.id
    fac.verification_status = "LINKED_TO_REGISTRY"
    db.add(
        AuditLog(
            entity_type="hospital",
            entity_id=hosp.id,
            action="IMPORTED_FROM_OSM_UNVERIFIED",
            details={"mapped_facility_id": fac.id, "osm_source_id": fac.source_id, "actor": actor},
        )
    )
    db.commit()
    db.refresh(hosp)
    return hosp
