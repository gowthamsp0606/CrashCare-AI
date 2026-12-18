"""Service layer for multi-source evidence fusion, injury intelligence, recommendations, and handovers."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence, Tuple

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ai.emergency_recommendation import EmergencyRecommendationEngine
from ai.fusion_engine import (
    EvidenceFusionEngine,
    FusionConfig,
    FusionGroupProposal,
    MatchClassification,
    NormalizedEvidence,
    PairMatchResult,
)
from ai.injury_intelligence import (
    MEDICAL_SAFETY_DISCLAIMER,
    InjuryIntelligenceEngine,
    PreliminaryUrgencyFlag,
)
from backend.app.config import Settings, get_settings
from backend.app.models import (
    AuditLog,
    EmergencyHandoverRecord,
    EmergencyRecommendationRecord,
    Evidence,
    FusionDecision,
    FusionGroup,
    FusionProposal,
    Incident,
    IncidentIntelligence,
    PatientAssessment,
)
from backend.app.schemas.intelligence import (
    FusionDecisionRead,
    FusionGroupSummary,
    FusionProposalRead,
    FusionReplayEvidenceItem,
    PatientAssessmentInput,
)


def _utc_now() -> datetime:
    """Return current timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


def _build_fusion_engine(settings: Optional[Settings] = None) -> EvidenceFusionEngine:
    """Instantiate EvidenceFusionEngine from runtime configuration."""
    cfg = settings or get_settings()
    return EvidenceFusionEngine(
        FusionConfig(
            max_distance_meters=cfg.fusion_max_distance_meters,
            max_time_diff_seconds=cfg.fusion_max_time_diff_seconds,
            weight_geo=cfg.fusion_weight_geo,
            weight_time=cfg.fusion_weight_time,
            weight_category=cfg.fusion_weight_category,
            weight_quality=cfg.fusion_weight_quality,
            weight_corroboration=cfg.fusion_weight_corroboration,
            strong_threshold=cfg.fusion_strong_threshold,
            manual_review_threshold=cfg.fusion_manual_review_threshold,
        )
    )


def _to_replay_evidence(ev: Evidence) -> FusionReplayEvidenceItem:
    """Convert an ORM Evidence to a public-safe Fusion Replay item (no contact_info)."""
    return FusionReplayEvidenceItem(
        evidence_id=ev.evidence_id,
        db_id=ev.id,
        source_type=ev.source_type,
        source_timestamp=ev.event_timestamp,
        latitude=ev.latitude,
        longitude=ev.longitude,
        location_accuracy=ev.location_accuracy,
        event_category=ev.event_category,
        description=ev.description,
        confidence=ev.confidence,
        processing_status=ev.processing_status,
        is_simulation=ev.is_simulation,
    )


def _resolve_evidences_by_identifiers(db: Session, identifiers: Sequence[str]) -> List[Evidence]:
    """Resolve Evidence rows from UUID evidence_id strings or integer IDs."""
    resolved: List[Evidence] = []
    seen_ids = set()
    for raw_id in identifiers:
        ident = str(raw_id).strip()
        if ident.isdigit():
            ev = db.scalar(
                select(Evidence).where((Evidence.evidence_id == ident) | (Evidence.id == int(ident)))
            )
        else:
            ev = db.scalar(select(Evidence).where(Evidence.evidence_id == ident))
        if ev is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Evidence '{ident}' not found.",
            )
        if ev.id not in seen_ids:
            seen_ids.add(ev.id)
            resolved.append(ev)
    return resolved


def run_fusion_pipeline(
    db: Session,
    evidence_ids: Optional[Sequence[str]] = None,
    settings: Optional[Settings] = None,
) -> Tuple[int, List[FusionGroup], List[FusionProposal]]:
    """Run evidence correlation over eligible Evidence records and persist groups/proposals."""
    if evidence_ids:
        records = _resolve_evidences_by_identifiers(db, evidence_ids)
    else:
        records = list(
            db.scalars(
                select(Evidence)
                .where(Evidence.processing_status.notin_(["DUPLICATE", "REJECTED"]))
                .order_by(Evidence.event_timestamp.asc(), Evidence.id.asc())
            ).all()
        )

    engine = _build_fusion_engine(settings)
    _normalized, pair_results, group_proposals = engine.correlate(records)
    ev_by_uuid = {ev.evidence_id: ev for ev in records}

    # Index existing proposals by unordered pair (min_id, max_id) to keep re-runs idempotent
    existing_proposals = {
        (min(p.evidence_a_id, p.evidence_b_id), max(p.evidence_a_id, p.evidence_b_id)): p
        for p in db.scalars(select(FusionProposal)).all()
    }

    persisted_groups: List[FusionGroup] = []
    persisted_proposals: List[FusionProposal] = []
    pair_to_group: Dict[Tuple[int, int], FusionGroup] = {}

    for grp in group_proposals:
        contrib_sorted = sorted(grp.contributing_evidence_ids)
        # Reuse existing unreviewed group for the exact same evidence set if present
        existing_grp = None
        for candidate_grp in db.scalars(
            select(FusionGroup).where(FusionGroup.status == "PROPOSED")
        ).all():
            if sorted(candidate_grp.contributing_evidence_ids) == contrib_sorted:
                existing_grp = candidate_grp
                break

        grp_explanation = {
            "summary": grp.explanation_summary,
            "pair_count": len(grp.pair_matches),
        }
        if existing_grp is not None:
            existing_grp.classification = grp.classification.value
            existing_grp.overall_score = grp.overall_score
            existing_grp.conflicting_observations = grp.conflicting_observations
            existing_grp.missing_information = grp.missing_information
            existing_grp.explanation = grp_explanation
            existing_grp.is_simulation = grp.is_simulation
            db_grp = existing_grp
        else:
            db_grp = FusionGroup(
                status="PROPOSED",
                classification=grp.classification.value,
                overall_score=grp.overall_score,
                contributing_evidence_ids=contrib_sorted,
                conflicting_observations=grp.conflicting_observations,
                missing_information=grp.missing_information,
                explanation=grp_explanation,
                is_simulation=grp.is_simulation,
            )
            db.add(db_grp)
            db.flush()

        persisted_groups.append(db_grp)
        for p in grp.pair_matches:
            ev_a = ev_by_uuid[p.evidence_a_id]
            ev_b = ev_by_uuid[p.evidence_b_id]
            pair_key = (min(ev_a.id, ev_b.id), max(ev_a.id, ev_b.id))
            pair_to_group[pair_key] = db_grp

    for pair in pair_results:
        ev_a = ev_by_uuid[pair.evidence_a_id]
        ev_b = ev_by_uuid[pair.evidence_b_id]
        min_id, max_id = min(ev_a.id, ev_b.id), max(ev_a.id, ev_b.id)
        pair_key = (min_id, max_id)
        linked_grp = pair_to_group.get(pair_key)

        # Canonicalize: avoid flooding global scans with unrelated cross-city (>50km) or separate-incident noise
        is_cross_incident = (
            ev_a.incident_id is not None
            and ev_b.incident_id is not None
            and ev_a.incident_id != ev_b.incident_id
        )
        is_cross_city = pair.distance_meters is not None and pair.distance_meters > 50000.0
        if (
            evidence_ids is None
            and pair.classification.value == "KEEP_SEPARATE"
            and (is_cross_incident or is_cross_city)
            and pair_key not in existing_proposals
        ):
            continue

        existing_prop = existing_proposals.get(pair_key)
        if existing_prop is not None:
            if existing_prop.approval_status == "PENDING":
                existing_prop.evidence_a_id = min_id
                existing_prop.evidence_b_id = max_id
                existing_prop.fusion_group_id = linked_grp.id if linked_grp else None
                existing_prop.match_score = pair.match_score
                existing_prop.classification = pair.classification.value
                existing_prop.geographic_score = pair.geographic_score
                existing_prop.temporal_score = pair.temporal_score
                existing_prop.category_score = pair.category_score
                existing_prop.quality_score = pair.quality_score
                existing_prop.corroboration_score = pair.corroboration_score
                existing_prop.distance_meters = pair.distance_meters
                existing_prop.time_diff_seconds = pair.time_diff_seconds
                existing_prop.explanation = pair.explanation.to_dict()
                existing_prop.conflicting_observations = pair.explanation.conflicting_observations
                existing_prop.missing_information = pair.explanation.missing_fields
                existing_prop.is_simulation = ev_a.is_simulation or ev_b.is_simulation
            persisted_proposals.append(existing_prop)
        else:
            prop = FusionProposal(
                fusion_group_id=linked_grp.id if linked_grp else None,
                evidence_a_id=min_id,
                evidence_b_id=max_id,
                match_score=pair.match_score,
                classification=pair.classification.value,
                geographic_score=pair.geographic_score,
                temporal_score=pair.temporal_score,
                category_score=pair.category_score,
                quality_score=pair.quality_score,
                corroboration_score=pair.corroboration_score,
                distance_meters=pair.distance_meters,
                time_diff_seconds=pair.time_diff_seconds,
                explanation=pair.explanation.to_dict(),
                conflicting_observations=pair.explanation.conflicting_observations,
                missing_information=pair.explanation.missing_fields,
                approval_status="PENDING",
                is_simulation=ev_a.is_simulation or ev_b.is_simulation,
            )
            db.add(prop)
            db.flush()
            persisted_proposals.append(prop)

    db.add(
        AuditLog(
            entity_type="fusion",
            entity_id=None,
            action="FUSION_RUN_EXECUTED",
            details={
                "eligible_evidence_count": len(records),
                "groups_count": len(persisted_groups),
                "proposals_count": len(persisted_proposals),
            },
        )
    )
    db.commit()
    return len(records), persisted_groups, persisted_proposals


def serialize_proposal(db: Session, proposal: FusionProposal) -> FusionProposalRead:
    """Hydrate a FusionProposal with contributing evidence summaries and latest human decision."""
    ev_a = db.get(Evidence, proposal.evidence_a_id)
    ev_b = db.get(Evidence, proposal.evidence_b_id)
    contribs = [_to_replay_evidence(ev) for ev in (ev_a, ev_b) if ev is not None]

    latest_decision = db.scalar(
        select(FusionDecision)
        .where(FusionDecision.proposal_id == proposal.id)
        .order_by(FusionDecision.timestamp.desc(), FusionDecision.id.desc())
    )
    decision_read = (
        FusionDecisionRead.model_validate(latest_decision)
        if latest_decision is not None
        else None
    )

    return FusionProposalRead(
        proposal_id=proposal.id,
        fusion_group_id=proposal.fusion_group_id,
        match_score=proposal.match_score,
        classification=proposal.classification,
        geographic_score=proposal.geographic_score,
        temporal_score=proposal.temporal_score,
        category_score=proposal.category_score,
        quality_score=proposal.quality_score,
        corroboration_score=proposal.corroboration_score,
        distance_meters=proposal.distance_meters,
        time_diff_seconds=proposal.time_diff_seconds,
        approval_status=proposal.approval_status,
        matching_explanation=proposal.explanation,
        conflicting_observations=proposal.conflicting_observations,
        missing_information=proposal.missing_information,
        contributing_evidences=contribs,
        human_reviewer_decision=decision_read,
        is_simulation=proposal.is_simulation,
        created_at=proposal.created_at,
    )


def serialize_group(group: FusionGroup) -> FusionGroupSummary:
    """Convert FusionGroup ORM row to schema."""
    return FusionGroupSummary(
        group_id=group.id,
        incident_id=group.incident_id,
        status=group.status,
        classification=group.classification,
        overall_score=group.overall_score,
        contributing_evidence_ids=group.contributing_evidence_ids,
        conflicting_observations=group.conflicting_observations,
        missing_information=group.missing_information,
        explanation=group.explanation,
        is_simulation=group.is_simulation,
    )


def list_fusion_proposals(
    db: Session,
    *,
    classification: Optional[str] = None,
    approval_status: Optional[str] = None,
) -> List[FusionProposalRead]:
    """Return stored fusion proposals filtered optionally by classification and approval status."""
    stmt = select(FusionProposal).order_by(FusionProposal.match_score.desc(), FusionProposal.created_at.desc())
    if classification:
        stmt = stmt.where(FusionProposal.classification == classification.strip().upper())
    if approval_status:
        stmt = stmt.where(FusionProposal.approval_status == approval_status.strip().upper())
    rows = list(db.scalars(stmt).all())
    return [serialize_proposal(db, prop) for prop in rows]


def get_fusion_proposal(db: Session, proposal_id: str) -> FusionProposalRead:
    """Return a single fusion proposal with full explanation."""
    prop = db.get(FusionProposal, proposal_id)
    if prop is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Fusion proposal '{proposal_id}' not found.",
        )
    return serialize_proposal(db, prop)


def build_fusion_replay(db: Session) -> Tuple[List[FusionGroupSummary], List[FusionProposalRead]]:
    """Assemble full Fusion Replay data across groups and pairwise proposals."""
    groups = list(
        db.scalars(select(FusionGroup).order_by(FusionGroup.overall_score.desc(), FusionGroup.created_at.desc())).all()
    )
    proposals = list_fusion_proposals(db)
    return [serialize_group(g) for g in groups], proposals


def _resolve_incident_coordinates(
    evidences: Sequence[Evidence],
    fallback_lat: Optional[float],
    fallback_lon: Optional[float],
) -> Tuple[float, float]:
    """Compute incident coordinates from valid evidence GPS or explicit reviewer fallback."""
    coords = [
        (ev.latitude, ev.longitude)
        for ev in evidences
        if ev.latitude is not None and ev.longitude is not None
    ]
    if coords:
        avg_lat = round(sum(c[0] for c in coords) / len(coords), 6)
        avg_lon = round(sum(c[1] for c in coords) / len(coords), 6)
        return avg_lat, avg_lon

    if fallback_lat is not None and fallback_lon is not None:
        return fallback_lat, fallback_lon

    raise HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        detail="No evidence record has valid GPS coordinates; supply latitude and longitude to create the incident.",
    )


def approve_fusion_proposal(
    db: Session,
    *,
    proposal_id: str,
    actor: str,
    reason: Optional[str] = None,
    latitude: Optional[float] = None,
    longitude: Optional[float] = None,
) -> Tuple[FusionProposal, Optional[FusionGroup], Incident, List[str]]:
    """Approve a fusion proposal, link evidence into an Incident, and generate intelligence."""
    proposal = db.get(FusionProposal, proposal_id)
    if proposal is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Fusion proposal '{proposal_id}' not found.",
        )

    group = db.get(FusionGroup, proposal.fusion_group_id) if proposal.fusion_group_id else None

    # Gather all evidence records in the group (or just the pair)
    if group is not None and group.contributing_evidence_ids:
        evidences = _resolve_evidences_by_identifiers(db, group.contributing_evidence_ids)
    else:
        evidences = [
            ev for ev in (db.get(Evidence, proposal.evidence_a_id), db.get(Evidence, proposal.evidence_b_id))
            if ev is not None
        ]

    # Reuse existing linked incident if any member is already linked, otherwise create one
    existing_incident_ids = {ev.incident_id for ev in evidences if ev.incident_id is not None}
    if len(existing_incident_ids) > 1:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Evidences are already linked to different incidents; unmerge first before approving.",
        )

    if existing_incident_ids:
        incident = db.get(Incident, next(iter(existing_incident_ids)))
        assert incident is not None
    else:
        lat, lon = _resolve_incident_coordinates(evidences, latitude, longitude)
        # Derive coarse incident_type from highest-priority evidence category
        incident_type = evidences[0].event_category if evidences else "road_accident"
        incident = Incident(
            incident_type=incident_type,
            latitude=lat,
            longitude=lon,
            priority="MEDIUM",
            status="VERIFIED_BY_REVIEWER",
            simulation_mode=any(ev.is_simulation for ev in evidences),
        )
        db.add(incident)
        db.flush()

    affected_ids: List[str] = []
    for ev in evidences:
        ev.incident_id = incident.id
        ev.processing_status = "VERIFIED"
        affected_ids.append(ev.evidence_id)

    proposal.approval_status = "APPROVED"
    if group is not None:
        group.status = "APPROVED"
        group.incident_id = incident.id
        group.reviewed_by = actor
        group.reviewed_at = _utc_now()
        group.review_notes = reason
        # Mark all sibling proposals inside this approved group as APPROVED
        for sibling in group.proposals:
            if sibling.approval_status == "PENDING":
                sibling.approval_status = "APPROVED"

    decision = FusionDecision(
        proposal_id=proposal.id,
        fusion_group_id=group.id if group else None,
        decision="APPROVED",
        decided_by=actor,
        reason=reason,
        resulting_incident_id=incident.id,
    )
    db.add(decision)
    db.add(
        AuditLog(
            entity_type="incident",
            entity_id=incident.id,
            action="FUSION_PROPOSAL_APPROVED",
            details={
                "proposal_id": proposal.id,
                "fusion_group_id": group.id if group else None,
                "evidence_ids": affected_ids,
                "actor": actor,
                "reason": reason,
            },
        )
    )
    db.flush()

    refresh_incident_intelligence(db, incident.id, fusion_group_id=group.id if group else None)
    db.commit()
    return proposal, group, incident, affected_ids


def reject_fusion_proposal(
    db: Session,
    *,
    proposal_id: str,
    actor: str,
    reason: Optional[str] = None,
) -> Tuple[FusionProposal, Optional[FusionGroup], List[str]]:
    """Reject a proposed match so unrelated incidents remain separate."""
    proposal = db.get(FusionProposal, proposal_id)
    if proposal is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Fusion proposal '{proposal_id}' not found.",
        )

    group = db.get(FusionGroup, proposal.fusion_group_id) if proposal.fusion_group_id else None
    proposal.approval_status = "REJECTED"

    if group is not None:
        group.reviewed_by = actor
        group.reviewed_at = _utc_now()
        group.review_notes = reason
        if all(p.approval_status == "REJECTED" for p in group.proposals):
            group.status = "REJECTED"

    ev_a = db.get(Evidence, proposal.evidence_a_id)
    ev_b = db.get(Evidence, proposal.evidence_b_id)
    affected_ids = [ev.evidence_id for ev in (ev_a, ev_b) if ev is not None]

    decision = FusionDecision(
        proposal_id=proposal.id,
        fusion_group_id=group.id if group else None,
        decision="REJECTED",
        decided_by=actor,
        reason=reason,
        resulting_incident_id=None,
    )
    db.add(decision)
    db.add(
        AuditLog(
            entity_type="fusion",
            entity_id=None,
            action="FUSION_PROPOSAL_REJECTED",
            details={
                "proposal_id": proposal.id,
                "fusion_group_id": group.id if group else None,
                "evidence_ids": affected_ids,
                "actor": actor,
                "reason": reason,
            },
        )
    )
    db.commit()
    return proposal, group, affected_ids


def manual_link_evidences(
    db: Session,
    *,
    evidence_ids: Sequence[str],
    actor: str,
    reason: Optional[str] = None,
    incident_id: Optional[int] = None,
    latitude: Optional[float] = None,
    longitude: Optional[float] = None,
) -> Tuple[Incident, List[str]]:
    """Manually link one or more Evidence records to an Incident and generate intelligence."""
    evidences = _resolve_evidences_by_identifiers(db, evidence_ids)
    if not evidences:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No evidences provided.")

    if incident_id is not None:
        incident = db.get(Incident, incident_id)
        if incident is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Incident {incident_id} not found.",
            )
    else:
        lat, lon = _resolve_incident_coordinates(evidences, latitude, longitude)
        status_val = "NEEDS_VERIFICATION" if len(evidences) == 1 else "VERIFIED_BY_REVIEWER"
        incident = Incident(
            incident_type=evidences[0].event_category,
            latitude=lat,
            longitude=lon,
            priority="MEDIUM",
            status=status_val,
            simulation_mode=any(ev.is_simulation for ev in evidences),
        )
        db.add(incident)
        db.flush()

    affected_ids: List[str] = []
    for ev in evidences:
        ev.incident_id = incident.id
        if len(evidences) > 1:
            ev.processing_status = "VERIFIED"
        affected_ids.append(ev.evidence_id)

    db.add(
        FusionDecision(
            proposal_id=None,
            fusion_group_id=None,
            decision="MANUAL_LINK",
            decided_by=actor,
            reason=reason,
            resulting_incident_id=incident.id,
        )
    )
    db.add(
        AuditLog(
            entity_type="incident",
            entity_id=incident.id,
            action="EVIDENCES_MANUALLY_LINKED",
            details={
                "incident_id": incident.id,
                "evidence_ids": affected_ids,
                "actor": actor,
                "reason": reason,
            },
        )
    )
    db.flush()

    refresh_incident_intelligence(db, incident.id)
    db.commit()
    return incident, affected_ids


def unmerge_incident_evidence(
    db: Session,
    *,
    incident_id: int,
    actor: str,
    evidence_ids: Optional[Sequence[str]] = None,
    reason: Optional[str] = None,
) -> Tuple[Incident, List[str]]:
    """Detach specified (or all) Evidence records from an Incident with full audit history."""
    incident = db.get(Incident, incident_id)
    if incident is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Incident {incident_id} not found.",
        )

    linked = list(db.scalars(select(Evidence).where(Evidence.incident_id == incident_id)).all())
    if not linked:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Incident {incident_id} has no linked evidence records to unmerge.",
        )

    if evidence_ids:
        target_set = set(evidence_ids)
        to_detach = [
            ev for ev in linked
            if ev.evidence_id in target_set or str(ev.id) in target_set
        ]
    else:
        to_detach = linked

    if not to_detach:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="None of the specified evidence_ids are linked to this incident.",
        )

    detached_uuids: List[str] = []
    detached_db_ids: set[int] = set()
    for ev in to_detach:
        ev.incident_id = None
        ev.processing_status = "UNVERIFIED"
        detached_uuids.append(ev.evidence_id)
        detached_db_ids.add(ev.id)

    # Mark related fusion groups/proposals as UNMERGED
    for grp in db.scalars(select(FusionGroup).where(FusionGroup.incident_id == incident_id)).all():
        grp.status = "UNMERGED"
        grp.incident_id = None
        grp.reviewed_by = actor
        grp.reviewed_at = _utc_now()
        grp.review_notes = reason

    for prop in db.scalars(select(FusionProposal)).all():
        if prop.approval_status == "APPROVED" and (
            prop.evidence_a_id in detached_db_ids or prop.evidence_b_id in detached_db_ids
        ):
            prop.approval_status = "UNMERGED"

    db.add(
        FusionDecision(
            proposal_id=None,
            fusion_group_id=None,
            decision="UNMERGED",
            decided_by=actor,
            reason=reason,
            resulting_incident_id=incident.id,
        )
    )
    db.add(
        AuditLog(
            entity_type="incident",
            entity_id=incident.id,
            action="EVIDENCES_UNMERGED",
            details={
                "incident_id": incident.id,
                "detached_evidence_ids": detached_uuids,
                "actor": actor,
                "reason": reason,
            },
        )
    )

    remaining = [ev for ev in linked if ev.id not in detached_db_ids]
    if remaining:
        db.flush()
        refresh_incident_intelligence(db, incident.id)
    else:
        incident.status = "UNMERGED"

    db.commit()
    return incident, detached_uuids


def refresh_incident_intelligence(
    db: Session,
    incident_id: int,
    fusion_group_id: Optional[str] = None,
) -> IncidentIntelligence:
    """Compute and persist IncidentIntelligence, EmergencyRecommendationRecord, and Handover."""
    incident = db.get(Incident, incident_id)
    if incident is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Incident {incident_id} not found.",
        )

    linked_evidences = list(
        db.scalars(
            select(Evidence)
            .where(Evidence.incident_id == incident_id)
            .order_by(Evidence.event_timestamp.asc(), Evidence.id.asc())
        ).all()
    )
    assessments = list(
        db.scalars(
            select(PatientAssessment)
            .where(PatientAssessment.incident_id == incident_id)
            .order_by(PatientAssessment.assessment_timestamp.asc(), PatientAssessment.id.asc())
        ).all()
    )

    fusion_engine = _build_fusion_engine()
    normalized: List[NormalizedEvidence] = [fusion_engine.normalize_record(ev) for ev in linked_evidences]

    responder_dicts = [
        {
            "patient_reference": a.patient_reference,
            "consciousness_status": a.consciousness_status,
            "breathing_status": a.breathing_status,
            "major_visible_bleeding": a.major_visible_bleeding,
            "suspected_injury_areas": a.suspected_injury_areas,
            "entrapment_status": a.entrapment_status,
            "reported_symptoms": a.reported_symptoms,
            "vital_signs": a.vital_signs,
            "assessment_source": a.assessment_source,
            "assessment_timestamp": a.assessment_timestamp.isoformat(),
            "clinical_review_status": a.clinical_review_status,
        }
        for a in assessments
    ]

    injury_engine = InjuryIntelligenceEngine()
    injury_out = injury_engine.assess(normalized, responder_assessments=responder_dicts)

    # Update incident priority transparently based on preliminary urgency flag
    if injury_out.urgency_flag == PreliminaryUrgencyFlag.HIGH_PRIORITY_CLINICAL_REVIEW:
        incident.priority = "CRITICAL"
    elif injury_out.urgency_flag == PreliminaryUrgencyFlag.URGENT_ASSESSMENT_REQUIRED:
        incident.priority = "HIGH"

    rec_engine = EmergencyRecommendationEngine()
    rec_out = rec_engine.generate(
        incident_type=incident.incident_type,
        evidences=normalized,
        injury_output=injury_out,
    )

    audit_ids = list(
        db.scalars(
            select(AuditLog.id)
            .where(
                ((AuditLog.entity_type == "incident") & (AuditLog.entity_id == incident_id))
                | (AuditLog.entity_type == "evidence")
            )
            .order_by(AuditLog.id.desc())
            .limit(20)
        ).all()
    )
    event_time = (
        min((n.event_timestamp.value for n in normalized if n.event_timestamp.value is not None), default=incident.created_at)
    )
    handover_payload = rec_engine.build_structured_handover(
        incident_id=incident.id,
        latitude=incident.latitude,
        longitude=incident.longitude,
        event_time=event_time,
        evidences=normalized,
        injury_output=injury_out,
        recommendation_output=rec_out,
        audit_references=audit_ids,
    )

    # Upsert IncidentIntelligence
    intel_rec = db.scalar(select(IncidentIntelligence).where(IncidentIntelligence.incident_id == incident_id))
    concerns_dicts = [c.to_dict() for c in injury_out.concerns]
    if intel_rec is None:
        intel_rec = IncidentIntelligence(
            incident_id=incident.id,
            fusion_group_id=fusion_group_id,
            urgency_flag=injury_out.urgency_flag.value,
            urgency_reasons=injury_out.urgency_reasons,
            injury_concerns=concerns_dicts,
            missing_information=injury_out.missing_information,
            conflicting_observations=injury_out.conflicting_observations,
            confirmed_observations=injury_out.confirmed_observations,
            reported_observations=injury_out.reported_observations,
            inferred_observations=injury_out.inferred_observations,
            clinical_review_status=injury_out.patient_assessment.clinical_review_status,
            medical_safety_disclaimer=MEDICAL_SAFETY_DISCLAIMER,
        )
        db.add(intel_rec)
    else:
        if fusion_group_id is not None:
            intel_rec.fusion_group_id = fusion_group_id
        intel_rec.urgency_flag = injury_out.urgency_flag.value
        intel_rec.urgency_reasons = injury_out.urgency_reasons
        intel_rec.injury_concerns = concerns_dicts
        intel_rec.missing_information = injury_out.missing_information
        intel_rec.conflicting_observations = injury_out.conflicting_observations
        intel_rec.confirmed_observations = injury_out.confirmed_observations
        intel_rec.reported_observations = injury_out.reported_observations
        intel_rec.inferred_observations = injury_out.inferred_observations
        intel_rec.clinical_review_status = injury_out.patient_assessment.clinical_review_status

    # Upsert EmergencyRecommendationRecord
    rec_record = db.scalar(
        select(EmergencyRecommendationRecord).where(EmergencyRecommendationRecord.incident_id == incident_id)
    )
    actions_dicts = [a.to_dict() for a in rec_out.recommended_next_actions]
    if rec_record is None:
        rec_record = EmergencyRecommendationRecord(
            incident_id=incident.id,
            incident_summary=rec_out.incident_summary,
            urgency_flag=rec_out.urgency_flag,
            observed_information=rec_out.observed_information,
            potential_concerns=rec_out.potential_concerns,
            missing_information=rec_out.missing_information,
            uncertainty_notes=rec_out.uncertainty_notes,
            recommended_actions=actions_dicts,
            suggested_ambulance_capability=rec_out.suggested_ambulance_capability,
            suggested_hospital_specialties=rec_out.suggested_hospital_specialties,
            medical_safety_disclaimer=MEDICAL_SAFETY_DISCLAIMER,
        )
        db.add(rec_record)
    else:
        rec_record.incident_summary = rec_out.incident_summary
        rec_record.urgency_flag = rec_out.urgency_flag
        rec_record.observed_information = rec_out.observed_information
        rec_record.potential_concerns = rec_out.potential_concerns
        rec_record.missing_information = rec_out.missing_information
        rec_record.uncertainty_notes = rec_out.uncertainty_notes
        rec_record.recommended_actions = actions_dicts
        rec_record.suggested_ambulance_capability = rec_out.suggested_ambulance_capability
        rec_record.suggested_hospital_specialties = rec_out.suggested_hospital_specialties

    # Upsert EmergencyHandoverRecord
    handover_rec = db.scalar(
        select(EmergencyHandoverRecord).where(EmergencyHandoverRecord.incident_id == incident_id)
    )
    if handover_rec is None:
        handover_rec = EmergencyHandoverRecord(
            handover_id=handover_payload["handover_id"],
            incident_id=incident.id,
            payload=handover_payload,
        )
        db.add(handover_rec)
    else:
        handover_payload["handover_id"] = handover_rec.handover_id
        handover_rec.payload = handover_payload

    db.flush()
    return intel_rec


def submit_patient_assessment(
    db: Session,
    *,
    incident_id: int,
    payload: PatientAssessmentInput,
    actor: str,
) -> PatientAssessment:
    """Persist an authorized responder clinical assessment and refresh incident intelligence."""
    incident = db.get(Incident, incident_id)
    if incident is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Incident {incident_id} not found.",
        )

    missing: List[str] = []
    if payload.consciousness_status.upper() == "UNKNOWN":
        missing.append("Consciousness status")
    if payload.breathing_status.upper() == "UNKNOWN":
        missing.append("Breathing status")
    if payload.major_visible_bleeding.upper() == "UNKNOWN":
        missing.append("Major visible bleeding status")
    if payload.entrapment_status.upper() == "UNKNOWN":
        missing.append("Entrapment status")
    if payload.vital_signs is None:
        missing.append("Vital signs")

    assessment = PatientAssessment(
        incident_id=incident_id,
        patient_reference=payload.patient_reference,
        consciousness_status=payload.consciousness_status,
        breathing_status=payload.breathing_status,
        major_visible_bleeding=payload.major_visible_bleeding,
        suspected_injury_areas=payload.suspected_injury_areas,
        entrapment_status=payload.entrapment_status,
        reported_symptoms=payload.reported_symptoms,
        vital_signs=payload.vital_signs,
        assessment_source=payload.assessment_source,
        assessment_timestamp=_utc_now(),
        missing_information=missing,
        clinical_review_status=payload.clinical_review_status,
        notes=payload.notes,
    )
    db.add(assessment)
    db.flush()

    db.add(
        AuditLog(
            entity_type="patient_assessment",
            entity_id=assessment.id,
            action="CLINICAL_ASSESSMENT_RECORDED",
            details={
                "incident_id": incident_id,
                "patient_reference": payload.patient_reference,
                "actor": actor,
                "assessment_source": payload.assessment_source,
            },
        )
    )
    refresh_incident_intelligence(db, incident_id)
    db.commit()
    db.refresh(assessment)
    return assessment


def get_or_build_incident_bundle(
    db: Session,
    incident_id: int,
) -> Tuple[
    Incident,
    IncidentIntelligence,
    EmergencyRecommendationRecord,
    EmergencyHandoverRecord,
    List[PatientAssessment],
    List[FusionReplayEvidenceItem],
]:
    """Fetch complete incident intelligence bundle, building it on demand if absent."""
    incident = db.get(Incident, incident_id)
    if incident is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Incident {incident_id} not found.",
        )

    intel = db.scalar(select(IncidentIntelligence).where(IncidentIntelligence.incident_id == incident_id))
    rec = db.scalar(
        select(EmergencyRecommendationRecord).where(EmergencyRecommendationRecord.incident_id == incident_id)
    )
    handover = db.scalar(
        select(EmergencyHandoverRecord).where(EmergencyHandoverRecord.incident_id == incident_id)
    )
    if intel is None or rec is None or handover is None:
        refresh_incident_intelligence(db, incident_id)
        db.commit()
        intel = db.scalar(select(IncidentIntelligence).where(IncidentIntelligence.incident_id == incident_id))
        rec = db.scalar(
            select(EmergencyRecommendationRecord).where(EmergencyRecommendationRecord.incident_id == incident_id)
        )
        handover = db.scalar(
            select(EmergencyHandoverRecord).where(EmergencyHandoverRecord.incident_id == incident_id)
        )

    assert intel is not None and rec is not None and handover is not None
    assessments = list(
        db.scalars(
            select(PatientAssessment)
            .where(PatientAssessment.incident_id == incident_id)
            .order_by(PatientAssessment.assessment_timestamp.asc())
        ).all()
    )
    evidences = list(
        db.scalars(
            select(Evidence)
            .where(Evidence.incident_id == incident_id)
            .order_by(Evidence.event_timestamp.asc())
        ).all()
    )
    return incident, intel, rec, handover, assessments, [_to_replay_evidence(e) for e in evidences]
