"""Service layer for hospital registration, capability registry, and availability snapshots."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.config import Settings, get_settings
from backend.app.models import (
    AuditLog,
    Hospital,
    HospitalAuditHistory,
    HospitalAvailability,
    HospitalCapability,
    HospitalFacility,
    HospitalReadinessSnapshot,
    HospitalSpecialty,
)
from backend.app.schemas.hospital import (
    HospitalAvailabilityInput,
    HospitalCapabilitiesUpdateRequest,
    HospitalCreateRequest,
    HospitalUpdateRequest,
)


def _utc_now() -> datetime:
    """Return current timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


def _ensure_utc(dt: Optional[datetime]) -> Optional[datetime]:
    """Normalize optional datetime to UTC."""
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def get_hospital_or_404(db: Session, hospital_id: int) -> Hospital:
    """Fetch a Hospital by primary key or raise 404."""
    hosp = db.get(Hospital, hospital_id)
    if hosp is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Hospital {hospital_id} not found.",
        )
    return hosp


def register_hospital(
    db: Session,
    payload: HospitalCreateRequest,
    actor: str = "system_operator",
) -> Hospital:
    """Register a hospital with explicit specialty, facility, and availability records."""
    existing = db.scalar(select(Hospital).where(Hospital.name == payload.name.strip()))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Hospital '{payload.name}' is already registered.",
        )

    now = _utc_now()
    cap_summary = [s.specialty_code.value for s in payload.specialties]
    hosp = Hospital(
        name=payload.name.strip(),
        address=payload.address.strip(),
        latitude=payload.latitude,
        longitude=payload.longitude,
        hospital_type=payload.hospital_type.strip().upper(),
        ed_status=payload.ed_status,
        operating_status=payload.operating_status,
        contact_details=payload.contact_details,
        operating_hours=payload.operating_hours,
        last_verified_at=now if (payload.specialties or payload.facilities) else None,
        data_source=payload.data_source,
        is_simulation=payload.is_simulation,
        capabilities=cap_summary,
        readiness_status=payload.ed_status if payload.ed_status != "UNKNOWN" else "UNKNOWN",
    )
    db.add(hosp)
    db.flush()

    for spec in payload.specialties:
        spec_ts = _ensure_utc(spec.last_verified_at) or now
        db.add(
            HospitalSpecialty(
                hospital_id=hosp.id,
                specialty_code=spec.specialty_code.value,
                verification_status=spec.verification_status.value,
                availability_status=spec.availability_status.value,
                specialist_available=spec.specialist_available.value,
                last_verified_at=spec_ts,
                data_source=spec.data_source,
                notes=spec.notes,
            )
        )
        db.add(
            HospitalCapability(
                hospital_id=hosp.id,
                capability_kind="SPECIALTY",
                capability_code=spec.specialty_code.value,
                verification_status=spec.verification_status.value,
                availability_status=spec.availability_status.value,
                last_verified_at=spec_ts,
                data_source=spec.data_source,
                notes=spec.notes,
            )
        )

    for fac in payload.facilities:
        fac_ts = _ensure_utc(fac.last_verified_at) or now
        db.add(
            HospitalFacility(
                hospital_id=hosp.id,
                facility_code=fac.facility_code.strip().lower(),
                facility_name=fac.facility_name.strip(),
                verification_status=fac.verification_status.value,
                availability_status=fac.availability_status.value,
                last_verified_at=fac_ts,
                data_source=fac.data_source,
                notes=fac.notes,
            )
        )
        db.add(
            HospitalCapability(
                hospital_id=hosp.id,
                capability_kind="FACILITY",
                capability_code=fac.facility_code.strip().lower(),
                verification_status=fac.verification_status.value,
                availability_status=fac.availability_status.value,
                last_verified_at=fac_ts,
                data_source=fac.data_source,
                notes=fac.notes,
            )
        )

    if payload.availability is not None:
        _apply_availability(db, hosp, payload.availability, actor=actor)
    else:
        # Never invent availability or bed counts when omitted
        db.add(
            HospitalAvailability(
                hospital_id=hosp.id,
                last_updated_at=now,
                source="NOT_SUPPLIED",
                verification_state="UNKNOWN",
            )
        )

    db.add(
        HospitalAuditHistory(
            hospital_id=hosp.id,
            action="HOSPITAL_REGISTERED",
            previous_status=None,
            new_status=hosp.operating_status,
            actor=actor,
            notes=f"Registered {hosp.name} (simulation={hosp.is_simulation})",
        )
    )
    db.add(
        AuditLog(
            entity_type="hospital",
            entity_id=hosp.id,
            action="HOSPITAL_REGISTERED",
            details={
                "name": hosp.name,
                "specialties_count": len(payload.specialties),
                "facilities_count": len(payload.facilities),
                "is_simulation": hosp.is_simulation,
            },
        )
    )
    db.commit()
    db.refresh(hosp)
    return hosp


def _apply_availability(
    db: Session,
    hosp: Hospital,
    payload: HospitalAvailabilityInput,
    actor: str,
) -> HospitalAvailability:
    """Create or update HospitalAvailability and record a historical readiness snapshot."""
    upd_ts = _ensure_utc(payload.last_updated_at) or _utc_now()
    exp_ts = _ensure_utc(payload.expires_at)

    avail = db.scalar(select(HospitalAvailability).where(HospitalAvailability.hospital_id == hosp.id))
    if avail is None:
        avail = HospitalAvailability(hospital_id=hosp.id)
        db.add(avail)

    avail.ed_readiness = payload.ed_readiness.value
    avail.icu_availability = payload.icu_availability.value
    avail.neuro_icu_availability = payload.neuro_icu_availability.value
    avail.cardiac_icu_availability = payload.cardiac_icu_availability.value
    avail.operating_theatre_readiness = payload.operating_theatre_readiness.value
    avail.specialist_availability = payload.specialist_availability.value
    avail.blood_bank_readiness = payload.blood_bank_readiness.value
    avail.incoming_acceptance_status = payload.incoming_acceptance_status
    avail.icu_beds_available = payload.icu_beds_available
    avail.last_updated_at = upd_ts
    avail.expires_at = exp_ts
    avail.source = payload.source
    avail.verification_state = payload.verification_state.value

    hosp.readiness_status = payload.ed_readiness.value
    hosp.last_verified_at = upd_ts

    db.add(
        HospitalReadinessSnapshot(
            hospital_id=hosp.id,
            ed_readiness=avail.ed_readiness,
            icu_availability=avail.icu_availability,
            neuro_icu_availability=avail.neuro_icu_availability,
            cardiac_icu_availability=avail.cardiac_icu_availability,
            operating_theatre_readiness=avail.operating_theatre_readiness,
            blood_bank_readiness=avail.blood_bank_readiness,
            incoming_acceptance_status=avail.incoming_acceptance_status,
            verification_state=avail.verification_state,
            source=avail.source,
            recorded_at=upd_ts,
        )
    )
    db.add(
        HospitalAuditHistory(
            hospital_id=hosp.id,
            action="AVAILABILITY_UPDATED",
            previous_status=None,
            new_status=avail.verification_state,
            actor=actor,
            notes=f"Acceptance={avail.incoming_acceptance_status}, ICU={avail.icu_availability}",
        )
    )
    return avail


def list_hospitals(
    db: Session,
    *,
    specialty: Optional[str] = None,
    operating_status: Optional[str] = None,
    ed_status: Optional[str] = None,
    is_simulation: Optional[bool] = None,
    limit: int = 100,
    offset: int = 0,
) -> List[Hospital]:
    """Query registered hospitals with optional filtering."""
    stmt = select(Hospital)
    if operating_status:
        stmt = stmt.where(Hospital.operating_status == operating_status.strip().upper())
    if ed_status:
        stmt = stmt.where(Hospital.ed_status == ed_status.strip().upper())
    if is_simulation is not None:
        stmt = stmt.where(Hospital.is_simulation == is_simulation)
    if specialty:
        spec_code = specialty.strip().upper()
        stmt = stmt.join(HospitalSpecialty).where(HospitalSpecialty.specialty_code == spec_code)

    stmt = stmt.order_by(Hospital.id.asc()).offset(offset).limit(min(limit, 500))
    return list(db.scalars(stmt).all())


def update_hospital_metadata(
    db: Session,
    hospital_id: int,
    payload: HospitalUpdateRequest,
    actor: str,
) -> Hospital:
    """Update hospital address, type, ED status, or operating status."""
    hosp = get_hospital_or_404(db, hospital_id)
    prev_op = hosp.operating_status

    if payload.address is not None:
        hosp.address = payload.address.strip()
    if payload.hospital_type is not None:
        hosp.hospital_type = payload.hospital_type.strip().upper()
    if payload.ed_status is not None:
        hosp.ed_status = payload.ed_status
    if payload.operating_status is not None:
        hosp.operating_status = payload.operating_status
    if payload.contact_details is not None:
        hosp.contact_details = payload.contact_details
    if payload.operating_hours is not None:
        hosp.operating_hours = payload.operating_hours

    db.add(
        HospitalAuditHistory(
            hospital_id=hosp.id,
            action="HOSPITAL_METADATA_UPDATED",
            previous_status=prev_op,
            new_status=hosp.operating_status,
            actor=actor,
        )
    )
    db.add(
        AuditLog(
            entity_type="hospital",
            entity_id=hosp.id,
            action="HOSPITAL_UPDATED",
            details={"actor": actor, "operating_status": hosp.operating_status, "ed_status": hosp.ed_status},
        )
    )
    db.commit()
    db.refresh(hosp)
    return hosp


def upsert_hospital_capabilities(
    db: Session,
    hospital_id: int,
    payload: HospitalCapabilitiesUpdateRequest,
    actor: str,
) -> Hospital:
    """Add or update verified specialties and facilities for a hospital."""
    hosp = get_hospital_or_404(db, hospital_id)
    now = _utc_now()

    for spec in payload.specialties:
        spec_ts = _ensure_utc(spec.last_verified_at) or now
        existing = db.scalar(
            select(HospitalSpecialty).where(
                HospitalSpecialty.hospital_id == hosp.id,
                HospitalSpecialty.specialty_code == spec.specialty_code.value,
            )
        )
        if existing is None:
            existing = HospitalSpecialty(
                hospital_id=hosp.id,
                specialty_code=spec.specialty_code.value,
            )
            db.add(existing)
        existing.verification_status = spec.verification_status.value
        existing.availability_status = spec.availability_status.value
        existing.specialist_available = spec.specialist_available.value
        existing.last_verified_at = spec_ts
        existing.data_source = spec.data_source
        existing.notes = spec.notes

        db.add(
            HospitalCapability(
                hospital_id=hosp.id,
                capability_kind="SPECIALTY",
                capability_code=spec.specialty_code.value,
                verification_status=spec.verification_status.value,
                availability_status=spec.availability_status.value,
                last_verified_at=spec_ts,
                data_source=spec.data_source,
                notes=spec.notes,
            )
        )

    for fac in payload.facilities:
        fac_code = fac.facility_code.strip().lower()
        fac_ts = _ensure_utc(fac.last_verified_at) or now
        existing_fac = db.scalar(
            select(HospitalFacility).where(
                HospitalFacility.hospital_id == hosp.id,
                HospitalFacility.facility_code == fac_code,
            )
        )
        if existing_fac is None:
            existing_fac = HospitalFacility(
                hospital_id=hosp.id,
                facility_code=fac_code,
                facility_name=fac.facility_name.strip(),
            )
            db.add(existing_fac)
        existing_fac.facility_name = fac.facility_name.strip()
        existing_fac.verification_status = fac.verification_status.value
        existing_fac.availability_status = fac.availability_status.value
        existing_fac.last_verified_at = fac_ts
        existing_fac.data_source = fac.data_source
        existing_fac.notes = fac.notes

        db.add(
            HospitalCapability(
                hospital_id=hosp.id,
                capability_kind="FACILITY",
                capability_code=fac_code,
                verification_status=fac.verification_status.value,
                availability_status=fac.availability_status.value,
                last_verified_at=fac_ts,
                data_source=fac.data_source,
                notes=fac.notes,
            )
        )

    db.flush()
    hosp.last_verified_at = now
    hosp.capabilities = [s.specialty_code for s in hosp.specialties]

    db.add(
        HospitalAuditHistory(
            hospital_id=hosp.id,
            action="CAPABILITIES_UPDATED",
            previous_status=None,
            new_status="UPDATED",
            actor=actor,
            notes=f"Specialties={len(payload.specialties)}, Facilities={len(payload.facilities)}",
        )
    )
    db.add(
        AuditLog(
            entity_type="hospital",
            entity_id=hosp.id,
            action="HOSPITAL_CAPABILITIES_UPDATED",
            details={"actor": actor, "specialties_count": len(hosp.specialties), "facilities_count": len(hosp.facilities)},
        )
    )
    db.commit()
    db.refresh(hosp)
    return hosp


def update_hospital_availability_record(
    db: Session,
    hospital_id: int,
    payload: HospitalAvailabilityInput,
    actor: str,
) -> Hospital:
    """Update hospital readiness/availability and log snapshot + audit."""
    hosp = get_hospital_or_404(db, hospital_id)
    _apply_availability(db, hosp, payload, actor=actor)
    db.add(
        AuditLog(
            entity_type="hospital",
            entity_id=hosp.id,
            action="HOSPITAL_AVAILABILITY_UPDATED",
            details={"actor": actor, "source": payload.source, "verification_state": payload.verification_state.value},
        )
    )
    db.commit()
    db.refresh(hosp)
    return hosp


def get_hospital_readiness(
    db: Session,
    hospital_id: int,
    settings: Optional[Settings] = None,
) -> Dict[str, Any]:
    """Evaluate current readiness and freshness, explicitly flagging STALE_INFORMATION or UNKNOWN."""
    active_settings = settings or get_settings()
    hosp = get_hospital_or_404(db, hospital_id)
    avail = hosp.availability
    now = _utc_now()

    if avail is None:
        return {
            "hospital_id": hosp.id,
            "hospital_uuid": hosp.hospital_id,
            "name": hosp.name,
            "operating_status": hosp.operating_status,
            "ed_status": hosp.ed_status,
            "freshness_state": "UNKNOWN",
            "age_seconds": None,
            "ttl_seconds": active_settings.hospital_availability_stale_seconds,
            "is_simulation": hosp.is_simulation,
            "availability": None,
            "freshness_note": "No readiness or availability record exists; all metrics are UNKNOWN.",
        }

    last_upd = _ensure_utc(avail.last_updated_at) or now
    exp_ts = _ensure_utc(avail.expires_at)
    age_sec = max(0.0, round((now - last_upd).total_seconds(), 1))
    is_stale = (
        age_sec > active_settings.hospital_availability_stale_seconds
        or (exp_ts is not None and exp_ts <= now)
    )

    if is_stale:
        freshness_state = "STALE_INFORMATION"
        note = (
            f"Availability data is STALE ({age_sec:.0f}s old > {active_settings.hospital_availability_stale_seconds}s); "
            "must not be treated as currently confirmed."
        )
    else:
        freshness_state = avail.verification_state
        note = f"Availability updated {age_sec:.0f}s ago (within {active_settings.hospital_availability_stale_seconds}s freshness window)."

    return {
        "hospital_id": hosp.id,
        "hospital_uuid": hosp.hospital_id,
        "name": hosp.name,
        "operating_status": hosp.operating_status,
        "ed_status": hosp.ed_status,
        "freshness_state": freshness_state,
        "age_seconds": age_sec,
        "ttl_seconds": active_settings.hospital_availability_stale_seconds,
        "is_simulation": hosp.is_simulation,
        "availability": avail,
        "freshness_note": note,
    }
