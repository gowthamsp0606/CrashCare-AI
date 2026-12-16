"""Structured ambulance equipment and crew qualification registry with expiration validation."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

CATEGORY_TIER_ORDER: Dict[str, int] = {
    "BLS": 1,
    "ALS": 2,
    "CCT": 3,
}

# Canonical equipment codes
EQUIPMENT_CATALOG: Dict[str, str] = {
    "oxygen_supply": "Medical Oxygen Supply",
    "patient_monitor": "Multiparameter Patient Monitor",
    "defibrillator": "Automated/Manual Defibrillator",
    "suction_equipment": "Portable Suction Equipment",
    "ventilator": "Transport Mechanical Ventilator",
    "infusion_pump": "Infusion / Syringe Pump",
    "emergency_airway_equipment": "Emergency Airway Management Kit",
    "patient_transport_equipment": "Stretcher & Immobilization Transport Equipment",
}

# Canonical crew role codes
CREW_ROLE_CATALOG: Dict[str, str] = {
    "EMT": "Emergency Medical Technician",
    "PARAMEDIC": "Paramedic",
    "ALS_TRAINED": "Advanced Life Support Trained Personnel",
    "CCT_SPECIALIST": "Critical-Care Trained Medical Personnel",
}

# Higher-acuity verified clinical roles satisfy lower-tier role prerequisites
ROLE_IMPLIES: Dict[str, Set[str]] = {
    "EMT": {"EMT"},
    "ALS_TRAINED": {"ALS_TRAINED", "EMT"},
    "PARAMEDIC": {"PARAMEDIC", "ALS_TRAINED", "EMT"},
    "CCT_SPECIALIST": {"CCT_SPECIALIST", "ALS_TRAINED", "EMT"},
}


@dataclass(frozen=True)
class CategoryRequirementProfile:
    """Configurable baseline equipment and crew requirements for a category."""

    category: str
    mandatory_equipment: Tuple[str, ...]
    recommended_equipment: Tuple[str, ...]
    mandatory_crew_roles: Tuple[str, ...]


DEFAULT_CAPABILITY_PROFILES: Dict[str, CategoryRequirementProfile] = {
    "BLS": CategoryRequirementProfile(
        category="BLS",
        mandatory_equipment=(
            "oxygen_supply",
            "suction_equipment",
            "patient_transport_equipment",
        ),
        recommended_equipment=("defibrillator",),
        mandatory_crew_roles=("EMT",),
    ),
    "ALS": CategoryRequirementProfile(
        category="ALS",
        mandatory_equipment=(
            "oxygen_supply",
            "patient_monitor",
            "defibrillator",
            "suction_equipment",
            "emergency_airway_equipment",
            "patient_transport_equipment",
        ),
        recommended_equipment=("infusion_pump",),
        mandatory_crew_roles=("PARAMEDIC", "ALS_TRAINED"),
    ),
    "CCT": CategoryRequirementProfile(
        category="CCT",
        mandatory_equipment=(
            "oxygen_supply",
            "patient_monitor",
            "defibrillator",
            "suction_equipment",
            "ventilator",
            "infusion_pump",
            "emergency_airway_equipment",
            "patient_transport_equipment",
        ),
        recommended_equipment=(),
        mandatory_crew_roles=("CCT_SPECIALIST", "PARAMEDIC"),
    ),
}


@dataclass
class CapabilityValidationResult:
    """Result of validating an ambulance's actual registered equipment, crew, and certification."""

    valid_for_category: bool
    registered_category: str
    certification_valid: bool
    verified_equipment_codes: Set[str] = field(default_factory=set)
    verified_crew_roles: Set[str] = field(default_factory=set)
    expired_items: List[str] = field(default_factory=list)
    unverified_items: List[str] = field(default_factory=list)
    missing_items: List[str] = field(default_factory=list)
    issues: List[str] = field(default_factory=list)


def _to_utc(dt: Optional[datetime]) -> Optional[datetime]:
    """Normalize optional datetime to UTC."""
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def validate_ambulance_registry(
    ambulance: Any,
    now: Optional[datetime] = None,
    profiles: Optional[Dict[str, CategoryRequirementProfile]] = None,
) -> CapabilityValidationResult:
    """Validate an ambulance against its registered profile, equipment, and crew (never assumes!)."""
    ref_now = _to_utc(now) or datetime.now(timezone.utc)
    catalog = profiles or DEFAULT_CAPABILITY_PROFILES
    reg_category = str(getattr(ambulance, "category", None) or getattr(ambulance, "capability", "BLS")).upper()

    result = CapabilityValidationResult(
        valid_for_category=False,
        registered_category=reg_category,
        certification_valid=False,
    )

    profile = getattr(ambulance, "capability_profile", None)
    if profile is None:
        result.issues.append("No capability profile registered for this ambulance.")
    else:
        cert_status = str(getattr(profile, "certification_status", "UNVERIFIED")).upper()
        cert_exp = _to_utc(getattr(profile, "certification_expires_at", None))
        if cert_status != "VERIFIED":
            result.issues.append(f"Capability certification status is {cert_status} (not VERIFIED).")
        elif cert_exp is not None and cert_exp <= ref_now:
            result.issues.append(f"Capability certification expired at {cert_exp.isoformat()}.")
            result.expired_items.append("capability_certification")
        else:
            result.certification_valid = True

    equipment_rows: Sequence[Any] = getattr(ambulance, "equipment_items", None) or []
    for item in equipment_rows:
        code = str(getattr(item, "equipment_code", "")).strip().lower()
        is_op = bool(getattr(item, "is_operational", False))
        is_ver = bool(getattr(item, "is_verified", False))
        qty = int(getattr(item, "quantity", 0) or 0)
        exp = _to_utc(getattr(item, "expires_at", None))

        if exp is not None and exp <= ref_now:
            result.expired_items.append(f"equipment:{code}")
            continue
        if not is_ver or not is_op or qty <= 0:
            result.unverified_items.append(f"equipment:{code}")
            continue
        result.verified_equipment_codes.add(code)

    crew_rows: Sequence[Any] = getattr(ambulance, "crew_members", None) or []
    for member in crew_rows:
        role = str(getattr(member, "role_code", "")).strip().upper()
        is_ver = bool(getattr(member, "is_verified", False))
        on_duty = bool(getattr(member, "is_on_duty", False))
        exp = _to_utc(getattr(member, "expires_at", None))

        if exp is not None and exp <= ref_now:
            result.expired_items.append(f"crew:{role}")
            continue
        if not is_ver or not on_duty:
            result.unverified_items.append(f"crew:{role}")
            continue
        result.verified_crew_roles.update(ROLE_IMPLIES.get(role, {role}))

    # Check if registered items satisfy the ambulance's own declared category baseline
    own_profile = catalog.get(reg_category)
    if own_profile is not None:
        for eq in own_profile.mandatory_equipment:
            if eq not in result.verified_equipment_codes:
                result.missing_items.append(f"equipment:{eq}")
        for role in own_profile.mandatory_crew_roles:
            if role not in result.verified_crew_roles:
                result.missing_items.append(f"crew:{role}")

    if result.expired_items:
        result.issues.append("Expired registry entries: " + ", ".join(sorted(result.expired_items)))
    if result.missing_items:
        result.issues.append(
            f"Incomplete registry for {reg_category}: missing {', '.join(sorted(result.missing_items))}"
        )

    result.valid_for_category = (
        result.certification_valid
        and not result.missing_items
        and reg_category in CATEGORY_TIER_ORDER
    )
    return result
