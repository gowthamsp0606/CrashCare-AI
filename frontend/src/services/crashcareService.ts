import { apiRequest, getApiBaseUrl } from './apiClient';
import type {
  AccidentStatisticsResponse,
  AmbulanceCandidateRead,
  AmbulanceHistoryResponse,
  AmbulanceRead,
  AnalyticsSummaryResponse,
  CCTVAnalyzeResponse,
  CCTVJobResultsResponse,
  CCTVJobStatusResponse,
  DataProvenanceResponse,
  DispatchRecommendationResponse,
  DispatchRecordRead,
  EmergencyHandoverResponse,
  EmergencyRecommendationResponse,
  EvidenceListResponse,
  EvidencePublicRead,
  ExternalDataStatusResponse,
  FusionActionResponse,
  FusionProposalRead,
  FusionReplayResponse,
  FusionRunResponse,
  HealthResponse,
  HospitalCandidateRead,
  HospitalPreAlertRead,
  HospitalRead,
  HospitalReadinessResponse,
  DataSourcesStatusResponse,
  HeroResetResponse,
  HospitalRecommendationResponse,
  IncidentLiveContextResponse,
  SafeFailureResponse,
  IncidentIntelligenceResponse,
  IncidentRead,
  IoTDeviceSummary,
  IoTScenario,
  IoTSimulateResponse,
  OSMHospitalsResponse,
  PatientAssessmentInput,
  PatientAssessmentRead,
  RealGeographyResponse,
  RegionsConfigResponse,
  ReverseGeocodeResponse,
  RootResponse,
  RouteQueryResponse,
} from '@/types/crashcare';

export const crashcareService = {
  // System & Analytics
  getRoot: () => apiRequest<RootResponse>('/'),
  getHealth: () => apiRequest<HealthResponse>('/health'),
  getAnalyticsSummary: () => apiRequest<AnalyticsSummaryResponse>('/api/v1/analytics/summary'),

  // Incidents
  listIncidents: (limit = 100, offset = 0) =>
    apiRequest<IncidentRead[]>(`/api/v1/incidents?limit=${limit}&offset=${offset}`),

  // Evidence & Multi-source ingestion
  listEvents: (params?: {
    source_type?: string;
    processing_status?: string;
    limit?: number;
    offset?: number;
  }) => {
    const q = new URLSearchParams();
    if (params?.source_type) q.set('source_type', params.source_type);
    if (params?.processing_status) q.set('processing_status', params.processing_status);
    q.set('limit', String(params?.limit ?? 100));
    q.set('offset', String(params?.offset ?? 0));
    return apiRequest<EvidenceListResponse>(`/api/v1/events?${q.toString()}`);
  },

  getEventDetail: (evidenceId: string, includeSensitive = false) =>
    apiRequest<EvidencePublicRead & Record<string, unknown>>(
      `/api/v1/events/${encodeURIComponent(evidenceId)}?include_sensitive=${includeSensitive}`,
      { includeAdminToken: includeSensitive }
    ),

  updateEvidenceStatus: (evidenceId: string, processing_status: string, reason: string) =>
    apiRequest<EvidencePublicRead>(
      `/api/v1/events/${encodeURIComponent(evidenceId)}/status`,
      {
        method: 'PATCH',
        body: { processing_status, reason },
        includeAdminToken: true,
      }
    ),

  listIoTDevices: () => apiRequest<IoTDeviceSummary[]>('/api/v1/events/iot/devices'),

  simulateIoTEvents: (payload: {
    scenario: IoTScenario;
    device_count?: number;
    events_per_device?: number;
    seed?: number;
    base_latitude?: number;
    base_longitude?: number;
  }) =>
    apiRequest<IoTSimulateResponse>('/api/v1/events/iot/simulate', {
      method: 'POST',
      body: payload,
    }),

  submitWitnessReport: (formData: FormData) =>
    apiRequest<{
      evidence_id: string;
      db_id: number;
      processing_status: string;
      duplicate_detected: boolean;
      media_path: string | null;
      message: string;
    }>('/api/v1/events/witness', {
      method: 'POST',
      body: formData,
      isFormData: true,
    }),

  // CCTV
  analyzeCCTVVideo: (formData: FormData) =>
    apiRequest<CCTVAnalyzeResponse>('/api/v1/cctv/analyze', {
      method: 'POST',
      body: formData,
      isFormData: true,
    }),

  getCCTVJobStatus: (jobId: string) =>
    apiRequest<CCTVJobStatusResponse>(`/api/v1/cctv/jobs/${encodeURIComponent(jobId)}`),

  getCCTVJobResults: (jobId: string) =>
    apiRequest<CCTVJobResultsResponse>(`/api/v1/cctv/jobs/${encodeURIComponent(jobId)}/results`),

  getCCTVAnnotatedVideoUrl: (jobId: string) =>
    `${getApiBaseUrl()}/api/v1/cctv/jobs/${encodeURIComponent(jobId)}/annotated-video`,

  ingestCCTVJobCandidates: (
    jobId: string,
    payload?: { latitude?: number; longitude?: number; camera_id?: string }
  ) =>
    apiRequest<EvidencePublicRead[]>(
      `/api/v1/events/cctv/jobs/${encodeURIComponent(jobId)}/ingest`,
      { method: 'POST', body: payload || {} }
    ),

  // Intelligence & Fusion
  runFusion: (evidence_ids?: string[]) =>
    apiRequest<FusionRunResponse>('/api/v1/intelligence/fusion/run', {
      method: 'POST',
      body: evidence_ids ? { evidence_ids } : {},
    }),

  listFusionProposals: (classification?: string, approval_status?: string) => {
    const q = new URLSearchParams();
    if (classification) q.set('classification', classification);
    if (approval_status) q.set('approval_status', approval_status);
    const suffix = q.toString() ? `?${q.toString()}` : '';
    return apiRequest<FusionProposalRead[]>(`/api/v1/intelligence/fusion/proposals${suffix}`);
  },

  getFusionProposal: (proposalId: string) =>
    apiRequest<FusionProposalRead>(`/api/v1/intelligence/fusion/proposals/${encodeURIComponent(proposalId)}`),

  approveFusionProposal: (proposalId: string, reason?: string) =>
    apiRequest<FusionActionResponse>(
      `/api/v1/intelligence/fusion/proposals/${encodeURIComponent(proposalId)}/approve`,
      { method: 'POST', body: { reason }, includeAdminToken: true }
    ),

  rejectFusionProposal: (proposalId: string, reason?: string) =>
    apiRequest<FusionActionResponse>(
      `/api/v1/intelligence/fusion/proposals/${encodeURIComponent(proposalId)}/reject`,
      { method: 'POST', body: { reason }, includeAdminToken: true }
    ),

  manualLinkEvidences: (payload: {
    evidence_ids: string[];
    reason?: string;
    incident_id?: number;
    latitude?: number;
    longitude?: number;
  }) =>
    apiRequest<FusionActionResponse>('/api/v1/intelligence/fusion/manual-link', {
      method: 'POST',
      body: payload,
      includeAdminToken: true,
    }),

  unmergeIncidentEvidence: (incidentId: number, payload?: { evidence_ids?: string[]; reason?: string }) =>
    apiRequest<FusionActionResponse>(`/api/v1/intelligence/fusion/incidents/${incidentId}/unmerge`, {
      method: 'POST',
      body: payload || {},
      includeAdminToken: true,
    }),

  getFusionReplay: () => apiRequest<FusionReplayResponse>('/api/v1/intelligence/fusion/replay'),

  getIncidentIntelligence: (incidentId: number) =>
    apiRequest<IncidentIntelligenceResponse>(`/api/v1/intelligence/incidents/${incidentId}`),

  assessIncidentPatient: (incidentId: number, payload: PatientAssessmentInput) =>
    apiRequest<PatientAssessmentRead>(`/api/v1/intelligence/incidents/${incidentId}/assess`, {
      method: 'POST',
      body: payload,
      includeAdminToken: true,
    }),

  getIncidentRecommendations: (incidentId: number) =>
    apiRequest<EmergencyRecommendationResponse>(
      `/api/v1/intelligence/incidents/${incidentId}/recommendations`
    ),

  getIncidentHandover: (incidentId: number) =>
    apiRequest<EmergencyHandoverResponse>(`/api/v1/intelligence/incidents/${incidentId}/handover`),

  // Ambulances & Dispatch
  listAmbulances: () => apiRequest<AmbulanceRead[]>('/api/v1/ambulances'),

  registerAmbulance: (payload: Record<string, unknown>) =>
    apiRequest<AmbulanceRead>('/api/v1/ambulances', {
      method: 'POST',
      body: payload,
      includeAdminToken: true,
    }),

  getAmbulanceHistory: (ambulanceId: number) =>
    apiRequest<AmbulanceHistoryResponse>(`/api/v1/ambulances/${ambulanceId}/history`),

  listDispatches: (incidentId?: number) =>
    apiRequest<DispatchRecordRead[]>(
      incidentId ? `/api/v1/dispatch?incident_id=${incidentId}` : '/api/v1/dispatch'
    ),

  recommendAmbulance: (incidentId: number) =>
    apiRequest<DispatchRecommendationResponse>(
      `/api/v1/dispatch/incidents/${incidentId}/recommend`,
      { method: 'POST' }
    ),

  getDispatchCandidates: (incidentId: number) =>
    apiRequest<AmbulanceCandidateRead[]>(`/api/v1/dispatch/incidents/${incidentId}/candidates`),

  getDispatchRecommendation: (incidentId: number) =>
    apiRequest<DispatchRecommendationResponse>(
      `/api/v1/dispatch/incidents/${incidentId}/recommendation`
    ),

  approveDispatch: (dispatchId: string, ambulanceId?: number, notes?: string) =>
    apiRequest<DispatchRecordRead>(`/api/v1/dispatch/${encodeURIComponent(dispatchId)}/approve`, {
      method: 'POST',
      body: { ambulance_id: ambulanceId, notes },
      includeAdminToken: true,
    }),

  cancelDispatch: (dispatchId: string, reason: string) =>
    apiRequest<DispatchRecordRead>(`/api/v1/dispatch/${encodeURIComponent(dispatchId)}/cancel`, {
      method: 'POST',
      body: { reason },
      includeAdminToken: true,
    }),

  updateDispatchStatus: (dispatchId: string, status: string, notes?: string) =>
    apiRequest<DispatchRecordRead>(`/api/v1/dispatch/${encodeURIComponent(dispatchId)}/status`, {
      method: 'PATCH',
      body: { status, notes },
      includeAdminToken: true,
    }),

  // Hospitals & Coordination
  listHospitals: () => apiRequest<HospitalRead[]>('/api/v1/hospitals'),

  registerHospital: (payload: Record<string, unknown>) =>
    apiRequest<HospitalRead>('/api/v1/hospitals', {
      method: 'POST',
      body: payload,
      includeAdminToken: true,
    }),

  getHospitalReadiness: (hospitalId: number) =>
    apiRequest<HospitalReadinessResponse>(`/api/v1/hospitals/${hospitalId}/readiness`),

  recommendHospitals: (
    incidentId: number,
    payload?: {
      override_specialties?: string[];
      override_facilities?: string[];
      require_icu?: boolean;
      override_reason?: string;
    }
  ) =>
    apiRequest<HospitalRecommendationResponse>(
      `/api/v1/hospital-matching/incidents/${incidentId}/recommend`,
      { method: 'POST', body: payload || {} }
    ),

  getHospitalCandidates: (incidentId: number) =>
    apiRequest<HospitalCandidateRead[]>(
      `/api/v1/hospital-matching/incidents/${incidentId}/candidates`
    ),

  getHospitalRecommendation: (incidentId: number) =>
    apiRequest<HospitalRecommendationResponse>(
      `/api/v1/hospital-matching/incidents/${incidentId}/recommendation`
    ),

  selectHospitalDestination: (incidentId: number, hospitalId: number, reason: string) =>
    apiRequest<HospitalPreAlertRead>(
      `/api/v1/hospital-matching/incidents/${incidentId}/select`,
      { method: 'POST', body: { hospital_id: hospitalId, reason }, includeAdminToken: true }
    ),

  changeHospitalDestination: (incidentId: number, newHospitalId: number, reason: string) =>
    apiRequest<HospitalPreAlertRead>(
      `/api/v1/hospital-matching/incidents/${incidentId}/change-destination`,
      {
        method: 'POST',
        body: { new_hospital_id: newHospitalId, reason },
        includeAdminToken: true,
      }
    ),

  confirmHospitalArrival: (incidentId: number, notes?: string) =>
    apiRequest<Record<string, unknown>>(
      `/api/v1/hospital-matching/incidents/${incidentId}/arrival`,
      { method: 'POST', body: { notes }, includeAdminToken: true }
    ),

  getHospitalHandover: (incidentId: number) =>
    apiRequest<Record<string, unknown>>(
      `/api/v1/hospital-matching/incidents/${incidentId}/handover`
    ),

  getHospitalAlert: (alertId: string) =>
    apiRequest<HospitalPreAlertRead>(`/api/v1/hospital-alerts/${encodeURIComponent(alertId)}`),

  sendHospitalAlert: (alertId: string) =>
    apiRequest<HospitalPreAlertRead>(
      `/api/v1/hospital-alerts/${encodeURIComponent(alertId)}/send`,
      { method: 'POST', includeAdminToken: true }
    ),

  respondHospitalAlert: (
    alertId: string,
    payload: { response_status: string; conditions?: string; reason?: string }
  ) =>
    apiRequest<HospitalPreAlertRead>(
      `/api/v1/hospital-alerts/${encodeURIComponent(alertId)}/respond`,
      { method: 'POST', body: payload, includeAdminToken: true }
    ),

  // Real External Open-Data, Geo & MoRTH Historical Statistics
  getExternalDataStatus: () =>
    apiRequest<ExternalDataStatusResponse>('/api/v1/external-data/status'),

  refreshExternalData: (payload?: {
    latitude?: number;
    longitude?: number;
    delta_deg?: number;
    refresh_overpass?: boolean;
    refresh_data_gov_in?: boolean;
  }) =>
    apiRequest<Record<string, unknown>>('/api/v1/external-data/refresh', {
      method: 'POST',
      body: payload || {},
    }),

  discoverOSMHospitals: (params?: {
    lat?: number;
    lon?: number;
    delta_deg?: number;
    limit?: number;
    force_refresh?: boolean;
  }) => {
    const q = new URLSearchParams();
    if (params?.lat !== undefined) q.set('lat', String(params.lat));
    if (params?.lon !== undefined) q.set('lon', String(params.lon));
    if (params?.delta_deg !== undefined) q.set('delta_deg', String(params.delta_deg));
    if (params?.limit !== undefined) q.set('limit', String(params.limit));
    if (params?.force_refresh) q.set('force_refresh', 'true');
    const suffix = q.toString() ? `?${q.toString()}` : '';
    return apiRequest<OSMHospitalsResponse>(`/api/v1/geo/hospitals${suffix}`);
  },

  getGeoRegions: () => apiRequest<RegionsConfigResponse>('/api/v1/geo/regions'),

  getIncidentRealGeography: (
    incidentId: number,
    params?: {
      delta_deg?: number;
      limit?: number;
      refresh_osm?: boolean;
      reverse_geocode_incident?: boolean;
      include_osrm_routes?: boolean;
    }
  ) => {
    const q = new URLSearchParams();
    if (params?.delta_deg !== undefined) q.set('delta_deg', String(params.delta_deg));
    if (params?.limit !== undefined) q.set('limit', String(params.limit));
    if (params?.refresh_osm) q.set('refresh_osm', 'true');
    if (params?.reverse_geocode_incident) q.set('reverse_geocode_incident', 'true');
    if (params?.include_osrm_routes === false) q.set('include_osrm_routes', 'false');
    const suffix = q.toString() ? `?${q.toString()}` : '';
    return apiRequest<RealGeographyResponse>(
      `/api/v1/hospital-matching/incidents/${incidentId}/real-geography${suffix}`
    );
  },

  rejectHospitalRecommendation: (incidentId: number, hospitalId: number, reason: string) =>
    apiRequest<Record<string, unknown>>(
      `/api/v1/hospital-matching/incidents/${incidentId}/reject`,
      { method: 'POST', body: { hospital_id: hospitalId, reason }, includeAdminToken: true }
    ),

  importOSMFacilityToRegistry: (facilityId: number) =>
    apiRequest<HospitalRead>(`/api/v1/geo/hospitals/${facilityId}/import`, {
      method: 'POST',
      includeAdminToken: true,
    }),

  getGeoRoute: (params: {
    origin_lat: number;
    origin_lon: number;
    dest_lat: number;
    dest_lon: number;
    allow_fallback?: boolean;
  }) => {
    const q = new URLSearchParams({
      origin_lat: String(params.origin_lat),
      origin_lon: String(params.origin_lon),
      dest_lat: String(params.dest_lat),
      dest_lon: String(params.dest_lon),
      allow_fallback: String(Boolean(params.allow_fallback)),
    });
    return apiRequest<RouteQueryResponse>(`/api/v1/geo/route?${q.toString()}`);
  },

  reverseGeocode: (lat: number, lon: number, forceRefresh = false) =>
    apiRequest<ReverseGeocodeResponse>(
      `/api/v1/geo/reverse-geocode?lat=${lat}&lon=${lon}&force_refresh=${forceRefresh}`
    ),

  getAccidentStatistics: (stateUt?: string, year?: number) => {
    const q = new URLSearchParams();
    if (stateUt) q.set('state_ut', stateUt);
    if (year !== undefined) q.set('year', String(year));
    const suffix = q.toString() ? `?${q.toString()}` : '';
    return apiRequest<AccidentStatisticsResponse>(`/api/v1/accident-statistics${suffix}`);
  },

  reverifySimulationHospitals: () =>
    apiRequest<HospitalRead[]>('/api/v1/hospitals/reverify-simulation', {
      method: 'POST',
    }),

  resetAndRunHeroScenario: () =>
    apiRequest<HeroResetResponse>('/api/v1/simulation/hero/reset', {
      method: 'POST',
    }),

  runSafeFailureScenario: () =>
    apiRequest<SafeFailureResponse>('/api/v1/simulation/safe-failure', {
      method: 'POST',
    }),

  getDataSourcesStatus: () =>
    apiRequest<DataSourcesStatusResponse>('/api/data-sources/status'),

  refreshDataSources: (lat?: number, lon?: number) => {
    const q = new URLSearchParams();
    if (lat !== undefined) q.set('lat', String(lat));
    if (lon !== undefined) q.set('lon', String(lon));
    const suffix = q.toString() ? `?${q.toString()}` : '';
    return apiRequest<Record<string, unknown>>(`/api/data-sources/refresh${suffix}`, {
      method: 'POST',
    });
  },

  getIncidentLiveContext: (incidentId: number, forceRefresh = false) =>
    apiRequest<IncidentLiveContextResponse>(
      `/api/v1/context/incidents/${incidentId}?force_refresh=${forceRefresh}`
    ),

  getLocationLiveContext: (lat: number, lon: number, forceRefresh = false) =>
    apiRequest<IncidentLiveContextResponse>(
      `/api/v1/context/location?lat=${lat}&lon=${lon}&force_refresh=${forceRefresh}`
    ),

  getDataProvenance: () => apiRequest<DataProvenanceResponse>('/api/v1/data-provenance'),
};
