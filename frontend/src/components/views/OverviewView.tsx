'use client';

import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  Ambulance,
  ArrowRight,
  Building2,
  CheckCircle2,
  Clock,
  FlaskConical,
  Globe,
  HeartPulse,
  MapPin,
  RefreshCw,
  ShieldAlert,
} from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { useCommandCentre } from '@/context/CommandCentreContext';
import { crashcareService } from '@/services/crashcareService';
import type {
  AccidentStatisticsResponse,
  AmbulanceRead,
  DataSourcesStatusResponse,
  DispatchRecommendationResponse,
  DispatchRecordRead,
  EvidencePublicRead,
  ExternalDataStatusResponse,
  FusionReplayResponse,
  HospitalRead,
  HospitalRecommendationResponse,
  IncidentIntelligenceResponse,
  IncidentLiveContextResponse,
  MappedFacilityRead,
  RegionPreset,
} from '@/types/crashcare';
import { formatCoords, formatRelativeAge } from '@/utils/formatters';
import { Card, ExpandableDetail, SectionHeader } from '@/components/ui/Card';
import { ConfidenceMeter } from '@/components/ui/ConfidenceMeter';
import { EvidenceSourceChip, inferEpistemicKind } from '@/components/ui/EvidenceSourceChip';
import { IncidentWorkflowStepper } from '@/components/ui/IncidentWorkflowStepper';
import { MetricCardSkeleton } from '@/components/ui/Skeleton';
import { SourceChip } from '@/components/ui/SourceChip';
import { MetricCard } from '@/components/ui/MetricCard';
import { EmptyState, ErrorState, LoadingState } from '@/components/ui/StateBanner';
import { StatusBadge } from '@/components/ui/StatusBadge';
import {
  TacticalCoordinateMap,
  type MapMarker,
  type MapRouteOverlay,
} from '@/components/ui/TacticalCoordinateMap';

export function OverviewView() {
  const {
    summary,
    incidents,
    selectedIncidentId,
    setActiveSection,
    setSelectedIncidentId,
    openIncidentWorkspace,
    pushToast,
    refreshGlobalState,
    health,
    dataMode,
    refreshNonce,
  } = useCommandCentre();

  const [ambulances, setAmbulances] = useState<AmbulanceRead[]>([]);
  const [hospitals, setHospitals] = useState<HospitalRead[]>([]);
  const [dispatches, setDispatches] = useState<DispatchRecordRead[]>([]);
  const [events, setEvents] = useState<EvidencePublicRead[]>([]);
  const [replay, setReplay] = useState<FusionReplayResponse | null>(null);
  const [hospitalRecs, setHospitalRecs] = useState<HospitalRecommendationResponse[]>([]);
  const [dispatchRecs, setDispatchRecs] = useState<Record<number, DispatchRecommendationResponse>>({});
  const [intelMap, setIntelMap] = useState<Record<number, IncidentIntelligenceResponse>>({});
  const [externalStatus, setExternalStatus] = useState<ExternalDataStatusResponse | null>(null);
  const [morthStats, setMorthStats] = useState<AccidentStatisticsResponse | null>(null);
  const [osmFacilities, setOsmFacilities] = useState<MappedFacilityRead[]>([]);
  const [regions, setRegions] = useState<RegionPreset[]>([]);
  const [activeRegionCode, setActiveRegionCode] = useState<string>('SALEM');
  const [refreshingExternal, setRefreshingExternal] = useState(false);
  const [resettingHero, setResettingHero] = useState(false);
  const [liveContext, setLiveContext] = useState<IncidentLiveContextResponse | null>(null);
  const [adapterStatuses, setAdapterStatuses] = useState<DataSourcesStatusResponse | null>(null);
  const [refreshingAdapters, setRefreshingAdapters] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const selectedRegion = regions.find((r) => r.region_code === activeRegionCode);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const regConfig = await crashcareService.getGeoRegions().catch(() => null);
      if (regConfig?.regions) setRegions(regConfig.regions);
      const regionMatch = regConfig?.regions.find((r) => r.region_code === activeRegionCode);
      const centerLat = regionMatch?.latitude ?? incidents[0]?.latitude ?? 11.6643;
      const centerLon = regionMatch?.longitude ?? incidents[0]?.longitude ?? 78.1460;

      const [ambs, hosps, disps, evs, rep, extSt, morth, osm] = await Promise.all([
        crashcareService.listAmbulances(),
        crashcareService.listHospitals(),
        crashcareService.listDispatches(),
        crashcareService.listEvents({ limit: 150 }),
        crashcareService.getFusionReplay(),
        crashcareService.getExternalDataStatus().catch(() => null),
        crashcareService.getAccidentStatistics().catch(() => null),
        crashcareService
          .discoverOSMHospitals({ lat: centerLat, lon: centerLon, delta_deg: 0.05, limit: 25 })
          .catch(() => null),
      ]);

      setAmbulances(ambs);
      setHospitals(hosps);
      setDispatches(disps);
      setEvents(evs.items);
      setReplay(rep);
      setExternalStatus(extSt);
      setMorthStats(morth);
      setOsmFacilities(osm?.facilities || []);

      const topIncs = incidents.slice(0, 6);
      const [recResults, intelResults, ambRecResults] = await Promise.all([
        Promise.all(topIncs.map((i) => crashcareService.getHospitalRecommendation(i.id).catch(() => null))),
        Promise.all(topIncs.map((i) => crashcareService.getIncidentIntelligence(i.id).catch(() => null))),
        Promise.all(topIncs.map((i) => crashcareService.getDispatchRecommendation(i.id).catch(() => null))),
      ]);
      setHospitalRecs(recResults.filter((r): r is HospitalRecommendationResponse => r !== null));
      const nextIntel: Record<number, IncidentIntelligenceResponse> = {};
      intelResults.forEach((it) => {
        if (it) nextIntel[it.incident_id] = it;
      });
      setIntelMap(nextIntel);
      const nextDispRecs: Record<number, DispatchRecommendationResponse> = {};
      ambRecResults.forEach((dr) => {
        if (dr) nextDispRecs[dr.incident_id] = dr;
      });
      setDispatchRecs(nextDispRecs);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load command centre');
    } finally {
      setLoading(false);
    }
  }, [incidents, activeRegionCode]);

  useEffect(() => {
    void loadData();
  }, [loadData, refreshNonce]);

  const handleRefreshRegionExternal = async () => {
    setRefreshingExternal(true);
    try {
      await crashcareService.refreshExternalData({
        latitude: selectedRegion?.latitude ?? 11.6643,
        longitude: selectedRegion?.longitude ?? 78.1460,
        delta_deg: selectedRegion?.default_delta_deg ?? 0.05,
        refresh_overpass: true,
        refresh_data_gov_in: false,
      });
      await loadData();
    } finally {
      setRefreshingExternal(false);
    }
  };

  // Metrics strictly derived from live SQLite & coordination engines
  const activeIncidentForStepper = incidents.find((i) => i.id === selectedIncidentId) || incidents[0];
  const activeIncEvents = activeIncidentForStepper
    ? events.filter((e) => e.linked_incident_id === activeIncidentForStepper.id)
    : [];
  const activeIncIntel = activeIncidentForStepper ? intelMap[activeIncidentForStepper.id] : undefined;
  const activeIncDispatch = activeIncidentForStepper
    ? dispatches.find((d) => d.incident_id === activeIncidentForStepper.id)
    : undefined;
  const activeIncDispatchRec = activeIncidentForStepper
    ? dispatchRecs[activeIncidentForStepper.id]
    : undefined;
  const activeIncHospRec = activeIncidentForStepper
    ? hospitalRecs.find((r) => r.incident_id === activeIncidentForStepper.id)
    : undefined;

  const activeIncidentsCount = incidents.length;
  const unverifiedEvidenceCount = events.filter((e) =>
    ['UNVERIFIED', 'PENDING_REVIEW', 'CONFLICTING'].includes(e.processing_status)
  ).length;
  const pendingProposalCount = (replay?.proposals || []).filter(
    (p) =>
      ['PENDING', 'MANUAL_REVIEW', 'PROPOSED'].includes(p.approval_status) &&
      p.classification !== 'KEEP_SEPARATE'
  ).length;
  const incidentsNeedingIncReview = incidents.filter((inc) => {
    const incEv = events.filter((e) => e.linked_incident_id === inc.id);
    const hasUnverifiedEv = incEv.some((e) =>
      ['UNVERIFIED', 'PENDING_REVIEW', 'CONFLICTING'].includes(e.processing_status)
    );
    const intel = intelMap[inc.id];
    const clinicalPending = intel && intel.clinical_review_status !== 'CLINICAL_REVIEW_RECORDED';
    return inc.status === 'OPEN' || inc.status === 'UNVERIFIED' || hasUnverifiedEv || Boolean(clinicalPending);
  }).length;
  const totalReviewQueueCount = Math.max(
    incidentsNeedingIncReview,
    unverifiedEvidenceCount > 0 || pendingProposalCount > 0 ? Math.max(incidentsNeedingIncReview, pendingProposalCount) : 0
  );

  const availableAmbulances = ambulances.filter((a) => a.availability === 'AVAILABLE').length;
  const eligibleAmbulancesCount = activeIncDispatchRec
    ? (activeIncDispatchRec.recommended_ambulance ? 1 : 0) + activeIncDispatchRec.alternative_eligible_ambulances.length
    : 0;
  const matchedHospitalsCount = activeIncHospRec
    ? (activeIncHospRec.recommended_hospital ? 1 : 0) + activeIncHospRec.alternative_hospitals.length
    : 0;

  const loadLiveContextForActive = useCallback(
    async (incId: number | undefined, force = false) => {
      if (dataMode === 'SIMULATION') {
        setLiveContext(null);
      } else if (incId) {
        const ctx = await crashcareService.getIncidentLiveContext(incId, force).catch(() => null);
        setLiveContext(ctx);
      }
      const dsStatus = await crashcareService.getDataSourcesStatus().catch(() => null);
      if (dsStatus) setAdapterStatuses(dsStatus);
    },
    [dataMode]
  );

  useEffect(() => {
    void loadLiveContextForActive(activeIncidentForStepper?.id, false);
  }, [activeIncidentForStepper?.id, dataMode, refreshNonce, loadLiveContextForActive]);

  // Pause auto-refresh when tab is hidden; refresh live context every 3 minutes cleanly
  useEffect(() => {
    if (dataMode === 'SIMULATION' || !activeIncidentForStepper?.id) return;
    const id = activeIncidentForStepper.id;
    const timer = setInterval(() => {
      if (typeof document !== 'undefined' && !document.hidden) {
        void loadLiveContextForActive(id, false);
      }
    }, 180000);
    return () => clearInterval(timer);
  }, [activeIncidentForStepper?.id, dataMode, loadLiveContextForActive]);

  const handleRefreshAllAdapters = async () => {
    setRefreshingAdapters(true);
    try {
      await crashcareService.refreshDataSources(
        activeIncidentForStepper?.latitude ?? selectedRegion?.latitude ?? 11.6643,
        activeIncidentForStepper?.longitude ?? selectedRegion?.longitude ?? 78.1460
      );
      await loadLiveContextForActive(activeIncidentForStepper?.id, false);
      pushToast({
        title: 'Live Context Refreshed',
        message: 'Weather, Overpass road/POIs, Nominatim & adapter metrics updated.',
        tone: 'success',
      });
    } finally {
      setRefreshingAdapters(false);
    }
  };

  // Map markers & routes
  const mapMarkers = useMemo<MapMarker[]>(() => {
    const items: MapMarker[] = [];
    for (const inc of incidents) {
      items.push({
        id: `inc-${inc.id}`,
        label: `Incident #${inc.id} · ${inc.priority}`,
        subtitle: `${inc.incident_type} (${inc.status})`,
        kind: 'incident',
        latitude: inc.latitude,
        longitude: inc.longitude,
        selected: activeIncidentForStepper?.id === inc.id,
        isSimulation: inc.simulation_mode,
      });
    }
    for (const amb of ambulances) {
      items.push({
        id: `amb-${amb.id}`,
        label: amb.vehicle_registration || amb.vehicle_number,
        subtitle: `${amb.category} · ${amb.availability} (${amb.is_simulation ? 'SIMULATION' : 'REGISTRY'})`,
        kind: 'ambulance',
        latitude: amb.latitude,
        longitude: amb.longitude,
        eligible: amb.availability === 'AVAILABLE',
        selected: activeIncDispatchRec?.recommended_ambulance?.ambulance_id === amb.id,
        isSimulation: amb.is_simulation,
      });
    }
    for (const h of hospitals) {
      const isSelected =
        activeIncHospRec?.selected_hospital_id === h.id ||
        activeIncHospRec?.recommended_hospital?.hospital_id === h.id;
      items.push({
        id: `hosp-${h.id}`,
        label: h.name,
        subtitle: `${h.hospital_type} · ${h.readiness_status} (${h.is_simulation ? 'SIMULATION' : h.data_source})`,
        kind: 'hospital',
        latitude: h.latitude,
        longitude: h.longitude,
        eligible: h.readiness_status === 'VERIFIED_AVAILABLE',
        selected: Boolean(isSelected),
        isSimulation: h.is_simulation,
      });
    }
    for (const osm of osmFacilities) {
      if (!osm.linked_hospital_id) {
        items.push({
          id: `osm-${osm.id}`,
          label: osm.name,
          subtitle: `${osm.source_id} · Clinical Readiness UNKNOWN`,
          kind: 'hospital',
          latitude: osm.latitude,
          longitude: osm.longitude,
          eligible: false,
          isSimulation: false,
        });
      }
    }
    if (liveContext && dataMode !== 'SIMULATION') {
      for (const p of liveContext.nearby_police) {
        items.push({
          id: `poi-${p.source_id}`,
          label: p.name,
          subtitle: `Police Station · ${p.distance_km} km (${p.source_id})`,
          kind: 'police',
          latitude: p.latitude,
          longitude: p.longitude,
          isSimulation: false,
        });
      }
      for (const f of liveContext.nearby_fuel) {
        items.push({
          id: `poi-${f.source_id}`,
          label: f.name,
          subtitle: `Fuel Station · ${f.distance_km} km (${f.source_id})`,
          kind: 'fuel',
          latitude: f.latitude,
          longitude: f.longitude,
          isSimulation: false,
        });
      }
    }
    return items;
  }, [incidents, ambulances, hospitals, osmFacilities, activeIncidentForStepper, activeIncDispatchRec, activeIncHospRec, liveContext, dataMode]);

  const mapRoutes = useMemo<MapRouteOverlay[]>(() => {
    const activeInc = activeIncidentForStepper;
    if (!activeInc) return [];
    const routes: MapRouteOverlay[] = [];

    if (activeIncDispatchRec?.recommended_ambulance) {
      const amb = activeIncDispatchRec.recommended_ambulance;
      routes.push({
        id: `cmd-amb-route-${amb.ambulance_id}`,
        label: `${amb.vehicle_registration} -> Incident #${activeInc.id}`,
        fromLat: amb.latitude,
        fromLon: amb.longitude,
        toLat: activeInc.latitude,
        toLon: activeInc.longitude,
        distanceKm: amb.route_distance_km,
        etaMin: amb.estimated_travel_time_min,
        source: amb.travel_time_source,
        isLiveTraffic: amb.is_live_traffic,
        geometry: amb.route_geometry ?? null,
        tone: 'ambulance',
      });
    }

    if (activeIncHospRec?.recommended_hospital) {
      const rec = activeIncHospRec.recommended_hospital;
      routes.push({
        id: `cmd-hosp-route-${rec.hospital_id}`,
        label: `Incident #${activeInc.id} -> ${rec.name}`,
        fromLat: activeInc.latitude,
        fromLon: activeInc.longitude,
        toLat: rec.latitude,
        toLon: rec.longitude,
        distanceKm: rec.route_distance_km,
        etaMin: rec.estimated_travel_time_min,
        source: rec.travel_time_source,
        isLiveTraffic: rec.is_live_traffic,
        geometry: rec.route_geometry ?? null,
        tone: 'hospital',
      });
    }
    return routes;
  }, [activeIncidentForStepper, activeIncDispatchRec, activeIncHospRec]);

  const evidenceSourceData = useMemo(() => {
    const counts = { CCTV: 0, IOT: 0, WITNESS: 0 };
    for (const ev of events) {
      if (ev.source_type === 'CCTV') counts.CCTV += 1;
      else if (ev.source_type === 'IOT') counts.IOT += 1;
      else if (ev.source_type === 'WITNESS') counts.WITNESS += 1;
    }
    return [
      { name: 'CCTV AI', count: counts.CCTV, fill: '#1B3A52' },
      { name: 'IoT Sensors', count: counts.IOT, fill: '#168C83' },
      { name: 'Witness', count: counts.WITNESS, fill: '#5A9EC0' },
    ];
  }, [events]);

  if (loading && !summary && incidents.length === 0) {
    return (
      <div className="space-y-6">
        <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
          <MetricCardSkeleton />
          <MetricCardSkeleton />
          <MetricCardSkeleton />
          <MetricCardSkeleton />
        </div>
        <LoadingState message="Connecting to CrashCare AI Command Centre..." />
      </div>
    );
  }

  if (error) {
    return <ErrorState message={error} onRetry={() => void loadData()} />;
  }

  return (
    <div className="space-y-6">
      {/* Executive Command Centre Header */}
      <SectionHeader
        title="Emergency Response Command Centre"
        subtitle="One connected view of incident intelligence, emergency resources and trauma coordination."
        action={
          <div className="flex flex-wrap items-center gap-2">
            {regions.length > 0 && (
              <div className="inline-flex items-center gap-1.5 rounded-xl border border-[#DCEAF1] bg-white px-3 py-1.5 shadow-soft">
                <Globe className="h-3.5 w-3.5 text-[#168C83]" aria-hidden="true" />
                <select
                  aria-label="Operational region preset"
                  value={activeRegionCode}
                  onChange={(e) => setActiveRegionCode(e.target.value)}
                  className="bg-transparent text-xs font-semibold text-deep-navy focus:outline-none"
                >
                  {regions.map((reg) => (
                    <option key={reg.region_code} value={reg.region_code}>
                      {reg.name}
                    </option>
                  ))}
                </select>
              </div>
            )}
            <button
              type="button"
              onClick={() => void handleRefreshRegionExternal()}
              disabled={refreshingExternal}
              className="cc-btn-secondary text-xs py-2"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${refreshingExternal ? 'animate-spin' : ''}`} />
              {refreshingExternal ? 'Syncing OSM...' : 'Refresh Map'}
            </button>
            <button
              type="button"
              disabled={resettingHero}
              onClick={() => {
                void (async () => {
                  setResettingHero(true);
                  try {
                    const res = await crashcareService.resetAndRunHeroScenario();
                    setSelectedIncidentId(res.hero_incident_id);
                    pushToast({
                      title: 'Hero Scenario Reset (GREEN)',
                      message: `Incident #${res.hero_incident_id}: ${res.recommended_ambulance} -> ${res.recommended_hospital}`,
                      tone: 'success',
                    });
                    await refreshGlobalState();
                  } catch (err) {
                    pushToast({
                      title: 'Hero Reset Failed',
                      message: err instanceof Error ? err.message : 'Unable to reset simulation scenario',
                      tone: 'error',
                    });
                  } finally {
                    setResettingHero(false);
                  }
                })();
              }}
              className="cc-btn-primary text-xs py-2"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${resettingHero ? 'animate-spin' : ''}`} />
              {resettingHero ? 'Resetting...' : 'Reset Hero Demo'}
            </button>
            <button
              type="button"
              onClick={() => setActiveSection('simulation')}
              className="cc-btn-teal text-xs py-2"
            >
              <FlaskConical className="h-3.5 w-3.5" />
              Simulation Lab
            </button>
          </div>
        }
      />

      {/* Compact Operational Summary (4 Clickable KPIs) */}
      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        <MetricCard
          title="Active Incidents"
          value={activeIncidentsCount}
          subtitle={`${incidents.filter((i) => i.simulation_mode).length} simulation · ${
            incidents.filter((i) => !i.simulation_mode).length
          } operational`}
          icon={AlertTriangle}
          tone={activeIncidentsCount > 0 ? 'red' : 'navy'}
          sourceLabel="SQLite Registry · Click to filter"
          onClick={() => setActiveSection('incidents')}
        />
        <MetricCard
          title="Queue Requiring Review"
          value={unverifiedEvidenceCount + pendingProposalCount > 0 ? unverifiedEvidenceCount + pendingProposalCount : totalReviewQueueCount}
          subtitle={`${unverifiedEvidenceCount} unverified evidence · ${pendingProposalCount} fusion proposal(s)`}
          icon={ShieldAlert}
          tone={unverifiedEvidenceCount + pendingProposalCount > 0 ? 'amber' : 'teal'}
          sourceLabel="Human Gate · Click to triage"
          onClick={() => setActiveSection('evidence')}
        />
        <MetricCard
          title="Eligible Ambulances"
          value={eligibleAmbulancesCount}
          subtitle={
            activeIncidentForStepper
              ? `${availableAmbulances} available / ${ambulances.length} fleet · Inc #${activeIncidentForStepper.id}`
              : `${ambulances.length} registered fleet units`
          }
          icon={Ambulance}
          tone={eligibleAmbulancesCount > 0 ? 'blue' : 'red'}
          badge={activeIncDispatchRec?.recommended_ambulance?.vehicle_registration || 'SIMULATION'}
          sourceLabel="Capability-First · Inspect"
          onClick={() => setActiveSection('ambulances')}
        />
        <MetricCard
          title="Suitable Hospitals"
          value={matchedHospitalsCount}
          subtitle={
            activeIncidentForStepper
              ? `${hospitals.length} verified · ${osmFacilities.length} OSM · Inc #${activeIncidentForStepper.id}`
              : `${hospitals.length} verified · ${osmFacilities.length} OSM mapped`
          }
          icon={Building2}
          tone={matchedHospitalsCount > 0 ? 'teal' : 'red'}
          sourceLabel="Verified Readiness · Inspect"
          onClick={() => setActiveSection('hospitals')}
        />
      </div>

      {/* Main 2-Column Command View: Hero OSM Map (Left 58%) + Active Incident Decision Card (Right 42%) */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-6 items-start">
        <div className="xl:col-span-7">
          <TacticalCoordinateMap
            markers={mapMarkers}
            routes={mapRoutes}
            height={470}
            title={`Geographical Operations Map — ${selectedRegion?.name || 'Salem, Tamil Nadu'}`}
            subtitle="OpenStreetMap tiles, clustered hospitals, nearby Police/Fuel POIs & OSRM road estimates (no live traffic)."
            showLayerControls
            weatherOverlay={
              liveContext && dataMode !== 'SIMULATION'
                ? {
                    condition: liveContext.weather.data.condition_label,
                    risk: liveContext.weather.data.road_condition_risk,
                    tempC: liveContext.weather.data.temperature_c,
                    precipitationMm: liveContext.weather.data.precipitation_mm,
                    visibilityM: liveContext.weather.data.visibility_m,
                    status: liveContext.weather.status,
                  }
                : null
            }
          />
        </div>

        <div className="xl:col-span-5 space-y-4">
          {/* Active Incident Decision + Next Best Action */}
          {activeIncidentForStepper ? (
            <Card className="space-y-3.5 border-l-4 border-l-[#168C83]">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <div className="flex items-center gap-1.5 flex-wrap">
                    <span className="text-[11px] font-bold uppercase tracking-wider text-ops-muted">
                      Focused Incident
                    </span>
                    <StatusBadge label={activeIncidentForStepper.priority} />
                    {activeIncidentForStepper.simulation_mode && <StatusBadge label="SIMULATION" tone="amber" />}
                  </div>
                  <h2 className="text-lg font-bold text-ops-text mt-1">
                    Incident #{activeIncidentForStepper.id} · {activeIncidentForStepper.incident_type.replace(/_/g, ' ')}
                  </h2>
                </div>
                <button
                  type="button"
                  onClick={() => openIncidentWorkspace(activeIncidentForStepper.id, 'overview')}
                  className="cc-btn-secondary py-1 px-2.5 text-xs shrink-0"
                >
                  Open <ArrowRight className="h-3.5 w-3.5" />
                </button>
              </div>

              {activeIncIntel?.injury_concerns?.[0] && (
                <div className="rounded-xl border border-ops-border bg-ops-elevated/60 p-3 space-y-1.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-bold text-ops-text flex items-center gap-1.5">
                      <HeartPulse className="h-3.5 w-3.5 text-red-500" />
                      {String(activeIncIntel.injury_concerns[0].category || 'UNKNOWN_INJURY').replace(/_/g, ' ')}
                    </span>
                    <span className="text-[10px] font-semibold uppercase tracking-wide text-amber-600 dark:text-amber-300">
                      Non-Diagnostic · Clinician Review
                    </span>
                  </div>
                  <ConfidenceMeter
                    compact
                    value={activeIncIntel.injury_concerns[0].confidence ?? 0.72}
                    uncertain={activeIncIntel.clinical_review_status !== 'CLINICAL_REVIEW_RECORDED'}
                  />
                </div>
              )}

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 text-xs">
                <div className="rounded-xl border border-ops-border p-2.5 bg-ops-surface">
                  <p className="text-[10px] font-bold uppercase text-ops-muted">Selected Ambulance</p>
                  <p className="font-bold text-ops-text mt-0.5 truncate">
                    {activeIncDispatchRec?.recommended_ambulance?.vehicle_registration ||
                      activeIncDispatchRec?.status ||
                      'Not Evaluated'}
                  </p>
                  <p className="text-[11px] text-ops-muted truncate">
                    {activeIncDispatchRec?.recommended_ambulance
                      ? `${activeIncDispatchRec.recommended_ambulance.category} · ${
                          activeIncDispatchRec.recommended_ambulance.estimated_travel_time_min?.toFixed(1) ?? '?'
                        } min OSRM`
                      : 'Capability gate check required'}
                  </p>
                </div>
                <div className="rounded-xl border border-ops-border p-2.5 bg-ops-surface">
                  <p className="text-[10px] font-bold uppercase text-ops-muted">Destination Hospital</p>
                  <p className="font-bold text-ops-text mt-0.5 truncate">
                    {activeIncHospRec?.recommended_hospital?.name ||
                      activeIncHospRec?.status ||
                      'Not Evaluated'}
                  </p>
                  <p className="text-[11px] text-ops-muted truncate">
                    {activeIncHospRec?.recommended_hospital
                      ? `${activeIncHospRec.recommended_hospital.estimated_travel_time_min?.toFixed(1) ?? '?'} min · ${
                          activeIncHospRec.hospital_response_status
                        }`
                      : 'Verified readiness check required'}
                  </p>
                </div>
              </div>

              {/* Next Best Action Bar */}
              <div className="flex flex-wrap items-center gap-2 pt-2 border-t border-ops-border">
                <span className="text-[11px] font-bold uppercase tracking-wider text-ops-muted mr-auto">
                  Next Best Action
                </span>
                <button
                  type="button"
                  onClick={() => setActiveSection(pendingProposalCount > 0 ? 'evidence' : 'handover')}
                  className="cc-btn-teal py-1.5 px-3 text-xs"
                >
                  <CheckCircle2 className="h-3.5 w-3.5" />
                  {pendingProposalCount > 0 ? `Review ${pendingProposalCount} Proposal(s)` : 'Inspect Handover Packet'}
                </button>
                <button
                  type="button"
                  onClick={() => setActiveSection('hospitals')}
                  className="cc-btn-secondary py-1.5 px-3 text-xs"
                >
                  Hospital Match
                </button>
              </div>
            </Card>
          ) : null}

          <Card>
            <div className="flex items-center justify-between mb-2.5">
              <h2 className="text-sm font-bold text-ops-text">Incident Switcher ({incidents.length})</h2>
              <button
                type="button"
                onClick={() => setActiveSection('incidents')}
                className="text-xs font-semibold text-[#168C83] hover:underline inline-flex items-center gap-1"
              >
                All <ArrowRight className="h-3.5 w-3.5" />
              </button>
            </div>
            {incidents.length === 0 ? (
              <EmptyState
                title="No Incidents Active"
                description="Click Reset Hero Demo above or open Simulation Lab to begin."
              />
            ) : (
              <div className="space-y-2 max-h-[210px] overflow-y-auto pr-1">
                {incidents.slice(0, 8).map((inc) => {
                  const incEvents = events.filter((e) => e.linked_incident_id === inc.id);
                  const verifiedCount = incEvents.filter((e) => e.processing_status === 'VERIFIED').length;
                  const hRec = hospitalRecs.find((r) => r.incident_id === inc.id);
                  const isSelected = activeIncidentForStepper?.id === inc.id;
                  const stageText =
                    hRec?.hospital_response_status === 'ARRIVAL_CONFIRMED'
                      ? 'Handover Confirmed'
                      : hRec?.status === 'DESTINATION_SELECTED'
                        ? 'Hospital Selected'
                        : hRec?.status === 'NO_SUITABLE_HOSPITAL'
                          ? 'Hospital Escalation'
                          : 'Active Triage';

                  return (
                    <button
                      key={inc.id}
                      type="button"
                      onClick={() => setSelectedIncidentId(inc.id)}
                      className={`w-full text-left rounded-xl border p-2.5 transition-all ${
                        isSelected
                          ? 'border-[#168C83] bg-ops-elevated'
                          : 'border-ops-border bg-ops-surface hover:bg-ops-elevated/60'
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex items-center gap-1.5 flex-wrap">
                          <span className="text-xs font-bold text-ops-text">Incident #{inc.id}</span>
                          <StatusBadge label={inc.priority} />
                          <StatusBadge label={stageText} tone={hRec?.status === 'NO_SUITABLE_HOSPITAL' ? 'red' : 'teal'} />
                        </div>
                        <span className="text-[11px] text-ops-muted shrink-0">
                          {formatRelativeAge(inc.updated_at)}
                        </span>
                      </div>
                      <div className="mt-1 flex items-center justify-between text-[11px] text-ops-muted">
                        <span className="font-mono inline-flex items-center gap-1">
                          <MapPin className="h-3 w-3 text-[#168C83]" />
                          {formatCoords(inc.latitude, inc.longitude)}
                        </span>
                        <span>
                          {verifiedCount}/{incEvents.length} verified
                        </span>
                      </div>
                    </button>
                  );
                })}
              </div>
            )}
          </Card>
        </div>
      </div>

      {/* Horizontal 6-Stage Response Timeline */}
      {activeIncidentForStepper && (
        <IncidentWorkflowStepper
          incidentId={activeIncidentForStepper.id}
          onNavigate={setActiveSection}
          data={{
            incidentStatus: activeIncidentForStepper.status,
            evidenceTotalCount: activeIncEvents.length,
            evidenceVerifiedCount: activeIncEvents.filter((e) => e.processing_status === 'VERIFIED').length,
            clinicalReviewStatus: activeIncIntel?.clinical_review_status,
            ambulanceStatus: activeIncDispatchRec?.status || activeIncDispatch?.status,
            hospitalStatus: activeIncHospRec?.status,
            preAlertStatus: activeIncHospRec?.hospital_response_status,
          }}
        />
      )}

      {/* Epistemic Evidence Trust Strip + Impact Timestamps */}
      {activeIncidentForStepper && (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
          <Card className="lg:col-span-7 space-y-2.5 p-4">
            <div className="flex items-center justify-between gap-2 flex-wrap">
              <h3 className="text-xs font-bold uppercase tracking-wider text-ops-muted">
                Evidence Trust &amp; Epistemic Boundaries (Incident #{activeIncidentForStepper.id})
              </h3>
              <button
                type="button"
                onClick={() => setActiveSection('evidence')}
                className="text-xs font-semibold text-[#168C83] hover:underline"
              >
                Inspect Evidence →
              </button>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {activeIncEvents.length === 0 ? (
                <EvidenceSourceChip kind="AI-Inferred" label="Awaiting linked evidence" />
              ) : (
                activeIncEvents.map((ev) => (
                  <EvidenceSourceChip
                    key={ev.evidence_id}
                    kind={inferEpistemicKind(ev.source_type, ev.processing_status)}
                    sourceType={ev.source_type}
                    label={`${ev.source_type} · ${inferEpistemicKind(ev.source_type, ev.processing_status)}`}
                  />
                ))
              )}
            </div>
            {activeIncIntel && activeIncIntel.missing_information.length > 0 && (
              <div className="pt-2 border-t border-ops-border flex flex-wrap items-center gap-1.5 text-[11px]">
                <span className="font-bold text-amber-600 dark:text-amber-300">What we don&apos;t know yet:</span>
                {activeIncIntel.missing_information.slice(0, 4).map((m) => (
                  <span
                    key={m}
                    className="rounded-md border border-amber-300/60 bg-amber-50/70 px-2 py-0.5 text-amber-900"
                  >
                    UNKNOWN: {m}
                  </span>
                ))}
              </div>
            )}
          </Card>

          <Card className="lg:col-span-5 space-y-2 p-4">
            <div className="flex items-center gap-1.5">
              <Clock className="h-3.5 w-3.5 text-[#168C83]" />
              <h3 className="text-xs font-bold uppercase tracking-wider text-ops-muted">
                Coordination Milestone Timestamps
              </h3>
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-[11px]">
              <div className="rounded-lg border border-ops-border bg-ops-elevated/40 p-2">
                <p className="text-ops-muted font-semibold">Detected</p>
                <p className="font-bold text-ops-text mt-0.5 truncate">
                  {activeIncEvents[0]
                    ? new Date(activeIncEvents[0].event_timestamp || activeIncEvents[0].received_timestamp).toLocaleTimeString([], {
                        hour: '2-digit',
                        minute: '2-digit',
                        second: '2-digit',
                      })
                    : '—'}
                </p>
              </div>
              <div className="rounded-lg border border-ops-border bg-ops-elevated/40 p-2">
                <p className="text-ops-muted font-semibold">Fused</p>
                <p className="font-bold text-ops-text mt-0.5 truncate">
                  {new Date(activeIncidentForStepper.created_at).toLocaleTimeString([], {
                    hour: '2-digit',
                    minute: '2-digit',
                    second: '2-digit',
                  })}
                </p>
              </div>
              <div className="rounded-lg border border-ops-border bg-ops-elevated/40 p-2">
                <p className="text-ops-muted font-semibold">Unit Match</p>
                <p className="font-bold text-ops-text mt-0.5 truncate">
                  {activeIncDispatchRec?.recommended_ambulance ? 'Matched ✓' : 'Pending'}
                </p>
              </div>
              <div className="rounded-lg border border-ops-border bg-ops-elevated/40 p-2">
                <p className="text-ops-muted font-semibold">Hospital Alert</p>
                <p className="font-bold text-ops-text mt-0.5 truncate">
                  {activeIncHospRec?.hospital_response_status || 'Pending'}
                </p>
              </div>
            </div>
          </Card>
        </div>
      )}

      {/* LIVE CONTEXT RAIL: Weather, Road Attributes, Traffic, Historical Area Risk & Adapter Health */}
      {dataMode !== 'SIMULATION' && (
        <div className="space-y-4">
          {liveContext?.weather.data.severe_weather_alert && (
            <div className="rounded-2xl border border-red-400/50 bg-red-50/90 dark:bg-red-500/15 px-4 py-3 flex items-center justify-between gap-3 text-xs text-red-900 dark:text-red-200">
              <div className="flex items-center gap-2">
                <AlertTriangle className="h-4 w-4 text-red-600 shrink-0" />
                <span>
                  <strong>Severe Weather Hazard Alert:</strong> {liveContext.weather.data.condition_label} ·{' '}
                  {liveContext.weather.data.risk_factors.join(' · ')}
                </span>
              </div>
              <SourceChip
                source="Open-Meteo"
                status={liveContext.weather.status}
                ageSeconds={liveContext.weather.cache_age_seconds}
                fetchedAt={liveContext.weather.fetched_at}
              />
            </div>
          )}

          <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-stretch">
            {/* Incident Context Card */}
            <Card className="lg:col-span-5 space-y-3 p-4">
              <div className="flex items-center justify-between gap-2 flex-wrap">
                <div>
                  <h3 className="text-sm font-bold text-ops-text">Live Incident Context</h3>
                  <p className="text-[11px] text-ops-muted">
                    Situational corridor context — never modifies medical triage or matching
                  </p>
                </div>
                {liveContext && (
                  <StatusBadge
                    label={`Context Risk: ${liveContext.context_risk.level}`}
                    tone={
                      liveContext.context_risk.level === 'HIGH'
                        ? 'red'
                        : liveContext.context_risk.level === 'ELEVATED'
                          ? 'amber'
                          : 'teal'
                    }
                  />
                )}
              </div>

              {!liveContext ? (
                <p className="text-xs text-ops-muted">Select an incident with coordinates to inspect live environmental context.</p>
              ) : (
                <div className="space-y-2.5 text-xs">
                  <div className={`rounded-xl border border-ops-border p-2.5 space-y-1 ${liveContext.address.status === 'STALE' ? 'opacity-65' : ''}`}>
                    <div className="flex items-center justify-between gap-2 flex-wrap">
                      <span className="font-bold text-ops-text">Address (OSM Nominatim)</span>
                      <SourceChip
                        source={liveContext.address.source}
                        status={liveContext.address.status}
                        ageSeconds={liveContext.address.cache_age_seconds}
                        fetchedAt={liveContext.address.fetched_at}
                        method={liveContext.address.method}
                        attribution={liveContext.address.attribution}
                        attributionUrl={liveContext.address.attribution_url}
                      />
                    </div>
                    <p className="text-ops-muted text-[11px]">{liveContext.address.data.display_name || 'Address lookup pending'}</p>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                    <div className={`rounded-xl border border-ops-border p-2.5 space-y-1 ${liveContext.weather.status === 'STALE' ? 'opacity-65' : ''}`}>
                      <div className="flex items-center justify-between gap-1 flex-wrap">
                        <span className="font-bold text-ops-text">Weather</span>
                        <SourceChip
                          source="Open-Meteo"
                          status={liveContext.weather.status}
                          ageSeconds={liveContext.weather.cache_age_seconds}
                          fetchedAt={liveContext.weather.fetched_at}
                          method={liveContext.weather.method}
                          attribution={liveContext.weather.attribution}
                          attributionUrl={liveContext.weather.attribution_url}
                        />
                      </div>
                      <p className="text-[11px] text-ops-muted">
                        {liveContext.weather.data.condition_label} ·{' '}
                        {liveContext.weather.data.temperature_c != null ? `${liveContext.weather.data.temperature_c.toFixed(1)}°C` : 'Temp N/A'} ·{' '}
                        Wind {liveContext.weather.data.wind_speed_kmh ?? '?'} km/h
                      </p>
                      <p className="text-[10px] font-semibold text-ops-muted">
                        Road Weather Risk: {liveContext.weather.data.road_condition_risk}
                      </p>
                    </div>

                    <div className="rounded-xl border border-ops-border p-2.5 space-y-1">
                      <div className="flex items-center justify-between gap-1 flex-wrap">
                        <span className="font-bold text-ops-text">Corridor &amp; Traffic</span>
                        <SourceChip
                          source="Traffic"
                          status={liveContext.traffic.status}
                          ageSeconds={liveContext.traffic.cache_age_seconds}
                          fetchedAt={liveContext.traffic.fetched_at}
                          method={liveContext.traffic.method}
                          attribution={liveContext.traffic.attribution}
                          attributionUrl={liveContext.traffic.attribution_url}
                        />
                      </div>
                      <p className="text-[11px] text-ops-muted">
                        Road: <strong className="text-ops-text">{liveContext.road_attributes.highway_class}</strong>
                        {liveContext.road_attributes.maxspeed ? ` · ${liveContext.road_attributes.maxspeed} km/h` : ''}
                        {liveContext.road_attributes.lit ? ` · lit=${liveContext.road_attributes.lit}` : ''}
                      </p>
                      <p className="text-[10px] text-ops-muted">
                        Time: {liveContext.time_of_day.window.replace(/_/g, ' ')} ·{' '}
                        {liveContext.traffic.data.configured
                          ? `Congestion ${liveContext.traffic.data.congestion_level}`
                          : 'Traffic unconfigured (plain OSRM ETA)'}
                      </p>
                    </div>
                  </div>

                  <div className="flex flex-wrap gap-1 pt-1">
                    {liveContext.context_risk.factors.map((f, i) => (
                      <span
                        key={i}
                        className="rounded-md border border-ops-border bg-ops-elevated/60 px-2 py-0.5 text-[10px] text-ops-muted"
                      >
                        {f}
                      </span>
                    ))}
                  </div>
                </div>
              )}
            </Card>

            {/* Area Risk Card (Historical MoRTH 2022 + OSM Corridor Estimate) */}
            <Card className="lg:col-span-3 space-y-2.5 p-4 flex flex-col justify-between">
              <div className="space-y-2">
                <div className="flex items-center justify-between gap-2 flex-wrap">
                  <h3 className="text-sm font-bold text-ops-text">Historical Area Risk</h3>
                  {liveContext && (
                    <SourceChip
                      source="MoRTH 2022"
                      status={liveContext.area_risk.status}
                      attribution={liveContext.area_risk.attribution}
                      attributionUrl={liveContext.area_risk.attribution_url}
                      method={liveContext.area_risk.method}
                    />
                  )}
                </div>
                <p className="text-[10px] font-bold uppercase tracking-wider text-amber-600 dark:text-amber-300">
                  Historical / Estimated — Not Live Alerts
                </p>
                {liveContext ? (
                  <>
                    <div className="flex items-baseline gap-2">
                      <span className="text-2xl font-bold text-ops-text">
                        {liveContext.area_risk.data.historical_risk_tier}
                      </span>
                      <span className="text-xs font-mono text-ops-muted">
                        ({Math.round(liveContext.area_risk.data.historical_risk_score * 100)}/100 est.)
                      </span>
                    </div>
                    <ul className="space-y-1 text-[11px] text-ops-muted list-disc pl-4">
                      {liveContext.area_risk.data.factors.map((f, idx) => (
                        <li key={idx}>{f}</li>
                      ))}
                    </ul>
                  </>
                ) : (
                  <p className="text-xs text-ops-muted">Area baseline loads when an incident with GPS is active.</p>
                )}
              </div>
              <p className="text-[10px] text-ops-muted pt-2 border-t border-ops-border">
                Combines MoRTH 2022 state severity with OSM road tags strictly as background context.
              </p>
            </Card>

            {/* Live Data Sources Health Widget */}
            <Card className="lg:col-span-4 space-y-2.5 p-4">
              <div className="flex items-center justify-between gap-2">
                <div>
                  <h3 className="text-sm font-bold text-ops-text">Data Sources Health</h3>
                  <p className="text-[11px] text-ops-muted">Live circuit breakers &amp; cache TTL telemetry</p>
                </div>
                <button
                  type="button"
                  onClick={() => void handleRefreshAllAdapters()}
                  disabled={refreshingAdapters}
                  className="cc-btn-secondary py-1 px-2.5 text-[11px]"
                >
                  <RefreshCw className={`h-3 w-3 ${refreshingAdapters ? 'animate-spin' : ''}`} />
                  Refresh All
                </button>
              </div>
              <div className="space-y-1.5 max-h-[210px] overflow-y-auto pr-1">
                {(adapterStatuses?.adapters || []).map((ad) => (
                  <div
                    key={ad.provider_name}
                    className="flex items-center justify-between gap-2 rounded-lg border border-ops-border bg-ops-elevated/40 px-2.5 py-1.5 text-[11px]"
                  >
                    <div className="min-w-0">
                      <p className="font-semibold text-ops-text truncate">{ad.display_name}</p>
                      <p className="text-[10px] text-ops-muted truncate">
                        {ad.latency_ms != null ? `${ad.latency_ms.toFixed(0)}ms` : ad.circuit_state} ·{' '}
                        {ad.rate_limit_state}
                      </p>
                    </div>
                    <SourceChip
                      source={ad.requires_key ? 'Key' : 'API'}
                      status={ad.status}
                      ageSeconds={ad.cache_age_seconds}
                      fetchedAt={ad.last_success}
                      attribution={ad.attribution}
                      attributionUrl={ad.attribution_url}
                    />
                  </div>
                ))}
              </div>
            </Card>
          </div>
        </div>
      )}

      {/* Bottom Operational Insights & Historical Context */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        {/* Evidence & Pipeline Overview */}
        <Card className="lg:col-span-4">
          <div className="flex items-center justify-between mb-3">
            <div>
              <h3 className="text-sm font-bold text-deep-navy">Evidence & Activity</h3>
              <p className="text-xs text-charcoal/70">Live source mix & fusion proposals</p>
            </div>
            <button
              type="button"
              onClick={() => setActiveSection('analytics')}
              className="text-xs font-semibold text-[#168C83] hover:underline"
            >
              Analytics
            </button>
          </div>
          <div className="h-44 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={evidenceSourceData} margin={{ top: 6, right: 8, left: -18, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#E2ECF2" />
                <XAxis dataKey="name" tick={{ fill: '#36454F', fontSize: 11 }} />
                <YAxis allowDecimals={false} tick={{ fill: '#36454F', fontSize: 11 }} />
                <Tooltip contentStyle={{ borderRadius: '10px', borderColor: '#B0D4E3', fontSize: 12 }} />
                <Bar dataKey="count" radius={[6, 6, 0, 0]} name="Evidence Items">
                  {evidenceSourceData.map((entry, idx) => (
                    <Cell key={idx} fill={entry.fill} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
          <p className="text-[11px] text-charcoal/70 mt-2">
            Proposals reviewed: <strong>{replay?.proposals.length ?? 0}</strong> · Audit entries:{' '}
            <strong>{summary?.total_audit_logs ?? 0}</strong>
          </p>
        </Card>

        {/* Collapsible MoRTH 2022 Historical Context */}
        <Card className="lg:col-span-5">
          {morthStats && morthStats.records.length > 0 ? (
            <ExpandableDetail
              title="Historical Accident Baseline · MoRTH 2022 (Official Dataset)"
              subtitle={`${morthStats.records.length} official rows — not live alerts`}
            >
              <div className="space-y-2.5 pt-2">
                <div className="h-44 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart
                      data={morthStats.records.filter((r) => r.state_ut !== 'All India')}
                      margin={{ top: 6, right: 8, left: -10, bottom: 0 }}
                    >
                      <CartesianGrid strokeDasharray="3 3" stroke="#24344f" strokeOpacity={0.25} />
                      <XAxis dataKey="state_ut" tick={{ fill: '#94A3B8', fontSize: 11 }} />
                      <YAxis tick={{ fill: '#94A3B8', fontSize: 11 }} />
                      <Tooltip contentStyle={{ borderRadius: '10px', borderColor: '#24344f', backgroundColor: '#111B2E', color: '#F1F5F9', fontSize: 12 }} />
                      <Bar dataKey="total_accidents" fill="#3B82F6" radius={[5, 5, 0, 0]} name="Total Accidents" />
                      <Bar dataKey="persons_killed" fill="#14B8A6" radius={[5, 5, 0, 0]} name="Fatalities" />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
                <p className="text-xs text-ops-muted">{morthStats.disclaimer}</p>
              </div>
            </ExpandableDetail>
          ) : (
            <EmptyState
              title="Historical Statistics Not Loaded"
              description="Sync external data from Settings to inspect MoRTH statistics."
            />
          )}
        </Card>

        {/* System & External Provider Health */}
        <Card className="lg:col-span-3 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-bold text-deep-navy flex items-center gap-1.5">
              <Activity className="h-4 w-4 text-[#168C83]" /> System Health
            </h3>
            <button
              type="button"
              onClick={() => setActiveSection('settings')}
              className="text-xs font-semibold text-[#168C83] hover:underline"
            >
              Settings
            </button>
          </div>
          <div className="rounded-xl border border-[#E2ECF2] bg-[#FAFDFE] p-3 text-xs space-y-1.5">
            <div className="flex items-center justify-between">
              <span className="text-charcoal/70">Backend API</span>
              <StatusBadge label={health?.status === 'healthy' ? 'HEALTHY' : 'OFFLINE'} />
            </div>
            <div className="flex items-center justify-between">
              <span className="text-charcoal/70">SQLite DB</span>
              <StatusBadge label={health?.database === 'connected' ? 'CONNECTED' : 'UNKNOWN'} />
            </div>
          </div>
          {externalStatus && (
            <div className="space-y-1.5">
              {externalStatus.providers.map((p) => (
                <div
                  key={p.provider_name}
                  className="flex items-center justify-between gap-2 rounded-lg border border-[#E2ECF2] px-2.5 py-1.5 text-[11px]"
                >
                  <span className="font-medium text-deep-navy truncate">
                    {p.provider_name.replace('OPENSTREETMAP_', 'OSM ').replace('_GOV_IN', '')}
                  </span>
                  <span
                    className={`font-bold shrink-0 ${
                      p.status === 'HEALTHY' || p.status === 'HISTORICAL_READY'
                        ? 'text-[#168C83]'
                        : p.status === 'STALE_CACHE'
                          ? 'text-amber-700'
                          : 'text-red-700'
                    }`}
                  >
                    {p.status}
                  </span>
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}
