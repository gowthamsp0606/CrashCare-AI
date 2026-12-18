"""Service layer for hospital matching, destination selection, pre-alerts, responses, and arrival handover."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from fastapi import HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ai.hospital_matching import (
    HospitalMatchingEngine,
    HospitalRankingConfig,
    EvaluatedHospital,
)
from ai.hospital_requirement import HospitalRequirementEngine
from backend.app.config import Settings, get_settings
from backend.app.models import (
    Ambulance,
    AuditLog,
    DispatchRecord,
    Hospital,
    HospitalAuditHistory,
    HospitalDestinationDecision,
    HospitalMatchResult,
    HospitalPreAlert,
    HospitalRecommendation,
    HospitalResponse,
    MappedFacility,
)
from backend.app.services.dispatch_service import update_dispatch_operational_status
from backend.app.services.hospital_service import get_hospital_or_404
from backend.app.services.intelligence_service import get_or_build_incident_bundle
from backend.app.services.routing_service import estimate_road_route


def _utc_now() -> datetime:
    """Return current timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


def _build_hospital_matcher(settings: Optional[Settings] = None) -> HospitalMatchingEngine:
    """Instantiate HospitalMatchingEngine from settings."""
    cfg = settings or get_settings()
    return HospitalMatchingEngine(
        config=HospitalRankingConfig(
            stale_availability_seconds=cfg.hospital_availability_stale_seconds,
            weight_capability=cfg.hospital_weight_capability,
            weight_facility=cfg.hospital_weight_facility,
            weight_acceptance=cfg.hospital_weight_acceptance,
            weight_travel_time=cfg.hospital_weight_travel_time,
            weight_freshness=cfg.hospital_weight_freshness,
            weight_readiness=cfg.hospital_weight_readiness,
        )
    )


def _resolve_routing_origin(
    db: Session,
    incident_id: int,
    incident_lat: float,
    incident_lon: float,
) -> tuple[float, float, Optional[Ambulance], Optional[DispatchRecord], str]:
    """Use active dispatched/reserved ambulance GPS if available, else fall back to incident GPS."""
    active_dispatch = db.scalar(
        select(DispatchRecord)
        .where(
            DispatchRecord.incident_id == incident_id,
            DispatchRecord.status.in_(
                ["RESERVED", "DISPATCHED", "EN_ROUTE", "ARRIVED_AT_SCENE", "PATIENT_ONBOARD", "TRANSPORTING"]
            ),
        )
        .order_by(DispatchRecord.updated_at.desc())
    )
    if active_dispatch and active_dispatch.ambulance_id is not None:
        amb = db.get(Ambulance, active_dispatch.ambulance_id)
        if amb is not None and -90.0 <= amb.latitude <= 90.0 and -180.0 <= amb.longitude <= 180.0 and not (amb.latitude == 0.0 and amb.longitude == 0.0):
            return (
                amb.latitude,
                amb.longitude,
                amb,
                active_dispatch,
                f"Routed from assigned ambulance {amb.vehicle_number} ({amb.category}) location.",
            )
        return (
            incident_lat,
            incident_lon,
            amb,
            active_dispatch,
            "Assigned ambulance GPS unavailable/invalid; routed from incident location instead.",
        )

    return (
        incident_lat,
        incident_lon,
        None,
        None,
        "No ambulance currently assigned; routed from incident coordinates.",
    )


def recommend_hospitals_for_incident(
    db: Session,
    *,
    incident_id: int,
    requested_by: str = "system_operator",
    override_specialties: Optional[List[str]] = None,
    override_facilities: Optional[List[str]] = None,
    override_require_icu: Optional[bool] = None,
    override_reason: Optional[str] = None,
    settings: Optional[Settings] = None,
    matching_engine: Optional[HospitalMatchingEngine] = None,
) -> Dict[str, Any]:
    """Derive clinical hospital requirements, run Stage-A/B matching, and persist recommendation."""
    incident, intel, rec, _handover, assessments, _evidences = get_or_build_incident_bundle(
        db=db,
        incident_id=incident_id,
    )

    req_engine = HospitalRequirementEngine()
    requirement = req_engine.derive_requirement(
        incident_id=incident.id,
        urgency_flag=intel.urgency_flag,
        injury_concerns=intel.injury_concerns,
        missing_information=intel.missing_information,
        clinical_review_status=intel.clinical_review_status,
        patient_assessments=assessments,
        override_specialties=override_specialties,
        override_facilities=override_facilities,
        override_require_icu=override_require_icu,
        override_reason=override_reason,
    )

    origin_lat, origin_lon, _amb, _dispatch, origin_note = _resolve_routing_origin(
        db, incident.id, incident.latitude, incident.longitude
    )

    hospitals = list(db.scalars(select(Hospital).order_by(Hospital.id.asc())).all())
    rejected_hospital_ids = set(
        db.scalars(
            select(HospitalPreAlert.hospital_id).where(
                HospitalPreAlert.incident_id == incident.id,
                HospitalPreAlert.status == "REJECTED",
            )
        ).all()
    )

    matcher = matching_engine or _build_hospital_matcher(settings)
    summary = matcher.match(
        origin_lat=origin_lat,
        origin_lon=origin_lon,
        requirement=requirement,
        hospitals=hospitals,
        rejected_hospital_ids={int(x) for x in rejected_hospital_ids},
    )

    db.execute(delete(HospitalMatchResult).where(HospitalMatchResult.incident_id == incident.id))
    all_evals: List[EvaluatedHospital] = []
    if summary.recommended_hospital is not None:
        all_evals.append(summary.recommended_hospital)
    all_evals.extend(summary.alternative_hospitals)
    all_evals.extend(summary.excluded_hospitals)

    for cand in all_evals:
        db.add(
            HospitalMatchResult(
                incident_id=incident.id,
                hospital_id=cand.hospital_id,
                eligible=cand.eligible,
                rank_order=cand.rank_order,
                overall_score=cand.overall_score,
                capability_score=cand.capability_score,
                facility_score=cand.facility_score,
                acceptance_score=cand.acceptance_score,
                travel_time_score=cand.travel_time_score,
                freshness_score=cand.freshness_score,
                readiness_score=cand.readiness_score,
                route_distance_km=cand.route_distance_km,
                estimated_travel_time_min=cand.estimated_travel_time_min,
                travel_time_source=cand.travel_time_source,
                is_live_traffic=cand.is_live_traffic,
                availability_confidence=cand.availability_confidence,
                freshness_state=cand.freshness_state,
                exclusion_reasons=cand.exclusion_reasons,
                missing_information=cand.missing_information,
                explanation=cand.explanation,
                route_geometry=cand.route_geometry,
            )
        )

    eligible_hosp_ids = {c.hospital_id for c in all_evals if c.eligible}

    latest_alert = db.scalar(
        select(HospitalPreAlert)
        .where(HospitalPreAlert.incident_id == incident.id)
        .order_by(HospitalPreAlert.created_at.desc())
    )
    # Prevent stale/ineligible NOT_SENT draft alerts from remaining attached when destination is now ineligible
    if latest_alert is not None and latest_alert.status == "NOT_SENT" and latest_alert.hospital_id not in eligible_hosp_ids:
        latest_alert.status = "EXPIRED"
        db.add(
            HospitalAuditHistory(
                hospital_id=latest_alert.hospital_id,
                incident_id=incident.id,
                alert_id=latest_alert.id,
                action="PRE_ALERT_DRAFT_EXPIRED_INELIGIBLE",
                previous_status="NOT_SENT",
                new_status="EXPIRED",
                actor=requested_by,
                notes="Draft pre-alert automatically expired because destination hospital became ineligible or stale.",
            )
        )
        latest_alert = None

    valid_active_alert = (
        latest_alert
        if latest_alert is not None
        and (
            latest_alert.hospital_id in eligible_hosp_ids
            or latest_alert.status in {"PENDING", "ACKNOWLEDGED", "ACCEPTED", "CONDITIONALLY_ACCEPTED", "ARRIVAL_CONFIRMED"}
        )
        else None
    )

    payload = {
        "incident_id": incident.id,
        "status": "DESTINATION_SELECTED" if valid_active_alert is not None else summary.status,
        "incident_summary": rec.incident_summary,
        "injury_concern_summary": requirement.potential_concerns,
        "required_specialties": requirement.mandatory_specialties,
        "required_facilities": requirement.mandatory_facilities,
        "requirement_details": requirement.to_dict(),
        "recommended_hospital": summary.recommended_hospital.to_dict() if summary.recommended_hospital else None,
        "alternative_hospitals": [a.to_dict() for a in summary.alternative_hospitals],
        "excluded_hospitals": [e.to_dict() for e in summary.excluded_hospitals],
        "routing_origin_note": origin_note,
        "confidence_and_limitations": summary.confidence_and_limitations,
        "destination_approval_status": (
            "APPROVED_BY_DISPATCHER"
            if valid_active_alert is not None
            else (
                "PENDING_DISPATCHER_SELECTION"
                if summary.recommended_hospital is not None
                else "ESCALATED_NO_SUITABLE_HOSPITAL"
            )
        ),
        "hospital_response_status": valid_active_alert.status if valid_active_alert else "NOT_SENT",
        "selected_hospital_id": valid_active_alert.hospital_id if valid_active_alert is not None else None,
        "active_alert_id": valid_active_alert.id if valid_active_alert else None,
        "availability_ttl_seconds": (settings or get_settings()).hospital_availability_stale_seconds,
        "explanation_summary": summary.explanation_summary,
    }

    existing_rec = db.scalar(
        select(HospitalRecommendation).where(HospitalRecommendation.incident_id == incident.id)
    )
    if existing_rec is None:
        existing_rec = HospitalRecommendation(
            incident_id=incident.id,
            status=payload["status"],
            recommended_hospital_id=(
                summary.recommended_hospital.hospital_id if summary.recommended_hospital else None
            ),
            selected_hospital_id=payload["selected_hospital_id"],
            required_specialties=requirement.mandatory_specialties,
            required_facilities=requirement.mandatory_facilities,
            recommendation_payload=payload,
        )
        db.add(existing_rec)
        db.flush()
    else:
        existing_rec.status = payload["status"]
        existing_rec.recommended_hospital_id = (
            summary.recommended_hospital.hospital_id if summary.recommended_hospital else None
        )
        existing_rec.selected_hospital_id = payload["selected_hospital_id"]
        existing_rec.required_specialties = requirement.mandatory_specialties
        existing_rec.required_facilities = requirement.mandatory_facilities

    payload["recommendation_id"] = existing_rec.id
    existing_rec.recommendation_payload = payload

    db.add(
        HospitalAuditHistory(
            hospital_id=existing_rec.recommended_hospital_id,
            incident_id=incident.id,
            action="HOSPITAL_MATCHING_RUN",
            previous_status=None,
            new_status=summary.status,
            actor=requested_by,
            notes=summary.explanation_summary,
        )
    )
    db.add(
        AuditLog(
            entity_type="hospital_matching",
            entity_id=incident.id,
            action="HOSPITAL_RECOMMENDATION_GENERATED",
            details={
                "recommendation_id": existing_rec.id,
                "status": summary.status,
                "recommended_hospital_id": existing_rec.recommended_hospital_id,
            },
        )
    )
    db.commit()
    return payload


def get_hospital_recommendation(db: Session, incident_id: int) -> Dict[str, Any]:
    """Return latest HospitalRecommendation payload or generate on demand."""
    row = db.scalar(
        select(HospitalRecommendation).where(HospitalRecommendation.incident_id == incident_id)
    )
    if row is not None and row.recommendation_payload:
        payload = dict(row.recommendation_payload)
        payload["recommendation_id"] = row.id
        payload["status"] = row.status
        payload["selected_hospital_id"] = row.selected_hospital_id
        return payload
    return recommend_hospitals_for_incident(db=db, incident_id=incident_id)


def get_hospital_candidates(db: Session, incident_id: int) -> List[Dict[str, Any]]:
    """Return ranked eligible and excluded hospital candidates for an incident."""
    payload = get_hospital_recommendation(db=db, incident_id=incident_id)
    candidates: List[Dict[str, Any]] = []
    if payload.get("recommended_hospital"):
        candidates.append(payload["recommended_hospital"])
    candidates.extend(payload.get("alternative_hospitals") or [])
    candidates.extend(payload.get("excluded_hospitals") or [])
    return candidates


def _build_pre_alert_payload(
    db: Session,
    *,
    incident_id: int,
    hospital: Hospital,
    ambulance: Optional[Ambulance],
    eta_min: Optional[float],
    distance_km: Optional[float],
    travel_source: str,
) -> Dict[str, Any]:
    """Build structured pre-arrival notification packet from Modules 4 & 5."""
    incident, intel, _rec, handover, assessments, _evidences = get_or_build_incident_bundle(
        db=db,
        incident_id=incident_id,
    )
    latest_vitals = assessments[-1].vital_signs if assessments else None

    return {
        "incident_id": incident.id,
        "hospital_id": hospital.id,
        "hospital_name": hospital.name,
        "estimated_arrival_min": eta_min,
        "route_distance_km": distance_km,
        "travel_time_source": travel_source,
        "is_live_traffic": False,
        "ambulance_id": ambulance.id if ambulance else None,
        "ambulance_registration": ambulance.vehicle_number if ambulance else None,
        "ambulance_capability": ambulance.category if ambulance else None,
        "available_patient_information": handover.payload.get("available_patient_information"),
        "suspected_injury_concerns": intel.injury_concerns,
        "confirmed_observations": intel.confirmed_observations,
        "unverified_reports": intel.reported_observations,
        "available_vital_signs": latest_vitals,
        "missing_clinical_information": intel.missing_information,
        "required_hospital_specialties": handover.payload.get("suggested_hospital_specialties", []),
        "evidence_summary": handover.payload.get("evidence_source_summary"),
        "source_timestamps": {
            "incident_created_at": incident.created_at.isoformat(),
            "intelligence_updated_at": intel.updated_at.isoformat(),
        },
        "is_simulation": hospital.is_simulation or incident.simulation_mode,
    }


def select_destination_and_create_alert(
    db: Session,
    *,
    incident_id: int,
    hospital_id: int,
    actor: str,
    reason: Optional[str] = None,
    settings: Optional[Settings] = None,
) -> HospitalPreAlert:
    """Authorized dispatcher selects a destination hospital and prepares a DRAFT pre-alert (NOT_SENT)."""
    hosp = get_hospital_or_404(db, hospital_id)
    recommend_hospitals_for_incident(db=db, incident_id=incident_id, requested_by=actor, settings=settings)
    rec = db.scalar(select(HospitalRecommendation).where(HospitalRecommendation.incident_id == incident_id))
    assert rec is not None

    match_row = db.scalar(
        select(HospitalMatchResult)
        .where(HospitalMatchResult.incident_id == incident_id, HospitalMatchResult.hospital_id == hospital_id)
        .order_by(HospitalMatchResult.id.desc())
    )
    if match_row is None or not match_row.eligible:
        reasons = "; ".join(match_row.exclusion_reasons) if match_row else "Hospital not eligible under current clinical/readiness checks."
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Hospital '{hosp.name}' is ineligible: {reasons}",
        )

    # Duplicate pre-alert prevention for same (incident_id, hospital_id)
    existing_open = db.scalar(
        select(HospitalPreAlert).where(
            HospitalPreAlert.incident_id == incident_id,
            HospitalPreAlert.hospital_id == hospital_id,
            HospitalPreAlert.status.in_(["NOT_SENT", "PENDING", "ACKNOWLEDGED", "ACCEPTED", "CONDITIONALLY_ACCEPTED"]),
        )
    )
    if existing_open is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"An active pre-alert ('{existing_open.id}', status={existing_open.status}) already exists for hospital {hosp.name}.",
        )

    incident, _intel, _rec_obj, _handover, _assess, _evs = get_or_build_incident_bundle(db, incident_id)
    origin_lat, origin_lon, amb, active_dispatch, _note = _resolve_routing_origin(
        db, incident_id, incident.latitude, incident.longitude
    )
    route = estimate_road_route(origin_lat, origin_lon, hosp.latitude, hosp.longitude, settings=settings)

    alert_payload = _build_pre_alert_payload(
        db,
        incident_id=incident_id,
        hospital=hosp,
        ambulance=amb,
        eta_min=route.estimated_travel_time_min,
        distance_km=route.distance_km,
        travel_source=route.source,
    )

    alert = HospitalPreAlert(
        incident_id=incident_id,
        hospital_id=hosp.id,
        dispatch_id=active_dispatch.id if active_dispatch else None,
        ambulance_id=amb.id if amb else None,
        status="NOT_SENT",
        estimated_arrival_min=route.estimated_travel_time_min,
        payload=alert_payload,
    )
    db.add(alert)
    db.flush()

    rec.selected_hospital_id = hosp.id
    rec.status = "DESTINATION_SELECTED"
    if rec.recommendation_payload:
        rp = dict(rec.recommendation_payload)
        rp["status"] = "DESTINATION_SELECTED"
        rp["selected_hospital_id"] = hosp.id
        rp["active_alert_id"] = alert.id
        rp["destination_approval_status"] = "APPROVED_BY_DISPATCHER"
        rp["hospital_response_status"] = "NOT_SENT"
        rec.recommendation_payload = rp

    db.add(
        HospitalDestinationDecision(
            incident_id=incident_id,
            hospital_id=hosp.id,
            previous_hospital_id=None,
            decision_type="SELECTED",
            reason=reason,
            decided_by=actor,
            route_distance_km=route.distance_km,
            estimated_arrival_min=route.estimated_travel_time_min,
        )
    )
    db.add(
        HospitalAuditHistory(
            hospital_id=hosp.id,
            incident_id=incident_id,
            alert_id=alert.id,
            action="DESTINATION_SELECTED_PRE_ALERT_CREATED",
            previous_status=None,
            new_status="NOT_SENT",
            actor=actor,
            notes=reason,
        )
    )
    db.add(
        AuditLog(
            entity_type="hospital_coordination",
            entity_id=incident_id,
            action="HOSPITAL_DESTINATION_SELECTED",
            details={"hospital_id": hosp.id, "alert_id": alert.id, "actor": actor},
        )
    )
    db.commit()
    db.refresh(alert)
    return alert


def send_pre_alert(
    db: Session,
    *,
    alert_id: str,
    actor: str,
) -> HospitalPreAlert:
    """Transmit a NOT_SENT pre-alert (via simulation/configured adapter) and set PENDING."""
    alert = db.get(HospitalPreAlert, alert_id)
    if alert is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Hospital pre-alert '{alert_id}' not found.",
        )

    if alert.status != "NOT_SENT":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Pre-alert '{alert_id}' cannot be sent from status '{alert.status}' (duplicate send prevented).",
        )

    # Enforce rule: A pre-alert must NEVER be sent to an ineligible hospital
    incident, intel, _rec, _handover, assessments, _ev = get_or_build_incident_bundle(
        db=db, incident_id=alert.incident_id
    )
    target_hosp = get_hospital_or_404(db, alert.hospital_id)
    requirement = HospitalRequirementEngine().derive_requirement(
        incident_id=incident.id,
        urgency_flag=intel.urgency_flag,
        injury_concerns=intel.injury_concerns,
        missing_information=intel.missing_information,
        clinical_review_status=intel.clinical_review_status,
        patient_assessments=assessments,
    )
    matcher = _build_hospital_matcher()
    check_summary = matcher.match(
        origin_lat=incident.latitude,
        origin_lon=incident.longitude,
        requirement=requirement,
        hospitals=[target_hosp],
        rejected_hospital_ids=set(),
    )
    eval_target = check_summary.recommended_hospital
    if eval_target is None or not eval_target.eligible:
        excl = (
            "; ".join(check_summary.excluded_hospitals[0].exclusion_reasons)
            if check_summary.excluded_hospitals
            else "Hospital no longer meets mandatory clinical/readiness checks."
        )
        alert.status = "EXPIRED"
        db.add(
            HospitalAuditHistory(
                hospital_id=alert.hospital_id,
                incident_id=alert.incident_id,
                alert_id=alert.id,
                action="PRE_ALERT_SEND_BLOCKED_INELIGIBLE",
                previous_status="NOT_SENT",
                new_status="EXPIRED",
                actor=actor,
                notes=excl,
            )
        )
        db.add(
            AuditLog(
                entity_type="hospital_alert",
                entity_id=alert.incident_id,
                action="PRE_ALERT_SEND_BLOCKED_INELIGIBLE",
                details={"alert_id": alert.id, "hospital_id": alert.hospital_id, "reason": excl, "actor": actor},
            )
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot send pre-alert to ineligible hospital: {excl}",
        )

    now = _utc_now()
    alert.status = "PENDING"
    alert.sent_by = actor
    alert.sent_at = now
    alert.expires_at = now + timedelta(minutes=15)

    rec = db.scalar(select(HospitalRecommendation).where(HospitalRecommendation.incident_id == alert.incident_id))
    if rec is not None and rec.recommendation_payload:
        rp = dict(rec.recommendation_payload)
        rp["hospital_response_status"] = "PENDING"
        rec.recommendation_payload = rp

    db.add(
        HospitalAuditHistory(
            hospital_id=alert.hospital_id,
            incident_id=alert.incident_id,
            alert_id=alert.id,
            action="PRE_ALERT_SENT",
            previous_status="NOT_SENT",
            new_status="PENDING",
            actor=actor,
        )
    )
    db.add(
        AuditLog(
            entity_type="hospital_alert",
            entity_id=alert.incident_id,
            action="HOSPITAL_PRE_ALERT_SENT",
            details={"alert_id": alert.id, "hospital_id": alert.hospital_id, "actor": actor},
        )
    )
    db.commit()
    db.refresh(alert)
    return alert


def respond_to_pre_alert(
    db: Session,
    *,
    alert_id: str,
    response_status: str,
    actor: str,
    conditions: Optional[str] = None,
    reason: Optional[str] = None,
    settings: Optional[Settings] = None,
) -> HospitalPreAlert:
    """Record an authorized hospital response (ACKNOWLEDGED, ACCEPTED, CONDITIONALLY_ACCEPTED, REJECTED)."""
    alert = db.get(HospitalPreAlert, alert_id)
    if alert is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Hospital pre-alert '{alert_id}' not found.",
        )

    if alert.status not in {"PENDING", "ACKNOWLEDGED"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Pre-alert '{alert_id}' cannot receive a response while status is '{alert.status}'.",
        )

    now = _utc_now()
    if alert.expires_at is not None:
        exp_utc = alert.expires_at.replace(tzinfo=timezone.utc) if alert.expires_at.tzinfo is None else alert.expires_at.astimezone(timezone.utc)
        if exp_utc <= now:
            alert.status = "EXPIRED"
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Pre-alert '{alert_id}' has expired.",
            )

    prev_status = alert.status
    alert.status = response_status

    db.add(
        HospitalResponse(
            alert_id=alert.id,
            hospital_id=alert.hospital_id,
            response_status=response_status,
            responded_by=actor,
            conditions=conditions,
            reason=reason,
            responded_at=now,
        )
    )

    rec = db.scalar(select(HospitalRecommendation).where(HospitalRecommendation.incident_id == alert.incident_id))
    if rec is not None:
        if response_status in {"ACCEPTED", "CONDITIONALLY_ACCEPTED"}:
            rec.status = "DESTINATION_ACCEPTED"
        elif response_status == "REJECTED":
            rec.status = "DESTINATION_REJECTED_RECONSIDER"
            rec.selected_hospital_id = None
        if rec.recommendation_payload:
            rp = dict(rec.recommendation_payload)
            rp["status"] = rec.status
            rp["hospital_response_status"] = response_status
            rec.recommendation_payload = rp

    db.add(
        HospitalAuditHistory(
            hospital_id=alert.hospital_id,
            incident_id=alert.incident_id,
            alert_id=alert.id,
            action="HOSPITAL_RESPONSE_RECORDED",
            previous_status=prev_status,
            new_status=response_status,
            actor=actor,
            notes=reason or conditions,
        )
    )
    db.add(
        AuditLog(
            entity_type="hospital_alert",
            entity_id=alert.incident_id,
            action=f"HOSPITAL_PRE_ALERT_{response_status}",
            details={
                "alert_id": alert.id,
                "hospital_id": alert.hospital_id,
                "reason": reason,
                "conditions": conditions,
                "actor": actor,
            },
        )
    )
    db.commit()

    # When rejected, automatically re-evaluate alternatives with this hospital excluded
    if response_status == "REJECTED":
        recommend_hospitals_for_incident(
            db=db,
            incident_id=alert.incident_id,
            requested_by=actor,
            settings=settings,
        )

    db.refresh(alert)
    return alert


def change_destination(
    db: Session,
    *,
    incident_id: int,
    new_hospital_id: int,
    reason: str,
    actor: str,
    settings: Optional[Settings] = None,
) -> HospitalPreAlert:
    """Authorized destination change: supersedes prior open alert, recomputes route/ETA, and audits change."""
    rec = db.scalar(select(HospitalRecommendation).where(HospitalRecommendation.incident_id == incident_id))
    prev_hospital_id = rec.selected_hospital_id if rec else None
    if prev_hospital_id == new_hospital_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="new_hospital_id is already the selected destination.",
        )

    # Supersede any open alerts for this incident
    open_alerts = list(
        db.scalars(
            select(HospitalPreAlert).where(
                HospitalPreAlert.incident_id == incident_id,
                HospitalPreAlert.status.in_(["NOT_SENT", "PENDING", "ACKNOWLEDGED", "ACCEPTED", "CONDITIONALLY_ACCEPTED"]),
            )
        ).all()
    )
    for old_alert in open_alerts:
        old_status = old_alert.status
        old_alert.status = "EXPIRED"
        db.add(
            HospitalAuditHistory(
                hospital_id=old_alert.hospital_id,
                incident_id=incident_id,
                alert_id=old_alert.id,
                action="PRE_ALERT_SUPERSEDED_BY_DESTINATION_CHANGE",
                previous_status=old_status,
                new_status="EXPIRED",
                actor=actor,
                notes=reason,
            )
        )
    db.flush()

    new_alert = select_destination_and_create_alert(
        db=db,
        incident_id=incident_id,
        hospital_id=new_hospital_id,
        actor=actor,
        reason=reason,
        settings=settings,
    )

    # Record explicit DESTINATION_CHANGED decision referencing previous hospital
    db.add(
        HospitalDestinationDecision(
            incident_id=incident_id,
            hospital_id=new_hospital_id,
            previous_hospital_id=prev_hospital_id,
            decision_type="DESTINATION_CHANGED",
            reason=reason,
            decided_by=actor,
            route_distance_km=new_alert.payload.get("route_distance_km"),
            estimated_arrival_min=new_alert.estimated_arrival_min,
        )
    )
    db.commit()
    db.refresh(new_alert)
    return new_alert


def confirm_hospital_arrival(
    db: Session,
    *,
    incident_id: int,
    actor: str,
    notes: Optional[str] = None,
) -> Dict[str, Any]:
    """Confirm arrival only if destination pre-alert has been ACCEPTED or CONDITIONALLY_ACCEPTED."""
    rec = db.scalar(select(HospitalRecommendation).where(HospitalRecommendation.incident_id == incident_id))
    if rec is None or rec.selected_hospital_id is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Incident {incident_id} has no selected hospital destination.",
        )

    accepted_alert = db.scalar(
        select(HospitalPreAlert).where(
            HospitalPreAlert.incident_id == incident_id,
            HospitalPreAlert.hospital_id == rec.selected_hospital_id,
            HospitalPreAlert.status.in_(["ACCEPTED", "CONDITIONALLY_ACCEPTED"]),
        )
    )
    if accepted_alert is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot confirm arrival: destination hospital has not accepted the pre-alert.",
        )

    rec.status = "ARRIVAL_CONFIRMED"
    if rec.recommendation_payload:
        rp = dict(rec.recommendation_payload)
        rp["status"] = "ARRIVAL_CONFIRMED"
        rec.recommendation_payload = rp

    # Complete active dispatch if present
    active_dispatch = db.scalar(
        select(DispatchRecord).where(
            DispatchRecord.incident_id == incident_id,
            DispatchRecord.status.in_(
                ["RESERVED", "DISPATCHED", "EN_ROUTE", "ARRIVED_AT_SCENE", "PATIENT_ONBOARD", "TRANSPORTING"]
            ),
        )
    )
    if active_dispatch is not None:
        update_dispatch_operational_status(
            db=db,
            dispatch_id=active_dispatch.id,
            new_status="COMPLETED",
            actor=actor,
            notes=notes or "Hospital arrival confirmed",
        )

    db.add(
        HospitalDestinationDecision(
            incident_id=incident_id,
            hospital_id=rec.selected_hospital_id,
            decision_type="ARRIVAL_CONFIRMED",
            reason=notes,
            decided_by=actor,
        )
    )
    db.add(
        HospitalAuditHistory(
            hospital_id=rec.selected_hospital_id,
            incident_id=incident_id,
            alert_id=accepted_alert.id,
            action="HOSPITAL_ARRIVAL_CONFIRMED",
            previous_status=accepted_alert.status,
            new_status="ARRIVAL_CONFIRMED",
            actor=actor,
            notes=notes,
        )
    )
    db.commit()
    return {
        "incident_id": incident_id,
        "hospital_id": rec.selected_hospital_id,
        "status": "ARRIVAL_CONFIRMED",
        "alert_id": accepted_alert.id,
    }


def get_hospital_handover_packet(db: Session, incident_id: int) -> Dict[str, Any]:
    """Assemble final structured hospital handover combining Modules 4, 5, and 6."""
    incident, intel, _rec, handover, assessments, _evs = get_or_build_incident_bundle(db, incident_id)
    hosp_rec = db.scalar(
        select(HospitalRecommendation).where(HospitalRecommendation.incident_id == incident_id)
    )
    latest_alert = db.scalar(
        select(HospitalPreAlert)
        .where(HospitalPreAlert.incident_id == incident_id)
        .order_by(HospitalPreAlert.created_at.desc())
    )
    active_dispatch = db.scalar(
        select(DispatchRecord)
        .where(DispatchRecord.incident_id == incident_id)
        .order_by(DispatchRecord.created_at.desc())
    )

    selected_hospital = (
        db.get(Hospital, hosp_rec.selected_hospital_id)
        if hosp_rec and hosp_rec.selected_hospital_id
        else None
    )
    linked_osm = (
        db.scalar(
            select(MappedFacility).where(MappedFacility.linked_hospital_id == selected_hospital.id)
        )
        if selected_hospital is not None
        else None
    )
    from backend.app.services.real_geography_service import validate_and_describe_incident_location
    loc_ctx = validate_and_describe_incident_location(db, incident, reverse_geocode=False)

    verified_specs = (
        [
            sp.specialty_code
            for sp in selected_hospital.specialties
            if str(sp.verification_status).upper() == "VERIFIED_AVAILABLE"
        ]
        if selected_hospital
        else []
    )
    decisions = list(
        db.scalars(
            select(HospitalDestinationDecision)
            .where(HospitalDestinationDecision.incident_id == incident_id)
            .order_by(HospitalDestinationDecision.timestamp.desc())
        ).all()
    )

    assigned_ambulance = (
        db.get(Ambulance, active_dispatch.ambulance_id)
        if active_dispatch and active_dispatch.ambulance_id
        else None
    )

    packet = dict(handover.payload)
    packet["location_context"] = loc_ctx
    packet["ambulance_coordination"] = {
        "dispatch_id": active_dispatch.id if active_dispatch else None,
        "dispatch_status": active_dispatch.status if active_dispatch else "NOT_DISPATCHED",
        "ambulance_id": assigned_ambulance.id if assigned_ambulance else None,
        "vehicle_registration": assigned_ambulance.vehicle_number if assigned_ambulance else None,
        "ambulance_category": assigned_ambulance.category if assigned_ambulance else None,
        "data_origin": (
            "SIMULATION"
            if assigned_ambulance and assigned_ambulance.is_simulation
            else ("REGISTERED_OPERATIONAL" if assigned_ambulance else "UNASSIGNED")
        ),
    }
    packet["hospital_coordination"] = {
        "recommendation_id": hosp_rec.id if hosp_rec else None,
        "coordination_status": hosp_rec.status if hosp_rec else "NOT_MATCHED",
        "selected_hospital_id": selected_hospital.id if selected_hospital else None,
        "selected_hospital_name": selected_hospital.name if selected_hospital else None,
        "selected_hospital_data_source": selected_hospital.data_source if selected_hospital else None,
        "selected_hospital_osm_source_id": linked_osm.source_id if linked_osm else None,
        "selected_hospital_readiness": selected_hospital.readiness_status if selected_hospital else "UNKNOWN",
        "verified_specialties": verified_specs,
        "pre_alert_id": latest_alert.id if latest_alert else None,
        "pre_alert_status": latest_alert.status if latest_alert else "NOT_SENT",
        "estimated_arrival_min": latest_alert.estimated_arrival_min if latest_alert else None,
        "route_distance_km": (latest_alert.payload or {}).get("route_distance_km") if latest_alert else None,
        "dispatcher_decisions": [
            {
                "decision_type": d.decision_type,
                "reason": d.reason,
                "decided_by": d.decided_by,
                "decided_at": d.timestamp.isoformat() if d.timestamp else None,
            }
            for d in decisions
        ],
    }
    return packet
