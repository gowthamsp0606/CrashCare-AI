"""Service layer for transport requirement derivation, ambulance matching, and controlled dispatch."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ai.ambulance_matching import (
    AmbulanceMatchingEngine,
    DispatchRankingConfig,
    EvaluatedAmbulance,
    PatientTransportRequirementEngine,
)
from backend.app.config import Settings, get_settings
from backend.app.models import (
    Ambulance,
    AmbulanceMatchResult,
    AmbulanceReservation,
    AuditLog,
    DispatchAuditHistory,
    DispatchRecord,
    TransportRequirementRecord,
)
from backend.app.services.intelligence_service import get_or_build_incident_bundle


def _utc_now() -> datetime:
    """Return current timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


def _build_matching_engine(settings: Optional[Settings] = None) -> AmbulanceMatchingEngine:
    """Create AmbulanceMatchingEngine from application config."""
    cfg = settings or get_settings()
    return AmbulanceMatchingEngine(
        config=DispatchRankingConfig(
            stale_location_seconds=cfg.ambulance_location_stale_seconds,
            weight_capability=cfg.dispatch_weight_capability,
            weight_equipment=cfg.dispatch_weight_equipment,
            weight_crew=cfg.dispatch_weight_crew,
            weight_travel_time=cfg.dispatch_weight_travel_time,
            weight_freshness=cfg.dispatch_weight_freshness,
        )
    )


def recommend_ambulance_for_incident(
    db: Session,
    *,
    incident_id: int,
    requested_by: str = "system_operator",
    settings: Optional[Settings] = None,
    matching_engine: Optional[AmbulanceMatchingEngine] = None,
) -> Dict[str, Any]:
    """Derive patient transport requirements, evaluate fleet, and create pending dispatch proposal."""
    incident, intel, rec, _handover, assessments, _evidences = get_or_build_incident_bundle(
        db=db,
        incident_id=incident_id,
    )

    req_engine = PatientTransportRequirementEngine()
    requirement = req_engine.derive_requirement(
        incident_id=incident.id,
        urgency_flag=intel.urgency_flag,
        injury_concerns=intel.injury_concerns,
        missing_information=intel.missing_information,
        clinical_review_status=intel.clinical_review_status,
        patient_assessments=assessments,
        uncertainty_notes=rec.uncertainty_notes,
    )

    # Upsert TransportRequirementRecord
    req_row = db.scalar(
        select(TransportRequirementRecord).where(TransportRequirementRecord.incident_id == incident.id)
    )
    if req_row is None:
        req_row = TransportRequirementRecord(
            incident_id=incident.id,
            required_category=requirement.required_category,
            preferred_category=requirement.preferred_category,
            clinical_review_priority=requirement.clinical_review_priority,
            patient_condition_status=requirement.patient_condition_status,
            mandatory_equipment=requirement.mandatory_equipment,
            recommended_equipment=requirement.recommended_equipment,
            mandatory_crew_roles=requirement.mandatory_crew_roles,
            potential_concerns=requirement.potential_concerns,
            missing_information=requirement.missing_information,
            uncertainty_notes=requirement.uncertainty_notes,
            rationale=requirement.rationale,
        )
        db.add(req_row)
        db.flush()
    else:
        req_row.required_category = requirement.required_category
        req_row.preferred_category = requirement.preferred_category
        req_row.clinical_review_priority = requirement.clinical_review_priority
        req_row.patient_condition_status = requirement.patient_condition_status
        req_row.mandatory_equipment = requirement.mandatory_equipment
        req_row.recommended_equipment = requirement.recommended_equipment
        req_row.mandatory_crew_roles = requirement.mandatory_crew_roles
        req_row.potential_concerns = requirement.potential_concerns
        req_row.missing_information = requirement.missing_information
        req_row.uncertainty_notes = requirement.uncertainty_notes
        req_row.rationale = requirement.rationale

    ambulances = list(db.scalars(select(Ambulance).order_by(Ambulance.id.asc())).all())
    reserved_ids = set(
        db.scalars(
            select(AmbulanceReservation.active_ambulance_id).where(
                AmbulanceReservation.active_ambulance_id.is_not(None)
            )
        ).all()
    )

    engine = matching_engine or _build_matching_engine(settings)
    summary = engine.match(
        incident_latitude=incident.latitude,
        incident_longitude=incident.longitude,
        requirement=requirement,
        ambulances=ambulances,
        reserved_ambulance_ids={int(x) for x in reserved_ids if x is not None},
    )

    # Replace prior unapproved match evaluations for this incident cleanly
    db.execute(delete(AmbulanceMatchResult).where(AmbulanceMatchResult.incident_id == incident.id))
    all_evals: List[EvaluatedAmbulance] = []
    if summary.recommended_ambulance is not None:
        all_evals.append(summary.recommended_ambulance)
    all_evals.extend(summary.alternative_eligible_ambulances)
    all_evals.extend(summary.excluded_ambulances)

    for cand in all_evals:
        db.add(
            AmbulanceMatchResult(
                incident_id=incident.id,
                requirement_id=req_row.id,
                ambulance_id=cand.ambulance_id,
                eligible=cand.eligible,
                rank_order=cand.rank_order,
                overall_score=cand.overall_score,
                capability_score=cand.capability_score,
                equipment_score=cand.equipment_score,
                crew_score=cand.crew_score,
                travel_time_score=cand.travel_time_score,
                freshness_score=cand.freshness_score,
                route_distance_km=cand.route_distance_km,
                estimated_travel_time_min=cand.estimated_travel_time_min,
                travel_time_source=cand.travel_time_source,
                is_live_traffic=cand.is_live_traffic,
                location_fresh=cand.location_fresh,
                location_age_seconds=cand.location_age_seconds,
                exclusion_reasons=cand.exclusion_reasons,
                explanation=cand.explanation,
                route_geometry=cand.route_geometry,
            )
        )

    dispatch_status = (
        "DISPATCH_PENDING_APPROVAL"
        if summary.recommended_ambulance is not None
        else "NO_SUITABLE_AMBULANCE"
    )
    available_count = sum(1 for a in ambulances if a.availability == "AVAILABLE")

    def _with_origin(cand_dict: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        if cand_dict is None:
            return None
        is_sim = bool(cand_dict.get("is_simulation", True))
        cand_dict["data_origin"] = "SIMULATION" if is_sim else "REGISTERED_OPERATIONAL"
        cand_dict["location_source_label"] = (
            "Simulation — not a live ambulance feed."
            if is_sim
            else "Registered operational ambulance record (no live AVL feed)."
        )
        return cand_dict

    rec_payload = {
        "incident_id": incident.id,
        "status": dispatch_status,
        "incident_summary": rec.incident_summary,
        "patient_requirement": requirement.to_dict(),
        "potential_injury_concerns": requirement.potential_concerns,
        "missing_clinical_information": requirement.missing_information,
        "required_ambulance_type": requirement.required_category,
        "recommended_ambulance": _with_origin(summary.recommended_ambulance.to_dict()) if summary.recommended_ambulance else None,
        "alternative_eligible_ambulances": [_with_origin(a.to_dict()) for a in summary.alternative_eligible_ambulances],
        "excluded_ambulances": [_with_origin(e.to_dict()) for e in summary.excluded_ambulances],
        "available_fleet_count": available_count,
        "confidence_and_limitations": summary.confidence_and_limitations,
        "human_approval_status": (
            "PENDING_DISPATCHER_APPROVAL"
            if summary.recommended_ambulance is not None
            else "ESCALATED_NO_SUITABLE_AMBULANCE"
        ),
        "explanation_summary": summary.explanation_summary,
    }

    # Reuse existing pending/no-suitable dispatch proposal if one exists, otherwise create new
    existing_pending = db.scalar(
        select(DispatchRecord)
        .where(
            DispatchRecord.incident_id == incident.id,
            DispatchRecord.status.in_(["DISPATCH_PENDING_APPROVAL", "NO_SUITABLE_AMBULANCE"]),
        )
        .order_by(DispatchRecord.created_at.desc())
    )
    if existing_pending is not None:
        existing_pending.status = dispatch_status
        existing_pending.recommended_ambulance_id = (
            summary.recommended_ambulance.ambulance_id if summary.recommended_ambulance else None
        )
        existing_pending.recommendation_payload = rec_payload
        existing_pending.requested_by = requested_by
        dispatch_rec = existing_pending
    else:
        dispatch_rec = DispatchRecord(
            incident_id=incident.id,
            ambulance_id=None,  # Not assigned until authorized dispatcher approves!
            recommended_ambulance_id=(
                summary.recommended_ambulance.ambulance_id if summary.recommended_ambulance else None
            ),
            status=dispatch_status,
            recommendation_payload=rec_payload,
            requested_by=requested_by,
        )
        db.add(dispatch_rec)
        db.flush()

    rec_payload["dispatch_id"] = dispatch_rec.id
    dispatch_rec.recommendation_payload = rec_payload

    db.add(
        DispatchAuditHistory(
            dispatch_id=dispatch_rec.id,
            ambulance_id=dispatch_rec.recommended_ambulance_id,
            incident_id=incident.id,
            action="RECOMMENDATION_GENERATED",
            previous_status=None,
            new_status=dispatch_status,
            actor=requested_by,
            notes=summary.explanation_summary,
        )
    )
    db.add(
        AuditLog(
            entity_type="dispatch",
            entity_id=incident.id,
            action="DISPATCH_RECOMMENDATION_GENERATED",
            details={
                "dispatch_id": dispatch_rec.id,
                "status": dispatch_status,
                "recommended_ambulance_id": dispatch_rec.recommended_ambulance_id,
            },
        )
    )
    db.commit()
    return rec_payload


def get_incident_dispatch_recommendation(db: Session, incident_id: int) -> Dict[str, Any]:
    """Return the latest stored recommendation payload for an incident, or generate if absent."""
    latest = db.scalar(
        select(DispatchRecord)
        .where(DispatchRecord.incident_id == incident_id)
        .order_by(DispatchRecord.created_at.desc())
    )
    if latest is not None and latest.recommendation_payload:
        payload = dict(latest.recommendation_payload)
        payload["dispatch_id"] = latest.id
        payload["status"] = latest.status
        return payload
    return recommend_ambulance_for_incident(db=db, incident_id=incident_id)


def get_incident_candidates(db: Session, incident_id: int) -> List[Dict[str, Any]]:
    """Return ranked eligible and excluded candidates for an incident."""
    payload = get_incident_dispatch_recommendation(db=db, incident_id=incident_id)
    candidates: List[Dict[str, Any]] = []
    if payload.get("recommended_ambulance"):
        candidates.append(payload["recommended_ambulance"])
    candidates.extend(payload.get("alternative_eligible_ambulances") or [])
    candidates.extend(payload.get("excluded_ambulances") or [])
    return candidates


def approve_dispatch(
    db: Session,
    *,
    dispatch_id: str,
    actor: str,
    ambulance_id: Optional[int] = None,
    notes: Optional[str] = None,
) -> DispatchRecord:
    """Authorize and atomically reserve an eligible ambulance for a dispatch record."""
    dispatch = db.get(DispatchRecord, dispatch_id)
    if dispatch is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Dispatch record '{dispatch_id}' not found.",
        )

    if dispatch.status == "NO_SUITABLE_AMBULANCE":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot approve dispatch: no suitable ambulance matched the transport requirement.",
        )

    if dispatch.status not in {"DISPATCH_PENDING_APPROVAL"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Dispatch '{dispatch_id}' cannot be approved in status '{dispatch.status}'.",
        )

    # Prevent duplicate active dispatch for the same incident
    existing_incident_dispatch = db.scalar(
        select(DispatchRecord).where(
            DispatchRecord.incident_id == dispatch.incident_id,
            DispatchRecord.id != dispatch.id,
            DispatchRecord.status.in_(
                ["RESERVED", "DISPATCHED", "EN_ROUTE", "ARRIVED_AT_SCENE", "PATIENT_ONBOARD", "TRANSPORTING"]
            ),
        )
    )
    if existing_incident_dispatch is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Incident {dispatch.incident_id} already has an active dispatch "
                f"('{existing_incident_dispatch.id}', status={existing_incident_dispatch.status})."
            ),
        )

    target_amb_id = ambulance_id or dispatch.recommended_ambulance_id
    if target_amb_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No ambulance_id specified or recommended for dispatch approval.",
        )

    # Verify target ambulance was evaluated as eligible for this incident
    match_row = db.scalar(
        select(AmbulanceMatchResult)
        .where(
            AmbulanceMatchResult.incident_id == dispatch.incident_id,
            AmbulanceMatchResult.ambulance_id == target_amb_id,
        )
        .order_by(AmbulanceMatchResult.id.desc())
    )
    if match_row is not None and not match_row.eligible:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Ambulance {target_amb_id} is ineligible for Incident {dispatch.incident_id}: "
                f"{'; '.join(match_row.exclusion_reasons)}"
            ),
        )

    amb = db.get(Ambulance, target_amb_id)
    if amb is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Ambulance {target_amb_id} not found.",
        )

    if amb.availability != "AVAILABLE":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Ambulance {amb.vehicle_number} is currently '{amb.availability}' and cannot be reserved.",
        )

    now = _utc_now()
    prev_amb_status = amb.availability
    prev_dispatch_status = dispatch.status

    try:
        reservation = AmbulanceReservation(
            dispatch_id=dispatch.id,
            ambulance_id=amb.id,
            active_ambulance_id=amb.id,
            incident_id=dispatch.incident_id,
            status="RESERVED",
            reserved_by=actor,
            reserved_at=now,
        )
        db.add(reservation)
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Concurrent reservation conflict: ambulance {amb.vehicle_number} is already reserved.",
        ) from exc

    amb.availability = "RESERVED"
    amb.current_incident_id = dispatch.incident_id

    dispatch.ambulance_id = amb.id
    dispatch.previous_ambulance_status = prev_amb_status
    dispatch.status = "RESERVED"
    dispatch.approved_by = actor
    dispatch.approved_at = now
    if dispatch.recommendation_payload:
        updated_payload = dict(dispatch.recommendation_payload)
        updated_payload["status"] = "RESERVED"
        updated_payload["human_approval_status"] = "APPROVED"
        dispatch.recommendation_payload = updated_payload

    db.add(
        DispatchAuditHistory(
            dispatch_id=dispatch.id,
            ambulance_id=amb.id,
            incident_id=dispatch.incident_id,
            action="DISPATCH_APPROVED_AND_RESERVED",
            previous_status=prev_dispatch_status,
            new_status="RESERVED",
            actor=actor,
            notes=notes,
        )
    )
    db.add(
        AuditLog(
            entity_type="dispatch",
            entity_id=dispatch.incident_id,
            action="DISPATCH_APPROVED",
            details={
                "dispatch_id": dispatch.id,
                "ambulance_id": amb.id,
                "vehicle_registration": amb.vehicle_number,
                "previous_ambulance_status": prev_amb_status,
                "actor": actor,
            },
        )
    )
    db.commit()
    db.refresh(dispatch)
    return dispatch


def cancel_dispatch(
    db: Session,
    *,
    dispatch_id: str,
    actor: str,
    reason: str,
) -> DispatchRecord:
    """Cancel a pending or active dispatch and release any reserved ambulance safely."""
    dispatch = db.get(DispatchRecord, dispatch_id)
    if dispatch is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Dispatch record '{dispatch_id}' not found.",
        )

    if dispatch.status in {"COMPLETED", "CANCELLED"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Dispatch '{dispatch_id}' is already {dispatch.status}.",
        )

    now = _utc_now()
    prev_status = dispatch.status

    reservation = db.scalar(
        select(AmbulanceReservation).where(AmbulanceReservation.dispatch_id == dispatch.id)
    )
    if reservation is not None and reservation.active_ambulance_id is not None:
        reservation.active_ambulance_id = None
        reservation.status = "RELEASED"
        reservation.released_at = now

    if dispatch.ambulance_id is not None:
        amb = db.get(Ambulance, dispatch.ambulance_id)
        if amb is not None:
            amb.availability = dispatch.previous_ambulance_status or "AVAILABLE"
            if amb.current_incident_id == dispatch.incident_id:
                amb.current_incident_id = None

    dispatch.status = "CANCELLED"
    dispatch.cancelled_by = actor
    dispatch.cancelled_at = now
    dispatch.cancellation_reason = reason
    if dispatch.recommendation_payload:
        updated_payload = dict(dispatch.recommendation_payload)
        updated_payload["status"] = "CANCELLED"
        updated_payload["human_approval_status"] = "CANCELLED"
        dispatch.recommendation_payload = updated_payload

    db.add(
        DispatchAuditHistory(
            dispatch_id=dispatch.id,
            ambulance_id=dispatch.ambulance_id,
            incident_id=dispatch.incident_id,
            action="DISPATCH_CANCELLED",
            previous_status=prev_status,
            new_status="CANCELLED",
            actor=actor,
            notes=reason,
        )
    )
    db.add(
        AuditLog(
            entity_type="dispatch",
            entity_id=dispatch.incident_id,
            action="DISPATCH_CANCELLED",
            details={
                "dispatch_id": dispatch.id,
                "ambulance_id": dispatch.ambulance_id,
                "reason": reason,
                "actor": actor,
            },
        )
    )
    db.commit()
    db.refresh(dispatch)
    return dispatch


def update_dispatch_operational_status(
    db: Session,
    *,
    dispatch_id: str,
    new_status: str,
    actor: str,
    notes: Optional[str] = None,
) -> DispatchRecord:
    """Advance an approved dispatch through operational states and release on COMPLETED."""
    dispatch = db.get(DispatchRecord, dispatch_id)
    if dispatch is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Dispatch record '{dispatch_id}' not found.",
        )

    if dispatch.status in {"DISPATCH_PENDING_APPROVAL", "NO_SUITABLE_AMBULANCE", "CANCELLED", "COMPLETED"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot update operational status while dispatch is '{dispatch.status}'.",
        )

    now = _utc_now()
    prev_status = dispatch.status
    dispatch.status = new_status

    amb = db.get(Ambulance, dispatch.ambulance_id) if dispatch.ambulance_id is not None else None
    if new_status == "COMPLETED":
        dispatch.completed_at = now
        reservation = db.scalar(
            select(AmbulanceReservation).where(AmbulanceReservation.dispatch_id == dispatch.id)
        )
        if reservation is not None and reservation.active_ambulance_id is not None:
            reservation.active_ambulance_id = None
            reservation.status = "RELEASED"
            reservation.released_at = now
        if amb is not None:
            amb.availability = dispatch.previous_ambulance_status or "AVAILABLE"
            if amb.current_incident_id == dispatch.incident_id:
                amb.current_incident_id = None
    elif amb is not None:
        amb.availability = new_status

    db.add(
        DispatchAuditHistory(
            dispatch_id=dispatch.id,
            ambulance_id=dispatch.ambulance_id,
            incident_id=dispatch.incident_id,
            action="DISPATCH_STATUS_UPDATED",
            previous_status=prev_status,
            new_status=new_status,
            actor=actor,
            notes=notes,
        )
    )
    db.add(
        AuditLog(
            entity_type="dispatch",
            entity_id=dispatch.incident_id,
            action="DISPATCH_STATUS_UPDATED",
            details={
                "dispatch_id": dispatch.id,
                "previous_status": prev_status,
                "new_status": new_status,
                "actor": actor,
            },
        )
    )
    db.commit()
    db.refresh(dispatch)
    return dispatch
