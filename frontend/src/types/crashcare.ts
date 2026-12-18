export type NavSection =
  | 'overview'
  | 'incidents'
  | 'evidence'
  | 'injury'
  | 'ambulances'
  | 'hospitals'
  | 'handover'
  | 'simulation'
  | 'analytics'
  | 'audit'
  | 'responsible-ai'
  | 'settings';

export type IncidentWorkspaceTab =
  | 'overview'
  | 'location'
  | 'evidence'
  | 'injury'
  | 'ambulance'
  | 'hospital'
  | 'handover'
  | 'audit';

export interface RootResponse {
  project: string;
  status: string;
}

export interface HealthResponse {
  status: string;
  database: string;
  detail?: string | null;
}

export interface AnalyticsSummaryResponse {
  total_incidents: number;
  total_evidences: number;
  total_ambulances: number;
  total_hospitals: number;
  total_audit_logs: number;
  simulation_mode: boolean;
}

export interface IncidentRead {
  id: number;
  incident_type: string;
  latitude: number;
  longitude: number;
  priority: string;
  status: string;
  created_at: string;
  updated_at: string;
  simulation_mode: boolean;
}

export interface EvidencePublicRead {
  id: number;
  evidence_id: string;
  source_type: 'CCTV' | 'IOT' | 'WITNESS' | string;
  source_reference: string | null;
  latitude: number | null;
  longitude: number | null;
  location_accuracy: number | null;
  location_description: string | null;
  event_timestamp: string;
  received_timestamp: string;
  event_category: string;
  description: string | null;
  confidence: number;
  media_path: string | null;
  device_id: string | null;
  processing_status: string;
  linked_incident_id: number | null;
  is_simulation: boolean;
}

export interface EvidenceListResponse {
  items: EvidencePublicRead[];
  total: number;
  limit: number;
  offset: number;
}

export interface IoTDeviceSummary {
  device_id: string;
  event_count: number;
  last_event_timestamp: string;
  latest_category: string;
  latest_latitude: number | null;
  latest_longitude: number | null;
  is_simulation: boolean;
}

export type IoTScenario =
  | 'NORMAL_MOVEMENT'
  | 'SUDDEN_BRAKING'
  | 'POSSIBLE_COLLISION'
  | 'EMERGENCY_BUTTON'
  | 'SENSOR_MALFUNCTION'
  | 'DUPLICATE_EVENT'
  | 'WEAK_GPS_SIGNAL';

export interface IoTSimulateResponse {
  scenario: string;
  simulation_label: string;
  seed: number;
  generated_count: number;
  ingested_count: number;
  duplicate_count: number;
  results: Array<{
    evidence_id: string;
    db_id: number;
    device_id: string;
    event_category: string;
    confidence: number;
    processing_status: string;
    duplicate_detected: boolean;
    is_simulation: boolean;
    message: string;
  }>;
}

export interface CCTVAnalyzeResponse {
  job_id: string;
  status: string;
  original_filename: string;
  message: string;
}

export interface CCTVJobStatusResponse {
  job_id: string;
  status: string;
  progress: number;
  original_filename: string;
  sample_interval_seconds: number;
  confidence_threshold: number;
  error_message: string | null;
  annotated_video_available: boolean;
  video_metadata: Record<string, unknown> | null;
  created_at: string;
  updated_at: string;
  completed_at: string | null;
}

export interface CCTVJobResultsResponse {
  job_id: string;
  status: string;
  experimental_notice: string;
  video_metadata: Record<string, unknown> | null;
  detection_count: number;
  detections: Array<Record<string, unknown>>;
  accident_candidates: Array<Record<string, unknown>>;
  results_json_path: string | null;
  annotated_video_available: boolean;
}

export interface FusionReplayEvidenceItem {
  evidence_id: string;
  db_id: number;
  source_type: string;
  source_timestamp: string | null;
  latitude: number | null;
  longitude: number | null;
  location_accuracy: number | null;
  event_category: string;
  description: string | null;
  confidence: number;
  processing_status: string;
  is_simulation: boolean;
}

export interface FusionDecisionRead {
  id?: number | string;
  proposal_id?: string | null;
  fusion_group_id?: string | null;
  resulting_incident_id?: number | null;
  decision: string;
  actor?: string;
  decided_by?: string;
  reason?: string | null;
  created_at?: string;
  timestamp?: string;
}

export interface FusionProposalRead {
  proposal_id: string;
  fusion_group_id: string | null;
  match_score: number;
  classification: 'STRONG_MATCH_CANDIDATE' | 'MANUAL_REVIEW' | 'KEEP_SEPARATE' | string;
  geographic_score: number;
  temporal_score: number;
  category_score: number;
  quality_score: number;
  corroboration_score: number;
  distance_meters: number | null;
  time_diff_seconds: number | null;
  approval_status: string;
  matching_explanation: {
    summary?: string;
    increasing_factors?: string[];
    decreasing_factors?: string[];
    missing_fields?: string[];
    contradictions?: string[];
    [key: string]: unknown;
  };
  conflicting_observations: Array<Record<string, unknown> | string>;
  missing_information: string[];
  contributing_evidences: FusionReplayEvidenceItem[];
  human_reviewer_decision: FusionDecisionRead | null;
  is_simulation: boolean;
  created_at: string;
}

export interface FusionGroupSummary {
  group_id: string;
  incident_id: number | null;
  status: string;
  classification: string;
  overall_score: number;
  contributing_evidence_ids: string[];
  conflicting_observations: Array<Record<string, unknown> | string>;
  missing_information: string[];
  explanation: Record<string, unknown>;
  is_simulation: boolean;
}

export interface FusionReplayResponse {
  total_groups: number;
  total_proposals: number;
  groups: FusionGroupSummary[];
  proposals: FusionProposalRead[];
}

export interface FusionRunResponse {
  eligible_evidence_count: number;
  proposals_count: number;
  groups_count: number;
  groups: FusionGroupSummary[];
  proposals: FusionProposalRead[];
}

export interface FusionActionResponse {
  status: string;
  decision: string;
  proposal_id?: string | null;
  fusion_group_id?: string | null;
  incident_id?: number | null;
  affected_evidence_ids: string[];
  message: string;
}

export interface InjuryConcernItem {
  category: string;
  status?: string;
  confidence?: number;
  supporting_evidence?: string[];
  source?: string;
  explanation?: string;
  uncertainty_note?: string;
  [key: string]: unknown;
}

export interface PatientAssessmentRead {
  id: number;
  incident_id: number;
  patient_reference: string;
  consciousness_status: string;
  breathing_status: string;
  major_visible_bleeding: string;
  suspected_injury_areas: string[];
  entrapment_status: string;
  reported_symptoms: string[];
  vital_signs: Record<string, number | string> | null;
  assessment_source: string;
  assessment_timestamp: string;
  missing_information: string[];
  clinical_review_status: string;
  notes: string | null;
}

export interface PatientAssessmentInput {
  patient_reference: string;
  consciousness_status: string;
  breathing_status: string;
  major_visible_bleeding: string;
  suspected_injury_areas: string[];
  entrapment_status: string;
  reported_symptoms: string[];
  vital_signs: Record<string, number | string> | null;
  assessment_source: string;
  clinical_review_status: string;
  notes?: string | null;
}

export interface IncidentIntelligenceResponse {
  incident_id: number;
  incident_type: string;
  status: string;
  priority: string;
  latitude: number;
  longitude: number;
  simulation_mode: boolean;
  urgency_flag: string;
  urgency_reasons: string[];
  injury_concerns: InjuryConcernItem[];
  missing_information: string[];
  conflicting_observations: Array<Record<string, unknown> | string>;
  confirmed_observations: Array<Record<string, unknown> | string>;
  reported_observations: Array<Record<string, unknown> | string>;
  inferred_observations: Array<Record<string, unknown> | string>;
  clinical_review_status: string;
  patient_assessments: PatientAssessmentRead[];
  contributing_evidences: FusionReplayEvidenceItem[];
  medical_safety_disclaimer: string;
}

export interface EmergencyRecommendationResponse {
  incident_id: number;
  incident_summary: string;
  urgency_flag: string;
  observed_information: Array<Record<string, unknown> | string>;
  potential_concerns: Array<Record<string, unknown> | string>;
  missing_information: string[];
  uncertainty_notes: string[];
  recommended_actions: Array<{ action?: string; rationale?: string } | string>;
  suggested_ambulance_capability: string;
  suggested_hospital_specialties: string[];
  medical_safety_disclaimer: string;
}

export interface EmergencyHandoverResponse {
  handover_id: string;
  incident_id: number;
  payload: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface MappedFacilityRead {
  id: number;
  source: string;
  source_id: string;
  name: string;
  facility_type: string;
  latitude: number;
  longitude: number;
  address: string | null;
  bbox_key: string;
  verification_status: string;
  mapped_attributes: Record<string, unknown>;
  unknown_attributes: string[];
  linked_hospital_id: number | null;
  source_attribution: string;
  last_fetched_at: string;
  is_stale: boolean;
}

export interface OSMHospitalsResponse {
  bbox: string;
  from_cache: boolean;
  is_stale: boolean;
  provider_used: string | null;
  last_fetched_at: string | null;
  warning: string | null;
  source_label: string;
  count: number;
  facilities: MappedFacilityRead[];
}

export interface RouteQueryResponse {
  route_calculation_status: string;
  from_cache: boolean;
  origin: { latitude: number; longitude: number };
  destination: { latitude: number; longitude: number };
  distance_km: number | null;
  estimated_travel_time_min: number | null;
  geometry: RouteGeometry | null;
  source: string;
  attribution: string;
  is_live_traffic: boolean;
  confidence: number;
  error: string | null;
}

export interface ReverseGeocodeResponse {
  status: string;
  from_cache: boolean;
  is_stale: boolean;
  latitude: number;
  longitude: number;
  display_name: string;
  address: Record<string, unknown>;
  source: string;
  attribution: string;
  last_fetched_at: string | null;
  warning: string | null;
}

export interface AccidentStatisticRead {
  id: number;
  state_ut: string;
  district: string;
  year: number;
  total_accidents: number;
  persons_killed: number;
  persons_injured: number | null;
  severity_per_100: number | null;
  road_category: string;
  primary_cause: string | null;
  source_name: string;
  publication_date: string;
  dataset_resource_id: string | null;
  data_provenance: string;
  imported_at: string;
}

export interface AccidentStatisticsResponse {
  data_provenance: string;
  source_label: string;
  disclaimer: string;
  count: number;
  records: AccidentStatisticRead[];
}

export interface ExternalProviderState {
  provider_name: string;
  endpoint_url: string;
  status: string;
  attribution: string;
  last_attempt_at: string | null;
  last_success_at: string | null;
  last_error: string | null;
  cached_records_count: number;
  stale_records_count?: number;
  fallback_urls?: string[];
  extra_metadata: Record<string, unknown>;
}

export interface ExternalDataStatusResponse {
  checked_at: string;
  providers: ExternalProviderState[];
  configuration_requirements: Record<string, string>;
}

export interface DataProvenanceResponse {
  generated_at: string;
  external_status: ExternalDataStatusResponse;
  datasets: Array<{
    domain: string;
    provenance_type: string;
    source_label: string;
    record_count: number | null;
    is_live_telemetry: boolean;
    notes: string;
  }>;
}

export interface RegionPreset {
  region_code: string;
  name: string;
  state_ut: string;
  latitude: number;
  longitude: number;
  default_delta_deg: number;
  is_default: boolean;
}

export interface RegionsConfigResponse {
  default_region_name: string;
  default_center: { latitude: number; longitude: number };
  default_delta_deg: number;
  default_result_limit: number;
  regions: RegionPreset[];
}

export interface IncidentLocationContext {
  valid: boolean;
  status: string;
  latitude: number | null;
  longitude: number | null;
  location_source: string;
  coordinate_accuracy_meters: number | null;
  address: string | null;
  address_attribution: string | null;
  last_updated_at: string | null;
  warning: string | null;
}

export interface RealGeographyCandidate {
  entity_key: string;
  hospital_id: number | null;
  mapped_facility_id: number | null;
  osm_source_id: string | null;
  name: string;
  hospital_type: string;
  latitude: number;
  longitude: number;
  is_simulation: boolean;
  data_source: string;
  mapped_attributes: Record<string, unknown>;
  verified_specialties: string[];
  unknown_specialties: string[];
  readiness_status: string;
  eligible: boolean;
  osrm_distance_km: number | null;
  osrm_estimated_travel_time_min: number | null;
  osrm_route_geometry: RouteGeometry | null;
  route_calculation_status: string;
  route_attribution: string;
  is_live_traffic: boolean;
  last_updated_at: string | null;
  is_stale: boolean;
  ranking_reason: string;
  exclusion_reasons: string[];
}

export interface RealGeographyResponse {
  incident_id: number;
  status: string;
  location_context: IncidentLocationContext;
  bbox: string | null;
  osm_from_cache: boolean;
  osm_is_stale: boolean;
  osm_warning: string | null;
  requirement: HospitalRequirementRead | null;
  candidates: RealGeographyCandidate[];
  excluded_count: number;
  eligible_verified_count: number;
  osm_mapped_count: number;
}


export interface EquipmentItemRead {
  id: number;
  equipment_code: string;
  display_name: string;
  quantity?: number;
  is_operational?: boolean;
  is_verified: boolean;
  expires_at?: string | null;
  last_checked_at?: string | null;
}

export interface CrewMemberRead {
  id: number;
  staff_name: string;
  role_code: string;
  qualification_label: string;
  is_verified: boolean;
  is_on_duty?: boolean;
  expires_at?: string | null;
}

export interface AmbulanceRead {
  id: number;
  vehicle_id: string;
  vehicle_number: string;
  vehicle_registration: string;
  latitude: number;
  longitude: number;
  availability: string;
  capability: string;
  category: 'BLS' | 'ALS' | 'CCT' | string;
  operating_region: string;
  last_location_update: string;
  is_simulation: boolean;
  current_incident_id: number | null;
  capability_profile: Record<string, unknown> | null;
  equipment_items: EquipmentItemRead[];
  crew_members: CrewMemberRead[];
}

export interface RouteGeometry {
  type: string;
  coordinates: Array<[number, number]>;
}

export interface AmbulanceCandidateRead {
  ambulance_id: number;
  vehicle_id: string;
  vehicle_registration: string;
  category: string;
  availability: string;
  operating_region: string;
  latitude: number;
  longitude: number;
  is_simulation: boolean;
  eligible: boolean;
  rank_order: number | null;
  overall_score: number;
  capability_score: number;
  equipment_score: number;
  crew_score: number;
  travel_time_score: number;
  freshness_score: number;
  route_distance_km: number | null;
  estimated_travel_time_min: number | null;
  travel_time_source: string;
  is_live_traffic: boolean;
  location_fresh: boolean;
  location_age_seconds: number;
  equipment_compatibility: Record<string, unknown>;
  crew_compatibility: Record<string, unknown>;
  exclusion_reasons: string[];
  explanation: string;
  route_geometry: RouteGeometry | null;
  data_origin?: string;
  location_source_label?: string;
}

export interface TransportRequirementRead {
  incident_id: number;
  required_category: string;
  preferred_category: string;
  clinical_review_priority: string;
  patient_condition_status: string;
  mandatory_equipment: string[];
  recommended_equipment: string[];
  mandatory_crew_roles: string[];
  potential_concerns: string[];
  missing_information: string[];
  uncertainty_notes: string[];
  rationale: string;
}

export interface DispatchRecommendationResponse {
  dispatch_id: string;
  incident_id: number;
  status: string;
  incident_summary: string;
  patient_requirement: TransportRequirementRead | null;
  potential_injury_concerns: string[];
  missing_clinical_information: string[];
  required_ambulance_type: string;
  recommended_ambulance: AmbulanceCandidateRead | null;
  alternative_eligible_ambulances: AmbulanceCandidateRead[];
  excluded_ambulances: AmbulanceCandidateRead[];
  available_fleet_count: number;
  confidence_and_limitations: string[];
  human_approval_status: string;
  explanation_summary: string;
}

export interface DispatchRecordRead {
  id: string;
  incident_id: number;
  ambulance_id: number | null;
  recommended_ambulance_id: number | null;
  status: string;
  previous_ambulance_status: string | null;
  requested_by: string | null;
  approved_by: string | null;
  approved_at: string | null;
  cancelled_by: string | null;
  cancelled_at: string | null;
  cancellation_reason: string | null;
  completed_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface MappedFacilityRead {
  id: number;
  source: string;
  source_id: string;
  name: string;
  facility_type: string;
  latitude: number;
  longitude: number;
  address: string | null;
  bbox_key: string;
  verification_status: string;
  mapped_attributes: Record<string, unknown>;
  unknown_attributes: string[];
  linked_hospital_id: number | null;
  source_attribution: string;
  last_fetched_at: string;
  is_stale: boolean;
}

export interface OSMHospitalsResponse {
  bbox: string;
  from_cache: boolean;
  is_stale: boolean;
  provider_used: string | null;
  last_fetched_at: string | null;
  warning: string | null;
  source_label: string;
  count: number;
  facilities: MappedFacilityRead[];
}

export interface RouteQueryResponse {
  route_calculation_status: string;
  from_cache: boolean;
  origin: { latitude: number; longitude: number };
  destination: { latitude: number; longitude: number };
  distance_km: number | null;
  estimated_travel_time_min: number | null;
  geometry: RouteGeometry | null;
  source: string;
  attribution: string;
  is_live_traffic: boolean;
  confidence: number;
  error: string | null;
}

export interface ReverseGeocodeResponse {
  status: string;
  from_cache: boolean;
  is_stale: boolean;
  latitude: number;
  longitude: number;
  display_name: string;
  address: Record<string, unknown>;
  source: string;
  attribution: string;
  last_fetched_at: string | null;
  warning: string | null;
}

export interface AccidentStatisticRead {
  id: number;
  state_ut: string;
  district: string;
  year: number;
  total_accidents: number;
  persons_killed: number;
  persons_injured: number | null;
  severity_per_100: number | null;
  road_category: string;
  primary_cause: string | null;
  source_name: string;
  publication_date: string;
  dataset_resource_id: string | null;
  data_provenance: string;
  imported_at: string;
}

export interface AccidentStatisticsResponse {
  data_provenance: string;
  source_label: string;
  disclaimer: string;
  count: number;
  records: AccidentStatisticRead[];
}

export interface ExternalProviderState {
  provider_name: string;
  endpoint_url: string;
  status: string;
  attribution: string;
  last_attempt_at: string | null;
  last_success_at: string | null;
  last_error: string | null;
  cached_records_count: number;
  stale_records_count?: number;
  fallback_urls?: string[];
  extra_metadata: Record<string, unknown>;
}

export interface ExternalDataStatusResponse {
  checked_at: string;
  providers: ExternalProviderState[];
  configuration_requirements: Record<string, string>;
}

export interface DataProvenanceResponse {
  generated_at: string;
  external_status: ExternalDataStatusResponse;
  datasets: Array<{
    domain: string;
    provenance_type: string;
    source_label: string;
    record_count: number | null;
    is_live_telemetry: boolean;
    notes: string;
  }>;
}

export interface RegionPreset {
  region_code: string;
  name: string;
  state_ut: string;
  latitude: number;
  longitude: number;
  default_delta_deg: number;
  is_default: boolean;
}

export interface RegionsConfigResponse {
  default_region_name: string;
  default_center: { latitude: number; longitude: number };
  default_delta_deg: number;
  default_result_limit: number;
  regions: RegionPreset[];
}

export interface IncidentLocationContext {
  valid: boolean;
  status: string;
  latitude: number | null;
  longitude: number | null;
  location_source: string;
  coordinate_accuracy_meters: number | null;
  address: string | null;
  address_attribution: string | null;
  last_updated_at: string | null;
  warning: string | null;
}

export interface RealGeographyCandidate {
  entity_key: string;
  hospital_id: number | null;
  mapped_facility_id: number | null;
  osm_source_id: string | null;
  name: string;
  hospital_type: string;
  latitude: number;
  longitude: number;
  is_simulation: boolean;
  data_source: string;
  mapped_attributes: Record<string, unknown>;
  verified_specialties: string[];
  unknown_specialties: string[];
  readiness_status: string;
  eligible: boolean;
  osrm_distance_km: number | null;
  osrm_estimated_travel_time_min: number | null;
  osrm_route_geometry: RouteGeometry | null;
  route_calculation_status: string;
  route_attribution: string;
  is_live_traffic: boolean;
  last_updated_at: string | null;
  is_stale: boolean;
  ranking_reason: string;
  exclusion_reasons: string[];
}

export interface RealGeographyResponse {
  incident_id: number;
  status: string;
  location_context: IncidentLocationContext;
  bbox: string | null;
  osm_from_cache: boolean;
  osm_is_stale: boolean;
  osm_warning: string | null;
  requirement: HospitalRequirementRead | null;
  candidates: RealGeographyCandidate[];
  excluded_count: number;
  eligible_verified_count: number;
  osm_mapped_count: number;
}


export interface AmbulanceHistoryResponse {
  ambulance_id: number;
  vehicle_registration: string;
  current_availability: string;
  location_history: Array<{
    latitude: number;
    longitude: number;
    recorded_at: string;
    source?: string;
  }>;
  dispatch_audit_history: Array<Record<string, unknown>>;
}

export type CapabilityState =
  | 'VERIFIED_AVAILABLE'
  | 'VERIFIED_UNAVAILABLE'
  | 'UNKNOWN'
  | 'STALE_INFORMATION';

export interface HospitalSpecialtyRead {
  id: number;
  specialty_code: string;
  verification_status: CapabilityState | string;
  availability_status: CapabilityState | string;
  specialist_available: CapabilityState | string;
  last_verified_at: string | null;
  data_source: string;
  notes: string | null;
}

export interface HospitalFacilityRead {
  id: number;
  facility_code: string;
  facility_name: string;
  verification_status: CapabilityState | string;
  availability_status: CapabilityState | string;
  last_verified_at: string | null;
  data_source: string;
  notes: string | null;
}

export interface HospitalAvailabilityRead {
  ed_readiness: CapabilityState | string;
  icu_availability: CapabilityState | string;
  neuro_icu_availability: CapabilityState | string;
  cardiac_icu_availability: CapabilityState | string;
  operating_theatre_readiness: CapabilityState | string;
  specialist_availability: CapabilityState | string;
  blood_bank_readiness: CapabilityState | string;
  incoming_acceptance_status: string;
  icu_beds_available: number | null;
  last_updated_at: string;
  source: string;
  verification_state: CapabilityState | string;
}

export interface HospitalRead {
  id: number;
  hospital_id: string;
  name: string;
  address: string;
  latitude: number;
  longitude: number;
  hospital_type: string;
  ed_status: string;
  operating_status: string;
  contact_details: Record<string, unknown> | null;
  operating_hours: string;
  last_verified_at: string | null;
  data_source: string;
  is_simulation: boolean;
  capabilities: unknown;
  readiness_status: string;
  specialties: HospitalSpecialtyRead[];
  facilities: HospitalFacilityRead[];
  availability: HospitalAvailabilityRead | null;
}

export interface HospitalReadinessResponse {
  hospital_id: number;
  hospital_uuid: string;
  name: string;
  operating_status: string;
  ed_status: string;
  freshness_state: CapabilityState | string;
  age_seconds: number | null;
  ttl_seconds?: number | null;
  is_simulation: boolean;
  availability: HospitalAvailabilityRead | null;
  freshness_note: string;
}

export interface HospitalRequirementRead {
  incident_id: number;
  patient_condition_status: string;
  clinical_confirmation_required: boolean;
  require_icu: boolean;
  mandatory_specialties: string[];
  preferred_specialties: string[];
  mandatory_facilities: string[];
  preferred_facilities: string[];
  potential_concerns: string[];
  missing_clinical_information: string[];
  uncertainty_notes: string[];
  rationale: string;
}

export interface HospitalCandidateRead {
  hospital_id: number;
  hospital_uuid: string;
  name: string;
  hospital_type: string;
  operating_status: string;
  ed_status: string;
  latitude: number;
  longitude: number;
  is_simulation: boolean;
  data_source_label: string;
  eligible: boolean;
  rank_order: number | null;
  overall_score: number;
  capability_score: number;
  facility_score: number;
  acceptance_score: number;
  travel_time_score: number;
  freshness_score: number;
  readiness_score: number;
  route_distance_km: number | null;
  estimated_travel_time_min: number | null;
  travel_time_source: string;
  is_live_traffic: boolean;
  availability_confidence: number;
  freshness_state: string;
  last_update_timestamp: string | null;
  facility_verification: Record<string, string>;
  specialty_verification: Record<string, string>;
  availability_status: Record<string, unknown>;
  exclusion_reasons: string[];
  missing_information: string[];
  explanation: string;
  route_geometry: RouteGeometry | null;
  data_origin?: string;
  location_source_label?: string;
}

export interface HospitalRecommendationResponse {
  recommendation_id: string;
  incident_id: number;
  status: string;
  incident_summary: string;
  injury_concern_summary: string[];
  required_specialties: string[];
  required_facilities: string[];
  requirement_details: HospitalRequirementRead | null;
  recommended_hospital: HospitalCandidateRead | null;
  alternative_hospitals: HospitalCandidateRead[];
  excluded_hospitals: HospitalCandidateRead[];
  routing_origin_note: string;
  confidence_and_limitations: string[];
  destination_approval_status: string;
  hospital_response_status: string;
  selected_hospital_id: number | null;
  active_alert_id: string | null;
  availability_ttl_seconds?: number | null;
  explanation_summary: string;
}

export interface HeroResetResponse {
  status: string;
  simulation_notice: string;
  cleanup: Record<string, number>;
  hero_incident_id: number;
  urgency_flag: string;
  injury_concerns: string[];
  recommended_ambulance: string | null;
  excluded_closer_ambulance: string;
  dispatch_status: string | null;
  recommended_hospital: string | null;
  pre_alert_id: string | null;
  pre_alert_status: string | null;
  handover_id: string;
  hospital_handover_status: string | null;
  readiness_verified_at: string;
  readiness_ttl_seconds: number;
  hero_hospital_id: number;
  seeded_fleet_count: number;
  seeded_hospital_count: number;
}

export interface SafeFailureResponse {
  status: string;
  simulation_notice: string;
  incident_id: number;
  ambulance_status: string;
  hospital_status: string;
  ambulance_explanation: string;
  hospital_explanation: string;
}

export interface HospitalPreAlertRead {
  id: string;
  incident_id: number;
  hospital_id: number;
  dispatch_id: string | null;
  ambulance_id: number | null;
  status: string;
  estimated_arrival_min: number | null;
  payload: Record<string, unknown>;
  sent_by: string | null;
  sent_at: string | null;
  expires_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface MappedFacilityRead {
  id: number;
  source: string;
  source_id: string;
  name: string;
  facility_type: string;
  latitude: number;
  longitude: number;
  address: string | null;
  bbox_key: string;
  verification_status: string;
  mapped_attributes: Record<string, unknown>;
  unknown_attributes: string[];
  linked_hospital_id: number | null;
  source_attribution: string;
  last_fetched_at: string;
  is_stale: boolean;
}

export interface OSMHospitalsResponse {
  bbox: string;
  from_cache: boolean;
  is_stale: boolean;
  provider_used: string | null;
  last_fetched_at: string | null;
  warning: string | null;
  source_label: string;
  count: number;
  facilities: MappedFacilityRead[];
}

export interface RouteQueryResponse {
  route_calculation_status: string;
  from_cache: boolean;
  origin: { latitude: number; longitude: number };
  destination: { latitude: number; longitude: number };
  distance_km: number | null;
  estimated_travel_time_min: number | null;
  geometry: RouteGeometry | null;
  source: string;
  attribution: string;
  is_live_traffic: boolean;
  confidence: number;
  error: string | null;
}

export interface ReverseGeocodeResponse {
  status: string;
  from_cache: boolean;
  is_stale: boolean;
  latitude: number;
  longitude: number;
  display_name: string;
  address: Record<string, unknown>;
  source: string;
  attribution: string;
  last_fetched_at: string | null;
  warning: string | null;
}

export interface AccidentStatisticRead {
  id: number;
  state_ut: string;
  district: string;
  year: number;
  total_accidents: number;
  persons_killed: number;
  persons_injured: number | null;
  severity_per_100: number | null;
  road_category: string;
  primary_cause: string | null;
  source_name: string;
  publication_date: string;
  dataset_resource_id: string | null;
  data_provenance: string;
  imported_at: string;
}

export interface AccidentStatisticsResponse {
  data_provenance: string;
  source_label: string;
  disclaimer: string;
  count: number;
  records: AccidentStatisticRead[];
}

export interface ExternalProviderState {
  provider_name: string;
  endpoint_url: string;
  status: string;
  attribution: string;
  last_attempt_at: string | null;
  last_success_at: string | null;
  last_error: string | null;
  cached_records_count: number;
  stale_records_count?: number;
  fallback_urls?: string[];
  extra_metadata: Record<string, unknown>;
}

export interface ExternalDataStatusResponse {
  checked_at: string;
  providers: ExternalProviderState[];
  configuration_requirements: Record<string, string>;
}

export interface DataProvenanceResponse {
  generated_at: string;
  external_status: ExternalDataStatusResponse;
  datasets: Array<{
    domain: string;
    provenance_type: string;
    source_label: string;
    record_count: number | null;
    is_live_telemetry: boolean;
    notes: string;
  }>;
}

export interface RegionPreset {
  region_code: string;
  name: string;
  state_ut: string;
  latitude: number;
  longitude: number;
  default_delta_deg: number;
  is_default: boolean;
}

export interface RegionsConfigResponse {
  default_region_name: string;
  default_center: { latitude: number; longitude: number };
  default_delta_deg: number;
  default_result_limit: number;
  regions: RegionPreset[];
}

export interface IncidentLocationContext {
  valid: boolean;
  status: string;
  latitude: number | null;
  longitude: number | null;
  location_source: string;
  coordinate_accuracy_meters: number | null;
  address: string | null;
  address_attribution: string | null;
  last_updated_at: string | null;
  warning: string | null;
}

export interface RealGeographyCandidate {
  entity_key: string;
  hospital_id: number | null;
  mapped_facility_id: number | null;
  osm_source_id: string | null;
  name: string;
  hospital_type: string;
  latitude: number;
  longitude: number;
  is_simulation: boolean;
  data_source: string;
  mapped_attributes: Record<string, unknown>;
  verified_specialties: string[];
  unknown_specialties: string[];
  readiness_status: string;
  eligible: boolean;
  osrm_distance_km: number | null;
  osrm_estimated_travel_time_min: number | null;
  osrm_route_geometry: RouteGeometry | null;
  route_calculation_status: string;
  route_attribution: string;
  is_live_traffic: boolean;
  last_updated_at: string | null;
  is_stale: boolean;
  ranking_reason: string;
  exclusion_reasons: string[];
}

export interface RealGeographyResponse {
  incident_id: number;
  status: string;
  location_context: IncidentLocationContext;
  bbox: string | null;
  osm_from_cache: boolean;
  osm_is_stale: boolean;
  osm_warning: string | null;
  requirement: HospitalRequirementRead | null;
  candidates: RealGeographyCandidate[];
  excluded_count: number;
  eligible_verified_count: number;
  osm_mapped_count: number;
}

export type DataMode = 'SIMULATION' | 'HYBRID' | 'LIVE-CONTEXT';

export type AdapterStatus =
  | 'LIVE'
  | 'CACHED'
  | 'FALLBACK'
  | 'STALE'
  | 'SIMULATION'
  | 'NOT_CONFIGURED'
  | 'READY'
  | 'ERROR';

export interface NormalizedEnvelope<T = Record<string, unknown>> {
  data: T;
  source: string;
  provider_name: string;
  fetched_at: string;
  ttl: number;
  status: AdapterStatus;
  latency_ms: number | null;
  from_cache: boolean;
  cache_age_seconds: number | null;
  attribution: string;
  attribution_url: string;
  method: string;
  error: string | null;
}

export interface AdapterStatusEntry {
  provider_name: string;
  display_name: string;
  status: AdapterStatus;
  last_success: string | null;
  last_attempt: string | null;
  latency_ms: number | null;
  cache_age_seconds: number | null;
  ttl_seconds: number;
  rate_limit_state: string;
  circuit_state: string;
  requires_key: boolean;
  attribution: string;
  attribution_url: string;
  endpoint_url: string;
  last_error: string | null;
}

export interface DataSourcesStatusResponse {
  checked_at: string;
  default_data_mode: string;
  adapters: AdapterStatusEntry[];
}

export interface WeatherContextData {
  temperature_c: number | null;
  precipitation_mm: number | null;
  visibility_m: number | null;
  wind_speed_kmh: number | null;
  weather_code: number | null;
  condition_label: string;
  road_condition_risk: string;
  risk_factors: string[];
  severe_weather_alert: boolean;
}

export interface TrafficContextData {
  configured: boolean;
  vendor?: string;
  congestion_level: string;
  current_speed_kmh: number | null;
  free_flow_speed_kmh: number | null;
  confidence?: number;
  eta_multiplier: number;
  road_closure?: boolean;
  note?: string;
}

export interface AreaRiskData {
  historical_risk_tier: string;
  historical_risk_score: number;
  state_ut: string;
  morth_year: number;
  morth_total_accidents: number | null;
  morth_persons_killed: number | null;
  morth_severity_per_100: number | null;
  corridor_class: string;
  factors: string[];
  label: string;
  method: string;
}

export interface RoadPOIItem {
  source_id: string;
  name: string;
  amenity: 'police' | 'fuel' | string;
  latitude: number;
  longitude: number;
  distance_km: number;
}

export interface IncidentLiveContextResponse {
  incident_id: number | null;
  coordinates: { latitude: number; longitude: number };
  assembled_at: string;
  address: NormalizedEnvelope<ReverseGeocodeResponse>;
  weather: NormalizedEnvelope<WeatherContextData>;
  road_attributes: {
    osm_id: string | null;
    name: string;
    highway_class: string;
    maxspeed: string | null;
    lanes: string | null;
    lit: string | null;
    surface: string | null;
    junction: string | null;
  };
  nearby_police: RoadPOIItem[];
  nearby_fuel: RoadPOIItem[];
  road_and_poi_meta: Omit<NormalizedEnvelope<Record<string, unknown>>, 'data'>;
  traffic: NormalizedEnvelope<TrafficContextData>;
  area_risk: NormalizedEnvelope<AreaRiskData>;
  time_of_day: { ist_hour: number; window: string };
  context_risk: {
    level: 'LOW' | 'ELEVATED' | 'HIGH' | string;
    score_points: number;
    factors: string[];
    clinical_isolation_notice: string;
  };
  stale_sources: string[];
}


