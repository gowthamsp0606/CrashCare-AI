"""ORM model registry for CrashCare AI."""

from backend.app.models.ambulance import Ambulance
from backend.app.models.audit_log import AuditLog
from backend.app.models.cctv import (
    AccidentCandidateRecord,
    CCTVJob,
    DetectionResultRecord,
    VideoMetadataRecord,
)
from backend.app.models.dispatch import (
    AmbulanceCapabilityProfile,
    AmbulanceEquipment,
    AmbulanceLocationHistory,
    AmbulanceMatchResult,
    AmbulanceReservation,
    CrewQualification,
    DispatchAuditHistory,
    DispatchRecord,
    TransportRequirementRecord,
)
from backend.app.models.evidence import Evidence
from backend.app.models.external_data import (
    AccidentStatisticRecord,
    ExternalContextCache,
    ExternalDataSourceState,
    GeocodingCache,
    IngestIdempotencyRecord,
    MappedFacility,
)
from backend.app.models.hospital import Hospital
from backend.app.models.hospital_coordination import (
    HospitalAuditHistory,
    HospitalAvailability,
    HospitalCapability,
    HospitalDestinationDecision,
    HospitalFacility,
    HospitalMatchResult,
    HospitalPreAlert,
    HospitalReadinessSnapshot,
    HospitalRecommendation,
    HospitalResponse,
    HospitalSpecialty,
)
from backend.app.models.incident import Incident
from backend.app.models.intelligence import (
    EmergencyHandoverRecord,
    EmergencyRecommendationRecord,
    FusionDecision,
    FusionGroup,
    FusionProposal,
    IncidentIntelligence,
    PatientAssessment,
)

__all__ = [
    "AccidentCandidateRecord",
    "AccidentStatisticRecord",
    "Ambulance",
    "ExternalContextCache",
    "ExternalDataSourceState",
    "GeocodingCache",
    "IngestIdempotencyRecord",
    "MappedFacility",
    "AmbulanceCapabilityProfile",
    "AmbulanceEquipment",
    "AmbulanceLocationHistory",
    "AmbulanceMatchResult",
    "AmbulanceReservation",
    "AuditLog",
    "CCTVJob",
    "CrewQualification",
    "DetectionResultRecord",
    "DispatchAuditHistory",
    "DispatchRecord",
    "EmergencyHandoverRecord",
    "EmergencyRecommendationRecord",
    "Evidence",
    "FusionDecision",
    "FusionGroup",
    "FusionProposal",
    "Hospital",
    "HospitalAuditHistory",
    "HospitalAvailability",
    "HospitalCapability",
    "HospitalDestinationDecision",
    "HospitalFacility",
    "HospitalMatchResult",
    "HospitalPreAlert",
    "HospitalReadinessSnapshot",
    "HospitalRecommendation",
    "HospitalResponse",
    "HospitalSpecialty",
    "Incident",
    "IncidentIntelligence",
    "PatientAssessment",
    "TransportRequirementRecord",
    "VideoMetadataRecord",
]
