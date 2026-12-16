"""Service layer for ambulance registration, capability registry, and GPS telemetry."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models import (
    Ambulance,
    AmbulanceCapabilityProfile,
    AmbulanceEquipment,
    AmbulanceLocationHistory,
    AuditLog,
    CrewQualification,
    DispatchAuditHistory,
)
from backend.app.schemas.ambulance import (
    AmbulanceCreateRequest,
    AmbulanceLocationUpdateRequest,
    AmbulanceUpdateRequest,
    CapabilitiesUpdateRequest,
)


def _utc_now() -> datetime:
    """Return current timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


def _ensure_utc(dt: Optional[datetime]) -> Optional[datetime]:
    """Normalize optional datetime to UTC."""
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def register_ambulance(
    db: Session,
    payload: AmbulanceCreateRequest,
    actor: str = "system_operator",
) -> Ambulance:
    """Register a BLS, ALS, or CCT ambulance with explicit equipment and crew registry."""
    existing = db.scalar(
        select(Ambulance).where(Ambulance.vehicle_number == payload.vehicle_registration.strip())
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Ambulance with registration '{payload.vehicle_registration}' already exists.",
        )

    now = _utc_now()
    loc_ts = _ensure_utc(payload.last_location_update) or now
    amb = Ambulance(
        vehicle_number=payload.vehicle_registration.strip(),
        category=payload.category.value,
        capability=payload.category.value,
        latitude=payload.latitude,
        longitude=payload.longitude,
        operating_region=payload.operating_region.strip(),
        availability=payload.availability.value,
        last_location_update=loc_ts,
        is_simulation=payload.is_simulation,
    )
    db.add(amb)
    db.flush()

    profile = AmbulanceCapabilityProfile(
        ambulance_id=amb.id,
        category=payload.category.value,
        certification_status=payload.certification_status.strip().upper(),
        certification_expires_at=_ensure_utc(payload.certification_expires_at),
        verified_by=actor if payload.certification_status.upper() == "VERIFIED" else None,
        verified_at=now if payload.certification_status.upper() == "VERIFIED" else None,
    )
    db.add(profile)

    for eq in payload.equipment_items:
        db.add(
            AmbulanceEquipment(
                ambulance_id=amb.id,
                equipment_code=eq.equipment_code.strip().lower(),
                display_name=eq.display_name.strip(),
                quantity=eq.quantity,
                is_operational=eq.is_operational,
                is_verified=eq.is_verified,
                expires_at=_ensure_utc(eq.expires_at),
                last_checked_at=now,
            )
        )

    for crew in payload.crew_members:
        db.add(
            CrewQualification(
                ambulance_id=amb.id,
                staff_name=crew.staff_name.strip(),
                role_code=crew.role_code.strip().upper(),
                qualification_label=crew.qualification_label.strip(),
                is_verified=crew.is_verified,
                is_on_duty=crew.is_on_duty,
                expires_at=_ensure_utc(crew.expires_at),
            )
        )

    db.add(
        AmbulanceLocationHistory(
            ambulance_id=amb.id,
            latitude=payload.latitude,
            longitude=payload.longitude,
            recorded_at=loc_ts,
            source="SIMULATION" if payload.is_simulation else "REGISTRATION",
        )
    )
    db.add(
        AuditLog(
            entity_type="ambulance",
            entity_id=amb.id,
            action="AMBULANCE_REGISTERED",
            details={
                "vehicle_registration": amb.vehicle_number,
                "category": amb.category,
                "equipment_count": len(payload.equipment_items),
                "crew_count": len(payload.crew_members),
                "actor": actor,
            },
        )
    )
    db.commit()
    db.refresh(amb)
    return amb


def get_ambulance_or_404(db: Session, ambulance_id: int) -> Ambulance:
    """Fetch an Ambulance by primary key or raise 404."""
    amb = db.get(Ambulance, ambulance_id)
    if amb is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Ambulance {ambulance_id} not found.",
        )
    return amb


def update_ambulance_details(
    db: Session,
    ambulance_id: int,
    payload: AmbulanceUpdateRequest,
    actor: str = "authorized_operator",
) -> Ambulance:
    """Update ambulance region, category, or availability with audit log."""
    amb = get_ambulance_or_404(db, ambulance_id)
    changes: Dict[str, Any] = {}

    if payload.operating_region is not None:
        changes["operating_region"] = {"old": amb.operating_region, "new": payload.operating_region}
        amb.operating_region = payload.operating_region.strip()
    if payload.availability is not None:
        changes["availability"] = {"old": amb.availability, "new": payload.availability.value}
        amb.availability = payload.availability.value
    if payload.category is not None:
        changes["category"] = {"old": amb.category, "new": payload.category.value}
        amb.category = payload.category.value
        amb.capability = payload.category.value
        if amb.capability_profile is not None:
            amb.capability_profile.category = payload.category.value

    db.add(
        AuditLog(
            entity_type="ambulance",
            entity_id=amb.id,
            action="AMBULANCE_UPDATED",
            details={"changes": changes, "actor": actor},
        )
    )
    db.commit()
    db.refresh(amb)
    return amb


def update_ambulance_location(
    db: Session,
    ambulance_id: int,
    payload: AmbulanceLocationUpdateRequest,
) -> Ambulance:
    """Update ambulance GPS position and append location history."""
    amb = get_ambulance_or_404(db, ambulance_id)
    ts = payload.recorded_at or _utc_now()
    amb.latitude = payload.latitude
    amb.longitude = payload.longitude
    amb.last_location_update = ts

    db.add(
        AmbulanceLocationHistory(
            ambulance_id=amb.id,
            latitude=payload.latitude,
            longitude=payload.longitude,
            recorded_at=ts,
            source=payload.source,
        )
    )
    db.commit()
    db.refresh(amb)
    return amb


def update_ambulance_capabilities(
    db: Session,
    ambulance_id: int,
    payload: CapabilitiesUpdateRequest,
    actor: str = "authorized_operator",
) -> Ambulance:
    """Register or replace verified capabilities, equipment, and crew for an ambulance."""
    amb = get_ambulance_or_404(db, ambulance_id)
    now = _utc_now()
    target_cat = payload.category.value if payload.category else amb.category
    amb.category = target_cat
    amb.capability = target_cat

    if amb.capability_profile is None:
        amb.capability_profile = AmbulanceCapabilityProfile(
            ambulance_id=amb.id,
            category=target_cat,
        )

    amb.capability_profile.category = target_cat
    amb.capability_profile.certification_status = payload.certification_status.strip().upper()
    amb.capability_profile.certification_expires_at = _ensure_utc(payload.certification_expires_at)
    amb.capability_profile.verified_by = payload.verified_by or actor
    amb.capability_profile.verified_at = now
    amb.capability_profile.notes = payload.notes

    # Replace equipment & crew registry rows when supplied
    if payload.equipment_items:
        amb.equipment_items.clear()
        db.flush()
        for eq in payload.equipment_items:
            amb.equipment_items.append(
                AmbulanceEquipment(
                    ambulance_id=amb.id,
                    equipment_code=eq.equipment_code.strip().lower(),
                    display_name=eq.display_name.strip(),
                    quantity=eq.quantity,
                    is_operational=eq.is_operational,
                    is_verified=eq.is_verified,
                    expires_at=_ensure_utc(eq.expires_at),
                    last_checked_at=now,
                )
            )

    if payload.crew_members:
        amb.crew_members.clear()
        db.flush()
        for crew in payload.crew_members:
            amb.crew_members.append(
                CrewQualification(
                    ambulance_id=amb.id,
                    staff_name=crew.staff_name.strip(),
                    role_code=crew.role_code.strip().upper(),
                    qualification_label=crew.qualification_label.strip(),
                    is_verified=crew.is_verified,
                    is_on_duty=crew.is_on_duty,
                    expires_at=_ensure_utc(crew.expires_at),
                )
            )

    db.add(
        AuditLog(
            entity_type="ambulance",
            entity_id=amb.id,
            action="AMBULANCE_CAPABILITIES_UPDATED",
            details={
                "category": target_cat,
                "certification_status": amb.capability_profile.certification_status,
                "equipment_count": len(amb.equipment_items),
                "crew_count": len(amb.crew_members),
                "actor": actor,
            },
        )
    )
    db.commit()
    db.refresh(amb)
    return amb


def get_ambulance_history(db: Session, ambulance_id: int) -> Dict[str, Any]:
    """Return GPS location history and dispatch audit history for an ambulance."""
    amb = get_ambulance_or_404(db, ambulance_id)
    loc_rows = list(
        db.scalars(
            select(AmbulanceLocationHistory)
            .where(AmbulanceLocationHistory.ambulance_id == ambulance_id)
            .order_by(AmbulanceLocationHistory.recorded_at.desc(), AmbulanceLocationHistory.id.desc())
            .limit(100)
        ).all()
    )
    dispatch_logs = list(
        db.scalars(
            select(DispatchAuditHistory)
            .where(DispatchAuditHistory.ambulance_id == ambulance_id)
            .order_by(DispatchAuditHistory.timestamp.desc(), DispatchAuditHistory.id.desc())
            .limit(100)
        ).all()
    )
    return {
        "ambulance_id": amb.id,
        "vehicle_registration": amb.vehicle_number,
        "current_availability": amb.availability,
        "location_history": loc_rows,
        "dispatch_audit_history": [
            {
                "id": log.id,
                "dispatch_id": log.dispatch_id,
                "incident_id": log.incident_id,
                "action": log.action,
                "previous_status": log.previous_status,
                "new_status": log.new_status,
                "actor": log.actor,
                "notes": log.notes,
                "timestamp": log.timestamp.isoformat(),
            }
            for log in dispatch_logs
        ],
    }
