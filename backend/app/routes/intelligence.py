"""Intelligence API router for evidence fusion, Fusion Replay, injury intelligence, recommendations, and handovers."""

from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from backend.app.config import get_settings
from backend.app.database import get_db
from backend.app.schemas.intelligence import (
    EmergencyHandoverResponse,
    EmergencyRecommendationResponse,
    FusionActionResponse,
    FusionProposalRead,
    FusionReplayResponse,
    FusionReviewRequest,
    FusionRunRequest,
    FusionRunResponse,
    IncidentIntelligenceResponse,
    ManualLinkRequest,
    PatientAssessmentInput,
    PatientAssessmentRead,
    UnmergeRequest,
)
from backend.app.services.intelligence_service import (
    approve_fusion_proposal,
    build_fusion_replay,
    get_fusion_proposal,
    get_or_build_incident_bundle,
    list_fusion_proposals,
    manual_link_evidences,
    reject_fusion_proposal,
    run_fusion_pipeline,
    serialize_group,
    serialize_proposal,
    submit_patient_assessment,
    unmerge_incident_evidence,
)
from backend.app.services.security import require_authorized_reviewer

router = APIRouter(prefix="/intelligence", tags=["Intelligence & Fusion"])


@router.post(
    "/fusion/run",
    response_model=FusionRunResponse,
    summary="Run multi-source evidence correlation and generate fusion proposals",
)
def run_fusion(
    payload: Optional[FusionRunRequest] = None,
    db: Session = Depends(get_db),
) -> FusionRunResponse:
    """Normalize eligible evidence, score pairs, and persist proposed fusion groups."""
    settings = get_settings()
    ev_ids = payload.evidence_ids if payload else None
    eligible_count, groups, proposals = run_fusion_pipeline(
        db=db,
        evidence_ids=ev_ids,
        settings=settings,
    )
    return FusionRunResponse(
        eligible_evidence_count=eligible_count,
        proposals_count=len(proposals),
        groups_count=len(groups),
        groups=[serialize_group(g) for g in groups],
        proposals=[serialize_proposal(db, p) for p in proposals],
    )


@router.get(
    "/fusion/proposals",
    response_model=List[FusionProposalRead],
    summary="List proposed evidence matches",
)
def get_fusion_proposals(
    classification: Optional[str] = Query(default=None),
    approval_status: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
) -> List[FusionProposalRead]:
    """Return proposed evidence correlation matches with explanations."""
    return list_fusion_proposals(
        db=db,
        classification=classification,
        approval_status=approval_status,
    )


@router.get(
    "/fusion/proposals/{proposal_id}",
    response_model=FusionProposalRead,
    summary="Retrieve full match explanation for a proposal",
)
def get_fusion_proposal_detail(
    proposal_id: str,
    db: Session = Depends(get_db),
) -> FusionProposalRead:
    """Return detailed correlation factors, missing fields, conflicts, and reviewer history."""
    return get_fusion_proposal(db=db, proposal_id=proposal_id)


@router.post(
    "/fusion/proposals/{proposal_id}/approve",
    response_model=FusionActionResponse,
    summary="Approve a proposed match and create/update linked Incident intelligence (authorized)",
)
def approve_proposal(
    proposal_id: str,
    payload: Optional[FusionReviewRequest] = None,
    actor: str = Depends(require_authorized_reviewer),
    db: Session = Depends(get_db),
) -> FusionActionResponse:
    """Authorize merging the proposal's correlated evidence into an Incident."""
    req = payload or FusionReviewRequest()
    proposal, group, incident, affected_ids = approve_fusion_proposal(
        db=db,
        proposal_id=proposal_id,
        actor=actor,
        reason=req.reason,
        latitude=req.latitude,
        longitude=req.longitude,
    )
    return FusionActionResponse(
        status="APPROVED",
        decision="APPROVED",
        proposal_id=proposal.id,
        fusion_group_id=group.id if group else None,
        incident_id=incident.id,
        affected_evidence_ids=affected_ids,
        message=f"Proposal approved; {len(affected_ids)} evidence record(s) linked to Incident #{incident.id}.",
    )


@router.post(
    "/fusion/proposals/{proposal_id}/reject",
    response_model=FusionActionResponse,
    summary="Reject a proposed match so events stay separate (authorized)",
)
def reject_proposal(
    proposal_id: str,
    payload: Optional[FusionReviewRequest] = None,
    actor: str = Depends(require_authorized_reviewer),
    db: Session = Depends(get_db),
) -> FusionActionResponse:
    """Reject a fusion match proposal and record reviewer audit history."""
    req = payload or FusionReviewRequest()
    proposal, group, affected_ids = reject_fusion_proposal(
        db=db,
        proposal_id=proposal_id,
        actor=actor,
        reason=req.reason,
    )
    return FusionActionResponse(
        status="REJECTED",
        decision="REJECTED",
        proposal_id=proposal.id,
        fusion_group_id=group.id if group else None,
        incident_id=None,
        affected_evidence_ids=affected_ids,
        message="Proposal rejected; evidence records remain separate.",
    )


@router.post(
    "/fusion/manual-link",
    response_model=FusionActionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Manually link evidence records into an Incident (authorized)",
)
def manual_link(
    payload: ManualLinkRequest,
    actor: str = Depends(require_authorized_reviewer),
    db: Session = Depends(get_db),
) -> FusionActionResponse:
    """Manually group specified evidence IDs into a new or existing Incident."""
    incident, affected_ids = manual_link_evidences(
        db=db,
        evidence_ids=payload.evidence_ids,
        actor=actor,
        reason=payload.reason,
        incident_id=payload.incident_id,
        latitude=payload.latitude,
        longitude=payload.longitude,
    )
    return FusionActionResponse(
        status="LINKED",
        decision="MANUAL_LINK",
        incident_id=incident.id,
        affected_evidence_ids=affected_ids,
        message=f"Manually linked {len(affected_ids)} evidence record(s) to Incident #{incident.id}.",
    )


@router.post(
    "/fusion/incidents/{incident_id}/unmerge",
    response_model=FusionActionResponse,
    summary="Unmerge previously linked evidence records from an Incident (authorized)",
)
def unmerge_evidence(
    incident_id: int,
    payload: Optional[UnmergeRequest] = None,
    actor: str = Depends(require_authorized_reviewer),
    db: Session = Depends(get_db),
) -> FusionActionResponse:
    """Detach specified or all evidence records from an Incident with full audit tracking."""
    req = payload or UnmergeRequest()
    incident, detached_ids = unmerge_incident_evidence(
        db=db,
        incident_id=incident_id,
        actor=actor,
        evidence_ids=req.evidence_ids,
        reason=req.reason,
    )
    return FusionActionResponse(
        status="UNMERGED",
        decision="UNMERGED",
        incident_id=incident.id,
        affected_evidence_ids=detached_ids,
        message=f"Unmerged {len(detached_ids)} evidence record(s) from Incident #{incident.id}.",
    )


@router.get(
    "/fusion/replay",
    response_model=FusionReplayResponse,
    summary="Retrieve structured Fusion Replay data for frontend inspection",
)
def get_fusion_replay(db: Session = Depends(get_db)) -> FusionReplayResponse:
    """Return correlated evidence timeline, scores, explanations, conflicts, and reviewer decisions."""
    groups, proposals = build_fusion_replay(db)
    return FusionReplayResponse(
        total_groups=len(groups),
        total_proposals=len(proposals),
        groups=groups,
        proposals=proposals,
    )


@router.get(
    "/incidents/{incident_id}",
    response_model=IncidentIntelligenceResponse,
    summary="Retrieve structured incident intelligence and injury concerns",
)
def get_incident_intelligence(
    incident_id: int,
    db: Session = Depends(get_db),
) -> IncidentIntelligenceResponse:
    """Return preliminary injury concerns, missing info, conflicts, and patient assessments."""
    incident, intel, _rec, _handover, assessments, replay_evidences = get_or_build_incident_bundle(
        db=db,
        incident_id=incident_id,
    )
    return IncidentIntelligenceResponse(
        incident_id=incident.id,
        incident_type=incident.incident_type,
        status=incident.status,
        priority=incident.priority,
        latitude=incident.latitude,
        longitude=incident.longitude,
        simulation_mode=incident.simulation_mode,
        urgency_flag=intel.urgency_flag,
        urgency_reasons=intel.urgency_reasons,
        injury_concerns=intel.injury_concerns,
        missing_information=intel.missing_information,
        conflicting_observations=intel.conflicting_observations,
        confirmed_observations=intel.confirmed_observations,
        reported_observations=intel.reported_observations,
        inferred_observations=intel.inferred_observations,
        clinical_review_status=intel.clinical_review_status,
        patient_assessments=[PatientAssessmentRead.model_validate(a) for a in assessments],
        contributing_evidences=replay_evidences,
        medical_safety_disclaimer=intel.medical_safety_disclaimer,
    )


@router.post(
    "/incidents/{incident_id}/assess",
    response_model=PatientAssessmentRead,
    status_code=status.HTTP_201_CREATED,
    summary="Submit or update authorized patient assessment information",
)
def assess_incident_patient(
    incident_id: int,
    payload: PatientAssessmentInput,
    actor: str = Depends(require_authorized_reviewer),
    db: Session = Depends(get_db),
) -> PatientAssessmentRead:
    """Record authorized responder clinical observations and refresh incident intelligence."""
    assessment = submit_patient_assessment(
        db=db,
        incident_id=incident_id,
        payload=payload,
        actor=actor,
    )
    return PatientAssessmentRead.model_validate(assessment)


@router.get(
    "/incidents/{incident_id}/recommendations",
    response_model=EmergencyRecommendationResponse,
    summary="Retrieve explainable emergency response recommendations",
)
def get_incident_recommendations(
    incident_id: int,
    db: Session = Depends(get_db),
) -> EmergencyRecommendationResponse:
    """Return generated emergency workflow recommendations with supporting rationales."""
    incident, _intel, rec, _handover, _assessments, _evs = get_or_build_incident_bundle(
        db=db,
        incident_id=incident_id,
    )
    return EmergencyRecommendationResponse(
        incident_id=incident.id,
        incident_summary=rec.incident_summary,
        urgency_flag=rec.urgency_flag,
        observed_information=rec.observed_information,
        potential_concerns=rec.potential_concerns,
        missing_information=rec.missing_information,
        uncertainty_notes=rec.uncertainty_notes,
        recommended_actions=rec.recommended_actions,
        suggested_ambulance_capability=rec.suggested_ambulance_capability,
        suggested_hospital_specialties=rec.suggested_hospital_specialties,
        medical_safety_disclaimer=rec.medical_safety_disclaimer,
    )


@router.get(
    "/incidents/{incident_id}/handover",
    response_model=EmergencyHandoverResponse,
    summary="Retrieve structured emergency handover record",
)
def get_incident_handover(
    incident_id: int,
    db: Session = Depends(get_db),
) -> EmergencyHandoverResponse:
    """Return structured emergency handover distinguishing confirmed, reported, inferred, and unknown info."""
    _incident, _intel, _rec, handover, _assessments, _evs = get_or_build_incident_bundle(
        db=db,
        incident_id=incident_id,
    )
    return EmergencyHandoverResponse(
        handover_id=handover.handover_id,
        incident_id=handover.incident_id,
        payload=handover.payload,
        created_at=handover.created_at,
        updated_at=handover.updated_at,
    )
