"""Explainable Emergency Response Recommendation & Structured Handover Engine."""

from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence

from ai.fusion_engine import NormalizedEvidence
from ai.injury_intelligence import (
    MEDICAL_SAFETY_DISCLAIMER,
    InjuryAssessmentOutput,
    InjuryConcernCategory,
    PreliminaryUrgencyFlag,
)


@dataclass
class RecommendedAction:
    """Single explainable recommendation for dispatcher/clinical review (never autonomous dispatch)."""

    action: str
    priority: str
    rationale: str
    supporting_observations: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        """Serialize action."""
        return asdict(self)


@dataclass
class EmergencyRecommendationOutput:
    """Structured explainable emergency response recommendation."""

    incident_summary: str
    urgency_flag: str
    observed_information: List[str]
    potential_concerns: List[str]
    missing_information: List[str]
    uncertainty_notes: List[str]
    recommended_next_actions: List[RecommendedAction]
    suggested_ambulance_capability: str
    suggested_hospital_specialties: List[str]
    medical_safety_disclaimer: str = MEDICAL_SAFETY_DISCLAIMER

    def to_dict(self) -> Dict[str, Any]:
        """Serialize recommendation output."""
        return {
            "incident_summary": self.incident_summary,
            "urgency_flag": self.urgency_flag,
            "observed_information": list(self.observed_information),
            "potential_concerns": list(self.potential_concerns),
            "missing_information": list(self.missing_information),
            "uncertainty_notes": list(self.uncertainty_notes),
            "recommended_next_actions": [a.to_dict() for a in self.recommended_next_actions],
            "suggested_ambulance_capability": self.suggested_ambulance_capability,
            "suggested_hospital_specialties": list(self.suggested_hospital_specialties),
            "medical_safety_disclaimer": self.medical_safety_disclaimer,
        }


class EmergencyRecommendationEngine:
    """Combines fusion context and injury intelligence into explainable recommendations & handovers."""

    def generate(
        self,
        *,
        incident_type: str,
        evidences: Sequence[NormalizedEvidence],
        injury_output: InjuryAssessmentOutput,
        fusion_summary: Optional[str] = None,
    ) -> EmergencyRecommendationOutput:
        """Build an explainable recommendation without autonomously dispatching or diagnosing."""
        distinct_sources = sorted({ev.source_type for ev in evidences})
        observed = (
            list(injury_output.confirmed_observations)
            + list(injury_output.inferred_observations)
            + list(injury_output.reported_observations)
        )
        concerns_labels = [c.category.value for c in injury_output.concerns]

        uncertainty_notes: List[str] = []
        if len(distinct_sources) <= 1:
            uncertainty_notes.append(
                f"Evidence currently originates from a single source type ({', '.join(distinct_sources) or 'NONE'})."
            )
        if injury_output.conflicting_observations:
            uncertainty_notes.extend(injury_output.conflicting_observations)
        if injury_output.patient_assessment.clinical_review_status != "CLINICAL_REVIEW_RECORDED":
            uncertainty_notes.append(
                "No authorized responder clinical assessment has been recorded yet."
            )

        urgency = injury_output.urgency_flag
        actions: List[RecommendedAction] = []

        if urgency == PreliminaryUrgencyFlag.HIGH_PRIORITY_CLINICAL_REVIEW:
            incident_summary = (
                f"Potential serious {incident_type.replace('_', ' ')} requiring high-priority clinical review."
            )
            actions.append(
                RecommendedAction(
                    action="Request urgent clinical assessment",
                    priority="HIGH",
                    rationale=(
                        "High-priority warning observations were reported or recorded: "
                        + "; ".join(injury_output.urgency_reasons)
                    ),
                    supporting_observations=list(injury_output.urgency_reasons),
                )
            )
            actions.append(
                RecommendedAction(
                    action="Alert the emergency dispatcher for priority human review",
                    priority="HIGH",
                    rationale="Dispatcher review is needed to coordinate responders; CrashCare AI does not autonomously dispatch units.",
                    supporting_observations=observed[:3],
                )
            )
            actions.append(
                RecommendedAction(
                    action="Assess need for advanced or critical-care transport",
                    priority="HIGH",
                    rationale="Preliminary concern flags indicate potential serious trauma pending clinical verification.",
                    supporting_observations=concerns_labels,
                )
            )
            actions.append(
                RecommendedAction(
                    action="Identify a suitable trauma facility and prepare structured handover",
                    priority="MEDIUM",
                    rationale="Early notification allows receiving hospital teams to prepare upon clinical confirmation.",
                    supporting_observations=concerns_labels,
                )
            )
            suggested_amb = "ALS / Critical-Care Transport (advisory pending clinical review)"
        elif urgency == PreliminaryUrgencyFlag.URGENT_ASSESSMENT_REQUIRED:
            incident_summary = f"Potential {incident_type.replace('_', ' ')} requiring urgent responder assessment."
            actions.append(
                RecommendedAction(
                    action="Request urgent responder scene & clinical assessment",
                    priority="MEDIUM",
                    rationale="; ".join(injury_output.urgency_reasons),
                    supporting_observations=observed[:3],
                )
            )
            actions.append(
                RecommendedAction(
                    action="Alert emergency dispatcher to review correlated evidence",
                    priority="MEDIUM",
                    rationale=fusion_summary or "Multi-source evidence indicates a potential road incident.",
                    supporting_observations=observed[:3],
                )
            )
            suggested_amb = "ALS or BLS Unit for On-Scene Assessment (advisory)"
        elif urgency == PreliminaryUrgencyFlag.INSUFFICIENT_INFORMATION:
            incident_summary = (
                f"Unverified {incident_type.replace('_', ' ')} candidate with insufficient clinical/corroborating information."
            )
            actions.append(
                RecommendedAction(
                    action="Request secondary verification (additional CCTV, IoT, or dispatcher call)",
                    priority="MEDIUM",
                    rationale="Single unverified source is insufficient to confirm an emergency or patient injury.",
                    supporting_observations=observed[:2],
                )
            )
            actions.append(
                RecommendedAction(
                    action="Collect patient status and scene confirmation before committing critical-care resources",
                    priority="MEDIUM",
                    rationale="Missing fields: " + ", ".join(injury_output.missing_information),
                    supporting_observations=list(injury_output.missing_information),
                )
            )
            suggested_amb = "Pending Verification / Reconnaissance Assessment (advisory)"
        else:
            incident_summary = f"Reported {incident_type.replace('_', ' ')} under routine clinical review."
            actions.append(
                RecommendedAction(
                    action="Perform routine dispatcher and clinical review",
                    priority="LOW",
                    rationale="No high-priority trauma warning indicators were observed.",
                    supporting_observations=observed[:2],
                )
            )
            suggested_amb = "BLS Assessment Unit (advisory)"

        specialties = self._suggest_hospital_specialties(injury_output)

        return EmergencyRecommendationOutput(
            incident_summary=incident_summary,
            urgency_flag=urgency.value,
            observed_information=observed,
            potential_concerns=concerns_labels,
            missing_information=list(injury_output.missing_information),
            uncertainty_notes=uncertainty_notes,
            recommended_next_actions=actions,
            suggested_ambulance_capability=suggested_amb,
            suggested_hospital_specialties=specialties,
        )

    @staticmethod
    def _suggest_hospital_specialties(injury_output: InjuryAssessmentOutput) -> List[str]:
        """Suggest candidate hospital specialties for clinical review based on concern categories."""
        concerns = {c.category for c in injury_output.concerns}
        specialties: List[str] = ["Emergency Medicine"]

        if InjuryConcernCategory.POSSIBLE_HEAD_INJURY in concerns:
            specialties.extend(["Trauma Center", "Neurosurgery"])
        if InjuryConcernCategory.POSSIBLE_SPINAL_INJURY in concerns:
            specialties.extend(["Trauma Center", "Orthopedic / Spine Surgery"])
        if InjuryConcernCategory.POSSIBLE_CHEST_INJURY in concerns:
            specialties.extend(["Trauma Center", "Cardiothoracic / Trauma Surgery"])
        if InjuryConcernCategory.POSSIBLE_ABDOMINAL_INJURY in concerns or InjuryConcernCategory.POSSIBLE_SEVERE_BLEEDING in concerns:
            specialties.extend(["Trauma Center", "General / Trauma Surgery", "Blood Bank"])
        if InjuryConcernCategory.POSSIBLE_FRACTURE in concerns:
            specialties.append("Orthopedics")
        if InjuryConcernCategory.POSSIBLE_BURNS in concerns:
            specialties.append("Burn Unit")
        if InjuryConcernCategory.POSSIBLE_MULTIPLE_TRAUMA in concerns:
            specialties.extend(["Level 1 Trauma Center", "Critical Care / ICU"])

        # Deduplicate while preserving order
        seen = set()
        ordered: List[str] = []
        for item in specialties:
            if item not in seen:
                seen.add(item)
                ordered.append(item)
        return ordered

    def build_structured_handover(
        self,
        *,
        incident_id: int,
        latitude: Optional[float],
        longitude: Optional[float],
        event_time: Optional[datetime],
        evidences: Sequence[NormalizedEvidence],
        injury_output: InjuryAssessmentOutput,
        recommendation_output: EmergencyRecommendationOutput,
        audit_references: Sequence[int],
    ) -> Dict[str, Any]:
        """Assemble reusable Structured Emergency Handover distinguishing confirmed vs unverified data."""
        source_counts: Dict[str, int] = {}
        for ev in evidences:
            source_counts[ev.source_type] = source_counts.get(ev.source_type, 0) + 1

        return {
            "handover_id": str(uuid.uuid4()),
            "incident_id": incident_id,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "event_location": {
                "latitude": latitude,
                "longitude": longitude,
                "status": "REPORTED_OR_INFERRED" if latitude is not None else "UNKNOWN",
            },
            "event_time": event_time.isoformat() if event_time else None,
            "available_patient_information": injury_output.patient_assessment.to_dict(),
            "evidence_source_summary": {
                "total_evidence_count": len(evidences),
                "by_source": source_counts,
                "evidence_ids": [ev.evidence_id for ev in evidences],
                "contains_simulation_data": any(ev.is_simulation for ev in evidences),
            },
            "confirmed_observations": list(injury_output.confirmed_observations),
            "unverified_reports": list(injury_output.reported_observations),
            "inferred_observations": list(injury_output.inferred_observations),
            "conflicting_observations": list(injury_output.conflicting_observations),
            "potential_injury_concerns": [c.to_dict() for c in injury_output.concerns],
            "clinical_assessment_status": injury_output.patient_assessment.clinical_review_status,
            "missing_information": list(injury_output.missing_information),
            "preliminary_urgency_flags": [injury_output.urgency_flag.value],
            "suggested_ambulance_capability": recommendation_output.suggested_ambulance_capability,
            "suggested_hospital_specialties": list(recommendation_output.suggested_hospital_specialties),
            "recommendation_explanations": [
                a.to_dict() for a in recommendation_output.recommended_next_actions
            ],
            "audit_references": list(audit_references),
            "medical_safety_disclaimer": MEDICAL_SAFETY_DISCLAIMER,
        }
