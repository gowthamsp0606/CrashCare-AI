"""Hospital matching, destination coordination, pre-alert, and handover API router."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from backend.app.config import get_settings
from backend.app.database import get_db
from backend.app.models import HospitalPreAlert
from backend.app.schemas.hospital_coordination import (
    ChangeDestinationRequest,
    HospitalAlertRespondRequest,
    HospitalArrivalRequest,
    HospitalCandidateRead,
    HospitalPreAlertRead,
    HospitalRecommendationResponse,
    HospitalRecommendRequest,
    SelectDestinationRequest,
)
from backend.app.services.hospital_coordination_service import (
    change_destination,
    confirm_hospital_arrival,
    get_hospital_candidates,
    get_hospital_handover_packet,
    get_hospital_recommendation,
    recommend_hospitals_for_incident,
    respond_to_pre_alert,
    select_destination_and_create_alert,
    send_pre_alert,
)
from backend.app.services.real_geography_service import coordinate_incident_real_geography
from backend.app.services.security import require_authorized_reviewer

router = APIRouter(tags=["Hospital Matching & Pre-Alerts"])


@router.post(
    "/hospital-matching/incidents/{incident_id}/recommend",
    response_model=HospitalRecommendationResponse,
    summary="Generate capability-first hospital candidates for an incident",
)
def recommend_incident_hospitals(
    incident_id: int,
    payload: Optional[HospitalRecommendRequest] = None,
    db: Session = Depends(get_db),
) -> HospitalRecommendationResponse:
    """Derive clinical hospital requirements, run Stage-A/B matching, and route candidates."""
    settings = get_settings()
    req = payload or HospitalRecommendRequest()
    result = recommend_hospitals_for_incident(
        db=db,
        incident_id=incident_id,
        override_specialties=req.override_specialties,
        override_facilities=req.override_facilities,
        override_require_icu=req.require_icu,
        override_reason=req.override_reason,
        settings=settings,
    )
    return HospitalRecommendationResponse(**result)


@router.get(
    "/hospital-matching/incidents/{incident_id}/candidates",
    response_model=List[HospitalCandidateRead],
    summary="Retrieve ranked eligible and excluded hospitals",
)
def list_incident_hospital_candidates(
    incident_id: int,
    db: Session = Depends(get_db),
) -> List[HospitalCandidateRead]:
    """Return evaluated hospital candidates with verification, availability, and exclusion details."""
    rows = get_hospital_candidates(db=db, incident_id=incident_id)
    return [HospitalCandidateRead(**row) for row in rows]


@router.get(
    "/hospital-matching/incidents/{incident_id}/recommendation",
    response_model=HospitalRecommendationResponse,
    summary="Retrieve full hospital recommendation and explanation",
)
def read_incident_hospital_recommendation(
    incident_id: int,
    db: Session = Depends(get_db),
) -> HospitalRecommendationResponse:
    """Return structured hospital matching recommendation for an incident."""
    payload = get_hospital_recommendation(db=db, incident_id=incident_id)
    return HospitalRecommendationResponse(**payload)


@router.post(
    "/hospital-matching/incidents/{incident_id}/select",
    response_model=HospitalPreAlertRead,
    status_code=status.HTTP_201_CREATED,
    summary="Select destination hospital and prepare pre-alert (authorized)",
)
def select_incident_destination(
    incident_id: int,
    payload: SelectDestinationRequest,
    actor: str = Depends(require_authorized_reviewer),
    db: Session = Depends(get_db),
) -> HospitalPreAlert:
    """Authorize destination selection and generate a NOT_SENT pre-arrival notification."""
    settings = get_settings()
    return select_destination_and_create_alert(
        db=db,
        incident_id=incident_id,
        hospital_id=payload.hospital_id,
        actor=actor,
        reason=payload.reason,
        settings=settings,
    )


@router.post(
    "/hospital-alerts/{alert_id}/send",
    response_model=HospitalPreAlertRead,
    summary="Send a prepared hospital pre-alert (authorized)",
)
def send_hospital_pre_alert(
    alert_id: str,
    actor: str = Depends(require_authorized_reviewer),
    db: Session = Depends(get_db),
) -> HospitalPreAlert:
    """Send pre-arrival alert and transition status from NOT_SENT to PENDING."""
    return send_pre_alert(db=db, alert_id=alert_id, actor=actor)


@router.post(
    "/hospital-alerts/{alert_id}/respond",
    response_model=HospitalPreAlertRead,
    summary="Record an authorized hospital response to a pre-alert",
)
def respond_hospital_pre_alert(
    alert_id: str,
    payload: HospitalAlertRespondRequest,
    actor: str = Depends(require_authorized_reviewer),
    db: Session = Depends(get_db),
) -> HospitalPreAlert:
    """Record ACKNOWLEDGED, ACCEPTED, CONDITIONALLY_ACCEPTED, or REJECTED response."""
    settings = get_settings()
    return respond_to_pre_alert(
        db=db,
        alert_id=alert_id,
        response_status=payload.response_status,
        actor=actor,
        conditions=payload.conditions,
        reason=payload.reason,
        settings=settings,
    )


@router.get(
    "/hospital-alerts/{alert_id}",
    response_model=HospitalPreAlertRead,
    summary="Retrieve hospital pre-alert status and payload",
)
def read_hospital_pre_alert(
    alert_id: str,
    db: Session = Depends(get_db),
) -> HospitalPreAlert:
    """Return current pre-alert record."""
    alert = db.get(HospitalPreAlert, alert_id)
    if alert is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Hospital pre-alert '{alert_id}' not found.",
        )
    return alert


@router.post(
    "/hospital-matching/incidents/{incident_id}/change-destination",
    response_model=HospitalPreAlertRead,
    status_code=status.HTTP_201_CREATED,
    summary="Change incident destination hospital with audit reason (authorized)",
)
def change_incident_destination(
    incident_id: int,
    payload: ChangeDestinationRequest,
    actor: str = Depends(require_authorized_reviewer),
    db: Session = Depends(get_db),
) -> HospitalPreAlert:
    """Supersede previous pre-alert, recalculate route/ETA, and prepare new destination alert."""
    settings = get_settings()
    return change_destination(
        db=db,
        incident_id=incident_id,
        new_hospital_id=payload.new_hospital_id,
        reason=payload.reason,
        actor=actor,
        settings=settings,
    )


@router.post(
    "/hospital-matching/incidents/{incident_id}/arrival",
    summary="Confirm ambulance arrival at an accepted destination hospital (authorized)",
)
def confirm_incident_arrival(
    incident_id: int,
    payload: Optional[HospitalArrivalRequest] = None,
    actor: str = Depends(require_authorized_reviewer),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Confirm arrival only after hospital acceptance and complete active dispatch."""
    return confirm_hospital_arrival(
        db=db,
        incident_id=incident_id,
        actor=actor,
        notes=payload.notes if payload else None,
    )


@router.get(
    "/hospital-matching/incidents/{incident_id}/handover",
    summary="Retrieve final structured hospital handover packet",
)
def read_hospital_handover(
    incident_id: int,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Return combined Module 4+5+6 structured handover for clinical and hospital teams."""
    return get_hospital_handover_packet(db=db, incident_id=incident_id)


@router.get(
    "/hospital-matching/incidents/{incident_id}/real-geography",
    summary="Evaluate real nearby OpenStreetMap hospitals, OSRM routes, and verified capabilities for an incident",
)
def read_incident_real_geography_coordination(
    incident_id: int,
    delta_deg: Optional[float] = Query(default=None, gt=0.0, le=0.25),
    limit: Optional[int] = Query(default=None, ge=1, le=100),
    refresh_osm: bool = Query(default=False),
    reverse_geocode_incident: bool = Query(default=False),
    include_osrm_routes: bool = Query(default=True),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Run real-geography discovery, OSRM routing, and verified vs unknown capability evaluation."""
    return coordinate_incident_real_geography(
        db,
        incident_id=incident_id,
        delta_deg=delta_deg,
        limit=limit,
        refresh_osm=refresh_osm,
        reverse_geocode_incident=reverse_geocode_incident,
        include_osrm_routes=include_osrm_routes,
        settings=get_settings(),
    )


@router.post(
    "/hospital-matching/incidents/{incident_id}/reject",
    summary="Record authorized dispatcher rejection of a hospital recommendation",
)
def reject_incident_hospital_recommendation(
    incident_id: int,
    payload: Optional[SelectDestinationRequest] = None,
    reason: Optional[str] = Query(default=None),
    actor: str = Depends(require_authorized_reviewer),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Persist explicit dispatcher rejection decision and audit log without accepting any destination."""
    from backend.app.models import AuditLog, HospitalAuditHistory, HospitalDestinationDecision, HospitalRecommendation
    from sqlalchemy import select

    rec = db.scalar(select(HospitalRecommendation).where(HospitalRecommendation.incident_id == incident_id))
    final_reason = (payload.reason if payload and payload.reason else reason) or "Dispatcher rejected proposed hospital destination."
    hosp_id = payload.hospital_id if payload else (rec.recommended_hospital_id if rec else None)

    if rec is not None:
        rec.status = "DISPATCHER_REJECTED"
        if rec.recommendation_payload:
            rp = dict(rec.recommendation_payload)
            rp["destination_approval_status"] = "DISPATCHER_REJECTED"
            rec.recommendation_payload = rp

    if hosp_id is not None:
        db.add(
            HospitalDestinationDecision(
                incident_id=incident_id,
                hospital_id=hosp_id,
                decision_type="DISPATCHER_REJECTED",
                reason=final_reason,
                decided_by=actor,
            )
        )
        db.add(
            HospitalAuditHistory(
                hospital_id=hosp_id,
                incident_id=incident_id,
                action="DISPATCHER_RECOMMENDATION_REJECTED",
                previous_status=rec.status if rec else None,
                new_status="DISPATCHER_REJECTED",
                actor=actor,
                notes=final_reason,
            )
        )
    db.add(
        AuditLog(
            entity_type="hospital_recommendation",
            entity_id=incident_id,
            action="DISPATCHER_REJECTED_HOSPITAL_RECOMMENDATION",
            details={"hospital_id": hosp_id, "reason": final_reason, "actor": actor},
        )
    )
    db.commit()
    return {
        "incident_id": incident_id,
        "hospital_id": hosp_id,
        "status": "DISPATCHER_REJECTED",
        "reason": final_reason,
        "actor": actor,
    }
