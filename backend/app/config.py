"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import List

from dotenv import load_dotenv
from pydantic import BaseModel, Field

# Resolve project root relative to backend/app/config.py
PROJECT_ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = PROJECT_ROOT / ".env"

# Load .env if present without overriding explicitly exported environment variables
load_dotenv(dotenv_path=ENV_FILE, override=False)


def _parse_bool(value: str | None, default: bool = False) -> bool:
    """Parse boolean environment variable strings safely."""
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _parse_origins(value: str | None) -> List[str]:
    """Parse a comma-separated list of CORS origins."""
    if not value:
        return [
            "http://localhost:3000",
            "http://127.0.0.1:3000",
            "http://localhost:3001",
            "http://127.0.0.1:3001",
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "https://gowthamsp0606.github.io",
        ]
    return [origin.strip() for origin in value.split(",") if origin.strip()]


class Settings(BaseModel):
    """Strongly typed runtime settings for CrashCare AI."""

    project_name: str = Field(default="CrashCare AI")
    app_name: str = Field(default="CrashCare AI API")
    app_version: str = Field(default="1.0.0")
    environment: str = Field(default="development")
    debug: bool = Field(default=True)

    database_url: str = Field(default="sqlite:///./crashcare.db")
    upload_dir: Path = Field(default=PROJECT_ROOT / "uploads")
    allowed_origins: List[str] = Field(default_factory=lambda: _parse_origins(None))
    cors_allow_origin_regex: str | None = Field(default=None)
    simulation_mode: bool = Field(default=False)
    auto_seed_demo: bool = Field(default=False)

    api_v1_prefix: str = Field(default="/api/v1")
    host: str = Field(default="127.0.0.1")
    port: int = Field(default=8000)

    # Computer Vision / CCTV settings
    yolo_model_path: str = Field(default="yolov8n.pt")
    yolo_confidence_threshold: float = Field(default=0.35)
    yolo_device: str = Field(default="cpu")
    cctv_sample_interval_seconds: float = Field(default=0.25)
    cctv_max_upload_mb: int = Field(default=200)
    cctv_allowed_extensions: List[str] = Field(
        default_factory=lambda: [".mp4", ".avi", ".mov", ".mkv", ".webm"]
    )

    # Evidence ingestion, witness uploads & security settings
    witness_max_upload_mb: int = Field(default=10)
    witness_allowed_extensions: List[str] = Field(
        default_factory=lambda: [".jpg", ".jpeg", ".png", ".webp"]
    )
    duplicate_window_seconds: int = Field(default=300)
    rate_limit_requests_per_minute: int = Field(default=60)
    admin_access_token: str = Field(default="")

    # Evidence Fusion & Correlation settings (initial engineering defaults)
    fusion_max_distance_meters: float = Field(default=350.0)
    fusion_max_time_diff_seconds: float = Field(default=600.0)
    fusion_weight_geo: float = Field(default=0.30)
    fusion_weight_time: float = Field(default=0.25)
    fusion_weight_category: float = Field(default=0.20)
    fusion_weight_quality: float = Field(default=0.15)
    fusion_weight_corroboration: float = Field(default=0.10)
    fusion_strong_threshold: float = Field(default=0.80)
    fusion_manual_review_threshold: float = Field(default=0.60)

    # Ambulance Routing, Freshness & Dispatch Ranking settings
    osrm_base_url: str = Field(default="https://router.project-osrm.org")
    osrm_enabled: bool = Field(default=True)
    osrm_timeout_seconds: float = Field(default=4.0)
    ambulance_location_stale_seconds: int = Field(default=300)
    dispatch_weight_capability: float = Field(default=0.30)
    dispatch_weight_equipment: float = Field(default=0.20)
    dispatch_weight_crew: float = Field(default=0.20)
    dispatch_weight_travel_time: float = Field(default=0.20)
    dispatch_weight_freshness: float = Field(default=0.10)

    # Hospital Matching & Readiness settings
    hospital_availability_stale_seconds: int = Field(default=900)
    hospital_weight_capability: float = Field(default=0.30)
    hospital_weight_facility: float = Field(default=0.20)
    hospital_weight_acceptance: float = Field(default=0.15)
    hospital_weight_travel_time: float = Field(default=0.20)
    hospital_weight_freshness: float = Field(default=0.10)
    hospital_weight_readiness: float = Field(default=0.05)

    # Real External Data Integration settings (Overpass / OSM / Nominatim / MoRTH)
    overpass_api_url: str = Field(default="https://overpass-api.de/api/interpreter")
    overpass_fallback_urls: List[str] = Field(
        default_factory=lambda: ["https://maps.mail.ru/osm/tools/overpass/api/interpreter"]
    )
    overpass_timeout_seconds: float = Field(default=15.0)
    overpass_cache_ttl_seconds: int = Field(default=3600)
    nominatim_base_url: str = Field(default="https://nominatim.openstreetmap.org")
    nominatim_user_agent: str = Field(
        default="CrashCareAI/1.0 (EmergencyCoordinationPlatform; non-commercial research)"
    )
    nominatim_timeout_seconds: float = Field(default=10.0)
    nominatim_min_interval_seconds: float = Field(default=1.05)
    nominatim_enabled: bool = Field(default=True)
    data_gov_in_api_base: str = Field(default="https://api.data.gov.in/resource")
    data_gov_in_api_key: str = Field(default="")
    data_gov_in_morth_resource_id: str = Field(default="")
    external_max_retries: int = Field(default=2)
    external_backoff_seconds: float = Field(default=0.8)

    # Live Context Adapters (Open-Meteo keyless + optional TomTom/HERE Traffic + ABDM HFR + Ingest Security)
    open_meteo_base_url: str = Field(default="https://api.open-meteo.com/v1/forecast")
    open_meteo_timeout_seconds: float = Field(default=4.0)
    open_meteo_cache_ttl_seconds: int = Field(default=600)
    tomtom_api_key: str = Field(default="")
    tomtom_base_url: str = Field(
        default="https://api.tomtom.com/traffic/services/4/flowSegmentData/absolute/10/json"
    )
    here_api_key: str = Field(default="")
    here_traffic_url: str = Field(default="https://data.traffic.hereapi.com/v7/flow")
    traffic_timeout_seconds: float = Field(default=4.0)
    traffic_cache_ttl_seconds: int = Field(default=180)
    overpass_poi_cache_ttl_seconds: int = Field(default=86400)
    abdm_client_id: str = Field(default="")
    abdm_client_secret: str = Field(default="")
    abdm_sandbox_base_url: str = Field(default="https://dev.abdm.gov.in")
    ingest_api_keys: List[str] = Field(default_factory=list)
    ingest_require_key: bool = Field(default=False)
    iot_hmac_secret: str = Field(default="")
    default_data_mode: str = Field(default="HYBRID")

    # Real-Geography Region Configuration (Default: Salem, Tamil Nadu, India)
    default_region_name: str = Field(default="Salem, Tamil Nadu, India")
    default_center_latitude: float = Field(default=11.6643)
    default_center_longitude: float = Field(default=78.1460)
    default_hospital_search_delta_deg: float = Field(default=0.05)
    default_hospital_result_limit: int = Field(default=25)

    @classmethod
    def from_env(cls) -> "Settings":
        """Construct Settings from environment variables."""
        raw_upload_dir = os.getenv("UPLOAD_DIR")
        upload_dir = (
            Path(raw_upload_dir).expanduser()
            if raw_upload_dir
            else PROJECT_ROOT / "uploads"
        )
        if not upload_dir.is_absolute():
            upload_dir = (PROJECT_ROOT / upload_dir).resolve()

        raw_exts = os.getenv("CCTV_ALLOWED_EXTENSIONS")
        allowed_exts = (
            [ext.strip().lower() if ext.strip().startswith(".") else f".{ext.strip().lower()}"
             for ext in raw_exts.split(",") if ext.strip()]
            if raw_exts
            else [".mp4", ".avi", ".mov", ".mkv", ".webm"]
        )

        raw_witness_exts = os.getenv("WITNESS_ALLOWED_EXTENSIONS")
        witness_exts = (
            [ext.strip().lower() if ext.strip().startswith(".") else f".{ext.strip().lower()}"
             for ext in raw_witness_exts.split(",") if ext.strip()]
            if raw_witness_exts
            else [".jpg", ".jpeg", ".png", ".webp"]
        )

        return cls(
            project_name=os.getenv("PROJECT_NAME", "CrashCare AI"),
            app_name=os.getenv("APP_NAME", "CrashCare AI API"),
            app_version=os.getenv("APP_VERSION", "1.0.0"),
            environment=os.getenv("ENVIRONMENT", "development"),
            debug=_parse_bool(os.getenv("DEBUG"), default=True),
            database_url=os.getenv("DATABASE_URL", "sqlite:///./crashcare.db"),
            upload_dir=upload_dir,
            allowed_origins=_parse_origins(os.getenv("ALLOWED_ORIGINS")),
            cors_allow_origin_regex=os.getenv("CORS_ALLOW_ORIGIN_REGEX") or None,
            simulation_mode=_parse_bool(os.getenv("SIMULATION_MODE"), default=False),
            auto_seed_demo=_parse_bool(os.getenv("AUTO_SEED_DEMO"), default=False),
            api_v1_prefix=os.getenv("API_V1_PREFIX", "/api/v1"),
            host=os.getenv("HOST", "127.0.0.1"),
            port=int(os.getenv("PORT", "8000")),
            yolo_model_path=os.getenv("YOLO_MODEL_PATH", "yolov8n.pt"),
            yolo_confidence_threshold=float(os.getenv("YOLO_CONFIDENCE_THRESHOLD", "0.35")),
            yolo_device=os.getenv("YOLO_DEVICE", "cpu"),
            cctv_sample_interval_seconds=float(os.getenv("CCTV_SAMPLE_INTERVAL_SECONDS", "0.25")),
            cctv_max_upload_mb=int(os.getenv("CCTV_MAX_UPLOAD_MB", "200")),
            cctv_allowed_extensions=allowed_exts,
            witness_max_upload_mb=int(os.getenv("WITNESS_MAX_UPLOAD_MB", "10")),
            witness_allowed_extensions=witness_exts,
            duplicate_window_seconds=int(os.getenv("DUPLICATE_WINDOW_SECONDS", "300")),
            rate_limit_requests_per_minute=int(os.getenv("RATE_LIMIT_REQUESTS_PER_MINUTE", "60")),
            admin_access_token=os.getenv("ADMIN_ACCESS_TOKEN", ""),
            fusion_max_distance_meters=float(os.getenv("FUSION_MAX_DISTANCE_METERS", "350.0")),
            fusion_max_time_diff_seconds=float(os.getenv("FUSION_MAX_TIME_DIFF_SECONDS", "600.0")),
            fusion_weight_geo=float(os.getenv("FUSION_WEIGHT_GEO", "0.30")),
            fusion_weight_time=float(os.getenv("FUSION_WEIGHT_TIME", "0.25")),
            fusion_weight_category=float(os.getenv("FUSION_WEIGHT_CATEGORY", "0.20")),
            fusion_weight_quality=float(os.getenv("FUSION_WEIGHT_QUALITY", "0.15")),
            fusion_weight_corroboration=float(os.getenv("FUSION_WEIGHT_CORROBORATION", "0.10")),
            fusion_strong_threshold=float(os.getenv("FUSION_STRONG_THRESHOLD", "0.80")),
            fusion_manual_review_threshold=float(os.getenv("FUSION_MANUAL_REVIEW_THRESHOLD", "0.60")),
            osrm_base_url=os.getenv("OSRM_BASE_URL", "https://router.project-osrm.org"),
            osrm_enabled=_parse_bool(os.getenv("OSRM_ENABLED"), default=True),
            osrm_timeout_seconds=float(os.getenv("OSRM_TIMEOUT_SECONDS", "4.0")),
            ambulance_location_stale_seconds=int(os.getenv("AMBULANCE_LOCATION_STALE_SECONDS", "300")),
            dispatch_weight_capability=float(os.getenv("DISPATCH_WEIGHT_CAPABILITY", "0.30")),
            dispatch_weight_equipment=float(os.getenv("DISPATCH_WEIGHT_EQUIPMENT", "0.20")),
            dispatch_weight_crew=float(os.getenv("DISPATCH_WEIGHT_CREW", "0.20")),
            dispatch_weight_travel_time=float(os.getenv("DISPATCH_WEIGHT_TRAVEL_TIME", "0.20")),
            dispatch_weight_freshness=float(os.getenv("DISPATCH_WEIGHT_FRESHNESS", "0.10")),
            hospital_availability_stale_seconds=int(os.getenv("HOSPITAL_AVAILABILITY_STALE_SECONDS", "1800")),
            hospital_weight_capability=float(os.getenv("HOSPITAL_WEIGHT_CAPABILITY", "0.30")),
            hospital_weight_facility=float(os.getenv("HOSPITAL_WEIGHT_FACILITY", "0.20")),
            hospital_weight_acceptance=float(os.getenv("HOSPITAL_WEIGHT_ACCEPTANCE", "0.15")),
            hospital_weight_travel_time=float(os.getenv("HOSPITAL_WEIGHT_TRAVEL_TIME", "0.20")),
            hospital_weight_freshness=float(os.getenv("HOSPITAL_WEIGHT_FRESHNESS", "0.10")),
            hospital_weight_readiness=float(os.getenv("HOSPITAL_WEIGHT_READINESS", "0.05")),
            overpass_api_url=os.getenv("OVERPASS_API_URL", "https://overpass-api.de/api/interpreter"),
            overpass_fallback_urls=_parse_origins(
                os.getenv(
                    "OVERPASS_FALLBACK_URLS",
                    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
                )
            ),
            overpass_timeout_seconds=float(os.getenv("OVERPASS_TIMEOUT_SECONDS", "15.0")),
            overpass_cache_ttl_seconds=int(os.getenv("OVERPASS_CACHE_TTL_SECONDS", "3600")),
            nominatim_base_url=os.getenv("NOMINATIM_BASE_URL", "https://nominatim.openstreetmap.org"),
            nominatim_user_agent=os.getenv(
                "NOMINATIM_USER_AGENT",
                "CrashCareAI/1.0 (EmergencyCoordinationPlatform; non-commercial research)",
            ),
            nominatim_timeout_seconds=float(os.getenv("NOMINATIM_TIMEOUT_SECONDS", "10.0")),
            nominatim_min_interval_seconds=float(os.getenv("NOMINATIM_MIN_INTERVAL_SECONDS", "1.05")),
            nominatim_enabled=_parse_bool(os.getenv("NOMINATIM_ENABLED"), default=True),
            data_gov_in_api_base=os.getenv("DATA_GOV_IN_API_BASE", "https://api.data.gov.in/resource"),
            data_gov_in_api_key=os.getenv("DATA_GOV_IN_API_KEY", ""),
            data_gov_in_morth_resource_id=os.getenv("DATA_GOV_IN_MORTH_RESOURCE_ID", ""),
            external_max_retries=int(os.getenv("EXTERNAL_MAX_RETRIES", "2")),
            external_backoff_seconds=float(os.getenv("EXTERNAL_BACKOFF_SECONDS", "0.8")),
            open_meteo_base_url=os.getenv(
                "OPEN_METEO_BASE_URL", "https://api.open-meteo.com/v1/forecast"
            ),
            open_meteo_timeout_seconds=float(os.getenv("OPEN_METEO_TIMEOUT_SECONDS", "4.0")),
            open_meteo_cache_ttl_seconds=int(os.getenv("OPEN_METEO_CACHE_TTL_SECONDS", "600")),
            tomtom_api_key=os.getenv("TOMTOM_API_KEY", ""),
            tomtom_base_url=os.getenv(
                "TOMTOM_BASE_URL",
                "https://api.tomtom.com/traffic/services/4/flowSegmentData/absolute/10/json",
            ),
            here_api_key=os.getenv("HERE_API_KEY", ""),
            here_traffic_url=os.getenv("HERE_TRAFFIC_URL", "https://data.traffic.hereapi.com/v7/flow"),
            traffic_timeout_seconds=float(os.getenv("TRAFFIC_TIMEOUT_SECONDS", "4.0")),
            traffic_cache_ttl_seconds=int(os.getenv("TRAFFIC_CACHE_TTL_SECONDS", "180")),
            overpass_poi_cache_ttl_seconds=int(os.getenv("OVERPASS_POI_CACHE_TTL_SECONDS", "86400")),
            abdm_client_id=os.getenv("ABDM_CLIENT_ID", ""),
            abdm_client_secret=os.getenv("ABDM_CLIENT_SECRET", ""),
            abdm_sandbox_base_url=os.getenv("ABDM_SANDBOX_BASE_URL", "https://dev.abdm.gov.in"),
            ingest_api_keys=[
                k.strip() for k in os.getenv("INGEST_API_KEYS", "").split(",") if k.strip()
            ],
            ingest_require_key=_parse_bool(os.getenv("INGEST_REQUIRE_KEY"), default=False),
            iot_hmac_secret=os.getenv("IOT_HMAC_SECRET", ""),
            default_data_mode=os.getenv("DEFAULT_DATA_MODE", "HYBRID"),
            default_region_name=os.getenv("DEFAULT_REGION_NAME", "Salem, Tamil Nadu, India"),
            default_center_latitude=float(os.getenv("DEFAULT_CENTER_LATITUDE", "11.6643")),
            default_center_longitude=float(os.getenv("DEFAULT_CENTER_LONGITUDE", "78.1460")),
            default_hospital_search_delta_deg=float(os.getenv("DEFAULT_HOSPITAL_SEARCH_DELTA_DEG", "0.05")),
            default_hospital_result_limit=int(os.getenv("DEFAULT_HOSPITAL_RESULT_LIMIT", "25")),
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings.from_env()
