"""External live-context data source adapter framework."""

from backend.app.data_sources.abdm_hfr import ABDMHFRAdapter
from backend.app.data_sources.base import (
    AdapterStatus,
    BaseDataSourceAdapter,
    CircuitBreaker,
    NormalizedResult,
)
from backend.app.data_sources.morth_blackspot import MoRTHBlackspotAdapter
from backend.app.data_sources.nominatim_adapter import NominatimAdapter
from backend.app.data_sources.open_meteo import OpenMeteoWeatherAdapter
from backend.app.data_sources.osrm_adapter import OSRMAdapter
from backend.app.data_sources.overpass_context import OverpassContextAdapter
from backend.app.data_sources.registry import DataSourceRegistry, get_data_source_registry
from backend.app.data_sources.traffic_adapter import TrafficFlowAdapter

__all__ = [
    "ABDMHFRAdapter",
    "AdapterStatus",
    "BaseDataSourceAdapter",
    "CircuitBreaker",
    "DataSourceRegistry",
    "MoRTHBlackspotAdapter",
    "NominatimAdapter",
    "NormalizedResult",
    "OSRMAdapter",
    "OpenMeteoWeatherAdapter",
    "OverpassContextAdapter",
    "TrafficFlowAdapter",
    "get_data_source_registry",
]
