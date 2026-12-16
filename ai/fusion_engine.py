"""Multi-source evidence normalization, quality assessment, correlation, and fusion explanation."""

from __future__ import annotations

import math
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple


class FieldState(str, Enum):
    """Epistemic verification state for normalized evidence attributes."""

    VERIFIED = "VERIFIED"
    UNVERIFIED = "UNVERIFIED"
    INFERRED = "INFERRED"
    UNKNOWN = "UNKNOWN"
    CONFLICTING = "CONFLICTING"


class MatchClassification(str, Enum):
    """Proposed correlation outcome for evidence pairs/groups (not a confirmed fact)."""

    STRONG_MATCH_CANDIDATE = "STRONG_MATCH_CANDIDATE"
    MANUAL_REVIEW = "MANUAL_REVIEW"
    KEEP_SEPARATE = "KEEP_SEPARATE"


ENGINEERING_WEIGHTS_DISCLAIMER = (
    "Correlation scores use initial configurable engineering weights "
    "(not empirically validated scientific thresholds). Even a strong match "
    "candidate is a proposed correlation requiring review, not a confirmed incident."
)


def _haversine_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Calculate great-circle distance between two WGS84 points in meters."""
    radius_m = 6371000.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = (
        math.sin(dphi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    )
    return 2.0 * radius_m * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


def _ensure_utc(dt: Any) -> Optional[datetime]:
    """Parse or normalize a datetime value to timezone-aware UTC."""
    if dt is None:
        return None
    if isinstance(dt, str):
        try:
            dt = datetime.fromisoformat(dt.replace("Z", "+00:00"))
        except ValueError:
            return None
    if not isinstance(dt, datetime):
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _canonical_event_family(category: Optional[str], description: Optional[str] = None) -> str:
    """Map raw source-specific categories/descriptions into canonical accident families."""
    text = f"{category or ''} {description or ''}".lower()
    if any(k in text for k in ("malfunction", "sensor_malfunction", "offline")):
        return "sensor_malfunction"
    if any(k in text for k in ("normal_movement", "no_clear_event", "routine")):
        return "non_accident"
    if any(k in text for k in ("fire", "burn", "smoke", "explosion")):
        return "fire_or_burn"
    if any(k in text for k in ("pedestrian", "cyclist")):
        return "pedestrian_impact"
    if any(k in text for k in ("rollover", "overturn")):
        return "rollover"
    if any(k in text for k in ("emergency_button", "sos")):
        return "emergency_sos"
    if any(k in text for k in ("braking", "skid", "jolt", "uncertain")):
        return "sudden_braking_or_uncertain"
    if any(k in text for k in ("collision", "crash", "impact", "potential_accident", "accident", "pileup", "hit")):
        return "collision"
    return "other"


def _extract_subject_tags(text: str) -> Set[str]:
    """Extract coarse vehicle/incident descriptor tags to catch contradictory descriptions."""
    lower = text.lower()
    tags: Set[str] = set()
    if any(w in lower for w in ("motorcycle", "motorbike", "scooter", "bike", "two-wheeler")):
        tags.add("two_wheeler")
    if any(w in lower for w in ("bus", "coach")):
        tags.add("bus")
    if any(w in lower for w in ("truck", "lorry", "semi", "trailer")):
        tags.add("truck")
    if any(w in lower for w in ("car", "sedan", "suv", "hatchback", "vehicle")):
        tags.add("car")
    if any(w in lower for w in ("pedestrian", "walker")):
        tags.add("pedestrian")
    if any(w in lower for w in ("minor", "fender bender", "scratch", "no injury")):
        tags.add("minor")
    if any(w in lower for w in ("severe", "major", "critical", "rollover", "unconscious", "trapped", "entrapment", "bleeding")):
        tags.add("severe")
    return tags


@dataclass
class NormalizedField:
    """Normalized attribute paired with its verification state and provenance note."""

    value: Any
    state: FieldState
    note: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        """Serialize to JSON-compatible dict."""
        return {
            "value": self.value.isoformat() if isinstance(self.value, datetime) else self.value,
            "state": self.state.value,
            "note": self.note,
        }


@dataclass
class NormalizedEvidence:
    """Normalized representation preserving raw_payload untouched."""

    evidence_id: str
    db_id: Optional[int]
    source_type: str
    source_reference: Optional[str]
    device_id: Optional[str]
    processing_status: str
    is_simulation: bool
    raw_payload: Dict[str, Any]

    event_timestamp: NormalizedField
    received_timestamp: NormalizedField
    latitude: NormalizedField
    longitude: NormalizedField
    location_accuracy: NormalizedField
    event_category: NormalizedField
    canonical_family: str
    description: NormalizedField
    confidence: float

    source_reliability: float
    quality_score: float
    missing_fields: List[str] = field(default_factory=list)
    quality_issues: List[str] = field(default_factory=list)
    extracted_observations: Dict[str, Any] = field(default_factory=dict)
    subject_tags: Set[str] = field(default_factory=set)

    def to_dict(self) -> Dict[str, Any]:
        """Serialize normalized record while keeping raw_payload intact."""
        return {
            "evidence_id": self.evidence_id,
            "db_id": self.db_id,
            "source_type": self.source_type,
            "source_reference": self.source_reference,
            "device_id": self.device_id,
            "processing_status": self.processing_status,
            "is_simulation": self.is_simulation,
            "event_timestamp": self.event_timestamp.to_dict(),
            "received_timestamp": self.received_timestamp.to_dict(),
            "latitude": self.latitude.to_dict(),
            "longitude": self.longitude.to_dict(),
            "location_accuracy": self.location_accuracy.to_dict(),
            "event_category": self.event_category.to_dict(),
            "canonical_family": self.canonical_family,
            "description": self.description.to_dict(),
            "confidence": self.confidence,
            "source_reliability": self.source_reliability,
            "quality_score": self.quality_score,
            "missing_fields": list(self.missing_fields),
            "quality_issues": list(self.quality_issues),
            "extracted_observations": dict(self.extracted_observations),
            "raw_payload": dict(self.raw_payload),
        }


@dataclass
class FusionExplanation:
    """Structured human-readable explanation for a proposed evidence match."""

    summary: str
    increasing_factors: List[str]
    reducing_factors: List[str]
    missing_fields: List[str]
    conflicting_observations: List[str]
    factor_breakdown: Dict[str, float]
    weights_used: Dict[str, float]
    engineering_disclaimer: str = ENGINEERING_WEIGHTS_DISCLAIMER

    def to_dict(self) -> Dict[str, Any]:
        """Serialize explanation to dictionary."""
        return asdict(self)


@dataclass
class PairMatchResult:
    """Correlation result for two normalized evidence records."""

    evidence_a_id: str
    evidence_b_id: str
    match_score: float
    classification: MatchClassification
    geographic_score: float
    temporal_score: float
    category_score: float
    quality_score: float
    corroboration_score: float
    distance_meters: Optional[float]
    time_diff_seconds: Optional[float]
    explanation: FusionExplanation

    def to_dict(self) -> Dict[str, Any]:
        """Serialize pair match to dictionary."""
        data = asdict(self)
        data["classification"] = self.classification.value
        data["explanation"] = self.explanation.to_dict()
        return data


@dataclass
class FusionGroupProposal:
    """Proposed grouping of evidence records referencing a potential single incident."""

    contributing_evidence_ids: List[str]
    classification: MatchClassification
    overall_score: float
    pair_matches: List[PairMatchResult]
    conflicting_observations: List[str]
    missing_information: List[str]
    explanation_summary: str
    is_simulation: bool

    def to_dict(self) -> Dict[str, Any]:
        """Serialize group proposal to dictionary."""
        return {
            "contributing_evidence_ids": list(self.contributing_evidence_ids),
            "classification": self.classification.value,
            "overall_score": self.overall_score,
            "pair_matches": [p.to_dict() for p in self.pair_matches],
            "conflicting_observations": list(self.conflicting_observations),
            "missing_information": list(self.missing_information),
            "explanation_summary": self.explanation_summary,
            "is_simulation": self.is_simulation,
        }


@dataclass
class FusionConfig:
    """Configurable initial engineering parameters for multi-source correlation."""

    max_distance_meters: float = 350.0
    max_time_diff_seconds: float = 600.0
    late_witness_max_seconds: float = 1200.0
    weight_geo: float = 0.30
    weight_time: float = 0.25
    weight_category: float = 0.20
    weight_quality: float = 0.15
    weight_corroboration: float = 0.10
    strong_threshold: float = 0.80
    manual_review_threshold: float = 0.60


class EvidenceFusionEngine:
    """Normalizes heterogeneous CCTV/IoT/Witness evidence and computes explainable correlations."""

    def __init__(self, config: Optional[FusionConfig] = None) -> None:
        self.config = config or FusionConfig()

    def normalize_record(self, raw_record: Any) -> NormalizedEvidence:
        """Normalize an ORM Evidence instance or dict without mutating raw_payload."""
        if isinstance(raw_record, dict):
            get = raw_record.get
        else:
            def get(key: str, default: Any = None) -> Any:
                return getattr(raw_record, key, default)

        evidence_id = str(get("evidence_id") or get("id") or "")
        db_id = get("id") if isinstance(get("id"), int) else None
        source_type = str(get("source_type") or get("source") or "UNKNOWN").strip().upper()
        source_reference = get("source_reference")
        device_id = get("device_id")
        processing_status = str(get("processing_status") or "UNVERIFIED").strip().upper()
        is_simulation = bool(get("is_simulation", False))
        raw_payload = dict(get("raw_payload") or get("payload") or {})

        base_state = FieldState.VERIFIED if processing_status == "VERIFIED" else FieldState.UNVERIFIED
        missing_fields: List[str] = []
        quality_issues: List[str] = []

        # 1. Timestamp normalization & consistency checks
        ev_ts = _ensure_utc(get("event_timestamp") or get("timestamp"))
        rx_ts = _ensure_utc(get("received_timestamp")) or datetime.now(timezone.utc)

        if ev_ts is None:
            missing_fields.append("event_timestamp")
            quality_issues.append("Missing or unparseable event timestamp.")
            ev_ts_field = NormalizedField(None, FieldState.UNKNOWN, "Event timestamp missing or invalid.")
        else:
            skew_sec = (ev_ts - rx_ts).total_seconds()
            if skew_sec > 300:
                quality_issues.append(f"Event timestamp is {skew_sec:.0f}s ahead of received timestamp.")
                ev_ts_field = NormalizedField(
                    ev_ts,
                    FieldState.CONFLICTING,
                    "Event timestamp precedes/exceeds reception clock significantly.",
                )
            elif (rx_ts - ev_ts).total_seconds() > 86400:
                quality_issues.append("Event timestamp is more than 24 hours older than reception time.")
                ev_ts_field = NormalizedField(ev_ts, FieldState.UNVERIFIED, "Stale event timestamp (>24h).")
            else:
                ev_ts_field = NormalizedField(ev_ts, base_state)

        rx_ts_field = NormalizedField(rx_ts, FieldState.VERIFIED)

        # 2. GPS & location accuracy validation
        raw_lat = get("latitude")
        raw_lon = get("longitude")
        raw_acc = get("location_accuracy")

        lat_valid = isinstance(raw_lat, (int, float)) and not math.isnan(raw_lat) and -90.0 <= float(raw_lat) <= 90.0
        lon_valid = isinstance(raw_lon, (int, float)) and not math.isnan(raw_lon) and -180.0 <= float(raw_lon) <= 180.0

        if raw_lat is None and raw_lon is None:
            missing_fields.append("gps_coordinates")
            lat_field = NormalizedField(None, FieldState.UNKNOWN, "GPS latitude not provided.")
            lon_field = NormalizedField(None, FieldState.UNKNOWN, "GPS longitude not provided.")
        elif not (lat_valid and lon_valid):
            quality_issues.append("Invalid GPS coordinates outside WGS84 bounds.")
            lat_field = NormalizedField(None, FieldState.CONFLICTING, "Invalid latitude discarded from matching.")
            lon_field = NormalizedField(None, FieldState.CONFLICTING, "Invalid longitude discarded from matching.")
        elif float(raw_lat) == 0.0 and float(raw_lon) == 0.0:
            quality_issues.append("Suspicious (0.0, 0.0) GPS coordinate treated as unverified/missing fix.")
            missing_fields.append("gps_coordinates")
            lat_field = NormalizedField(None, FieldState.UNKNOWN, "Null-island (0,0) GPS fix.")
            lon_field = NormalizedField(None, FieldState.UNKNOWN, "Null-island (0,0) GPS fix.")
        else:
            lat_field = NormalizedField(float(raw_lat), base_state)
            lon_field = NormalizedField(float(raw_lon), base_state)

        if raw_acc is None:
            missing_fields.append("location_accuracy")
            acc_field = NormalizedField(None, FieldState.UNKNOWN)
        elif not isinstance(raw_acc, (int, float)) or float(raw_acc) < 0:
            quality_issues.append("Invalid negative location_accuracy.")
            acc_field = NormalizedField(None, FieldState.CONFLICTING)
        else:
            acc_val = float(raw_acc)
            if acc_val > 150.0:
                quality_issues.append(f"Low GPS accuracy ({acc_val:.1f}m).")
            acc_field = NormalizedField(acc_val, base_state)

        # 3. Category, description & source-specific feature extraction
        raw_cat = str(get("event_category") or get("event_type") or "").strip()
        raw_desc = get("description")
        if not raw_cat:
            missing_fields.append("event_category")
            cat_field = NormalizedField("unknown", FieldState.UNKNOWN)
        else:
            cat_state = FieldState.INFERRED if source_type in {"CCTV", "IOT"} and processing_status != "VERIFIED" else base_state
            cat_field = NormalizedField(raw_cat, cat_state)

        if raw_desc and str(raw_desc).strip():
            desc_text = str(raw_desc).strip()
            desc_field = NormalizedField(desc_text, base_state)
        else:
            desc_text = ""
            missing_fields.append("description")
            desc_field = NormalizedField(None, FieldState.UNKNOWN)

        canonical_family = _canonical_event_family(raw_cat, desc_text)
        confidence = max(0.0, min(1.0, float(get("confidence") or 0.0)))

        extracted, source_reliability, extra_issues, extra_missing = self._extract_source_details(
            source_type=source_type,
            raw_payload=raw_payload,
            canonical_family=canonical_family,
            desc_text=desc_text,
            confidence=confidence,
            processing_status=processing_status,
            media_path=get("media_path"),
        )
        quality_issues.extend(extra_issues)
        for item in extra_missing:
            if item not in missing_fields:
                missing_fields.append(item)

        if processing_status == "DUPLICATE":
            quality_issues.append("Evidence is marked DUPLICATE.")

        # Compute overall evidence quality score in [0.0, 1.0]
        quality_score = source_reliability
        if lat_field.value is None or lon_field.value is None:
            quality_score -= 0.15
        if ev_ts_field.value is None:
            quality_score -= 0.25
        if ev_ts_field.state == FieldState.CONFLICTING:
            quality_score -= 0.25
        if acc_field.value is not None and acc_field.value > 150.0:
            quality_score -= 0.10
        if processing_status in {"DUPLICATE", "REJECTED"}:
            quality_score = 0.05
        quality_score = round(max(0.05, min(1.0, quality_score)), 3)

        subject_tags = _extract_subject_tags(f"{raw_cat} {desc_text}")

        return NormalizedEvidence(
            evidence_id=evidence_id,
            db_id=db_id,
            source_type=source_type,
            source_reference=source_reference,
            device_id=device_id,
            processing_status=processing_status,
            is_simulation=is_simulation,
            raw_payload=raw_payload,
            event_timestamp=ev_ts_field,
            received_timestamp=rx_ts_field,
            latitude=lat_field,
            longitude=lon_field,
            location_accuracy=acc_field,
            event_category=cat_field,
            canonical_family=canonical_family,
            description=desc_field,
            confidence=confidence,
            source_reliability=round(source_reliability, 3),
            quality_score=quality_score,
            missing_fields=missing_fields,
            quality_issues=quality_issues,
            extracted_observations=extracted,
            subject_tags=subject_tags,
        )

    def _extract_source_details(
        self,
        *,
        source_type: str,
        raw_payload: Dict[str, Any],
        canonical_family: str,
        desc_text: str,
        confidence: float,
        processing_status: str,
        media_path: Optional[str],
    ) -> Tuple[Dict[str, Any], float, List[str], List[str]]:
        """Extract source-specific observations and baseline reliability."""
        issues: List[str] = []
        missing: List[str] = []

        if source_type == "CCTV":
            tracked_objs = raw_payload.get("tracked_objects") or []
            observations = raw_payload.get("evidence_observations") or []
            extracted = {
                "video_id": raw_payload.get("video_id") or raw_payload.get("job_id"),
                "candidate_id": raw_payload.get("candidate_id"),
                "classification": raw_payload.get("classification"),
                "start_timestamp": raw_payload.get("start_timestamp"),
                "end_timestamp": raw_payload.get("end_timestamp"),
                "tracked_objects": tracked_objs,
                "vehicle_count": sum(
                    1 for obj in tracked_objs
                    if str(obj.get("class_name", "")).lower() in {"car", "truck", "bus", "motorcycle", "bicycle"}
                ),
                "pedestrian_count": sum(
                    1 for obj in tracked_objs if str(obj.get("class_name", "")).lower() == "person"
                ),
                "observations": observations,
                "is_experimental": raw_payload.get("is_experimental", True),
            }
            if not tracked_objs:
                missing.append("tracked_objects")
            reliability = 0.65 + (0.20 * confidence)
            if canonical_family == "non_accident":
                reliability = 0.35
            return extracted, min(0.85, reliability), issues, missing

        if source_type == "IOT":
            impact = raw_payload.get("impact_magnitude")
            accel = raw_payload.get("accelerometer") or {}
            gyro = raw_payload.get("gyroscope") or {}
            emergency_btn = bool(raw_payload.get("emergency_button", False))
            battery = raw_payload.get("battery_level")
            signal = raw_payload.get("signal_strength")

            reliability = 0.72
            if battery is not None and float(battery) <= 10.0:
                issues.append(f"Low IoT battery ({battery}%).")
                reliability -= 0.25
            if signal is not None and float(signal) <= -110.0:
                issues.append(f"Weak IoT cellular/RF signal ({signal} dBm).")
                reliability -= 0.15
            if canonical_family == "sensor_malfunction":
                issues.append("IoT telemetry indicates possible sensor malfunction.")
                reliability = 0.15
            if impact is None:
                missing.append("impact_magnitude")

            extracted = {
                "impact_magnitude": impact,
                "accelerometer": accel,
                "gyroscope": gyro,
                "emergency_button": emergency_btn,
                "battery_level": battery,
                "signal_strength": signal,
                "scenario": raw_payload.get("scenario"),
            }
            return extracted, max(0.10, min(0.88, reliability)), issues, missing

        if source_type == "WITNESS":
            has_photo = bool(media_path or raw_payload.get("has_photo"))
            cues = self._extract_witness_clinical_cues(desc_text)
            reliability = 0.55 + (0.12 if has_photo else 0.0)
            if processing_status == "VERIFIED":
                reliability += 0.18
            if not has_photo:
                missing.append("witness_photo")
            extracted = {
                "has_photo": has_photo,
                "reported_cues": cues,
                "location_description": raw_payload.get("location_description"),
            }
            return extracted, min(0.85, reliability), issues, missing

        return {}, 0.40, ["Unknown evidence source_type."], []

    @staticmethod
    def _extract_witness_clinical_cues(text: str) -> List[str]:
        """Extract reported (unverified) symptom/injury keywords using whole-word boundaries."""
        lower = text.lower()
        cue_map = {
            "unconscious": ("unconscious", "unresponsive", "passed out", "not waking", "fainted"),
            "abnormal_breathing": ("not breathing", "difficulty breathing", "gasping", "shortness of breath", "abnormal breathing"),
            "bleeding": ("bleeding", "blood", "hemorrhage"),
            "entrapment": ("trapped", "entrapment", "pinned", "stuck inside", "crushed"),
            "head": ("head", "concussion", "skull", "forehead"),
            "spine_neck_back": ("spine", "spinal", "neck", "back pain", "cannot move"),
            "chest": ("chest", "rib", "ribs"),
            "abdomen": ("abdomen", "abdominal", "stomach"),
            "fracture": ("fracture", "broken", "deformed limb", "leg broken", "arm broken"),
            "burns": ("burn", "burns", "burned", "fire", "flame"),
            "conscious_stable": ("conscious", "talking", "walking", "alert", "no injury", "unhurt"),
        }
        found: List[str] = []
        for label, keywords in cue_map.items():
            if any(re.search(rf"\b{re.escape(kw)}\b", lower) for kw in keywords):
                found.append(label)
        return found

    def score_pair(self, ev_a: NormalizedEvidence, ev_b: NormalizedEvidence) -> PairMatchResult:
        """Compute explainable correlation score and classification for two evidence records."""
        cfg = self.config
        increasing: List[str] = []
        reducing: List[str] = []
        missing: List[str] = []
        conflicts: List[str] = []

        # 1. Geographic proximity (30%)
        distance_m: Optional[float] = None
        lat_a, lon_a = ev_a.latitude.value, ev_a.longitude.value
        lat_b, lon_b = ev_b.latitude.value, ev_b.longitude.value

        if lat_a is None or lon_a is None or lat_b is None or lon_b is None:
            geo_score = 0.0
            missing.append("gps_coordinates")
            reducing.append("GPS coordinates missing on at least one record (not treated as a match).")
        else:
            distance_m = round(_haversine_meters(lat_a, lon_a, lat_b, lon_b), 2)
            # Expand effective tolerance slightly when GPS accuracy is degraded
            acc_a = ev_a.location_accuracy.value or 15.0
            acc_b = ev_b.location_accuracy.value or 15.0
            eff_max_dist = cfg.max_distance_meters + min(150.0, 0.25 * (acc_a + acc_b))
            if distance_m <= 50.0:
                geo_score = 1.0
                increasing.append(f"Reported locations are very close ({distance_m:.1f}m apart).")
            elif distance_m <= eff_max_dist:
                geo_score = round(1.0 - 0.5 * ((distance_m - 50.0) / max(1.0, eff_max_dist - 50.0)), 3)
                increasing.append(f"Reported locations are within tolerance ({distance_m:.1f}m <= {eff_max_dist:.0f}m).")
            else:
                geo_score = 0.0
                reducing.append(f"Locations are {distance_m:.1f}m apart (exceeds {eff_max_dist:.0f}m tolerance).")

        # 2. Temporal compatibility (25%)
        time_diff_s: Optional[float] = None
        ts_a, ts_b = ev_a.event_timestamp.value, ev_b.event_timestamp.value

        if ts_a is None or ts_b is None:
            time_score = 0.0
            missing.append("event_timestamp")
            reducing.append("Event timestamp missing on at least one record.")
        else:
            time_diff_s = round(abs((ts_a - ts_b).total_seconds()), 2)
            has_witness = "WITNESS" in {ev_a.source_type, ev_b.source_type}
            max_window = cfg.late_witness_max_seconds if has_witness else cfg.max_time_diff_seconds
            if time_diff_s <= 60.0:
                time_score = 1.0
                increasing.append(f"Timestamps are closely aligned ({time_diff_s:.0f}s apart).")
            elif time_diff_s <= max_window:
                time_score = round(max(0.2, 1.0 - 0.8 * ((time_diff_s - 60.0) / max(1.0, max_window - 60.0))), 3)
                if has_witness and time_diff_s > cfg.max_time_diff_seconds:
                    increasing.append(f"Late witness report within extended window ({time_diff_s:.0f}s apart).")
                else:
                    increasing.append(f"Timestamps fall within correlation window ({time_diff_s:.0f}s apart).")
            else:
                time_score = 0.0
                reducing.append(f"Timestamp gap of {time_diff_s:.0f}s exceeds {max_window:.0f}s correlation window.")

        if ev_a.event_timestamp.state == FieldState.CONFLICTING or ev_b.event_timestamp.state == FieldState.CONFLICTING:
            conflicts.append("At least one evidence record has a clock-skewed/conflicting timestamp.")
            time_score = min(time_score, 0.3)

        # 3. Event category compatibility & contradiction check (20%)
        cat_score, cat_conflicts = self._score_category_compatibility(ev_a, ev_b)
        if cat_conflicts:
            conflicts.extend(cat_conflicts)
            reducing.extend(cat_conflicts)
        elif cat_score >= 0.8:
            increasing.append(
                f"Event categories are compatible ({ev_a.canonical_family} / {ev_b.canonical_family})."
            )
        elif cat_score > 0.0:
            increasing.append(
                f"Event categories are moderately compatible ({ev_a.canonical_family} vs {ev_b.canonical_family})."
            )
        else:
            reducing.append(
                f"Event categories do not support matching ({ev_a.canonical_family} vs {ev_b.canonical_family})."
            )

        # Check conflicting witness/source observations
        obs_conflicts = self._detect_observation_conflicts(ev_a, ev_b)
        if obs_conflicts:
            conflicts.extend(obs_conflicts)
            reducing.extend(obs_conflicts)

        # 4. Evidence quality (15%)
        qual_score = round((ev_a.quality_score + ev_b.quality_score) / 2.0, 3)
        if qual_score >= 0.70:
            increasing.append(f"Combined evidence quality is adequate ({qual_score:.2f}).")
        else:
            reducing.append(f"Evidence quality is reduced due to missing/degraded fields ({qual_score:.2f}).")

        # 5. Independent source corroboration (10%)
        if ev_a.source_type != ev_b.source_type:
            corr_score = 1.0
            increasing.append(f"Independent multi-source corroboration ({ev_a.source_type} + {ev_b.source_type}).")
        elif ev_a.device_id and ev_b.device_id and ev_a.device_id != ev_b.device_id:
            corr_score = 0.75
            increasing.append(f"Independent sensors/cameras of same type ({ev_a.device_id} + {ev_b.device_id}).")
        elif ev_a.source_reference != ev_b.source_reference and (ev_a.source_reference or ev_b.source_reference):
            corr_score = 0.70
            increasing.append(f"Multiple distinct {ev_a.source_type} reports.")
        else:
            corr_score = 0.30
            reducing.append(f"Same source type ({ev_a.source_type}) without confirmed independent device ID.")

        # Weighted aggregate
        raw_score = (
            cfg.weight_geo * geo_score
            + cfg.weight_time * time_score
            + cfg.weight_category * cat_score
            + cfg.weight_quality * qual_score
            + cfg.weight_corroboration * corr_score
        )

        # Contradiction penalty & safety guards
        if cat_conflicts:
            raw_score = max(0.0, raw_score - 0.30)

        # Hard safety guards: never merge across large spatial/temporal gaps, duplicates, or non-accidents
        hard_separate_reasons: List[str] = []
        if ev_a.processing_status in {"DUPLICATE", "REJECTED"} or ev_b.processing_status in {"DUPLICATE", "REJECTED"}:
            hard_separate_reasons.append("Duplicate or rejected evidence cannot be merged.")
        if "non_accident" in {ev_a.canonical_family, ev_b.canonical_family} or "sensor_malfunction" in {ev_a.canonical_family, ev_b.canonical_family}:
            hard_separate_reasons.append("Non-accident or sensor-malfunction evidence kept separate.")
        if distance_m is not None and geo_score == 0.0:
            hard_separate_reasons.append("Geographic separation exceeds correlation threshold.")
        if time_diff_s is not None and time_score == 0.0:
            hard_separate_reasons.append("Temporal separation exceeds correlation threshold.")
        if cat_conflicts:
            hard_separate_reasons.append("Incompatible event descriptions or categories detected.")

        final_score = round(min(1.0, max(0.0, raw_score)), 3)

        if hard_separate_reasons:
            classification = MatchClassification.KEEP_SEPARATE
            # Cap score below manual review threshold when hard separation guard triggers
            final_score = round(min(final_score, cfg.manual_review_threshold - 0.05), 3)
            for reason in hard_separate_reasons:
                if reason not in reducing:
                    reducing.append(reason)
        elif final_score >= cfg.strong_threshold:
            classification = MatchClassification.STRONG_MATCH_CANDIDATE
        elif final_score >= cfg.manual_review_threshold:
            classification = MatchClassification.MANUAL_REVIEW
        else:
            classification = MatchClassification.KEEP_SEPARATE

        for mf in ev_a.missing_fields + ev_b.missing_fields:
            if mf not in missing:
                missing.append(mf)

        summary = (
            f"MATCH PROPOSAL ({classification.value}, score={final_score:.2f}) between "
            f"{ev_a.source_type} ({ev_a.evidence_id}) and {ev_b.source_type} ({ev_b.evidence_id})."
        )

        explanation = FusionExplanation(
            summary=summary,
            increasing_factors=increasing,
            reducing_factors=reducing,
            missing_fields=missing,
            conflicting_observations=conflicts,
            factor_breakdown={
                "geographic": geo_score,
                "temporal": time_score,
                "category": cat_score,
                "quality": qual_score,
                "corroboration": corr_score,
            },
            weights_used={
                "geographic": cfg.weight_geo,
                "temporal": cfg.weight_time,
                "category": cfg.weight_category,
                "quality": cfg.weight_quality,
                "corroboration": cfg.weight_corroboration,
            },
        )

        return PairMatchResult(
            evidence_a_id=ev_a.evidence_id,
            evidence_b_id=ev_b.evidence_id,
            match_score=final_score,
            classification=classification,
            geographic_score=geo_score,
            temporal_score=time_score,
            category_score=cat_score,
            quality_score=qual_score,
            corroboration_score=corr_score,
            distance_meters=distance_m,
            time_diff_seconds=time_diff_s,
            explanation=explanation,
        )

    @staticmethod
    def _score_category_compatibility(
        ev_a: NormalizedEvidence,
        ev_b: NormalizedEvidence,
    ) -> Tuple[float, List[str]]:
        """Evaluate whether two evidence categories/descriptions can describe the same incident."""
        fa, fb = ev_a.canonical_family, ev_b.canonical_family
        conflicts: List[str] = []

        if "non_accident" in {fa, fb} or "sensor_malfunction" in {fa, fb}:
            if fa != fb:
                conflicts.append(f"Contradictory status: {fa} vs {fb}.")
            return 0.0, conflicts

        # Check explicit subject tag contradictions (e.g. motorcycle-only vs bus crash, minor vs severe)
        tags_a, tags_b = ev_a.subject_tags, ev_b.subject_tags
        vehicle_types = {"two_wheeler", "bus", "truck"}
        vt_a = tags_a & vehicle_types
        vt_b = tags_b & vehicle_types
        if vt_a and vt_b and not (vt_a & vt_b) and "car" not in tags_a and "car" not in tags_b:
            conflicts.append(f"Incompatible vehicle descriptions reported ({sorted(vt_a)} vs {sorted(vt_b)}).")
            return 0.0, conflicts

        if "minor" in tags_a and "severe" in tags_b or "severe" in tags_a and "minor" in tags_b:
            conflicts.append("Conflicting severity descriptions (minor vs severe/critical).")
            return 0.15, conflicts

        if fa == fb:
            return 1.0, conflicts

        compatible_pairs = {
            frozenset({"collision", "emergency_sos"}): 0.85,
            frozenset({"collision", "rollover"}): 0.85,
            frozenset({"collision", "pedestrian_impact"}): 0.75,
            frozenset({"collision", "sudden_braking_or_uncertain"}): 0.65,
            frozenset({"collision", "fire_or_burn"}): 0.65,
            frozenset({"pedestrian_impact", "sudden_braking_or_uncertain"}): 0.65,
            frozenset({"emergency_sos", "sudden_braking_or_uncertain"}): 0.65,
            frozenset({"emergency_sos", "pedestrian_impact"}): 0.80,
            frozenset({"emergency_sos", "rollover"}): 0.85,
            frozenset({"emergency_sos", "fire_or_burn"}): 0.75,
        }
        pair_key = frozenset({fa, fb})
        if pair_key in compatible_pairs:
            return compatible_pairs[pair_key], conflicts

        if "other" in {fa, fb}:
            return 0.50, conflicts

        conflicts.append(f"Incompatible event categories: {fa} vs {fb}.")
        return 0.10, conflicts

    @staticmethod
    def _detect_observation_conflicts(
        ev_a: NormalizedEvidence,
        ev_b: NormalizedEvidence,
    ) -> List[str]:
        """Detect contradictory clinical/scene observations across correlated evidence."""
        conflicts: List[str] = []
        cues_a = set(ev_a.extracted_observations.get("reported_cues") or [])
        cues_b = set(ev_b.extracted_observations.get("reported_cues") or [])
        severe_cues = {"unconscious", "abnormal_breathing", "bleeding", "entrapment"}
        if ("conscious_stable" in cues_a and (cues_b & severe_cues)) or (
            "conscious_stable" in cues_b and (cues_a & severe_cues)
        ):
            conflicts.append(
                "Conflicting witness observations: one report indicates conscious/stable while another reports severe trauma/unresponsiveness."
            )
        return conflicts

    def correlate(self, raw_records: Sequence[Any]) -> Tuple[List[NormalizedEvidence], List[PairMatchResult], List[FusionGroupProposal]]:
        """Normalize a batch of evidence, score all eligible pairs, and propose fusion groups."""
        normalized = [self.normalize_record(rec) for rec in raw_records]
        eligible = [
            ev for ev in normalized
            if ev.processing_status not in {"DUPLICATE", "REJECTED"}
        ]

        pair_results: List[PairMatchResult] = []
        adjacency: Dict[str, List[PairMatchResult]] = {ev.evidence_id: [] for ev in eligible}

        for i in range(len(eligible)):
            for j in range(i + 1, len(eligible)):
                pair = self.score_pair(eligible[i], eligible[j])
                pair_results.append(pair)
                if pair.classification in {
                    MatchClassification.STRONG_MATCH_CANDIDATE,
                    MatchClassification.MANUAL_REVIEW,
                }:
                    adjacency[eligible[i].evidence_id].append(pair)
                    adjacency[eligible[j].evidence_id].append(pair)

        # Build connected components of matchable records
        visited: Set[str] = set()
        ev_by_id = {ev.evidence_id: ev for ev in eligible}
        groups: List[FusionGroupProposal] = []

        for ev in eligible:
            if ev.evidence_id in visited:
                continue
            component_ids: List[str] = []
            stack = [ev.evidence_id]
            while stack:
                curr = stack.pop()
                if curr in visited:
                    continue
                visited.add(curr)
                component_ids.append(curr)
                for edge in adjacency.get(curr, []):
                    neighbor = edge.evidence_b_id if edge.evidence_a_id == curr else edge.evidence_a_id
                    if neighbor not in visited:
                        stack.append(neighbor)

            component_set = set(component_ids)
            comp_pairs = [
                p for p in pair_results
                if p.evidence_a_id in component_set
                and p.evidence_b_id in component_set
                and p.classification != MatchClassification.KEEP_SEPARATE
            ]

            if len(component_ids) == 1:
                single = ev_by_id[component_ids[0]]
                groups.append(
                    FusionGroupProposal(
                        contributing_evidence_ids=component_ids,
                        classification=MatchClassification.KEEP_SEPARATE,
                        overall_score=round(single.quality_score * 0.5, 3),
                        pair_matches=[],
                        conflicting_observations=list(single.quality_issues),
                        missing_information=list(single.missing_fields),
                        explanation_summary=(
                            f"Single uncorroborated {single.source_type} evidence ({single.evidence_id}); "
                            "requires additional corroboration or manual review."
                        ),
                        is_simulation=single.is_simulation,
                    )
                )
            else:
                avg_score = round(sum(p.match_score for p in comp_pairs) / len(comp_pairs), 3)
                group_cls = (
                    MatchClassification.STRONG_MATCH_CANDIDATE
                    if avg_score >= self.config.strong_threshold
                    else MatchClassification.MANUAL_REVIEW
                )
                all_conflicts: List[str] = []
                all_missing: List[str] = []
                for p in comp_pairs:
                    for c in p.explanation.conflicting_observations:
                        if c not in all_conflicts:
                            all_conflicts.append(c)
                    for m in p.explanation.missing_fields:
                        if m not in all_missing:
                            all_missing.append(m)

                sources_str = ", ".join(sorted({ev_by_id[eid].source_type for eid in component_ids}))
                groups.append(
                    FusionGroupProposal(
                        contributing_evidence_ids=sorted(component_ids),
                        classification=group_cls,
                        overall_score=avg_score,
                        pair_matches=comp_pairs,
                        conflicting_observations=all_conflicts,
                        missing_information=all_missing,
                        explanation_summary=(
                            f"Proposed {group_cls.value} grouping {len(component_ids)} evidence records "
                            f"({sources_str}) with average correlation score {avg_score:.2f}."
                        ),
                        is_simulation=any(ev_by_id[eid].is_simulation for eid in component_ids),
                    )
                )

        return normalized, pair_results, groups
