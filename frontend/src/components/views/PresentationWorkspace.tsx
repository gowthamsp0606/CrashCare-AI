'use client';

import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  Ambulance,
  ArrowLeft,
  ArrowRight,
  Building2,
  ClipboardCheck,
  Download,
  FlaskConical,
  HeartPulse,
  Layers,
  MapPin,
  Minimize2,
  Pause,
  Play,
  Printer,
  RefreshCw,
} from 'lucide-react';
import { useCommandCentre } from '@/context/CommandCentreContext';
import { crashcareService } from '@/services/crashcareService';
import type {
  AmbulanceRead,
  DispatchRecommendationResponse,
  EmergencyHandoverResponse,
  EvidencePublicRead,
  HospitalRecommendationResponse,
  IncidentIntelligenceResponse,
  RealGeographyResponse,
} from '@/types/crashcare';
import { formatCoords, formatPercent, formatUtcTimestamp } from '@/utils/formatters';
import { Card } from '@/components/ui/Card';
import { IncidentWorkflowStepper } from '@/components/ui/IncidentWorkflowStepper';
import { EmptyState, LoadingState } from '@/components/ui/StateBanner';
import { StatusBadge } from '@/components/ui/StatusBadge';
import {
  TacticalCoordinateMap,
  type MapMarker,
  type MapRouteOverlay,
} from '@/components/ui/TacticalCoordinateMap';

export function PresentationWorkspace() {
  const {
    incidents,
    selectedIncidentId,
    setSelectedIncidentId,
    setActiveSection,
    openIncidentWorkspace,
    setPresentationMode,
    refreshNonce,
  } = useCommandCentre();

  const [intel, setIntel] = useState<IncidentIntelligenceResponse | null>(null);
  const [ambRec, setAmbRec] = useState<DispatchRecommendationResponse | null>(null);
  const [hospRec, setHospRec] = useState<HospitalRecommendationResponse | null>(null);
  const [realGeo, setRealGeo] = useState<RealGeographyResponse | null>(null);
  const [handover, setHandover] = useState<EmergencyHandoverResponse | null>(null);
  const [hospHandover, setHospHandover] = useState<Record<string, unknown> | null>(null);
  const [fleet, setFleet] = useState<AmbulanceRead[]>([]);
  const [events, setEvents] = useState<EvidencePublicRead[]>([]);
  const [loading, setLoading] = useState(true);
  const [storyStep, setStoryStep] = useState<number>(0);
  const [storyPlaying, setStoryPlaying] = useState<boolean>(false);

  const STORY_CHAPTERS = useMemo(
    () => [
      {
        title: '1. Multi-Source Detection & Fusion',
        caption: 'IoT collision telemetry + witness observations correlated cleanly without premature merge; epistemic chips preserve raw truth.',
      },
      {
        title: '2. Non-Diagnostic Injury Intelligence',
        caption: 'Flags possible head trauma for urgent clinician review while separating AI-inferred hypotheses from confirmed vitals (UNKNOWN stays UNKNOWN).',
      },
      {
        title: '3. Capability-First Ambulance Dispatch',
        caption: 'Selects ALS unit TN-30-SIM-ALS over a closer BLS unit because airway & monitor equipment outrank raw proximity.',
      },
      {
        title: '4. Verified Hospital Readiness & OSRM',
        caption: 'Matches a hospital only after checking verified CT/Neurosurgery/ICU capability and fresh readiness TTL, never inferring from OSM names.',
      },
      {
        title: '5. SBAR Emergency Handover Packet',
        caption: 'Dispatcher-approved destination alert + structured SBAR summary generated with full human audit provenance.',
      },
    ],
    []
  );

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement || e.target instanceof HTMLSelectElement) return;
      if (e.key === 'ArrowRight') {
        e.preventDefault();
        setStoryStep((s) => Math.min(4, s + 1));
      } else if (e.key === 'ArrowLeft') {
        e.preventDefault();
        setStoryStep((s) => Math.max(0, s - 1));
      } else if (e.key === 'Escape') {
        setPresentationMode(false);
      } else if (['1', '2', '3', '4', '5'].includes(e.key)) {
        setStoryStep(Number(e.key) - 1);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [setPresentationMode]);

  useEffect(() => {
    if (!storyPlaying) return;
    const t = setInterval(() => {
      setStoryStep((s) => (s >= 4 ? 0 : s + 1));
    }, 6500);
    return () => clearInterval(t);
  }, [storyPlaying]);

  const selectedIncident = incidents.find((i) => i.id === selectedIncidentId) || incidents[0] || null;

  const loadPresentation = useCallback(async () => {
    setLoading(true);
    try {
      const [ambs, evs] = await Promise.all([
        crashcareService.listAmbulances().catch(() => []),
        crashcareService.listEvents({ limit: 150 }).catch(() => ({ items: [] })),
      ]);
      setFleet(ambs);
      setEvents(evs.items);
      if (selectedIncident) {
        const [iData, dData, hData, gData, hoData, hhData] = await Promise.all([
          crashcareService.getIncidentIntelligence(selectedIncident.id).catch(() => null),
          crashcareService.getDispatchRecommendation(selectedIncident.id).catch(() => null),
          crashcareService.getHospitalRecommendation(selectedIncident.id).catch(() => null),
          crashcareService
            .getIncidentRealGeography(selectedIncident.id, { limit: 25, include_osrm_routes: true })
            .catch(() => null),
          crashcareService.getIncidentHandover(selectedIncident.id).catch(() => null),
          crashcareService.getHospitalHandover(selectedIncident.id).catch(() => null),
        ]);
        setIntel(iData);
        setAmbRec(dData);
        setHospRec(hData);
        setRealGeo(gData);
        setHandover(hoData);
        setHospHandover(hhData);
      }
    } finally {
      setLoading(false);
    }
  }, [selectedIncident]);

  useEffect(() => {
    void loadPresentation();
  }, [loadPresentation, refreshNonce]);

  const mapMarkers = useMemo<MapMarker[]>(() => {
    if (!selectedIncident) return [];
    const items: MapMarker[] = [
      {
        id: `inc-${selectedIncident.id}`,
        label: `Incident #${selectedIncident.id} · ${selectedIncident.priority}`,
        subtitle: selectedIncident.incident_type,
        kind: 'incident',
        latitude: selectedIncident.latitude,
        longitude: selectedIncident.longitude,
        selected: true,
        isSimulation: selectedIncident.simulation_mode,
      },
    ];
    for (const amb of fleet) {
      if (
        Math.abs(amb.latitude - selectedIncident.latitude) > 0.75 ||
        Math.abs(amb.longitude - selectedIncident.longitude) > 0.75
      ) {
        continue;
      }
      const isRec = ambRec?.recommended_ambulance?.ambulance_id === amb.id;
      items.push({
        id: `amb-${amb.id}`,
        label: `${amb.vehicle_registration} (${amb.category})`,
        subtitle: `${amb.availability} · ${amb.is_simulation ? 'SIMULATION' : 'REGISTRY'}`,
        kind: 'ambulance',
        latitude: amb.latitude,
        longitude: amb.longitude,
        eligible: isRec || amb.availability === 'AVAILABLE',
        selected: isRec,
        isSimulation: amb.is_simulation,
      });
    }
    for (const c of realGeo?.candidates || []) {
      const isSel =
        c.hospital_id != null &&
        (hospRec?.recommended_hospital?.hospital_id === c.hospital_id ||
          hospRec?.selected_hospital_id === c.hospital_id);
      items.push({
        id: c.entity_key,
        label: c.name,
        subtitle: `${c.osm_source_id || c.data_source} · ${c.readiness_status}`,
        kind: 'hospital',
        latitude: c.latitude,
        longitude: c.longitude,
        eligible: c.eligible,
        selected: isSel,
        isSimulation: c.is_simulation,
      });
    }
    return items;
  }, [selectedIncident, fleet, ambRec, hospRec, realGeo]);

  const mapRoutes = useMemo<MapRouteOverlay[]>(() => {
    if (!selectedIncident) return [];
    const out: MapRouteOverlay[] = [];
    if (ambRec?.recommended_ambulance) {
      const a = ambRec.recommended_ambulance;
      out.push({
        id: `pres-amb-${a.ambulance_id}`,
        label: a.vehicle_registration,
        fromLat: a.latitude,
        fromLon: a.longitude,
        toLat: selectedIncident.latitude,
        toLon: selectedIncident.longitude,
        distanceKm: a.route_distance_km,
        etaMin: a.estimated_travel_time_min,
        source: a.travel_time_source,
        isLiveTraffic: a.is_live_traffic,
        geometry: a.route_geometry,
        tone: 'ambulance',
      });
    }
    const recH = hospRec?.recommended_hospital;
    if (recH) {
      out.push({
        id: `pres-hosp-${recH.hospital_id}`,
        label: recH.name,
        fromLat: selectedIncident.latitude,
        fromLon: selectedIncident.longitude,
        toLat: recH.latitude,
        toLon: recH.longitude,
        distanceKm: recH.route_distance_km,
        etaMin: recH.estimated_travel_time_min,
        source: recH.travel_time_source,
        isLiveTraffic: recH.is_live_traffic,
        geometry: recH.route_geometry,
        tone: 'hospital',
      });
    } else if (realGeo?.candidates?.length) {
      const firstRouted = realGeo.candidates.find((c) => c.osrm_route_geometry);
      if (firstRouted) {
        out.push({
          id: `pres-osm-${firstRouted.entity_key}`,
          label: `${firstRouted.name} (OSRM)`,
          fromLat: selectedIncident.latitude,
          fromLon: selectedIncident.longitude,
          toLat: firstRouted.latitude,
          toLon: firstRouted.longitude,
          distanceKm: firstRouted.osrm_distance_km,
          etaMin: firstRouted.osrm_estimated_travel_time_min,
          source: firstRouted.route_calculation_status,
          isLiveTraffic: false,
          geometry: firstRouted.osrm_route_geometry,
          tone: 'hospital',
        });
      }
    }
    return out;
  }, [selectedIncident, ambRec, hospRec, realGeo]);

  const incEvents = events.filter((e) => e.linked_incident_id === selectedIncident?.id);

  const handleExportHandover = () => {
    if (!handover) return;
    const blob = new Blob(
      [JSON.stringify({ incident_handover: handover, hospital_coordination: hospHandover }, null, 2)],
      { type: 'application/json' }
    );
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `crashcare-presentation-handover-${handover.incident_id}.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  if (loading && (!selectedIncident || intel?.incident_id !== selectedIncident.id)) {
    return <LoadingState message="Preparing CrashCare AI Presentation Mode..." />;
  }

  if (!selectedIncident) {
    return (
      <EmptyState
        title="No Active Incidents to Present"
        description="Launch a scenario in Simulation Lab or ingest live events to populate Presentation Mode."
      />
    );
  }

  const hc = (hospHandover?.hospital_coordination || {}) as Record<string, unknown>;
  const ac = (hospHandover?.ambulance_coordination || {}) as Record<string, unknown>;

  return (
    <div className="space-y-6">
      {/* Interactive Keyboard Story Mode Navigator */}
      <Card className="p-4 border-l-4 border-l-[#168C83] space-y-3 no-print">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <p className="text-[11px] font-bold uppercase tracking-wider text-[#168C83]">
              3-Minute Judge Story Walkthrough · Step {storyStep + 1} of 5
            </p>
            <h2 className="text-base font-bold text-ops-text mt-0.5">{STORY_CHAPTERS[storyStep].title}</h2>
            <p className="text-xs text-ops-muted mt-0.5">{STORY_CHAPTERS[storyStep].caption}</p>
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            <button
              type="button"
              onClick={() => setStoryStep((s) => Math.max(0, s - 1))}
              disabled={storyStep === 0}
              className="cc-btn-secondary py-1.5 px-2.5 text-xs"
              aria-label="Previous story step"
            >
              <ArrowLeft className="h-3.5 w-3.5" /> Prev
            </button>
            <button
              type="button"
              onClick={() => setStoryPlaying((p) => !p)}
              className="cc-btn-teal py-1.5 px-3 text-xs"
            >
              {storyPlaying ? <Pause className="h-3.5 w-3.5" /> : <Play className="h-3.5 w-3.5" />}
              {storyPlaying ? 'Pause' : 'Auto-Play'}
            </button>
            <button
              type="button"
              onClick={() => setStoryStep((s) => Math.min(4, s + 1))}
              disabled={storyStep === 4}
              className="cc-btn-secondary py-1.5 px-2.5 text-xs"
              aria-label="Next story step"
            >
              Next <ArrowRight className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
        <div className="grid grid-cols-5 gap-1.5">
          {STORY_CHAPTERS.map((ch, idx) => (
            <button
              key={ch.title}
              type="button"
              onClick={() => setStoryStep(idx)}
              className={`rounded-lg border px-2 py-1.5 text-left text-[11px] font-semibold transition-colors ${
                storyStep === idx
                  ? 'border-[#168C83] bg-ops-elevated text-ops-text'
                  : 'border-ops-border bg-ops-surface text-ops-muted hover:text-ops-text'
              }`}
            >
              <span className="truncate block">{ch.title}</span>
            </button>
          ))}
        </div>
        <p className="text-[10px] text-ops-muted">
          Keyboard shortcuts: <kbd className="rounded border border-ops-border px-1">←</kbd>{' '}
          <kbd className="rounded border border-ops-border px-1">→</kbd> step ·{' '}
          <kbd className="rounded border border-ops-border px-1">1</kbd>-<kbd className="rounded border border-ops-border px-1">5</kbd> jump ·{' '}
          <kbd className="rounded border border-ops-border px-1">Esc</kbd> return to Ops View
        </p>
      </Card>

      {/* Executive Presentation Hero */}
      <Card className="border-powder-blue bg-white p-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="space-y-2">
            <div className="flex items-center gap-2 flex-wrap">
              <span className="text-xs font-bold uppercase tracking-wider text-[#116962] bg-ops-teal-soft border border-[#9CE0D9] px-3 py-0.5 rounded-full">
                Live Operations Briefing
              </span>
              <span
                className={`inline-flex items-center gap-1.5 text-xs font-bold px-3 py-0.5 rounded-full border ${
                  selectedIncident.simulation_mode
                    ? 'bg-amber-50 border-amber-200 text-amber-800'
                    : 'bg-ops-teal-soft border-[#9CE0D9] text-[#116962]'
                }`}
              >
                <FlaskConical className="h-3.5 w-3.5" />
                {selectedIncident.simulation_mode ? 'SIMULATION PROVENANCE' : 'OPERATIONAL PROVENANCE'}
              </span>
              <StatusBadge label={selectedIncident.priority} />
              <StatusBadge label={selectedIncident.status} />
            </div>
            <h1 className="text-2xl sm:text-3xl font-bold tracking-tight text-deep-navy">
              Incident #{selectedIncident.id} — {selectedIncident.incident_type.replace(/_/g, ' ')}
            </h1>
            <p className="text-base text-charcoal/80 flex items-center gap-2">
              <MapPin className="h-4 w-4 text-[#168C83]" aria-hidden="true" />
              <span className="font-mono font-medium">
                {formatCoords(selectedIncident.latitude, selectedIncident.longitude)}
              </span>
              {realGeo?.location_context?.address && (
                <span className="text-charcoal/70 hidden sm:inline">
                  · {realGeo.location_context.address}
                </span>
              )}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2.5 no-print">
            <select
              aria-label="Select incident for presentation"
              value={selectedIncident.id}
              onChange={(e) => setSelectedIncidentId(Number(e.target.value))}
              className="cc-input w-auto text-sm py-2"
            >
              {incidents.map((inc) => (
                <option key={inc.id} value={inc.id}>
                  Incident #{inc.id} · {inc.priority}
                </option>
              ))}
            </select>
            <button type="button" onClick={() => void loadPresentation()} className="cc-btn-secondary text-sm py-2">
              <RefreshCw className="h-4 w-4" /> Refresh
            </button>
            <button
              type="button"
              onClick={() => setPresentationMode(false)}
              className="cc-btn-primary text-sm py-2"
            >
              <Minimize2 className="h-4 w-4" /> Exit Presentation
            </button>
          </div>
        </div>
      </Card>

      {/* Large Response Workflow Stepper */}
      <IncidentWorkflowStepper
        large
        incidentId={selectedIncident.id}
        data={{
          incidentStatus: selectedIncident.status,
          evidenceTotalCount: incEvents.length,
          evidenceVerifiedCount: incEvents.filter((e) => e.processing_status === 'VERIFIED').length,
          clinicalReviewStatus: intel?.clinical_review_status,
          ambulanceStatus: ambRec?.status,
          hospitalStatus: hospRec?.status,
          preAlertStatus: hospRec?.hospital_response_status,
        }}
        onNavigate={(sec) => {
          setPresentationMode(false);
          setActiveSection(sec);
        }}
      />

      {/* Clustered Routing Map + Decision Pillars */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-6 items-start">
        <div className="xl:col-span-7">
          <TacticalCoordinateMap
            markers={mapMarkers}
            routes={mapRoutes}
            height={420}
            title="Geographical Routing & Resource Overlay"
            subtitle="Clustered facilities with calculated OSRM geometry (no live traffic)."
            showLayerControls
          />
        </div>

        <div className="xl:col-span-5 space-y-4">
          {/* Evidence & Possible Injury Concerns */}
          <Card className="p-5">
            <div className="flex items-center justify-between gap-2 mb-2.5">
              <h2 className="text-base font-bold text-deep-navy flex items-center gap-2">
                <HeartPulse className="h-4 w-4 text-red-700" /> Evidence & Injury Awareness
              </h2>
              {intel && <StatusBadge label={intel.urgency_flag} />}
            </div>
            <p className="text-xs text-charcoal/70 mb-2 flex items-center gap-1.5">
              <Layers className="h-3.5 w-3.5 text-[#168C83]" />
              {incEvents.filter((e) => e.processing_status === 'VERIFIED').length}/{incEvents.length} linked evidence verified
            </p>
            {intel?.injury_concerns?.length ? (
              <div className="space-y-1.5 text-sm">
                {intel.injury_concerns.slice(0, 3).map((c, i) => (
                  <p key={i} className="font-semibold text-deep-navy">
                    • {c.category.replace(/_/g, ' ')} ({formatPercent(c.confidence)}){' '}
                    <span className="text-xs font-normal text-charcoal/70">— clinical review required</span>
                  </p>
                ))}
              </div>
            ) : (
              <p className="text-sm text-charcoal/75">Requires responder clinical evaluation.</p>
            )}
          </Card>

          {/* Ambulance Decision */}
          <Card className="p-5">
            <div className="flex items-center justify-between gap-2 mb-2">
              <h2 className="text-base font-bold text-deep-navy flex items-center gap-2">
                <Ambulance className="h-4 w-4 text-deep-navy" /> Ambulance Allocation
              </h2>
              <StatusBadge label={ambRec?.status || 'NOT_EVALUATED'} />
            </div>
            {ambRec?.recommended_ambulance ? (
              <div className="text-sm space-y-1">
                <p className="text-base font-bold text-[#116962]">
                  {ambRec.recommended_ambulance.vehicle_registration} ({ambRec.recommended_ambulance.category})
                </p>
                <p className="text-xs text-charcoal/80">
                  {ambRec.recommended_ambulance.route_distance_km?.toFixed(2) ?? 'N/A'} km ·{' '}
                  {ambRec.recommended_ambulance.estimated_travel_time_min?.toFixed(1) ?? 'N/A'} min (SIMULATION)
                </p>
              </div>
            ) : (
              <p className="text-sm text-red-800 font-medium flex items-start gap-2">
                <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />
                {ambRec?.status === 'NO_SUITABLE_AMBULANCE'
                  ? 'No registered ambulance meets all mandatory requirements. Escalation required.'
                  : 'Evaluate ambulance requirements in Emergency Resources.'}
              </p>
            )}
          </Card>

          {/* Hospital Decision */}
          <Card className="p-5">
            <div className="flex items-center justify-between gap-2 mb-2">
              <h2 className="text-base font-bold text-deep-navy flex items-center gap-2">
                <Building2 className="h-4 w-4 text-[#168C83]" /> Hospital Coordination
              </h2>
              <StatusBadge label={hospRec?.status || 'NOT_EVALUATED'} />
            </div>
            {hospRec?.recommended_hospital ? (
              <div className="text-sm space-y-1">
                <p className="text-base font-bold text-[#116962]">{hospRec.recommended_hospital.name}</p>
                <p className="text-xs text-charcoal/80">
                  {hospRec.recommended_hospital.route_distance_km?.toFixed(2) ?? 'N/A'} km ·{' '}
                  {hospRec.recommended_hospital.estimated_travel_time_min?.toFixed(1) ?? 'N/A'} min ·{' '}
                  {realGeo?.osm_mapped_count ?? 0} OSM mapped nearby
                </p>
              </div>
            ) : (
              <p className="text-sm text-amber-900 font-medium">
                {hospRec?.status === 'NO_SUITABLE_HOSPITAL'
                  ? `NO SUITABLE VERIFIED HOSPITAL (${realGeo?.osm_mapped_count ?? 0} unverified OSM facilities nearby — readiness unknown).`
                  : 'Run Hospital Matching in Emergency Resources.'}
              </p>
            )}
          </Card>
        </div>
      </div>

      {/* Final Emergency Handover Summary Card */}
      <Card className="p-6">
        <div className="flex flex-wrap items-center justify-between gap-3 pb-4 border-b border-[#E2ECF2]">
          <div className="flex items-center gap-2.5">
            <ClipboardCheck className="h-5 w-5 text-[#168C83]" />
            <div>
              <h2 className="text-base font-bold text-deep-navy">
                Emergency Handover Summary {handover ? `· ${handover.handover_id.slice(0, 12)}` : ''}
              </h2>
              <p className="text-xs text-charcoal/70">
                {handover
                  ? `Updated ${formatUtcTimestamp(handover.updated_at)} · Structured non-diagnostic transfer packet`
                  : 'Handover packet reflects live backend incident & coordination state.'}
              </p>
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2 no-print">
            {handover && (
              <>
                <button type="button" onClick={() => window.print()} className="cc-btn-secondary text-xs py-1.5">
                  <Printer className="h-3.5 w-3.5" /> Print
                </button>
                <button type="button" onClick={handleExportHandover} className="cc-btn-secondary text-xs py-1.5">
                  <Download className="h-3.5 w-3.5" /> Export JSON
                </button>
              </>
            )}
            <button
              type="button"
              onClick={() => openIncidentWorkspace(selectedIncident.id, 'handover')}
              className="cc-btn-teal text-xs py-1.5"
            >
              Open Incident Workspace <ArrowRight className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-4 pt-4 text-sm">
          <div className="rounded-xl border border-[#E2ECF2] bg-[#F6F9FB] p-4">
            <p className="text-xs font-bold uppercase tracking-wider text-charcoal/65 mb-1">Missing Clinical Info</p>
            <p className="font-semibold text-deep-navy">
              {intel?.missing_information?.length
                ? intel.missing_information.slice(0, 3).join(' · ')
                : 'No missing fields flagged'}
            </p>
          </div>
          <div className="rounded-xl border border-[#E2ECF2] bg-[#F6F9FB] p-4">
            <p className="text-xs font-bold uppercase tracking-wider text-charcoal/65 mb-1">Dispatch Decision</p>
            <p className="font-semibold text-deep-navy">
              {String(ac.dispatch_status || ambRec?.status || 'NOT_EVALUATED')}
            </p>
          </div>
          <div className="rounded-xl border border-[#E2ECF2] bg-[#F6F9FB] p-4">
            <p className="text-xs font-bold uppercase tracking-wider text-charcoal/65 mb-1">Receiving Destination</p>
            <p className="font-semibold text-deep-navy">
              {String(hc.selected_hospital_name || hospRec?.recommended_hospital?.name || hospRec?.status || 'Pending')}
            </p>
          </div>
        </div>
      </Card>
    </div>
  );
}
