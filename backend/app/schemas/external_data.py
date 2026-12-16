"""Pydantic schemas for external open-data APIs, mapped facilities, routes, and MoRTH statistics."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field


class MappedFacilityRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    source: str
    source_id: str
    name: str
    facility_type: str
    latitude: float
    longitude: float
    address: Optional[str] = None
    bbox_key: str
    verification_status: str
    mapped_attributes: Dict[str, Any]
    unknown_attributes: List[str]
    linked_hospital_id: Optional[int] = None
    source_attribution: str
    last_fetched_at: datetime
    is_stale: bool


class OSMHospitalsResponse(BaseModel):
    bbox: str
    from_cache: bool
    is_stale: bool
    provider_used: Optional[str] = None
    last_fetched_at: Optional[datetime] = None
    warning: Optional[str] = None
    source_label: str = "Mapped hospital — OpenStreetMap (Overpass API)"
    count: int
    facilities: List[MappedFacilityRead]


class RouteQueryResponse(BaseModel):
    route_calculation_status: str
    from_cache: bool
    origin: Dict[str, float]
    destination: Dict[str, float]
    distance_km: Optional[float] = None
    estimated_travel_time_min: Optional[float] = None
    geometry: Optional[Dict[str, Any]] = None
    source: str
    attribution: str
    is_live_traffic: bool
    confidence: float
    error: Optional[str] = None


class ReverseGeocodeResponse(BaseModel):
    status: str
    from_cache: bool
    is_stale: bool
    latitude: float
    longitude: float
    display_name: str
    address: Dict[str, Any]
    source: str
    attribution: str
    last_fetched_at: Optional[datetime] = None
    warning: Optional[str] = None


class AccidentStatisticRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    state_ut: str
    district: str
    year: int
    total_accidents: int
    persons_killed: int
    persons_injured: Optional[int] = None
    severity_per_100: Optional[float] = None
    road_category: str
    primary_cause: Optional[str] = None
    source_name: str
    publication_date: str
    dataset_resource_id: Optional[str] = None
    data_provenance: str
    imported_at: datetime


class AccidentStatisticsResponse(BaseModel):
    data_provenance: str
    source_label: str
    disclaimer: str
    count: int
    records: List[AccidentStatisticRead]


class AccidentStatImportRequest(BaseModel):
    source_name: str = Field(default="MoRTH Custom Dataset Import", min_length=2, max_length=180)
    publication_date: str = Field(default="2023-10-30", min_length=4, max_length=40)
    records: Optional[List[Dict[str, Any]]] = None
    csv_text: Optional[str] = None


class ExternalRefreshRequest(BaseModel):
    latitude: Optional[float] = Field(default=None, ge=-90.0, le=90.0)
    longitude: Optional[float] = Field(default=None, ge=-180.0, le=180.0)
    delta_deg: Optional[float] = Field(default=None, gt=0.0, le=0.5)
    refresh_overpass: bool = True
    refresh_data_gov_in: bool = False
