"""Two-stage capability-first hospital matching and ranking engine."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from ai.hospital_requirement import HospitalRequirement
from backend.app.services.routing_service import RouteEstimate, estimate_road_route

RouteFn = Callable[[float, float, float, float], RouteEstimate]


@dataclass
class HospitalRankingConfig:
    """Configurable freshness threshold and Stage-B ranking weights."""

    stale_availability_seconds: int = 900
    weight_capability: float = 0.30
    weight_facility: float = 0.20
    weight_acceptance: float = 0.15
    weight_travel_time: float = 0.20
    weight_freshness: float = 0.10
    weight_readiness: float = 0.05


@dataclass
class EvaluatedHospital:
    """Eligibility, readiness verification, route, ranking scores, and explanation for one hospital."""

    hospital_id: int
    hospital_uuid: str
    name: str
    hospital_type: str
    operating_status: str
    ed_status: str
    latitude: float
    longitude: float
    is_simulation: bool
    data_source_label: str
    eligible: bool
    rank_order: Optional[int]
    overall_score: float
    capability_score: float
    facility_score: float
    acceptance_score: float
    travel_time_score: float
    freshness_score: float
    readiness_score: float
    route_distance_km: Optional[float]
    estimated_travel_time_min: Optional[float]
    travel_time_source: str
    is_live_traffic: bool
    availability_confidence: float
    freshness_state: str
    last_update_timestamp: Optional[datetime]
    facility_verification: Dict[str, Any]
    specialty_verification: Dict[str, Any]
    availability_status: Dict[str, Any]
    exclusion_reasons: List[str]
    missing_information: List[str]
    explanation: str
    route_geometry: Optional[Dict[str, Any]] = None

    def to_dict(self) -> Dict[str, Any]:
        """Serialize evaluated hospital candidate."""
        data = asdict(self)
        if self.last_update_timestamp is not None:
            data["last_update_timestamp"] = self.last_update_timestamp.isoformat()
        return data


@dataclass
class HospitalMatchingSummary:
    """Complete two-stage matching outcome."""

    status: str  # "DESTINATION_PENDING_APPROVAL" or "NO_SUITABLE_HOSPITAL"
    recommended_hospital: Optional[EvaluatedHospital]
    alternative_hospitals: List[EvaluatedHospital]
    excluded_hospitals: List[EvaluatedHospital]
    confidence_and_limitations: List[str]
    explanation_summary: str


def _to_utc(dt: Optional[datetime]) -> Optional[datetime]:
    """Normalize optional datetime to UTC."""
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


class HospitalMatchingEngine:
    """Two-stage capability-first hospital eligibility filter and transparent ranker."""

    def __init__(
        self,
        config: Optional[HospitalRankingConfig] = None,
        route_estimator: Optional[RouteFn] = None,
    ) -> None:
        self.config = config or HospitalRankingConfig()
        self.route_estimator = route_estimator or estimate_road_route

    def match(
        self,
        *,
        origin_lat: float,
        origin_lon: float,
        requirement: HospitalRequirement,
        hospitals: Sequence[Any],
        rejected_hospital_ids: Optional[set[int]] = None,
        now: Optional[datetime] = None,
    ) -> HospitalMatchingSummary:
        """Execute Stage A hard eligibility filtering and Stage B weighted ranking."""
        ref_now = _to_utc(now) or datetime.now(timezone.utc)
        rejected_ids = rejected_hospital_ids or set()
        eligible_list: List[EvaluatedHospital] = []
        excluded_list: List[EvaluatedHospital] = []
        limitations: List[str] = list(requirement.uncertainty_notes)

        for hosp in hospitals:
            hid = int(getattr(hosp, "id"))
            huuid = str(getattr(hosp, "hospital_id", f"HOSP-{hid}"))
            name = str(getattr(hosp, "name"))
            htype = str(getattr(hosp, "hospital_type", "GENERAL_EMERGENCY"))
            op_status = str(getattr(hosp, "operating_status", "OPERATIONAL")).upper()
            ed_status = str(getattr(hosp, "ed_status", "UNKNOWN")).upper()
            lat = float(getattr(hosp, "latitude"))
            lon = float(getattr(hosp, "longitude"))
            is_sim = bool(getattr(hosp, "is_simulation", False))
            source_label = "SIMULATED" if is_sim else "REGISTERED"

            exclusions: List[str] = []
            missing_info: List[str] = []

            if hid in rejected_ids:
                exclusions.append("Hospital previously rejected the pre-alert for this incident.")
            if op_status != "OPERATIONAL":
                exclusions.append(f"Operating status is '{op_status}' (must be OPERATIONAL).")
            if ed_status in {"CLOSED", "DIVERTING"}:
                exclusions.append(f"Emergency department status is '{ed_status}'.")

            # Index registered specialties & facilities (never assume from hospital name!)
            spec_map = {
                str(s.specialty_code).upper(): s
                for s in (getattr(hosp, "specialties", None) or [])
            }
            fac_map = {
                str(f.facility_code).lower(): f
                for f in (getattr(hosp, "facilities", None) or [])
            }

            # Evaluate availability & freshness
            avail_obj = getattr(hosp, "availability", None)
            freshness_state, last_upd, avail_dict, stale_warning = self._evaluate_availability(
                avail_obj, ref_now
            )

            acceptance_val = avail_dict.get("incoming_acceptance_status", "UNKNOWN")
            if acceptance_val in {"NOT_ACCEPTING", "DIVERTING"}:
                exclusions.append(f"Hospital incoming acceptance status is '{acceptance_val}'.")

            # Stage A: Check mandatory specialties
            spec_details: Dict[str, str] = {}
            missing_mand_specs: List[str] = []
            for req_spec in requirement.mandatory_specialties:
                entry = spec_map.get(req_spec)
                if entry is None:
                    spec_details[req_spec] = "UNKNOWN"
                    missing_mand_specs.append(f"{req_spec} (not registered)")
                else:
                    ver = str(entry.verification_status).upper()
                    avl = str(entry.availability_status).upper()
                    if ver == "VERIFIED_AVAILABLE" and avl == "VERIFIED_AVAILABLE":
                        spec_details[req_spec] = "VERIFIED_AVAILABLE"
                    else:
                        spec_details[req_spec] = avl if avl != "VERIFIED_AVAILABLE" else ver
                        missing_mand_specs.append(f"{req_spec} ({spec_details[req_spec]})")

            for pref_spec in requirement.preferred_specialties:
                entry = spec_map.get(pref_spec)
                spec_details[pref_spec] = (
                    str(entry.availability_status).upper()
                    if entry is not None and str(entry.verification_status).upper() == "VERIFIED_AVAILABLE"
                    else "UNKNOWN"
                )

            if missing_mand_specs:
                exclusions.append(
                    "Lacks verified/available mandatory specialties: " + ", ".join(missing_mand_specs) + "."
                )

            # Stage A: Check mandatory facilities
            fac_details: Dict[str, str] = {}
            missing_mand_facs: List[str] = []
            for req_fac in requirement.mandatory_facilities:
                entry = fac_map.get(req_fac.lower())
                if entry is None:
                    fac_details[req_fac] = "UNKNOWN"
                    missing_mand_facs.append(f"{req_fac} (not registered)")
                else:
                    ver = str(entry.verification_status).upper()
                    avl = str(entry.availability_status).upper()
                    if ver == "VERIFIED_AVAILABLE" and avl == "VERIFIED_AVAILABLE":
                        fac_details[req_fac] = "VERIFIED_AVAILABLE"
                    else:
                        fac_details[req_fac] = avl if avl != "VERIFIED_AVAILABLE" else ver
                        missing_mand_facs.append(f"{req_fac} ({fac_details[req_fac]})")

            for pref_fac in requirement.preferred_facilities:
                entry = fac_map.get(pref_fac.lower())
                fac_details[pref_fac] = (
                    str(entry.availability_status).upper()
                    if entry is not None and str(entry.verification_status).upper() == "VERIFIED_AVAILABLE"
                    else "UNKNOWN"
                )

            if missing_mand_facs:
                exclusions.append(
                    "Lacks verified/available mandatory facilities: " + ", ".join(missing_mand_facs) + "."
                )

            # Stage A: Check ICU readiness if mandatory (never treat UNKNOWN as available!)
            if requirement.require_icu:
                icu_state = avail_dict.get("icu_availability", "UNKNOWN")
                neuro_icu_state = avail_dict.get("neuro_icu_availability", "UNKNOWN")
                cardiac_icu_state = avail_dict.get("cardiac_icu_availability", "UNKNOWN")
                has_verified_icu = any(
                    st == "VERIFIED_AVAILABLE"
                    for st in (icu_state, neuro_icu_state, cardiac_icu_state)
                )
                if not has_verified_icu:
                    exclusions.append(
                        f"Mandatory ICU readiness is not verified available (icu={icu_state}, neuro_icu={neuro_icu_state}, cardiac_icu={cardiac_icu_state})."
                    )

            for key, val in avail_dict.items():
                if val in {"UNKNOWN", "STALE_INFORMATION"} and key not in {"icu_beds_available"}:
                    missing_info.append(f"{key}:{val}")

            route = self.route_estimator(origin_lat, origin_lon, lat, lon)

            if exclusions:
                explanation = (
                    f"{name} ({source_label}, est. {route.distance_km:.2f} km / {route.estimated_travel_time_min:.1f} min via {route.source}) "
                    f"was EXCLUDED: {' '.join(exclusions)}"
                )
                excluded_list.append(
                    EvaluatedHospital(
                        hospital_id=hid,
                        hospital_uuid=huuid,
                        name=name,
                        hospital_type=htype,
                        operating_status=op_status,
                        ed_status=ed_status,
                        latitude=lat,
                        longitude=lon,
                        is_simulation=is_sim,
                        data_source_label=source_label,
                        eligible=False,
                        rank_order=None,
                        overall_score=0.0,
                        capability_score=0.0,
                        facility_score=0.0,
                        acceptance_score=0.0,
                        travel_time_score=0.0,
                        freshness_score=0.10 if freshness_state == "STALE_INFORMATION" else 0.0,
                        readiness_score=0.0,
                        route_distance_km=route.distance_km,
                        estimated_travel_time_min=route.estimated_travel_time_min,
                        travel_time_source=route.source,
                        is_live_traffic=route.is_live_traffic,
                        availability_confidence=0.20 if freshness_state == "STALE_INFORMATION" else 0.0,
                        freshness_state=freshness_state,
                        last_update_timestamp=last_upd,
                        facility_verification=fac_details,
                        specialty_verification=spec_details,
                        availability_status=avail_dict,
                        exclusion_reasons=exclusions,
                        missing_information=missing_info,
                        explanation=explanation,
                        route_geometry=route.geometry,
                    )
                )
                continue

            # Stage B: Rank eligible hospitals (capability-first)
            total_specs = len(requirement.mandatory_specialties) + len(requirement.preferred_specialties)
            matched_pref_specs = sum(
                1 for ps in requirement.preferred_specialties
                if spec_details.get(ps) == "VERIFIED_AVAILABLE"
            )
            cap_score = round(
                (len(requirement.mandatory_specialties) + matched_pref_specs) / max(1, total_specs),
                3,
            )

            total_facs = len(requirement.mandatory_facilities) + len(requirement.preferred_facilities)
            matched_pref_facs = sum(
                1 for pf in requirement.preferred_facilities
                if fac_details.get(pf) == "VERIFIED_AVAILABLE"
            )
            fac_score = (
                round((len(requirement.mandatory_facilities) + matched_pref_facs) / total_facs, 3)
                if total_facs > 0
                else 0.85
            )

            if acceptance_val == "ACCEPTING":
                acc_score = 1.0
            elif acceptance_val == "CONDITIONAL":
                acc_score = 0.70
            else:
                acc_score = 0.40  # UNKNOWN acceptance penalized vs confirmed ACCEPTING

            eta_norm = max(0.05, 1.0 - (route.estimated_travel_time_min / 60.0))
            if route.source == "FALLBACK_ESTIMATE":
                eta_norm *= 0.85
            travel_score = round(min(1.0, eta_norm), 3)

            if freshness_state == "VERIFIED_AVAILABLE":
                fresh_score = 1.0
                avail_conf = 0.90
            elif freshness_state == "STALE_INFORMATION":
                fresh_score = 0.10
                avail_conf = 0.35
                if stale_warning:
                    limitations.append(f"{name}: {stale_warning}")
            else:
                fresh_score = 0.30
                avail_conf = 0.45

            if route.source == "FALLBACK_ESTIMATE" and route.note and route.note not in limitations:
                limitations.append(route.note)

            ed_ready = avail_dict.get("ed_readiness", "UNKNOWN")
            readiness_score = 1.0 if ed_ready == "VERIFIED_AVAILABLE" else (0.50 if ed_ready == "STALE_INFORMATION" else 0.30)

            cfg = self.config
            overall = round(
                cfg.weight_capability * cap_score
                + cfg.weight_facility * fac_score
                + cfg.weight_acceptance * acc_score
                + cfg.weight_travel_time * travel_score
                + cfg.weight_freshness * fresh_score
                + cfg.weight_readiness * readiness_score,
                4,
            )

            stale_note = f" WARNING: {stale_warning}" if stale_warning else ""
            explanation = (
                f"{name} ({source_label}) is ELIGIBLE (score={overall:.3f}): satisfies mandatory capabilities "
                f"({', '.join(requirement.mandatory_specialties)}); est. {route.distance_km:.2f} km / "
                f"{route.estimated_travel_time_min:.1f} min ({route.source}, not live traffic); "
                f"readiness={freshness_state}.{stale_note}"
            )

            eligible_list.append(
                EvaluatedHospital(
                    hospital_id=hid,
                    hospital_uuid=huuid,
                    name=name,
                    hospital_type=htype,
                    operating_status=op_status,
                    ed_status=ed_status,
                    latitude=lat,
                    longitude=lon,
                    is_simulation=is_sim,
                    data_source_label=source_label,
                    eligible=True,
                    rank_order=None,
                    overall_score=overall,
                    capability_score=cap_score,
                    facility_score=fac_score,
                    acceptance_score=acc_score,
                    travel_time_score=travel_score,
                    freshness_score=fresh_score,
                    readiness_score=readiness_score,
                    route_distance_km=route.distance_km,
                    estimated_travel_time_min=route.estimated_travel_time_min,
                    travel_time_source=route.source,
                    is_live_traffic=route.is_live_traffic,
                    availability_confidence=round(avail_conf, 3),
                    freshness_state=freshness_state,
                    last_update_timestamp=last_upd,
                    facility_verification=fac_details,
                    specialty_verification=spec_details,
                    availability_status=avail_dict,
                    exclusion_reasons=[],
                    missing_information=missing_info,
                    explanation=explanation,
                    route_geometry=route.geometry,
                )
            )

        eligible_list.sort(
            key=lambda h: (-h.overall_score, h.estimated_travel_time_min or 9999.0, h.hospital_id)
        )
        for idx, cand in enumerate(eligible_list, start=1):
            cand.rank_order = idx

        if not eligible_list:
            limitations.append(
                "No operational hospital satisfies all mandatory clinical, facility, and acceptance requirements."
            )
            return HospitalMatchingSummary(
                status="NO_SUITABLE_HOSPITAL",
                recommended_hospital=None,
                alternative_hospitals=[],
                excluded_hospitals=excluded_list,
                confidence_and_limitations=limitations,
                explanation_summary=(
                    f"NO_SUITABLE_HOSPITAL: Evaluated {len(hospitals)} hospital(s) for "
                    f"{', '.join(requirement.mandatory_specialties)}, but none qualified. "
                    "Escalate to emergency dispatcher and medical control."
                ),
            )

        best = eligible_list[0]
        alts = eligible_list[1:]
        excl_msg = (
            f" {len(excluded_list)} hospital(s) were excluded due to missing/unavailable capabilities or closure."
            if excluded_list
            else ""
        )
        summary = (
            f"{best.name} is the highest-ranked eligible destination (score={best.overall_score:.3f}, "
            f"est. {best.estimated_travel_time_min:.1f} min via {best.travel_time_source}).{excl_msg} "
            "Subject to authorized dispatcher selection and hospital acceptance."
        )
        return HospitalMatchingSummary(
            status="DESTINATION_PENDING_APPROVAL",
            recommended_hospital=best,
            alternative_hospitals=alts,
            excluded_hospitals=excluded_list,
            confidence_and_limitations=limitations,
            explanation_summary=summary,
        )

    def _evaluate_availability(
        self,
        avail_obj: Any,
        ref_now: datetime,
    ) -> Tuple[str, Optional[datetime], Dict[str, Any], Optional[str]]:
        """Assess HospitalAvailability freshness; stale records become STALE_INFORMATION."""
        if avail_obj is None:
            return (
                "UNKNOWN",
                None,
                {
                    "ed_readiness": "UNKNOWN",
                    "icu_availability": "UNKNOWN",
                    "neuro_icu_availability": "UNKNOWN",
                    "cardiac_icu_availability": "UNKNOWN",
                    "operating_theatre_readiness": "UNKNOWN",
                    "specialist_availability": "UNKNOWN",
                    "blood_bank_readiness": "UNKNOWN",
                    "incoming_acceptance_status": "UNKNOWN",
                    "icu_beds_available": None,
                },
                "No readiness or availability record registered; values are UNKNOWN.",
            )

        last_upd = _to_utc(getattr(avail_obj, "last_updated_at", None))
        expires_at = _to_utc(getattr(avail_obj, "expires_at", None))
        age_sec = (ref_now - last_upd).total_seconds() if last_upd else float("inf")
        is_stale = (
            age_sec > self.config.stale_availability_seconds
            or (expires_at is not None and expires_at <= ref_now)
        )

        fields = {
            "ed_readiness": str(getattr(avail_obj, "ed_readiness", "UNKNOWN")).upper(),
            "icu_availability": str(getattr(avail_obj, "icu_availability", "UNKNOWN")).upper(),
            "neuro_icu_availability": str(getattr(avail_obj, "neuro_icu_availability", "UNKNOWN")).upper(),
            "cardiac_icu_availability": str(getattr(avail_obj, "cardiac_icu_availability", "UNKNOWN")).upper(),
            "operating_theatre_readiness": str(getattr(avail_obj, "operating_theatre_readiness", "UNKNOWN")).upper(),
            "specialist_availability": str(getattr(avail_obj, "specialist_availability", "UNKNOWN")).upper(),
            "blood_bank_readiness": str(getattr(avail_obj, "blood_bank_readiness", "UNKNOWN")).upper(),
            "incoming_acceptance_status": str(getattr(avail_obj, "incoming_acceptance_status", "UNKNOWN")).upper(),
            "icu_beds_available": getattr(avail_obj, "icu_beds_available", None),
        }

        if is_stale:
            # Never display stale availability as currently confirmed!
            for key in (
                "ed_readiness",
                "icu_availability",
                "neuro_icu_availability",
                "cardiac_icu_availability",
                "operating_theatre_readiness",
                "specialist_availability",
                "blood_bank_readiness",
            ):
                if fields[key] == "VERIFIED_AVAILABLE":
                    fields[key] = "STALE_INFORMATION"
            fields["icu_beds_available"] = None
            return (
                "STALE_INFORMATION",
                last_upd,
                fields,
                f"Availability data is STALE ({age_sec:.0f}s old > {self.config.stale_availability_seconds}s); phone/direct confirmation required.",
            )

        ver_state = str(getattr(avail_obj, "verification_state", "UNKNOWN")).upper()
        freshness = "VERIFIED_AVAILABLE" if ver_state == "VERIFIED_AVAILABLE" else ver_state
        return freshness, last_upd, fields, None
