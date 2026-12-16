"""Injury-to-specialty hospital requirement derivation engine."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Dict, List, Optional, Sequence


@dataclass
class HospitalRequirement:
    """Structured hospital clinical and facility requirements for an incident."""

    incident_id: int
    patient_condition_status: str
    clinical_confirmation_required: bool
    require_icu: bool
    mandatory_specialties: List[str]
    preferred_specialties: List[str]
    mandatory_facilities: List[str]
    preferred_facilities: List[str]
    potential_concerns: List[str]
    missing_clinical_information: List[str]
    uncertainty_notes: List[str]
    rationale: str

    def to_dict(self) -> Dict[str, Any]:
        """Serialize requirement profile."""
        return asdict(self)


class HospitalRequirementEngine:
    """Translates Module 4 intelligence & assessments into transparent hospital requirements."""

    def derive_requirement(
        self,
        *,
        incident_id: int,
        urgency_flag: str,
        injury_concerns: Sequence[Dict[str, Any]],
        missing_information: Sequence[str],
        clinical_review_status: str,
        patient_assessments: Optional[Sequence[Any]] = None,
        override_specialties: Optional[Sequence[str]] = None,
        override_facilities: Optional[Sequence[str]] = None,
        override_require_icu: Optional[bool] = None,
        override_reason: Optional[str] = None,
    ) -> HospitalRequirement:
        """Derive hospital specialty and facility requirements without inventing diagnoses."""
        concern_cats = [str(c.get("category", "UNKNOWN_INJURY")) for c in injury_concerns]
        has_confirmed_assessment = (
            clinical_review_status == "CLINICAL_REVIEW_RECORDED"
            and bool(patient_assessments)
        )
        condition_status = (
            "CLINICALLY_CONFIRMED" if has_confirmed_assessment else "NOT_CLINICALLY_CONFIRMED"
        )

        mandatory_specs: List[str] = ["GENERAL_EMERGENCY"]
        preferred_specs: List[str] = []
        mandatory_facs: List[str] = []
        preferred_facs: List[str] = []
        notes: List[str] = []
        require_icu = False

        # Inspect confirmed responder clinical assessments (symptoms, vitals, consciousness, breathing)
        reported_symptoms_text = ""
        is_critical_confirmed = False
        if patient_assessments:
            latest = patient_assessments[-1]
            symp = getattr(latest, "reported_symptoms", None) or []
            areas = getattr(latest, "suspected_injury_areas", None) or []
            notes_txt = getattr(latest, "notes", "") or ""
            reported_symptoms_text = " ".join([*symp, *areas, notes_txt]).lower()

            consc = str(getattr(latest, "consciousness_status", "")).upper()
            breath = str(getattr(latest, "breathing_status", "")).upper()
            bleed = str(getattr(latest, "major_visible_bleeding", "")).upper()
            vitals = getattr(latest, "vital_signs", None) or {}
            spo2 = vitals.get("spo2")
            sbp = vitals.get("sbp")
            if (
                consc in {"UNRESPONSIVE", "UNCONSCIOUS", "CRITICAL"}
                or breath in {"ABNORMAL", "ABSENT", "DISTRESS"}
                or bleed in {"SEVERE", "YES", "PRESENT"}
                or (spo2 is not None and float(spo2) < 90.0)
                or (sbp is not None and float(sbp) < 90.0)
            ):
                is_critical_confirmed = True

        # Map observed concerns & clinical cues to specialty/facility needs
        candidate_specs: List[str] = []
        candidate_facs: List[str] = []

        if "POSSIBLE_HEAD_INJURY" in concern_cats or "head" in reported_symptoms_text:
            candidate_specs.extend(["TRAUMA_CARE", "NEUROSURGERY"])
            candidate_facs.append("ct_imaging")
            if is_critical_confirmed:
                candidate_facs.append("neuro_icu")
                require_icu = True

        if "POSSIBLE_SPINAL_INJURY" in concern_cats or any(w in reported_symptoms_text for w in ("spine", "spinal", "neck")):
            candidate_specs.extend(["TRAUMA_CARE", "SPINAL_SURGERY"])
            candidate_facs.append("ct_imaging")
            if is_critical_confirmed:
                candidate_facs.append("icu")
                require_icu = True

        if any(w in reported_symptoms_text for w in ("cardiac", "chest pain", "arrhythmia", "ecg", "heart")):
            candidate_specs.extend(["CARDIAC_CARE"])
            candidate_facs.append("cardiac_icu" if is_critical_confirmed else "emergency_laboratory")
            if is_critical_confirmed:
                require_icu = True

        if "POSSIBLE_CHEST_INJURY" in concern_cats:
            candidate_specs.extend(["TRAUMA_CARE"])
            candidate_facs.append("xray")

        if (
            "POSSIBLE_MULTIPLE_TRAUMA" in concern_cats
            or "POSSIBLE_SEVERE_BLEEDING" in concern_cats
            or "POSSIBLE_ABDOMINAL_INJURY" in concern_cats
        ):
            candidate_specs.extend(["TRAUMA_CARE", "EMERGENCY_SURGERY", "BLOOD_BANK"])
            candidate_facs.extend(["emergency_operating_theatre", "blood_bank"])
            if is_critical_confirmed or "POSSIBLE_MULTIPLE_TRAUMA" in concern_cats:
                candidate_specs.append("INTENSIVE_CARE")
                candidate_facs.append("icu")
                require_icu = True

        if "POSSIBLE_FRACTURE" in concern_cats:
            candidate_specs.extend(["TRAUMA_CARE", "ORTHOPEDIC_TRAUMA"])
            candidate_facs.append("xray")

        if "POSSIBLE_BURNS" in concern_cats:
            candidate_specs.extend(["BURNS_CARE"])
            candidate_facs.append("burn_treatment_facilities")

        has_override = bool(override_specialties or override_facilities or override_require_icu is not None)

        if has_override:
            if override_specialties:
                mandatory_specs.extend([s.strip().upper() for s in override_specialties if s.strip()])
            if override_facilities:
                mandatory_facs.extend([f.strip().lower() for f in override_facilities if f.strip()])
            if override_require_icu is not None:
                require_icu = bool(override_require_icu)
                if require_icu and "icu" not in mandatory_facs:
                    mandatory_facs.append("icu")
            notes.append(
                f"Authorized clinical override applied ({override_reason or 'explicit clinical directive'})."
            )
            clinical_confirmation_required = False
            rationale = (
                "Hospital capability requirements were established via authorized clinical override "
                f"({', '.join(dict.fromkeys(mandatory_specs))})."
            )
        elif has_confirmed_assessment:
            mandatory_specs.extend(candidate_specs)
            mandatory_facs.extend(candidate_facs)
            clinical_confirmation_required = False
            rationale = (
                "Hospital specialty and facility requirements reflect recorded responder clinical assessment "
                "and observed injury concerns."
            )
        else:
            # Never route mandatorily to specialist-only centers solely on unverified AI/witness suspicion!
            clinical_confirmation_required = True
            if urgency_flag in {"HIGH_PRIORITY_CLINICAL_REVIEW", "URGENT_ASSESSMENT_REQUIRED"} and "TRAUMA_CARE" in candidate_specs:
                mandatory_specs.append("TRAUMA_CARE")
            preferred_specs.extend([s for s in candidate_specs if s not in mandatory_specs])
            preferred_facs.extend(candidate_facs)
            require_icu = False  # ICU cannot be mandated without clinical confirmation or override
            notes.append(
                "Patient condition is NOT clinically confirmed; specialist capabilities are listed as "
                "advisory preferences pending authorized clinical confirmation (never routing solely on unverified AI suspicion)."
            )
            rationale = (
                "Unverified suspicion only: baseline emergency/trauma readiness required while "
                "specialist capabilities remain advisory preferences pending responder assessment."
            )

        def _dedup(seq: Sequence[str]) -> List[str]:
            return list(dict.fromkeys(seq))

        return HospitalRequirement(
            incident_id=incident_id,
            patient_condition_status=condition_status,
            clinical_confirmation_required=clinical_confirmation_required,
            require_icu=require_icu,
            mandatory_specialties=_dedup(mandatory_specs),
            preferred_specialties=_dedup([s for s in preferred_specs if s not in mandatory_specs]),
            mandatory_facilities=_dedup(mandatory_facs),
            preferred_facilities=_dedup([f for f in preferred_facs if f not in mandatory_facs]),
            potential_concerns=concern_cats,
            missing_clinical_information=list(missing_information),
            uncertainty_notes=notes,
            rationale=rationale,
        )
