"""Patient transport requirement interpretation and capability-first ambulance matching engine."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Sequence, Set

from ai.capability_registry import (
    CATEGORY_TIER_ORDER,
    DEFAULT_CAPABILITY_PROFILES,
    CategoryRequirementProfile,
    validate_ambulance_registry,
)
from backend.app.services.routing_service import RouteEstimate, estimate_road_route


@dataclass
class TransportRequirement:
    """Structured transport capability requirement derived from Module 4 intelligence."""

    incident_id: int
    required_category: str  # BLS, ALS, CCT
    preferred_category: str
    clinical_review_priority: str  # HIGH, URGENT, MEDIUM, LOW
    patient_condition_status: str  # CLINICALLY_CONFIRMED, NOT_CLINICALLY_CONFIRMED
    mandatory_equipment: List[str]
    recommended_equipment: List[str]
    mandatory_crew_roles: List[str]
    potential_concerns: List[str]
    missing_information: List[str]
    uncertainty_notes: List[str]
    rationale: str

    def to_dict(self) -> Dict[str, Any]:
        """Serialize requirement to dictionary."""
        return asdict(self)


@dataclass
class DispatchRankingConfig:
    """Configurable ranking weights and location staleness settings."""

    stale_location_seconds: int = 300
    weight_capability: float = 0.30
    weight_equipment: float = 0.20
    weight_crew: float = 0.20
    weight_travel_time: float = 0.20
    weight_freshness: float = 0.10


@dataclass
class EvaluatedAmbulance:
    """Eligibility, route estimate, ranking scores, and explanation for one ambulance."""

    ambulance_id: int
    vehicle_id: str
    vehicle_registration: str
    category: str
    availability: str
    operating_region: str
    latitude: float
    longitude: float
    is_simulation: bool
    eligible: bool
    rank_order: Optional[int]
    overall_score: float
    capability_score: float
    equipment_score: float
    crew_score: float
    travel_time_score: float
    freshness_score: float
    route_distance_km: Optional[float]
    estimated_travel_time_min: Optional[float]
    travel_time_source: str
    is_live_traffic: bool
    location_fresh: bool
    location_age_seconds: float
    equipment_compatibility: Dict[str, Any]
    crew_compatibility: Dict[str, Any]
    exclusion_reasons: List[str]
    explanation: str
    route_geometry: Optional[Dict[str, Any]] = None

    def to_dict(self) -> Dict[str, Any]:
        """Serialize candidate result."""
        return asdict(self)


@dataclass
class MatchingSummary:
    """Full capability-first ambulance matching output."""

    status: str  # "CANDIDATES_FOUND" or "NO_SUITABLE_AMBULANCE"
    recommended_ambulance: Optional[EvaluatedAmbulance]
    alternative_eligible_ambulances: List[EvaluatedAmbulance]
    excluded_ambulances: List[EvaluatedAmbulance]
    confidence_and_limitations: List[str]
    explanation_summary: str


class PatientTransportRequirementEngine:
    """Translates Module 4 incident & injury intelligence into structured transport requirements."""

    def __init__(
        self,
        profiles: Optional[Dict[str, CategoryRequirementProfile]] = None,
    ) -> None:
        self.profiles = profiles or DEFAULT_CAPABILITY_PROFILES

    def derive_requirement(
        self,
        *,
        incident_id: int,
        urgency_flag: str,
        injury_concerns: Sequence[Dict[str, Any]],
        missing_information: Sequence[str],
        clinical_review_status: str,
        patient_assessments: Optional[Sequence[Any]] = None,
        uncertainty_notes: Optional[Sequence[str]] = None,
    ) -> TransportRequirement:
        """Interpret Module 4 outputs without diagnosing or inventing vital signs."""
        concern_cats = [str(c.get("category", "UNKNOWN_INJURY")) for c in injury_concerns]
        has_confirmed_assessment = (
            clinical_review_status == "CLINICAL_REVIEW_RECORDED"
            and bool(patient_assessments)
        )
        condition_status = (
            "CLINICALLY_CONFIRMED"
            if has_confirmed_assessment
            else "NOT_CLINICALLY_CONFIRMED"
        )

        notes: List[str] = list(uncertainty_notes or [])
        if not has_confirmed_assessment:
            notes.append(
                "Patient condition is NOT clinically confirmed; transport requirement is advisory "
                "pending authorized dispatcher and clinical assessment."
            )

        # Evaluate confirmed critical-care clinical indicators (never triggered by impact magnitude alone)
        requires_cct = False
        if patient_assessments:
            latest = patient_assessments[-1]
            resp_breath = str(getattr(latest, "breathing_status", "")).upper()
            resp_consc = str(getattr(latest, "consciousness_status", "")).upper()
            resp_vitals = getattr(latest, "vital_signs", None) or {}
            spo2 = resp_vitals.get("spo2")
            sbp = resp_vitals.get("sbp")
            if (
                (resp_breath in {"ABNORMAL", "ABSENT", "DISTRESS"} and resp_consc in {"UNRESPONSIVE", "UNCONSCIOUS", "CRITICAL"})
                or (spo2 is not None and float(spo2) < 90.0)
                or (sbp is not None and float(sbp) < 90.0)
            ):
                requires_cct = True

        als_trigger_concerns = {
            "POSSIBLE_HEAD_INJURY",
            "POSSIBLE_SPINAL_INJURY",
            "POSSIBLE_CHEST_INJURY",
            "POSSIBLE_ABDOMINAL_INJURY",
            "POSSIBLE_SEVERE_BLEEDING",
            "POSSIBLE_BURNS",
            "POSSIBLE_MULTIPLE_TRAUMA",
        }

        if requires_cct:
            required_category = "CCT"
            preferred_category = "CCT"
            priority = "HIGH"
            rationale = (
                "Authorized responder clinical assessment documented critical respiratory/hemodynamic "
                "or neurological instability; Critical Care Transport (CCT) capability is required."
            )
        elif urgency_flag == "HIGH_PRIORITY_CLINICAL_REVIEW" or any(c in als_trigger_concerns for c in concern_cats):
            required_category = "ALS"
            preferred_category = "CCT" if "POSSIBLE_MULTIPLE_TRAUMA" in concern_cats else "ALS"
            priority = "HIGH" if urgency_flag == "HIGH_PRIORITY_CLINICAL_REVIEW" else "URGENT"
            rationale = (
                f"Preliminary concerns ({', '.join(concern_cats)}) indicate need for Advanced Life Support (ALS) "
                "assessment and airway/monitoring equipment, subject to urgent clinical confirmation."
            )
        elif urgency_flag == "URGENT_ASSESSMENT_REQUIRED":
            required_category = "ALS"
            preferred_category = "ALS"
            priority = "URGENT"
            rationale = (
                "Urgent scene/clinical assessment requested; ALS capability recommended for initial response."
            )
        elif urgency_flag == "INSUFFICIENT_INFORMATION":
            required_category = "BLS"
            preferred_category = "ALS"
            priority = "MEDIUM"
            notes.append(
                "Insufficient clinical or corroborating evidence to determine exact trauma acuity; "
                "request dispatcher verification before committing critical-care resources."
            )
            rationale = (
                "Insufficient patient information available; baseline BLS assessment minimum set "
                "with ALS preferred pending dispatcher/clinical verification."
            )
        else:
            required_category = "BLS"
            preferred_category = "BLS"
            priority = "LOW"
            rationale = (
                "No high-acuity trauma indicators observed; Basic Life Support (BLS) capability satisfies baseline review."
            )

        profile = self.profiles[required_category]
        return TransportRequirement(
            incident_id=incident_id,
            required_category=required_category,
            preferred_category=preferred_category,
            clinical_review_priority=priority,
            patient_condition_status=condition_status,
            mandatory_equipment=list(profile.mandatory_equipment),
            recommended_equipment=list(profile.recommended_equipment),
            mandatory_crew_roles=list(profile.mandatory_crew_roles),
            potential_concerns=concern_cats,
            missing_information=list(missing_information),
            uncertainty_notes=notes,
            rationale=rationale,
        )


def _to_utc(dt: Optional[datetime]) -> datetime:
    """Normalize datetime to UTC."""
    if dt is None:
        return datetime.now(timezone.utc)
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


RouteFn = Callable[[float, float, float, float], RouteEstimate]


class AmbulanceMatchingEngine:
    """Capability-first ambulance eligibility filter, route evaluator, and transparent ranker."""

    def __init__(
        self,
        config: Optional[DispatchRankingConfig] = None,
        route_estimator: Optional[RouteFn] = None,
    ) -> None:
        self.config = config or DispatchRankingConfig()
        self.route_estimator = route_estimator or estimate_road_route

    def match(
        self,
        *,
        incident_latitude: float,
        incident_longitude: float,
        requirement: TransportRequirement,
        ambulances: Sequence[Any],
        reserved_ambulance_ids: Optional[Set[int]] = None,
        now: Optional[datetime] = None,
    ) -> MatchingSummary:
        """Filter ineligible ambulances first, route and rank eligible candidates."""
        ref_now = _to_utc(now)
        reserved_ids = reserved_ambulance_ids or set()
        req_tier = CATEGORY_TIER_ORDER.get(requirement.required_category, 1)

        eligible_list: List[EvaluatedAmbulance] = []
        excluded_list: List[EvaluatedAmbulance] = []
        limitations: List[str] = list(requirement.uncertainty_notes)

        for amb in ambulances:
            amb_id = int(getattr(amb, "id"))
            vehicle_id = str(getattr(amb, "vehicle_id", f"AMB-{amb_id}"))
            reg = str(getattr(amb, "vehicle_number", getattr(amb, "vehicle_registration", "")))
            amb_cat = str(getattr(amb, "category", getattr(amb, "capability", "BLS"))).upper()
            avail = str(getattr(amb, "availability", "UNKNOWN")).upper()
            region = str(getattr(amb, "operating_region", "DEFAULT"))
            lat = float(getattr(amb, "latitude"))
            lon = float(getattr(amb, "longitude"))
            is_sim = bool(getattr(amb, "is_simulation", False))
            last_upd = _to_utc(getattr(amb, "last_location_update", None))
            age_sec = max(0.0, round((ref_now - last_upd).total_seconds(), 1))
            location_fresh = age_sec <= self.config.stale_location_seconds

            exclusions: List[str] = []

            # 1. Availability & reservation check
            if amb_id in reserved_ids:
                exclusions.append("Ambulance currently holds an active reservation for another incident.")
            if avail != "AVAILABLE":
                exclusions.append(f"Current availability is '{avail}' (must be AVAILABLE).")

            # 2. Strict registry verification (equipment, crew, certification)
            registry_check = validate_ambulance_registry(amb, now=ref_now)
            if not registry_check.certification_valid:
                exclusions.extend(
                    [msg for msg in registry_check.issues if "certification" in msg.lower() or "profile" in msg.lower()]
                )

            amb_tier = CATEGORY_TIER_ORDER.get(amb_cat, 0)
            if amb_tier < req_tier:
                exclusions.append(
                    f"Category {amb_cat} does not satisfy mandatory minimum requirement {requirement.required_category}."
                )

            missing_eq = [
                eq for eq in requirement.mandatory_equipment
                if eq not in registry_check.verified_equipment_codes
            ]
            if missing_eq:
                exclusions.append(
                    f"Missing or unverified/expired mandatory equipment: {', '.join(missing_eq)}."
                )

            missing_crew = [
                role for role in requirement.mandatory_crew_roles
                if role not in registry_check.verified_crew_roles
            ]
            if missing_crew:
                exclusions.append(
                    f"Missing or unverified/off-duty mandatory crew qualification(s): {', '.join(missing_crew)}."
                )

            eq_compat = {
                "required": list(requirement.mandatory_equipment),
                "verified_present": sorted(registry_check.verified_equipment_codes),
                "missing_or_expired": missing_eq,
                "satisfied": len(missing_eq) == 0,
            }
            crew_compat = {
                "required": list(requirement.mandatory_crew_roles),
                "verified_present": sorted(registry_check.verified_crew_roles),
                "missing_or_expired": missing_crew,
                "satisfied": len(missing_crew) == 0,
            }

            # Compute route estimate even for excluded vehicles so UI can explain why "nearest" was skipped!
            route = self.route_estimator(lat, lon, incident_latitude, incident_longitude)

            if exclusions:
                explanation = (
                    f"{reg} ({amb_cat}, est. {route.distance_km:.2f} km / {route.estimated_travel_time_min:.1f} min via {route.source}) "
                    f"was EXCLUDED: {' '.join(exclusions)}"
                )
                excluded_list.append(
                    EvaluatedAmbulance(
                        ambulance_id=amb_id,
                        vehicle_id=vehicle_id,
                        vehicle_registration=reg,
                        category=amb_cat,
                        availability=avail,
                        operating_region=region,
                        latitude=lat,
                        longitude=lon,
                        is_simulation=is_sim,
                        eligible=False,
                        rank_order=None,
                        overall_score=0.0,
                        capability_score=0.0,
                        equipment_score=0.0,
                        crew_score=0.0,
                        travel_time_score=0.0,
                        freshness_score=1.0 if location_fresh else 0.15,
                        route_distance_km=route.distance_km,
                        estimated_travel_time_min=route.estimated_travel_time_min,
                        travel_time_source=route.source,
                        is_live_traffic=route.is_live_traffic,
                        location_fresh=location_fresh,
                        location_age_seconds=age_sec,
                        equipment_compatibility=eq_compat,
                        crew_compatibility=crew_compat,
                        exclusion_reasons=exclusions,
                        explanation=explanation,
                        route_geometry=route.geometry,
                    )
                )
                continue

            # Score eligible ambulance transparently
            if amb_cat == requirement.required_category:
                cap_score = 1.0
            elif amb_cat == requirement.preferred_category:
                cap_score = 0.96
            else:
                cap_score = 0.90

            total_eq_targets = len(requirement.mandatory_equipment) + len(requirement.recommended_equipment)
            matched_rec_eq = sum(
                1 for eq in requirement.recommended_equipment
                if eq in registry_check.verified_equipment_codes
            )
            eq_score = round(
                (len(requirement.mandatory_equipment) + matched_rec_eq) / max(1, total_eq_targets),
                3,
            )

            crew_bonus = 0.10 if ("CCT_SPECIALIST" in registry_check.verified_crew_roles and requirement.required_category == "ALS") else 0.0
            crew_score = round(min(1.0, 0.90 + crew_bonus), 3) if not missing_crew else 0.0

            # Travel time score favors shorter road ETA, slightly discounting fallback uncertainty
            eta_norm = max(0.05, 1.0 - (route.estimated_travel_time_min / 60.0))
            if route.source == "FALLBACK_ESTIMATE":
                eta_norm *= 0.85
            travel_score = round(min(1.0, eta_norm), 3)

            freshness_score = 1.0 if location_fresh else 0.15

            cfg = self.config
            overall = round(
                cfg.weight_capability * cap_score
                + cfg.weight_equipment * eq_score
                + cfg.weight_crew * crew_score
                + cfg.weight_travel_time * travel_score
                + cfg.weight_freshness * freshness_score,
                4,
            )

            freshness_note = (
                f"Location is fresh ({age_sec:.0f}s old)."
                if location_fresh
                else f"WARNING: Location is STALE ({age_sec:.0f}s old > {cfg.stale_location_seconds}s); GPS verification requested."
            )
            if not location_fresh:
                limitations.append(
                    f"Ambulance {reg} has stale GPS telemetry ({age_sec:.0f}s old); verify current position before dispatch."
                )
            if route.source == "FALLBACK_ESTIMATE" and route.note:
                if route.note not in limitations:
                    limitations.append(route.note)

            explanation = (
                f"{reg} ({amb_cat}) is ELIGIBLE (score={overall:.3f}): satisfies {requirement.required_category} "
                f"equipment & crew requirements; est. {route.distance_km:.2f} km / {route.estimated_travel_time_min:.1f} min "
                f"({route.source}, not live traffic). {freshness_note}"
            )

            eligible_list.append(
                EvaluatedAmbulance(
                    ambulance_id=amb_id,
                    vehicle_id=vehicle_id,
                    vehicle_registration=reg,
                    category=amb_cat,
                    availability=avail,
                    operating_region=region,
                    latitude=lat,
                    longitude=lon,
                    is_simulation=is_sim,
                    eligible=True,
                    rank_order=None,
                    overall_score=overall,
                    capability_score=cap_score,
                    equipment_score=eq_score,
                    crew_score=crew_score,
                    travel_time_score=travel_score,
                    freshness_score=freshness_score,
                    route_distance_km=route.distance_km,
                    estimated_travel_time_min=route.estimated_travel_time_min,
                    travel_time_source=route.source,
                    is_live_traffic=route.is_live_traffic,
                    location_fresh=location_fresh,
                    location_age_seconds=age_sec,
                    equipment_compatibility=eq_compat,
                    crew_compatibility=crew_compat,
                    exclusion_reasons=[],
                    explanation=explanation,
                    route_geometry=route.geometry,
                )
            )

        # Rank eligible ambulances by overall_score descending, then shorter ETA
        eligible_list.sort(
            key=lambda c: (-c.overall_score, c.estimated_travel_time_min or 9999.0, c.ambulance_id)
        )
        for idx, cand in enumerate(eligible_list, start=1):
            cand.rank_order = idx

        if not eligible_list:
            limitations.append(
                "No registered available ambulance satisfies the required capability, equipment, and crew profile."
            )
            return MatchingSummary(
                status="NO_SUITABLE_AMBULANCE",
                recommended_ambulance=None,
                alternative_eligible_ambulances=[],
                excluded_ambulances=excluded_list,
                confidence_and_limitations=limitations,
                explanation_summary=(
                    f"NO_SUITABLE_AMBULANCE: Evaluated {len(ambulances)} unit(s) for "
                    f"{requirement.required_category} requirement, but all were excluded. "
                    "Escalate immediately to dispatcher for external/mutual-aid support."
                ),
            )

        best = eligible_list[0]
        alternatives = eligible_list[1:]
        excl_summary = (
            f" {len(excluded_list)} unit(s) were excluded due to unavailability or insufficient/unverified capabilities."
            if excluded_list
            else ""
        )
        summary = (
            f"{best.vehicle_registration} ({best.category}) is the highest-ranked eligible candidate "
            f"(score={best.overall_score:.3f}, est. {best.estimated_travel_time_min:.1f} min via {best.travel_time_source})."
            f"{excl_summary} Dispatcher and clinical review remain required before dispatch."
        )

        return MatchingSummary(
            status="CANDIDATES_FOUND",
            recommended_ambulance=best,
            alternative_eligible_ambulances=alternatives,
            excluded_ambulances=excluded_list,
            confidence_and_limitations=limitations,
            explanation_summary=summary,
        )
