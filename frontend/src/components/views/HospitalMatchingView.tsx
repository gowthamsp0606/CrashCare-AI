'use client';

import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  Building2,
  CheckCircle2,
  Globe,
  Navigation,
  PlusCircle,
  RefreshCw,
  Send,
  ShieldAlert,
  XCircle,
} from 'lucide-react';
import { useCommandCentre } from '@/context/CommandCentreContext';
import { crashcareService } from '@/services/crashcareService';
import type {
  DispatchRecommendationResponse,
  EvidencePublicRead,
  HospitalCandidateRead,
  HospitalPreAlertRead,
  HospitalRead,
  HospitalRecommendationResponse,
  IncidentIntelligenceResponse,
  OSMHospitalsResponse,
  RealGeographyResponse,
  RegionPreset,
  RouteQueryResponse,
} from '@/types/crashcare';
import { formatCoords, formatPercent, formatUtcTimestamp } from '@/utils/formatters';
import { Card, ExpandableDetail, SectionHeader } from '@/components/ui/Card';
import { ConfirmDialog } from '@/components/ui/ConfirmDialog';
import { IncidentWorkflowStepper } from '@/components/ui/IncidentWorkflowStepper';
import { EmptyState, ErrorState, LoadingState, SafetyNoticeBanner } from '@/components/ui/StateBanner';
import { StatusBadge } from '@/components/ui/StatusBadge';
import {
  TacticalCoordinateMap,
  type MapMarker,
  type MapRouteOverlay,
} from '@/components/ui/TacticalCoordinateMap';

export function HospitalMatchingView() {
  const {
    incidents,
    selectedIncidentId,
    setSelectedIncidentId,
    setActiveSection,
    refreshGlobalState,
    refreshNonce,
    pushToast,
  } = useCommandCentre();

  const [hospitals, setHospitals] = useState<HospitalRead[]>([]);
  const [recommendation, setRecommendation] = useState<HospitalRecommendationResponse | null>(null);
  const [ambRec, setAmbRec] = useState<DispatchRecommendationResponse | null>(null);
  const [incEvents, setIncEvents] = useState<EvidencePublicRead[]>([]);
  const [intel, setIntel] = useState<IncidentIntelligenceResponse | null>(null);
  const [activeAlert, setActiveAlert] = useState<HospitalPreAlertRead | null>(null);
  const [osmDiscovery, setOsmDiscovery] = useState<OSMHospitalsResponse | null>(null);
  const [realGeo, setRealGeo] = useState<RealGeographyResponse | null>(null);
  const [regions, setRegions] = useState<RegionPreset[]>([]);
  const [activeRegionCode, setActiveRegionCode] = useState<string>('SALEM');
  const [searchDeltaDeg, setSearchDeltaDeg] = useState<number>(0.05);
  const [resultLimit, setResultLimit] = useState<number>(25);
  const [selectedMapMarkerId, setSelectedMapMarkerId] = useState<string | null>(null);
  const [osmLoading, setOsmLoading] = useState(false);
  const [previewRoute, setPreviewRoute] = useState<RouteQueryResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [matching, setMatching] = useState(false);
  const [reverifying, setReverifying] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [dialog, setDialog] = useState<{
    mode: 'select' | 'change' | 'respond' | 'arrival' | 'reject_rec' | null;
    hospitalId?: number;
    hospitalName?: string;
    responseStatus?: string;
  }>({ mode: null });
  const [dialogLoading, setDialogLoading] = useState(false);

  const selectedIncident = incidents.find((i) => i.id === selectedIncidentId) || null;
  const activeRegion = regions.find((r) => r.region_code === activeRegionCode);

  const loadHospitalData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const regConfig = await crashcareService.getGeoRegions().catch(() => null);
      if (regConfig?.regions) setRegions(regConfig.regions);
      const regionMatch = regConfig?.regions.find((r) => r.region_code === activeRegionCode);
      const centerLat = selectedIncident?.latitude ?? regionMatch?.latitude ?? 11.6643;
      const centerLon = selectedIncident?.longitude ?? regionMatch?.longitude ?? 78.1460;

      const [hosps, osm, rec, rGeoFast, iData, dRec, evList] = await Promise.all([
        crashcareService.listHospitals(),
        crashcareService
          .discoverOSMHospitals({
            lat: centerLat,
            lon: centerLon,
            delta_deg: searchDeltaDeg,
            limit: resultLimit,
          })
          .catch(() => null),
        selectedIncidentId
          ? crashcareService.getHospitalRecommendation(selectedIncidentId).catch(() => null)
          : Promise.resolve(null),
        selectedIncidentId
          ? crashcareService
              .getIncidentRealGeography(selectedIncidentId, {
                delta_deg: searchDeltaDeg,
                limit: resultLimit,
                include_osrm_routes: false,
              })
              .catch(() => null)
          : Promise.resolve(null),
        selectedIncidentId
          ? crashcareService.getIncidentIntelligence(selectedIncidentId).catch(() => null)
          : Promise.resolve(null),
        selectedIncidentId
          ? crashcareService.getDispatchRecommendation(selectedIncidentId).catch(() => null)
          : Promise.resolve(null),
        selectedIncidentId
          ? crashcareService.listEvents({ limit: 150 }).catch(() => ({ items: [] }))
          : Promise.resolve({ items: [] }),
      ]);

      const activeAlertPromise = rec?.active_alert_id
        ? crashcareService.getHospitalAlert(rec.active_alert_id).catch(() => null)
        : Promise.resolve(null);
      const alertData = await activeAlertPromise;

      setHospitals(hosps);
      setOsmDiscovery(osm);
      setRecommendation(rec);
      setRealGeo(rGeoFast);
      setIntel(iData);
      setAmbRec(dRec);
      setIncEvents(
        selectedIncidentId
          ? evList.items.filter((e) => e.linked_incident_id === selectedIncidentId)
          : []
      );
      setActiveAlert(alertData);

      if (selectedIncidentId) {
        void crashcareService
          .getIncidentRealGeography(selectedIncidentId, {
            delta_deg: searchDeltaDeg,
            limit: resultLimit,
            include_osrm_routes: true,
          })
          .then((routedGeo) => {
            if (routedGeo) setRealGeo(routedGeo);
          })
          .catch(() => null);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load hospital coordination');
    } finally {
      setLoading(false);
    }
  }, [selectedIncidentId, selectedIncident, activeRegionCode, searchDeltaDeg, resultLimit]);

  useEffect(() => {
    void loadHospitalData();
  }, [loadHospitalData, refreshNonce]);

  const handleRunHospitalMatch = async () => {
    if (!selectedIncidentId) return;
    setMatching(true);
    try {
      const rec = await crashcareService.recommendHospitals(selectedIncidentId);
      setRecommendation(rec);
      const updatedGeo = await crashcareService
        .getIncidentRealGeography(selectedIncidentId, {
          delta_deg: searchDeltaDeg,
          limit: resultLimit,
          include_osrm_routes: true,
        })
        .catch(() => null);
      if (updatedGeo) setRealGeo(updatedGeo);

      if (rec.active_alert_id) {
        const alert = await crashcareService.getHospitalAlert(rec.active_alert_id).catch(() => null);
        setActiveAlert(alert);
      } else {
        setActiveAlert(null);
      }

      pushToast({
        title:
          rec.status === 'NO_SUITABLE_HOSPITAL'
            ? 'No Suitable Hospital Found'
            : 'Hospital Matching Complete',
        message: rec.explanation_summary,
        tone: rec.status === 'NO_SUITABLE_HOSPITAL' ? 'warning' : 'success',
      });
      await refreshGlobalState();
    } catch (err) {
      pushToast({
        title: 'Hospital Matching Failed',
        message: err instanceof Error ? err.message : 'Unable to evaluate hospitals',
        tone: 'error',
      });
    } finally {
      setMatching(false);
    }
  };

  const handleDiscoverOSM = async (forceRefresh: boolean) => {
    setOsmLoading(true);
    try {
      const centerLat = selectedIncident?.latitude ?? activeRegion?.latitude ?? 11.6643;
      const centerLon = selectedIncident?.longitude ?? activeRegion?.longitude ?? 78.1460;
      const res = await crashcareService.discoverOSMHospitals({
        lat: centerLat,
        lon: centerLon,
        delta_deg: searchDeltaDeg,
        limit: resultLimit,
        force_refresh: forceRefresh,
      });
      setOsmDiscovery(res);
      if (selectedIncidentId) {
        const updatedGeo = await crashcareService
          .getIncidentRealGeography(selectedIncidentId, {
            delta_deg: searchDeltaDeg,
            limit: resultLimit,
            refresh_osm: false,
            include_osrm_routes: true,
          })
          .catch(() => null);
        if (updatedGeo) setRealGeo(updatedGeo);
      }
      pushToast({
        title: res.is_stale ? 'OSM Cache Retained (Stale)' : 'OpenStreetMap Facilities Updated',
        message: res.warning || `${res.count} mapped hospital(s) loaded for ${res.bbox}.`,
        tone: res.is_stale ? 'warning' : 'success',
      });
    } catch (err) {
      pushToast({
        title: 'OSM Discovery Error',
        message: err instanceof Error ? err.message : 'Unable to query Overpass endpoint',
        tone: 'error',
      });
    } finally {
      setOsmLoading(false);
    }
  };

  const handlePreviewOSRMRoute = async (destLat: number, destLon: number, label: string, markerKey?: string) => {
    if (markerKey) setSelectedMapMarkerId(markerKey);
    const oLat = selectedIncident?.latitude ?? activeRegion?.latitude ?? 11.6643;
    const oLon = selectedIncident?.longitude ?? activeRegion?.longitude ?? 78.1460;
    try {
      const r = await crashcareService.getGeoRoute({
        origin_lat: oLat,
        origin_lon: oLon,
        dest_lat: destLat,
        dest_lon: destLon,
      });
      setPreviewRoute(r);
      pushToast({
        title: `OSRM Route -> ${label}`,
        message:
          r.route_calculation_status === 'OSRM_OK'
            ? `${r.distance_km?.toFixed(2)} km · ${r.estimated_travel_time_min?.toFixed(1)} min (no live traffic)`
            : r.error || 'Routing service unavailable',
        tone: r.route_calculation_status === 'OSRM_OK' ? 'success' : 'warning',
      });
    } catch (err) {
      pushToast({
        title: 'Route Error',
        message: err instanceof Error ? err.message : 'Unable to compute OSRM route',
        tone: 'error',
      });
    }
  };

  const handleImportOSMFacility = async (facilityId: number, name: string) => {
    try {
      await crashcareService.importOSMFacilityToRegistry(facilityId);
      pushToast({
        title: 'OSM Facility Imported (UNVERIFIED)',
        message: `${name} registered cleanly with readiness UNKNOWN until attested.`,
        tone: 'success',
      });
      await refreshGlobalState();
    } catch (err) {
      pushToast({
        title: 'Import Failed (Reviewer Token Required)',
        message: err instanceof Error ? err.message : 'Set X-Admin-Token in Settings',
        tone: 'error',
      });
    }
  };

  const handleSendAlert = async () => {
    if (!activeAlert) return;
    setDialogLoading(true);
    try {
      const updated = await crashcareService.sendHospitalAlert(activeAlert.id);
      setActiveAlert(updated);
      pushToast({
        title: 'Hospital Pre-Alert Sent',
        message: `Pre-alert ${updated.id.slice(0, 8)} is now ${updated.status}.`,
        tone: 'success',
      });
      await refreshGlobalState();
    } catch (err) {
      pushToast({
        title: 'Pre-Alert Blocked or Failed',
        message: err instanceof Error ? err.message : 'Check eligibility & X-Admin-Token.',
        tone: 'error',
      });
      await loadHospitalData();
    } finally {
      setDialogLoading(false);
    }
  };

  const handleDialogConfirm = async (reason: string) => {
    if (!selectedIncidentId || !dialog.mode) return;
    setDialogLoading(true);
    try {
      if (dialog.mode === 'select' && dialog.hospitalId) {
        const alert = await crashcareService.selectHospitalDestination(
          selectedIncidentId,
          dialog.hospitalId,
          reason
        );
        setActiveAlert(alert);
        pushToast({
          title: 'Destination Selected (Draft Pre-Alert)',
          message: `Pre-alert ${alert.id.slice(0, 8)} created as DRAFT / NOT_SENT. Review & send next.`,
          tone: 'success',
        });
      } else if (dialog.mode === 'change' && dialog.hospitalId) {
        const alert = await crashcareService.changeHospitalDestination(
          selectedIncidentId,
          dialog.hospitalId,
          reason
        );
        setActiveAlert(alert);
        pushToast({
          title: 'Destination Changed',
          message: `Rerouted to ${dialog.hospitalName}. Draft pre-alert prepared.`,
          tone: 'warning',
        });
      } else if (dialog.mode === 'respond' && activeAlert && dialog.responseStatus) {
        const alert = await crashcareService.respondHospitalAlert(activeAlert.id, {
          response_status: dialog.responseStatus,
          reason,
        });
        setActiveAlert(alert);
        pushToast({
          title: `Hospital Response: ${alert.status}`,
          message: 'Response recorded and audited.',
          tone: alert.status === 'REJECTED' ? 'warning' : 'success',
        });
      } else if (dialog.mode === 'arrival') {
        await crashcareService.confirmHospitalArrival(selectedIncidentId, reason);
        pushToast({
          title: 'Hospital Arrival Confirmed',
          message: `Handover complete for Incident #${selectedIncidentId}.`,
          tone: 'success',
        });
      } else if (dialog.mode === 'reject_rec' && dialog.hospitalId) {
        await crashcareService.rejectHospitalRecommendation(
          selectedIncidentId,
          dialog.hospitalId,
          reason
        );
        pushToast({
          title: 'Recommendation Rejected',
          message: 'Dispatcher rejection persisted in AuditLog.',
          tone: 'warning',
        });
      }
      setDialog({ mode: null });
      await refreshGlobalState();
    } catch (err) {
      pushToast({
        title: 'Hospital Coordination Error',
        message: err instanceof Error ? err.message : 'Check X-Admin-Token or eligibility.',
        tone: 'error',
      });
    } finally {
      setDialogLoading(false);
    }
  };

  const eligibleHospitals = useMemo(() => {
    if (!recommendation) return [];
    return [
      ...(recommendation.recommended_hospital ? [recommendation.recommended_hospital] : []),
      ...recommendation.alternative_hospitals,
    ];
  }, [recommendation]);

  const mapMarkers = useMemo<MapMarker[]>(() => {
    const items: MapMarker[] = [];
    if (selectedIncident) {
      items.push({
        id: `inc-${selectedIncident.id}`,
        label: `Incident #${selectedIncident.id}`,
        subtitle: selectedIncident.incident_type,
        kind: 'incident',
        latitude: selectedIncident.latitude,
        longitude: selectedIncident.longitude,
        isSimulation: selectedIncident.simulation_mode,
      });
    }
    const candMap = new Map<number, HospitalCandidateRead>();
    for (const c of [...eligibleHospitals, ...(recommendation?.excluded_hospitals || [])]) {
      candMap.set(c.hospital_id, c);
    }
    for (const h of hospitals) {
      const c = candMap.get(h.id);
      if (
        selectedIncident &&
        selectedIncident.latitude !== 0 &&
        selectedIncident.longitude !== 0 &&
        !c?.eligible &&
        (Math.abs(h.latitude - selectedIncident.latitude) > 0.75 ||
          Math.abs(h.longitude - selectedIncident.longitude) > 0.75)
      ) {
        continue;
      }
      const isSelected =
        recommendation?.selected_hospital_id === h.id ||
        recommendation?.recommended_hospital?.hospital_id === h.id ||
        selectedMapMarkerId === `HOSP-${h.id}`;
      items.push({
        id: `HOSP-${h.id}`,
        label: h.name,
        subtitle: c
          ? c.eligible
            ? `Eligible #${c.rank_order} · ${c.estimated_travel_time_min?.toFixed(1) ?? 'N/A'} min · ${c.freshness_state}`
            : `Excluded: ${c.exclusion_reasons[0] || 'Ineligible'}`
          : `${h.hospital_type} · ${h.readiness_status}`,
        kind: 'hospital',
        latitude: h.latitude,
        longitude: h.longitude,
        eligible: c ? c.eligible : false,
        selected: isSelected,
        isSimulation: h.is_simulation,
      });
    }
    for (const osm of osmDiscovery?.facilities || []) {
      if (!osm.linked_hospital_id) {
        items.push({
          id: `OSM-${osm.id}`,
          label: osm.name,
          subtitle: `${osm.source_id} · Clinical Readiness UNKNOWN`,
          kind: 'hospital',
          latitude: osm.latitude,
          longitude: osm.longitude,
          eligible: false,
          selected: selectedMapMarkerId === `OSM-${osm.id}`,
          isSimulation: false,
        });
      }
    }
    return items;
  }, [selectedIncident, hospitals, eligibleHospitals, recommendation, osmDiscovery, selectedMapMarkerId]);

  const mapRoutes = useMemo<MapRouteOverlay[]>(() => {
    const overlays: MapRouteOverlay[] = [];
    if (previewRoute && previewRoute.distance_km != null) {
      overlays.push({
        id: 'preview-osrm-route',
        label: 'Selected Route',
        fromLat: previewRoute.origin.latitude,
        fromLon: previewRoute.origin.longitude,
        toLat: previewRoute.destination.latitude,
        toLon: previewRoute.destination.longitude,
        distanceKm: previewRoute.distance_km,
        etaMin: previewRoute.estimated_travel_time_min,
        source: previewRoute.source,
        isLiveTraffic: previewRoute.is_live_traffic,
        geometry: previewRoute.geometry,
        tone: 'hospital',
      });
    } else if (selectedIncident && recommendation?.recommended_hospital) {
      const rec = recommendation.recommended_hospital;
      overlays.push({
        id: `hosp-route-${rec.hospital_id}`,
        label: rec.name,
        fromLat: selectedIncident.latitude,
        fromLon: selectedIncident.longitude,
        toLat: rec.latitude,
        toLon: rec.longitude,
        distanceKm: rec.route_distance_km,
        etaMin: rec.estimated_travel_time_min,
        source: rec.travel_time_source,
        isLiveTraffic: rec.is_live_traffic,
        geometry: rec.route_geometry,
        tone: 'hospital',
      });
    } else if (realGeo?.candidates) {
      const topRouted = realGeo.candidates.find((c) => c.osrm_route_geometry && c.osrm_distance_km !== null);
      if (topRouted && selectedIncident) {
        overlays.push({
          id: `realgeo-route-${topRouted.entity_key}`,
          label: topRouted.name,
          fromLat: selectedIncident.latitude,
          fromLon: selectedIncident.longitude,
          toLat: topRouted.latitude,
          toLon: topRouted.longitude,
          distanceKm: topRouted.osrm_distance_km,
          etaMin: topRouted.osrm_estimated_travel_time_min,
          source: topRouted.route_calculation_status,
          isLiveTraffic: false,
          geometry: topRouted.osrm_route_geometry,
          tone: 'hospital',
        });
      }
    }
    return overlays;
  }, [selectedIncident, recommendation, previewRoute, realGeo]);

  // Consistent counts derived from exact same matching result
  const mappedCount = realGeo?.osm_mapped_count ?? osmDiscovery?.count ?? 0;
  const verifiedCount = hospitals.filter((h) => h.readiness_status === 'VERIFIED_AVAILABLE').length;
  const eligibleCount = recommendation ? eligibleHospitals.length : realGeo?.eligible_verified_count ?? 0;
  const matchingStatusLabel =
    recommendation?.status?.replace(/_/g, ' ') || realGeo?.status?.replace(/_/g, ' ') || 'NOT EVALUATED';

  const recHosp = recommendation?.recommended_hospital || null;
  const isDraftValidForEligible = Boolean(
    activeAlert && (recHosp || eligibleHospitals.some((e) => e.hospital_id === activeAlert.hospital_id) || ['PENDING', 'ACKNOWLEDGED', 'ACCEPTED', 'CONDITIONALLY_ACCEPTED', 'ARRIVAL_CONFIRMED'].includes(activeAlert.status))
  );

  return (
    <div className="space-y-5">
      {/* Compact Header */}
      <SectionHeader
        title="Hospital Coordination"
        subtitle="Find the most suitable receiving facility for the selected incident."
        action={
          <div className="flex flex-wrap items-center gap-2">
            {incidents.length > 0 && (
              <select
                value={selectedIncidentId ?? ''}
                onChange={(e) => {
                  setPreviewRoute(null);
                  setSelectedIncidentId(Number(e.target.value));
                }}
                className="cc-input w-auto text-xs py-2"
              >
                {incidents.map((inc) => (
                  <option key={inc.id} value={inc.id}>
                    Incident #{inc.id} · {inc.incident_type}
                  </option>
                ))}
              </select>
            )}
            {selectedIncidentId && (
              <button
                type="button"
                onClick={() => void handleRunHospitalMatch()}
                disabled={matching}
                className="cc-btn-primary text-xs py-2"
              >
                <RefreshCw className={`h-3.5 w-3.5 ${matching ? 'animate-spin' : ''}`} />
                {matching ? 'Matching...' : 'Run Matching'}
              </button>
            )}
            <button
              type="button"
              onClick={() => {
                void (async () => {
                  setReverifying(true);
                  try {
                    const updated = await crashcareService.reverifySimulationHospitals();
                    pushToast({
                      title: 'Simulation Readiness Re-verified',
                      message: `Refreshed verification timestamps for ${updated.length} hospital(s).`,
                      tone: 'success',
                    });
                    if (selectedIncidentId) {
                      await crashcareService.recommendHospitals(selectedIncidentId);
                    }
                    await refreshGlobalState();
                  } catch (err) {
                    pushToast({
                      title: 'Re-verification Failed',
                      message: err instanceof Error ? err.message : 'Unable to refresh hospital readiness',
                      tone: 'error',
                    });
                  } finally {
                    setReverifying(false);
                  }
                })();
              }}
              disabled={reverifying}
              className="cc-btn-teal text-xs py-2"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${reverifying ? 'animate-spin' : ''}`} />
              {reverifying ? 'Re-verifying...' : 'Re-verify Readiness'}
            </button>
          </div>
        }
      />

      {selectedIncidentId && (
        <IncidentWorkflowStepper
          incidentId={selectedIncidentId}
          data={{
            incidentStatus: selectedIncident?.status,
            evidenceTotalCount: incEvents.length,
            evidenceVerifiedCount: incEvents.filter((e) => e.processing_status === 'VERIFIED').length,
            clinicalReviewStatus: intel?.clinical_review_status,
            ambulanceStatus: ambRec?.status,
            hospitalStatus: recommendation?.status,
            preAlertStatus: activeAlert?.status || recommendation?.hospital_response_status,
          }}
          onNavigate={setActiveSection}
        />
      )}

      {error && <ErrorState message={error} onRetry={() => void loadHospitalData()} />}

      {/* Visible Readiness Freshness Indicator */}
      {(() => {
        const refTs = recHosp?.last_update_timestamp || hospitals.find((h) => h.is_simulation)?.availability?.last_updated_at || hospitals.find((h) => h.is_simulation)?.last_verified_at;
        const ttlMin = Math.round((recommendation?.availability_ttl_seconds ?? 1800) / 60);
        const ageMin = refTs ? Math.max(0, Math.round((Date.now() - new Date(refTs).getTime()) / 60000)) : null;
        const staleDetected = recHosp?.freshness_state === 'STALE_INFORMATION' || (ageMin !== null && ageMin > ttlMin);
        return (
          <div className={`rounded-xl border px-4 py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs ${staleDetected ? 'border-red-300 bg-red-50/70 text-red-900' : 'border-[#B0D4E3] bg-[#E6F3F8]/60 text-deep-navy'}`}>
            <div className="flex items-center gap-2 flex-wrap">
              <StatusBadge label={staleDetected ? 'STALE_INFORMATION' : 'READINESS_FRESH'} tone={staleDetected ? 'red' : 'teal'} />
              <span className="font-medium">
                {ageMin !== null
                  ? staleDetected
                    ? `Readiness verified ${ageMin} min ago — exceeded ${ttlMin} min TTL. Re-verify before dispatch.`
                    : `Readiness verified ${ageMin === 0 ? '<1' : ageMin} min ago, valid for ${ttlMin} min.`
                  : `Readiness verification status pending (validity window: ${ttlMin} min).`}
              </span>
            </div>
            {staleDetected && (
              <span className="text-[11px] font-semibold">Click Re-verify Readiness above to restore verified TTL</span>
            )}
          </div>
        );
      })()}

      {/* Compact 4-Metric Summary Strip */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <div className="cc-card p-3.5">
          <p className="text-[10px] font-bold uppercase tracking-wider text-charcoal/65">Mapped Facilities</p>
          <p className="text-xl font-bold text-deep-navy mt-0.5 tabular-nums">{mappedCount}</p>
        </div>
        <div className="cc-card p-3.5">
          <p className="text-[10px] font-bold uppercase tracking-wider text-charcoal/65">Verified Facilities</p>
          <p className="text-xl font-bold text-deep-navy mt-0.5 tabular-nums">{verifiedCount}</p>
        </div>
        <div className="cc-card p-3.5">
          <p className="text-[10px] font-bold uppercase tracking-wider text-charcoal/65">Eligible Matches</p>
          <p className={`text-xl font-bold mt-0.5 tabular-nums ${eligibleCount > 0 ? 'text-[#168C83]' : 'text-red-700'}`}>
            {eligibleCount}
          </p>
        </div>
        <div className="cc-card p-3.5">
          <p className="text-[10px] font-bold uppercase tracking-wider text-charcoal/65">Matching Status</p>
          <p className="text-xs font-bold text-deep-navy mt-1.5 leading-snug">{matchingStatusLabel}</p>
        </div>
      </div>

      {recommendation && (recommendation.required_specialties.length > 0 || recommendation.required_facilities.length > 0) && (
        <div className="rounded-xl border border-[#E2ECF2] bg-white px-4 py-2.5 flex flex-wrap items-center gap-2 text-xs">
          <span className="font-bold text-deep-navy text-[11px] uppercase tracking-wider">Required Capabilities:</span>
          {recommendation.required_specialties.map((s) => (
            <StatusBadge key={s} label={s.replace(/_/g, ' ')} tone="navy" />
          ))}
          {recommendation.required_facilities.map((f) => (
            <StatusBadge key={f} label={f.replace(/_/g, ' ')} tone="blue" />
          ))}
        </div>
      )}

      {/* Prominent Recommendation / Escalation Hero */}
      {recommendation && (
        recHosp ? (
          <Card className="border-l-4 border-l-teal-600 bg-ops-teal-soft/35 space-y-3">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <div className="flex items-center gap-2 flex-wrap">
                  <span className="text-xs font-bold uppercase tracking-wide text-teal-800">
                    Recommended Receiving Facility
                  </span>
                  <StatusBadge label={recHosp.freshness_state} />
                  {recHosp.is_simulation && <StatusBadge label="SIMULATION" />}
                  {activeAlert && (
                    <StatusBadge
                      label={activeAlert.status === 'NOT_SENT' ? 'DRAFT · NOT_SENT' : activeAlert.status}
                    />
                  )}
                </div>
                <h2 className="text-lg font-bold text-deep-navy mt-1">{recHosp.name}</h2>
                <p className="text-xs text-charcoal/85 mt-1">{recHosp.explanation}</p>
              </div>

              <div className="flex flex-wrap gap-2 shrink-0">
                {!activeAlert || activeAlert.status === 'REJECTED' ? (
                  <>
                    <button
                      type="button"
                      onClick={() =>
                        setDialog({
                          mode: activeAlert ? 'change' : 'select',
                          hospitalId: recHosp.hospital_id,
                          hospitalName: recHosp.name,
                        })
                      }
                      className="cc-btn-teal text-xs py-2"
                    >
                      {activeAlert ? 'Reroute & Approve' : 'Approve Destination'}
                    </button>
                    <button
                      type="button"
                      onClick={() =>
                        setDialog({
                          mode: 'reject_rec',
                          hospitalId: recHosp.hospital_id,
                          hospitalName: recHosp.name,
                        })
                      }
                      className="cc-btn-secondary border-red-200 text-red-700 hover:bg-red-50 text-xs py-2"
                    >
                      Reject
                    </button>
                  </>
                ) : activeAlert.status === 'NOT_SENT' && isDraftValidForEligible ? (
                  <button
                    type="button"
                    onClick={() => void handleSendAlert()}
                    disabled={dialogLoading}
                    className="cc-btn-primary text-xs py-2"
                  >
                    <Send className="h-3.5 w-3.5" /> Send Pre-Alert Draft
                  </button>
                ) : ['PENDING', 'ACKNOWLEDGED'].includes(activeAlert.status) ? (
                  <>
                    {activeAlert.status === 'PENDING' && (
                      <button
                        type="button"
                        onClick={() => setDialog({ mode: 'respond', responseStatus: 'ACKNOWLEDGED' })}
                        className="cc-btn-secondary text-xs py-2"
                      >
                        Acknowledge
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => setDialog({ mode: 'respond', responseStatus: 'ACCEPTED' })}
                      className="cc-btn-teal text-xs py-2"
                    >
                      <CheckCircle2 className="h-3.5 w-3.5" /> Hospital Accept
                    </button>
                    <button
                      type="button"
                      onClick={() => setDialog({ mode: 'respond', responseStatus: 'REJECTED' })}
                      className="cc-btn-secondary border-red-200 text-red-700 hover:bg-red-50 text-xs py-2"
                    >
                      <XCircle className="h-3.5 w-3.5" /> Reject
                    </button>
                  </>
                ) : ['ACCEPTED', 'CONDITIONALLY_ACCEPTED'].includes(activeAlert.status) ? (
                  <button
                    type="button"
                    onClick={() => setDialog({ mode: 'arrival' })}
                    className="cc-btn-teal text-xs py-2"
                  >
                    Confirm Arrival
                  </button>
                ) : null}
              </div>
            </div>

            <div className="pt-3 border-t border-[#DCEAF1] grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
              <div>
                <span className="text-[10px] font-bold uppercase text-charcoal/65 block">Road Distance</span>
                <span className="font-bold text-deep-navy">
                  {recHosp.route_distance_km?.toFixed(2) ?? 'N/A'} km
                </span>
              </div>
              <div>
                <span className="text-[10px] font-bold uppercase text-charcoal/65 block">OSRM Estimated Time</span>
                <span className="font-bold text-deep-navy">
                  {recHosp.estimated_travel_time_min?.toFixed(1) ?? 'N/A'} min (no live traffic)
                </span>
              </div>
              <div>
                <span className="text-[10px] font-bold uppercase text-charcoal/65 block">Verified Specialties</span>
                <span className="font-semibold text-teal-800">
                  {Object.entries(recHosp.specialty_verification)
                    .filter(([, v]) => String(v).toUpperCase() === 'VERIFIED_AVAILABLE')
                    .map(([k]) => k)
                    .join(', ') || 'See details'}
                </span>
              </div>
              <div>
                <span className="text-[10px] font-bold uppercase text-charcoal/65 block">Confidence</span>
                <span className="font-semibold text-deep-navy">
                  {formatPercent(recHosp.availability_confidence)}
                </span>
              </div>
            </div>

            {/* Verified Capability Matrix (CT / Neurosurgery / ICU / Freshness) */}
            <div className="pt-3 border-t border-ops-border overflow-x-auto">
              <p className="text-[10px] font-bold uppercase tracking-wider text-ops-muted mb-2">
                Hospital Verification Matrix (Explicitly Verified — Never Inferred from OSM)
              </p>
              <div className="flex flex-wrap gap-1.5">
                {Object.entries({
                  ...recHosp.specialty_verification,
                  ...recHosp.facility_verification,
                }).map(([key, st]) => {
                  const statusStr = String(st).toUpperCase();
                  const tone = statusStr === 'VERIFIED_AVAILABLE' ? 'teal' : statusStr.includes('STALE') || statusStr.includes('UNAVAILABLE') ? 'red' : 'amber';
                  return (
                    <StatusBadge
                      key={key}
                      label={`${key.replace(/_/g, ' ').toUpperCase()}: ${statusStr.replace('VERIFIED_', '')}`}
                      tone={tone}
                    />
                  );
                })}
              </div>
            </div>
          </Card>
        ) : (
          <div className="rounded-2xl border border-red-200 bg-white p-5 shadow-card space-y-3">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="flex items-start gap-3">
                <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-red-50 border border-red-200 text-red-600">
                  <ShieldAlert className="h-5 w-5" />
                </div>
                <div>
                  <h2 className="text-base font-bold text-red-900">
                    NO SUITABLE VERIFIED HOSPITAL AVAILABLE
                  </h2>
                  <p className="text-xs text-charcoal/85 mt-0.5">
                    {recommendation.explanation_summary} Pre-alert transmission is blocked until a hospital holds fresh verified clinical readiness.
                  </p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setActiveSection('handover')}
                className="cc-btn-secondary text-xs py-1.5"
              >
                Open Handover <ArrowRight className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>
        )
      )}

      {/* Synchronized Map + Facility Comparison */}
      {loading && hospitals.length === 0 ? (
        <LoadingState message="Loading spatial hospitals & capability registry..." />
      ) : (
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-5 items-start">
          {/* Map Column */}
          <div className="xl:col-span-6 space-y-3">
            <TacticalCoordinateMap
              markers={mapMarkers}
              routes={mapRoutes}
              height={390}
              selectedMarkerId={selectedMapMarkerId}
              onSelectMarker={(m) => setSelectedMapMarkerId(m.id)}
              title="Receiving Hospitals & Route Geometry"
              subtitle="Click clusters to expand OSM facilities. Labels appear on hover or selection."
            />

            {/* Compact OSM Controls Bar */}
            <Card className="p-3.5 flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-1.5 text-xs">
                <Globe className="h-3.5 w-3.5 text-teal-700" />
                {regions.length > 0 && (
                  <select
                    value={activeRegionCode}
                    onChange={(e) => setActiveRegionCode(e.target.value)}
                    className="cc-input w-auto text-xs py-1"
                  >
                    {regions.map((r) => (
                      <option key={r.region_code} value={r.region_code}>
                        {r.name}
                      </option>
                    ))}
                  </select>
                )}
                <select
                  value={searchDeltaDeg}
                  onChange={(e) => setSearchDeltaDeg(Number(e.target.value))}
                  className="cc-input w-auto text-xs py-1"
                >
                  <option value={0.03}>~3.3 km</option>
                  <option value={0.05}>~5.5 km</option>
                  <option value={0.1}>~11 km</option>
                </select>
                <select
                  value={resultLimit}
                  onChange={(e) => setResultLimit(Number(e.target.value))}
                  className="cc-input w-auto text-xs py-1"
                >
                  <option value={10}>Top 10</option>
                  <option value={25}>Top 25</option>
                  <option value={50}>Top 50</option>
                </select>
              </div>
              <button
                type="button"
                onClick={() => void handleDiscoverOSM(true)}
                disabled={osmLoading}
                className="cc-btn-secondary text-xs py-1.5"
              >
                <RefreshCw className={`h-3.5 w-3.5 ${osmLoading ? 'animate-spin' : ''}`} />
                {osmLoading ? 'Syncing...' : 'Refresh OSM'}
              </button>
            </Card>

            {osmDiscovery?.warning && (
              <div className="rounded-xl border border-amber-200 bg-amber-50 px-3.5 py-2 text-xs text-amber-900 flex items-center gap-2">
                <AlertTriangle className="h-4 w-4 shrink-0" />
                <span>{osmDiscovery.warning}</span>
              </div>
            )}
          </div>

          {/* Synchronized Comparison Cards Column */}
          <div className="xl:col-span-6 space-y-3">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-bold text-deep-navy flex items-center gap-2">
                <Building2 className="h-4 w-4 text-teal-700" />
                Facility Comparison ({realGeo?.candidates.length ?? eligibleHospitals.length})
              </h3>
              <span className="text-[11px] text-charcoal/65">
                Never infers readiness from OSM names
              </span>
            </div>

            {realGeo && realGeo.candidates.length > 0 ? (
              <div className="space-y-2.5 max-h-[540px] overflow-y-auto pr-1">
                {realGeo.candidates.slice(0, resultLimit).map((c) => {
                  const isMapSel = selectedMapMarkerId === c.entity_key;
                  return (
                    <div
                      key={c.entity_key}
                      onClick={() => setSelectedMapMarkerId(c.entity_key)}
                      className={`rounded-2xl border p-3.5 cursor-pointer transition-all ${
                        isMapSel
                          ? 'border-deep-navy bg-light-powder/45 shadow-soft'
                          : c.eligible
                            ? 'border-teal-200 bg-ops-teal-soft/35 hover:border-teal-400'
                            : 'border-[#DCEAF1] bg-white hover:bg-[#FAFDFE]'
                      }`}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <p className="text-sm font-bold text-deep-navy truncate">{c.name}</p>
                          <p className="text-[11px] font-mono text-charcoal/65">
                            {c.osm_source_id || c.data_source} {c.is_simulation ? '· SIMULATION' : ''}
                          </p>
                        </div>
                        <div className="flex items-center gap-1.5 shrink-0">
                          <StatusBadge label={c.eligible ? 'ELIGIBLE' : 'EXCLUDED'} tone={c.eligible ? 'teal' : 'red'} />
                          <StatusBadge label={c.readiness_status} />
                        </div>
                      </div>

                      <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-xs">
                        <span className="font-semibold text-deep-navy">
                          {c.osrm_distance_km != null
                            ? `${c.osrm_distance_km.toFixed(2)} km · ${c.osrm_estimated_travel_time_min?.toFixed(1)} min`
                            : c.route_calculation_status}
                        </span>
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            void handlePreviewOSRMRoute(c.latitude, c.longitude, c.name, c.entity_key);
                          }}
                          className="text-[11px] font-semibold text-teal-700 hover:underline inline-flex items-center gap-1"
                        >
                          <Navigation className="h-3 w-3" /> Show OSRM Route
                        </button>
                      </div>

                      <p className={`text-[11px] mt-1.5 ${c.eligible ? 'text-teal-800' : 'text-red-800'}`}>
                        {c.eligible ? c.ranking_reason : c.exclusion_reasons[0] || 'Clinical capability unknown.'}
                      </p>

                      <ExpandableDetail title="Specialties, unknown capabilities & actions" className="mt-2">
                        <div className="text-[11px] space-y-1.5 pt-1">
                          <p className="text-teal-800">
                            <strong>Verified:</strong> {c.verified_specialties.join(', ') || 'None'}
                          </p>
                          <p className="text-amber-800">
                            <strong>Unknown:</strong> {c.unknown_specialties.join(', ') || 'None'}
                          </p>
                          {c.exclusion_reasons.length > 1 && (
                            <ul className="text-charcoal/75 list-disc pl-4">
                              {c.exclusion_reasons.slice(1).map((r, i) => (
                                <li key={i}>{r}</li>
                              ))}
                            </ul>
                          )}
                          <div className="flex flex-wrap gap-2 pt-1">
                            {c.eligible && c.hospital_id && (
                              <button
                                type="button"
                                onClick={(e) => {
                                  e.stopPropagation();
                                  setDialog({
                                    mode: activeAlert ? 'change' : 'select',
                                    hospitalId: c.hospital_id!,
                                    hospitalName: c.name,
                                  });
                                }}
                                className="cc-btn-teal text-[11px] py-1 px-2.5"
                              >
                                Approve Destination
                              </button>
                            )}
                            {c.mapped_facility_id && !c.hospital_id && (
                              <button
                                type="button"
                                onClick={(e) => {
                                  e.stopPropagation();
                                  void handleImportOSMFacility(c.mapped_facility_id!, c.name);
                                }}
                                className="cc-btn-secondary text-[11px] py-1 px-2.5"
                              >
                                <PlusCircle className="h-3 w-3" /> Import (UNVERIFIED)
                              </button>
                            )}
                          </div>
                        </div>
                      </ExpandableDetail>
                    </div>
                  );
                })}
              </div>
            ) : (
              <EmptyState
                title="No Facilities Loaded"
                description="Select an incident or click Refresh OSM to discover nearby OpenStreetMap hospitals."
              />
            )}
          </div>
        </div>
      )}

      <SafetyNoticeBanner
        title="Capability Verification Rule"
        tone="blue"
        message="Unknown and Stale facilities are strictly excluded from mandatory trauma routing. Clinical readiness timestamps expire automatically after configured freshness limits."
      />

      <ConfirmDialog
        open={dialog.mode !== null}
        title={
          dialog.mode === 'select'
            ? `Approve Destination: ${dialog.hospitalName}`
            : dialog.mode === 'change'
              ? `Reroute Destination: ${dialog.hospitalName}`
              : dialog.mode === 'arrival'
                ? `Confirm Arrival for Incident #${selectedIncidentId}`
                : dialog.mode === 'reject_rec'
                  ? `Reject Recommendation: ${dialog.hospitalName}`
                  : `Hospital Response: ${dialog.responseStatus}`
        }
        description="Privileged destination and pre-alert actions require X-Admin-Token and write immutable entries to HospitalAuditHistory."
        confirmLabel={dialog.mode === 'reject_rec' ? 'Record Rejection' : 'Submit Decision'}
        tone={dialog.responseStatus === 'REJECTED' || dialog.mode === 'reject_rec' ? 'red' : 'navy'}
        requireReason
        defaultReason={
          dialog.mode === 'select'
            ? 'Dispatcher approved verified receiving facility.'
            : dialog.mode === 'reject_rec'
              ? 'Dispatcher rejected proposed destination.'
              : ''
        }
        loading={dialogLoading}
        onCancel={() => setDialog({ mode: null })}
        onConfirm={(reason) => void handleDialogConfirm(reason)}
      />
    </div>
  );
}
