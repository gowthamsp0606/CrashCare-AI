"""OpenStreetMap (OSM) element normalization and safe attribute extraction."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional


DEFAULT_UNKNOWN_CLINICAL_ATTRIBUTES: List[str] = [
    "verified_trauma_level",
    "icu_bed_availability",
    "neuro_icu_availability",
    "cardiac_icu_availability",
    "operating_theatre_readiness",
    "specialist_on_duty_status",
    "blood_bank_readiness",
    "incoming_patient_acceptance",
]


@dataclass
class ParsedOSMFacility:
    """Validated healthcare facility parsed from OpenStreetMap / Overpass."""

    source: str
    source_id: str
    name: str
    facility_type: str
    latitude: float
    longitude: float
    address: Optional[str]
    mapped_attributes: Dict[str, Any]
    unknown_attributes: List[str]
    source_attribution: str


def _valid_coords(lat: Any, lon: Any) -> bool:
    try:
        flat = float(lat)
        flon = float(lon)
    except (TypeError, ValueError):
        return False
    return -90.0 <= flat <= 90.0 and -180.0 <= flon <= 180.0 and not (flat == 0.0 and flon == 0.0)


def _format_osm_address(tags: Dict[str, Any]) -> Optional[str]:
    parts = [
        tags.get("addr:full"),
        tags.get("addr:housenumber"),
        tags.get("addr:street"),
        tags.get("addr:suburb") or tags.get("addr:neighbourhood"),
        tags.get("addr:city") or tags.get("addr:town") or tags.get("addr:village"),
        tags.get("addr:state"),
        tags.get("addr:postcode"),
    ]
    clean = [str(p).strip() for p in parts if p and str(p).strip()]
    return ", ".join(dict.fromkeys(clean)) if clean else None


def parse_overpass_elements(elements: List[Dict[str, Any]]) -> List[ParsedOSMFacility]:
    """Parse raw Overpass API JSON elements into normalized healthcare facilities.

    Never invents capabilities, ICU beds, or trauma center status from a facility name.
    """
    parsed: List[ParsedOSMFacility] = []
    seen_ids: set[str] = set()

    for elem in elements:
        if not isinstance(elem, dict):
            continue
        osm_type = str(elem.get("type") or "").strip().lower()
        osm_id = elem.get("id")
        if osm_type not in {"node", "way", "relation"} or osm_id is None:
            continue

        source_id = f"{osm_type}/{osm_id}"
        if source_id in seen_ids:
            continue

        # Ways/relations returned with `out center;` expose coordinates under `center`
        center = elem.get("center") if isinstance(elem.get("center"), dict) else {}
        lat = elem.get("lat") if elem.get("lat") is not None else center.get("lat")
        lon = elem.get("lon") if elem.get("lon") is not None else center.get("lon")
        if not _valid_coords(lat, lon):
            continue

        tags = elem.get("tags") if isinstance(elem.get("tags"), dict) else {}
        raw_name = str(tags.get("name") or tags.get("name:en") or "").strip()
        if not raw_name:
            raw_name = f"Unnamed OSM Healthcare Facility ({source_id})"

        facility_type = str(
            tags.get("amenity") or tags.get("healthcare") or "hospital"
        ).strip().lower()

        mapped_attrs: Dict[str, Any] = {}
        interesting_keys = (
            "amenity",
            "healthcare",
            "healthcare:speciality",
            "emergency",
            "operator",
            "operator:type",
            "opening_hours",
            "phone",
            "contact:phone",
            "wheelchair",
            "beds",
            "website",
        )
        for key in interesting_keys:
            val = tags.get(key)
            if val is not None and str(val).strip():
                mapped_attrs[key] = str(val).strip()

        mapped_attrs["osm_raw_tag_notice"] = (
            "Raw OpenStreetMap volunteer tags only; unverified clinical readiness."
        )

        seen_ids.add(source_id)
        parsed.append(
            ParsedOSMFacility(
                source="OPENSTREETMAP_OVERPASS",
                source_id=source_id,
                name=raw_name[:200],
                facility_type=facility_type[:60],
                latitude=round(float(lat), 6),
                longitude=round(float(lon), 6),
                address=_format_osm_address(tags),
                mapped_attributes=mapped_attrs,
                unknown_attributes=list(DEFAULT_UNKNOWN_CLINICAL_ATTRIBUTES),
                source_attribution="Mapped hospital — OpenStreetMap (ODbL)",
            )
        )

    return parsed
