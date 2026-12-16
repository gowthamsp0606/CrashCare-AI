"""Configurable Indian geographical region presets for CrashCare AI."""

from __future__ import annotations

from typing import Dict, List

SUPPORTED_REGIONS: Dict[str, Dict[str, object]] = {
    "SALEM": {
        "region_code": "SALEM",
        "name": "Salem, Tamil Nadu, India",
        "state_ut": "Tamil Nadu",
        "latitude": 11.6643,
        "longitude": 78.1460,
        "default_delta_deg": 0.05,
        "is_default": True,
    },
    "COIMBATORE": {
        "region_code": "COIMBATORE",
        "name": "Coimbatore, Tamil Nadu, India",
        "state_ut": "Tamil Nadu",
        "latitude": 11.0168,
        "longitude": 76.9558,
        "default_delta_deg": 0.05,
        "is_default": False,
    },
    "CHENNAI": {
        "region_code": "CHENNAI",
        "name": "Chennai, Tamil Nadu, India",
        "state_ut": "Tamil Nadu",
        "latitude": 13.0827,
        "longitude": 80.2707,
        "default_delta_deg": 0.05,
        "is_default": False,
    },
    "BENGALURU": {
        "region_code": "BENGALURU",
        "name": "Bengaluru, Karnataka, India",
        "state_ut": "Karnataka",
        "latitude": 12.9716,
        "longitude": 77.5946,
        "default_delta_deg": 0.04,
        "is_default": False,
    },
}


def list_supported_regions() -> List[Dict[str, object]]:
    """Return configured regional hubs for UI/API selection."""
    return list(SUPPORTED_REGIONS.values())
