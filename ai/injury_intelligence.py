"""Preliminary Injury Intelligence Engine (non-diagnostic clinical decision support)."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional, Sequence

from ai.fusion_engine import FieldState, NormalizedEvidence

MEDICAL_SAFETY_DISCLAIMER = (
    "PRELIMINARY WORKFLOW SUPPORT ONLY — NOT A MEDICAL DIAGNOSIS. "
    "CrashCare AI does not diagnose brain damage, internal bleeding, spinal injury, "
    "or cardiac conditions. All assessments and urgency flags require evaluation by "
    "qualified medical professionals."
)


class InjuryConcernCategory(str, Enum):
    """Preliminary injury concern categories (never confirmed diagnoses)."""

    POSSIBLE_HEAD_INJURY = "POSSIBLE_HEAD_INJURY"
    POSSIBLE_SPINAL_INJURY = "POSSIBLE_SPINAL_INJURY"
    POSSIBLE_CHEST_INJURY = "POSSIBLE_CHEST_INJURY"
    POSSIBLE_ABDOMINAL_INJURY = "POSSIBLE_ABDOMINAL_INJURY"
    POSSIBLE_FRACTURE = "POSSIBLE_FRACTURE"
    POSSIBLE_SEVERE_BLEEDING = "POSSIBLE_SEVERE_BLEEDING"
    POSSIBLE_BURNS = "POSSIBLE_BURNS"
    POSSIBLE_MULTIPLE_TRAUMA = "POSSIBLE_MULTIPLE_TRAUMA"
    UNKNOWN_INJURY = "UNKNOWN_INJURY"
    NO_INJURY_INFORMATION = "NO_INJURY_INFORMATION"


class PreliminaryUrgencyFlag(str, Enum):
    """Transparent workflow urgency flags (not medical triage decisions)."""

    HIGH_PRIORITY_CLINICAL_REVIEW = "HIGH_PRIORITY_CLINICAL_REVIEW"
    URGENT_ASSESSMENT_REQUIRED = "URGENT_ASSESSMENT_REQUIRED"
    INSUFFICIENT_INFORMATION = "INSUFFICIENT_INFORMATION"
    ROUTINE_REVIEW = "ROUTINE_REVIEW"


@dataclass
class InjuryConcernRecord:
    """Single preliminary injury concern tied strictly to supporting evidence."""

    category: InjuryConcernCategory
    supporting_observation: str
    source_type: str
    source_evidence_id: str
    timestamp: Optional[str]
    confidence: float
    uncertainty: str
    verification_state: str
    missing_clinical_information: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        """Serialize concern record."""
        data = asdict(self)
        data["category"] = self.category.value
        return data


@dataclass
class PatientAssessmentState:
    """Structured clinical information record preserving unknowns explicitly."""

    patient_reference: str
    consciousness_status: str = "UNKNOWN"
    breathing_status: str = "UNKNOWN"
    major_visible_bleeding: str = "UNKNOWN"
    suspected_injury_areas: List[str] = field(default_factory=list)
    entrapment_status: str = "UNKNOWN"
    reported_symptoms: List[str] = field(default_factory=list)
    vital_signs: Optional[Dict[str, Any]] = None
    assessment_source: str = "NO_CLINICAL_ASSESSMENT_RECORDED"
    assessment_timestamp: Optional[str] = None
    missing_information: List[str] = field(default_factory=list)
    clinical_review_status: str = "PENDING_CLINICAL_ASSESSMENT"

    def to_dict(self) -> Dict[str, Any]:
        """Serialize structured patient assessment."""
        return asdict(self)


@dataclass
class InjuryAssessmentOutput:
    """Complete preliminary injury intelligence output for an incident."""

    concerns: List[InjuryConcernRecord]
    patient_assessment: PatientAssessmentState
    urgency_flag: PreliminaryUrgencyFlag
    urgency_reasons: List[str]
    missing_information: List[str]
    conflicting_observations: List[str]
    confirmed_observations: List[str]
    reported_observations: List[str]
    inferred_observations: List[str]
    medical_safety_disclaimer: str = MEDICAL_SAFETY_DISCLAIMER

    def to_dict(self) -> Dict[str, Any]:
        """Serialize output to dictionary."""
        return {
            "concerns": [c.to_dict() for c in self.concerns],
            "patient_assessment": self.patient_assessment.to_dict(),
            "urgency_flag": self.urgency_flag.value,
            "urgency_reasons": list(self.urgency_reasons),
            "missing_information": list(self.missing_information),
            "conflicting_observations": list(self.conflicting_observations),
            "confirmed_observations": list(self.confirmed_observations),
            "reported_observations": list(self.reported_observations),
            "inferred_observations": list(self.inferred_observations),
            "medical_safety_disclaimer": self.medical_safety_disclaimer,
        }


class InjuryIntelligenceEngine:
    """Rules-based preliminary injury concern and missing-info engine."""

    BASE_MISSING_CLINICAL_INFO = [
        "Actual consciousness assessment (e.g. AVPU/GCS by responder)",
        "Breathing status assessment",
        "Vital signs (only from authorized responders)",
        "Responder clinical assessment",
    ]

    def assess(
        self,
        evidences: Sequence[NormalizedEvidence],
        responder_assessments: Optional[Sequence[Dict[str, Any]]] = None,
    ) -> InjuryAssessmentOutput:
        """Assess preliminary injury concerns strictly from present observations."""
        concerns: List[InjuryConcernRecord] = []
        confirmed_obs: List[str] = []
        reported_obs: List[str] = []
        inferred_obs: List[str] = []
        conflicting_obs: List[str] = []
        high_priority_triggers: List[str] = []

        # Default patient state with UNKNOWNs — never fabricated
        patient = PatientAssessmentState(patient_reference="PATIENT-PRIMARY-UNKNOWN")

        witness_cues_seen: Dict[str, List[NormalizedEvidence]] = {}
        collision_signals = 0

        for ev in evidences:
            ts_str = ev.event_timestamp.value.isoformat() if ev.event_timestamp.value else None

            if ev.source_type == "CCTV":
                cls_name = ev.extracted_observations.get("classification") or ev.event_category.value
                obs_msg = f"CCTV candidate ({cls_name}, conf={ev.confidence:.2f})"
                if ev.processing_status == "VERIFIED":
                    confirmed_obs.append(obs_msg)
                else:
                    inferred_obs.append(obs_msg)
                if ev.canonical_family in {"collision", "pedestrian_impact", "rollover"}:
                    collision_signals += 1

            elif ev.source_type == "IOT":
                impact = ev.extracted_observations.get("impact_magnitude")
                emergency_btn = bool(ev.extracted_observations.get("emergency_button", False))
                obs_msg = (
                    f"IoT telemetry from {ev.device_id or 'unknown device'} "
                    f"(category={ev.event_category.value}, impact={impact}, emergency_btn={emergency_btn})"
                )
                if ev.processing_status == "VERIFIED":
                    confirmed_obs.append(obs_msg)
                else:
                    inferred_obs.append(obs_msg)

                if ev.canonical_family in {"collision", "emergency_sos"}:
                    collision_signals += 1
                if emergency_btn:
                    high_priority_triggers.append("IoT manual emergency/SOS button activated.")

            elif ev.source_type == "WITNESS":
                desc = ev.description.value or ev.event_category.value
                obs_msg = f"Witness report ({ev.evidence_id}): {desc}"
                if ev.processing_status == "VERIFIED":
                    confirmed_obs.append(obs_msg)
                else:
                    reported_obs.append(obs_msg)

                cues: List[str] = ev.extracted_observations.get("reported_cues") or []
                for cue in cues:
                    witness_cues_seen.setdefault(cue, []).append(ev)

                if ev.canonical_family in {"collision", "pedestrian_impact", "rollover", "fire_or_burn"}:
                    collision_signals += 1

        # Detect conflicting witness clinical observations (do not discard either side)
        severe_cues = {"unconscious", "abnormal_breathing", "bleeding", "entrapment"}
        if "conscious_stable" in witness_cues_seen and any(c in witness_cues_seen for c in severe_cues):
            conflicting_obs.append(
                "Conflicting witness observations: one witness reported a conscious/stable person "
                "while another reported severe symptoms/unresponsiveness."
            )

        # Map actual witness-reported cues to preliminary concerns (never medical diagnoses!)
        if "unconscious" in witness_cues_seen:
            ev = witness_cues_seen["unconscious"][0]
            patient.consciousness_status = "REPORTED_UNCONSCIOUS_UNVERIFIED"
            patient.reported_symptoms.append("Reported unconsciousness / unresponsiveness")
            patient.suspected_injury_areas.append("Head / Neurological (unverified witness report)")
            high_priority_triggers.append("Witness reported unconsciousness/unresponsiveness.")
            concerns.append(
                InjuryConcernRecord(
                    category=InjuryConcernCategory.POSSIBLE_HEAD_INJURY,
                    supporting_observation=ev.description.value or "Witness reported unresponsiveness",
                    source_type=ev.source_type,
                    source_evidence_id=ev.evidence_id,
                    timestamp=ev.event_timestamp.value.isoformat() if ev.event_timestamp.value else None,
                    confidence=round(min(0.65, ev.confidence), 3),
                    uncertainty="Unverified witness report; cannot confirm consciousness or intracranial injury without clinical exam.",
                    verification_state=FieldState.CONFLICTING.value if conflicting_obs else FieldState.UNVERIFIED.value,
                    missing_clinical_information=list(self.BASE_MISSING_CLINICAL_INFO),
                )
            )

        if "abnormal_breathing" in witness_cues_seen:
            ev = witness_cues_seen["abnormal_breathing"][0]
            patient.breathing_status = "REPORTED_ABNORMAL_UNVERIFIED"
            patient.reported_symptoms.append("Reported abnormal or difficult breathing")
            patient.suspected_injury_areas.append("Airway / Chest (unverified witness report)")
            high_priority_triggers.append("Witness reported abnormal breathing.")
            concerns.append(
                InjuryConcernRecord(
                    category=InjuryConcernCategory.POSSIBLE_CHEST_INJURY,
                    supporting_observation=ev.description.value or "Witness reported abnormal breathing",
                    source_type=ev.source_type,
                    source_evidence_id=ev.evidence_id,
                    timestamp=ev.event_timestamp.value.isoformat() if ev.event_timestamp.value else None,
                    confidence=round(min(0.60, ev.confidence), 3),
                    uncertainty="Unverified witness observation; respiratory status requires clinical assessment.",
                    verification_state=FieldState.UNVERIFIED.value,
                    missing_clinical_information=["Airway & respiratory assessment", "Oxygen saturation / vital signs"],
                )
            )

        if "bleeding" in witness_cues_seen:
            ev = witness_cues_seen["bleeding"][0]
            patient.major_visible_bleeding = "REPORTED_VISIBLE_BLEEDING_UNVERIFIED"
            patient.reported_symptoms.append("Reported visible bleeding")
            high_priority_triggers.append("Witness reported visible bleeding.")
            concerns.append(
                InjuryConcernRecord(
                    category=InjuryConcernCategory.POSSIBLE_SEVERE_BLEEDING,
                    supporting_observation=ev.description.value or "Witness reported bleeding",
                    source_type=ev.source_type,
                    source_evidence_id=ev.evidence_id,
                    timestamp=ev.event_timestamp.value.isoformat() if ev.event_timestamp.value else None,
                    confidence=round(min(0.65, ev.confidence), 3),
                    uncertainty="Bleeding volume/severity unknown without direct responder inspection.",
                    verification_state=FieldState.UNVERIFIED.value,
                    missing_clinical_information=["Bleeding source & severity assessment", "Vital signs"],
                )
            )

        if "entrapment" in witness_cues_seen:
            ev = witness_cues_seen["entrapment"][0]
            patient.entrapment_status = "REPORTED_ENTRAPMENT_UNVERIFIED"
            patient.reported_symptoms.append("Reported occupant entrapment")
            high_priority_triggers.append("Witness reported entrapment.")
            concerns.append(
                InjuryConcernRecord(
                    category=InjuryConcernCategory.POSSIBLE_MULTIPLE_TRAUMA,
                    supporting_observation=ev.description.value or "Witness reported entrapment",
                    source_type=ev.source_type,
                    source_evidence_id=ev.evidence_id,
                    timestamp=ev.event_timestamp.value.isoformat() if ev.event_timestamp.value else None,
                    confidence=round(min(0.60, ev.confidence), 3),
                    uncertainty="Entrapment raises concern for multi-region trauma; actual injuries unconfirmed.",
                    verification_state=FieldState.UNVERIFIED.value,
                    missing_clinical_information=list(self.BASE_MISSING_CLINICAL_INFO),
                )
            )

        cue_to_category = [
            ("head", InjuryConcernCategory.POSSIBLE_HEAD_INJURY, "Head"),
            ("spine_neck_back", InjuryConcernCategory.POSSIBLE_SPINAL_INJURY, "Neck / Spine"),
            ("chest", InjuryConcernCategory.POSSIBLE_CHEST_INJURY, "Chest"),
            ("abdomen", InjuryConcernCategory.POSSIBLE_ABDOMINAL_INJURY, "Abdomen"),
            ("fracture", InjuryConcernCategory.POSSIBLE_FRACTURE, "Extremities / Skeletal"),
            ("burns", InjuryConcernCategory.POSSIBLE_BURNS, "Burns / Thermal"),
        ]
        existing_cats = {c.category for c in concerns}
        for cue_key, category, area_label in cue_to_category:
            if cue_key in witness_cues_seen and category not in existing_cats:
                ev = witness_cues_seen[cue_key][0]
                if area_label not in patient.suspected_injury_areas:
                    patient.suspected_injury_areas.append(f"{area_label} (reported)")
                concerns.append(
                    InjuryConcernRecord(
                        category=category,
                        supporting_observation=ev.description.value or f"Witness mentioned {cue_key}",
                        source_type=ev.source_type,
                        source_evidence_id=ev.evidence_id,
                        timestamp=ev.event_timestamp.value.isoformat() if ev.event_timestamp.value else None,
                        confidence=round(min(0.58, ev.confidence), 3),
                        uncertainty="Reported by unverified witness; clinical assessment required.",
                        verification_state=FieldState.UNVERIFIED.value,
                        missing_clinical_information=list(self.BASE_MISSING_CLINICAL_INFO),
                    )
                )
                existing_cats.add(category)

        # Incorporate authorized responder clinical assessments if supplied
        if responder_assessments:
            latest = responder_assessments[-1]
            patient.patient_reference = latest.get("patient_reference", patient.patient_reference)
            patient.consciousness_status = latest.get("consciousness_status", patient.consciousness_status)
            patient.breathing_status = latest.get("breathing_status", patient.breathing_status)
            patient.major_visible_bleeding = latest.get("major_visible_bleeding", patient.major_visible_bleeding)
            patient.entrapment_status = latest.get("entrapment_status", patient.entrapment_status)
            if latest.get("suspected_injury_areas"):
                patient.suspected_injury_areas = list(latest["suspected_injury_areas"])
            if latest.get("reported_symptoms"):
                patient.reported_symptoms = list(latest["reported_symptoms"])
            if latest.get("vital_signs") is not None:
                patient.vital_signs = dict(latest["vital_signs"])
            patient.assessment_source = latest.get("assessment_source", "AUTHORIZED_RESPONDER")
            patient.assessment_timestamp = latest.get("assessment_timestamp") or datetime.now(timezone.utc).isoformat()
            patient.clinical_review_status = latest.get("clinical_review_status", "CLINICAL_REVIEW_RECORDED")

            confirmed_obs.append(
                f"Authorized clinical assessment recorded by {patient.assessment_source}."
            )
            # Trigger high-priority review if responder documented critical findings
            if str(patient.consciousness_status).upper() in {"UNRESPONSIVE", "UNCONSCIOUS", "CRITICAL"}:
                high_priority_triggers.append("Responder documented unresponsive/critical consciousness status.")
                if InjuryConcernCategory.POSSIBLE_HEAD_INJURY not in {c.category for c in concerns}:
                    concerns.append(
                        InjuryConcernRecord(
                            category=InjuryConcernCategory.POSSIBLE_HEAD_INJURY,
                            supporting_observation=f"Responder recorded consciousness_status={patient.consciousness_status}",
                            source_type="RESPONDER_ASSESSMENT",
                            source_evidence_id="CLINICAL-ASSESSMENT",
                            timestamp=patient.assessment_timestamp,
                            confidence=0.80,
                            uncertainty="Preliminary clinical concern; requires definitive hospital evaluation.",
                            verification_state=FieldState.VERIFIED.value,
                            missing_clinical_information=[],
                        )
                    )
            if str(patient.breathing_status).upper() in {"ABNORMAL", "ABSENT", "DISTRESS"}:
                high_priority_triggers.append("Responder documented abnormal breathing status.")
            if str(patient.major_visible_bleeding).upper() in {"SEVERE", "YES", "PRESENT"}:
                high_priority_triggers.append("Responder documented visible bleeding.")
            if str(patient.entrapment_status).upper() in {"TRAPPED", "YES", "CONFIRMED"}:
                high_priority_triggers.append("Responder documented occupant entrapment.")

        # If multiple distinct anatomical trauma concerns exist, add POSSIBLE_MULTIPLE_TRAUMA
        anatomical_concerns = {
            c.category for c in concerns
            if c.category not in {
                InjuryConcernCategory.POSSIBLE_MULTIPLE_TRAUMA,
                InjuryConcernCategory.UNKNOWN_INJURY,
                InjuryConcernCategory.NO_INJURY_INFORMATION,
            }
        }
        if len(anatomical_concerns) >= 2 and InjuryConcernCategory.POSSIBLE_MULTIPLE_TRAUMA not in {c.category for c in concerns}:
            concerns.append(
                InjuryConcernRecord(
                    category=InjuryConcernCategory.POSSIBLE_MULTIPLE_TRAUMA,
                    supporting_observation=(
                        "Multiple preliminary concern categories identified across available evidence: "
                        + ", ".join(sorted(c.value for c in anatomical_concerns))
                    ),
                    source_type="MULTI_SOURCE_SYNTHESIS",
                    source_evidence_id="COMBINED",
                    timestamp=datetime.now(timezone.utc).isoformat(),
                    confidence=0.60,
                    uncertainty="Reflects multiple reported/observed concerns; requires full trauma evaluation.",
                    verification_state=FieldState.INFERRED.value,
                    missing_clinical_information=list(self.BASE_MISSING_CLINICAL_INFO),
                )
            )

        # If NO injury observations exist at all: never invent injuries!
        if not concerns:
            if collision_signals > 0:
                concerns.append(
                    InjuryConcernRecord(
                        category=InjuryConcernCategory.NO_INJURY_INFORMATION,
                        supporting_observation=(
                            "Collision/impact candidate detected from sensor or CCTV evidence, "
                            "but zero patient or injury observations are present."
                        ),
                        source_type="SYSTEM_ASSESSMENT",
                        source_evidence_id="NONE",
                        timestamp=datetime.now(timezone.utc).isoformat(),
                        confidence=0.10,
                        uncertainty="No witness or clinical data available to assess injuries.",
                        verification_state=FieldState.UNKNOWN.value,
                        missing_clinical_information=list(self.BASE_MISSING_CLINICAL_INFO),
                    )
                )
            else:
                concerns.append(
                    InjuryConcernRecord(
                        category=InjuryConcernCategory.UNKNOWN_INJURY,
                        supporting_observation="Insufficient accident and patient evidence available.",
                        source_type="SYSTEM_ASSESSMENT",
                        source_evidence_id="NONE",
                        timestamp=datetime.now(timezone.utc).isoformat(),
                        confidence=0.05,
                        uncertainty="No injury indicators observed.",
                        verification_state=FieldState.UNKNOWN.value,
                        missing_clinical_information=list(self.BASE_MISSING_CLINICAL_INFO),
                    )
                )

        # Compute explicit missing information list (never fake vitals or answers!)
        missing_info: List[str] = []
        if patient.consciousness_status == "UNKNOWN" or "UNVERIFIED" in patient.consciousness_status:
            missing_info.append("Verified consciousness status")
        if patient.breathing_status == "UNKNOWN" or "UNVERIFIED" in patient.breathing_status:
            missing_info.append("Verified breathing status")
        if patient.major_visible_bleeding == "UNKNOWN" or "UNVERIFIED" in patient.major_visible_bleeding:
            missing_info.append("Verified visible bleeding status")
        if patient.entrapment_status == "UNKNOWN" or "UNVERIFIED" in patient.entrapment_status:
            missing_info.append("Verified entrapment status")
        if patient.vital_signs is None:
            missing_info.append("Vital signs (not supplied by authorized responders)")
        if patient.clinical_review_status != "CLINICAL_REVIEW_RECORDED":
            missing_info.append("Responder clinical assessment")
        patient.missing_information = missing_info

        # Determine PreliminaryUrgencyFlag
        if high_priority_triggers:
            urgency_flag = PreliminaryUrgencyFlag.HIGH_PRIORITY_CLINICAL_REVIEW
            urgency_reasons = high_priority_triggers
        elif len(anatomical_concerns) >= 1 or (collision_signals >= 2 and any(ev.source_type == "IOT" for ev in evidences)):
            urgency_flag = PreliminaryUrgencyFlag.URGENT_ASSESSMENT_REQUIRED
            urgency_reasons = [
                "Multi-source crash indicators or reported anatomical concerns warrant urgent responder assessment."
            ]
        elif not evidences or (
            len(evidences) == 1
            and evidences[0].processing_status != "VERIFIED"
            and not witness_cues_seen
        ):
            urgency_flag = PreliminaryUrgencyFlag.INSUFFICIENT_INFORMATION
            urgency_reasons = [
                "Single unverified source without clinical or witness injury observations; verification required."
            ]
        else:
            urgency_flag = PreliminaryUrgencyFlag.ROUTINE_REVIEW
            urgency_reasons = ["No high-priority trauma triggers observed; subject to routine clinical review."]

        return InjuryAssessmentOutput(
            concerns=concerns,
            patient_assessment=patient,
            urgency_flag=urgency_flag,
            urgency_reasons=urgency_reasons,
            missing_information=missing_info,
            conflicting_observations=conflicting_obs,
            confirmed_observations=confirmed_obs,
            reported_observations=reported_obs,
            inferred_observations=inferred_obs,
        )
