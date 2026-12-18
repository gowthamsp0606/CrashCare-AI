'use client';

import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  Ambulance,
  ArrowRight,
  Building2,
  Calendar,
  Camera,
  ClipboardCheck,
  Clock,
  Download,
  FileClock,
  FileVideo,
  HeartPulse,
  Layers,
  MapPin,
  MessageSquarePlus,
  Radio,
  RefreshCw,
  Search,
  Upload,
} from 'lucide-react';
import { useCommandCentre } from '@/context/CommandCentreContext';
import { crashcareService } from '@/services/crashcareService';
import type {
  CCTVJobResultsResponse,
  CCTVJobStatusResponse,
  DispatchRecommendationResponse,
  EmergencyHandoverResponse,
  EvidencePublicRead,
  FusionReplayResponse,
  HospitalRecommendationResponse,
  IncidentIntelligenceResponse,
  IncidentRead,
  IncidentWorkspaceTab,
  RealGeographyResponse,
  ReverseGeocodeResponse,
} from '@/types/crashcare';
import { formatCoords, formatPercent, formatRelativeAge, formatUtcTimestamp } from '@/utils/formatters';
import { Card, ExpandableDetail, SectionHeader } from '@/components/ui/Card';
import { IncidentWorkflowStepper } from '@/components/ui/IncidentWorkflowStepper';
import { EmptyState, ErrorState, LoadingState, SafetyNoticeBanner } from '@/components/ui/StateBanner';
import { StatusBadge } from '@/components/ui/StatusBadge';
import { TacticalCoordinateMap, type MapMarker } from '@/components/ui/TacticalCoordinateMap';

const WORKSPACE_TABS: Array<{ id: IncidentWorkspaceTab; code: string; label: string }> = [
  { id: 'overview', code: 'A', label: 'Overview' },
  { id: 'location', code: 'B', label: 'Location' },
  { id: 'evidence', code: 'C', label: 'Evidence' },
  { id: 'injury', code: 'D', label: 'Injury' },
  { id: 'ambulance', code: 'E', label: 'Ambulance' },
  { id: 'hospital', code: 'F', label: 'Hospital' },
  { id: 'handover', code: 'G', label: 'Handover' },
  { id: 'audit', code: 'H', label: 'Audit' },
];

function epistemicLabel(ev: EvidencePublicRead): string {
  if (ev.processing_status === 'CONFLICTING') return 'CONFLICTING';
  if (ev.processing_status === 'VERIFIED') return 'CONFIRMED';
  if (ev.source_type === 'CCTV') return 'AI-INFERRED';
  if (ev.source_type === 'IOT') return 'SENSOR REPORTED';
  if (ev.source_type === 'WITNESS') return 'WITNESS REPORTED';
  return ev.processing_status || 'UNKNOWN';
}

export function LiveIncidentsView() {
  const {
    incidents,
    selectedIncidentId,
    setSelectedIncidentId,
    incidentTab,
    setIncidentTab,
    setActiveSection,
    refreshGlobalState,
    refreshNonce,
    pushToast,
  } = useCommandCentre();

  const [allEvents, setAllEvents] = useState<EvidencePublicRead[]>([]);
  const [selectedIntel, setSelectedIntel] = useState<IncidentIntelligenceResponse | null>(null);
  const [selectedAmbRec, setSelectedAmbRec] = useState<DispatchRecommendationResponse | null>(null);
  const [selectedHospRec, setSelectedHospRec] = useState<HospitalRecommendationResponse | null>(null);
  const [selectedRealGeo, setSelectedRealGeo] = useState<RealGeographyResponse | null>(null);
  const [selectedHandover, setSelectedHandover] = useState<EmergencyHandoverResponse | null>(null);
  const [selectedHospHandover, setSelectedHospHandover] = useState<Record<string, unknown> | null>(null);
  const [replay, setReplay] = useState<FusionReplayResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);
  const [runningMatch, setRunningMatch] = useState<'amb' | 'hosp' | null>(null);
  const [error, setError] = useState<string | null>(null);
  const detailReqIdRef = React.useRef(0);

  const [search, setSearch] = useState('');
  const [priorityFilter, setPriorityFilter] = useState('ALL');
  const [statusFilter, setStatusFilter] = useState('ALL');
  const [dateFilter, setDateFilter] = useState<'ALL' | 'TODAY' | '7D'>('ALL');

  // Evidence Intake Drawers
  const [activeIntake, setActiveIntake] = useState<'none' | 'witness' | 'cctv'>('none');
  const [wDesc, setWDesc] = useState('');
  const [wCategory, setWCategory] = useState('POSSIBLE_COLLISION');
  const [wLat, setWLat] = useState('11.6643');
  const [wLon, setWLon] = useState('78.1460');
  const [wLocDesc, setWLocDesc] = useState('');
  const [wPhoto, setWPhoto] = useState<File | null>(null);
  const [submittingIntake, setSubmittingIntake] = useState(false);

  const [cctvFile, setCctvFile] = useState<File | null>(null);
  const [cctvJob, setCctvJob] = useState<CCTVJobStatusResponse | null>(null);
  const [cctvResults, setCctvResults] = useState<CCTVJobResultsResponse | null>(null);

  const [geoAddress, setGeoAddress] = useState<ReverseGeocodeResponse | null>(null);
  const [geoLoading, setGeoLoading] = useState(false);

  const loadListData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [evRes, rep] = await Promise.all([
        crashcareService.listEvents({ limit: 300 }),
        crashcareService.getFusionReplay().catch(() => null),
      ]);
      setAllEvents(evRes.items);
      setReplay(rep);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load incident events');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadListData();
  }, [loadListData, refreshNonce]);

  const selectedIncident: IncidentRead | undefined = incidents.find((i) => i.id === selectedIncidentId);

  const loadSelectedDetail = useCallback(async (incId: number) => {
    const reqId = ++detailReqIdRef.current;
    setDetailLoading(true);
    setDetailError(null);
    setSelectedRealGeo(null);
    try {
      const intelPromise = crashcareService.getIncidentIntelligence(incId);
      const [intel, amb, hosp, ho, hHo] = await Promise.all([
        intelPromise.catch((err) => {
          if (detailReqIdRef.current === reqId) {
            setDetailError(err instanceof Error ? err.message : 'Unable to load incident intelligence');
          }
          return null;
        }),
        crashcareService.getDispatchRecommendation(incId).catch(() => null),
        crashcareService.getHospitalRecommendation(incId).catch(() => null),
        crashcareService.getIncidentHandover(incId).catch(() => null),
        crashcareService.getHospitalHandover(incId).catch(() => null),
      ]);
      if (detailReqIdRef.current !== reqId) return;
      setSelectedIntel(intel);
      setSelectedAmbRec(amb);
      setSelectedHospRec(hosp);
      setSelectedHandover(ho);
      setSelectedHospHandover(hHo);
    } finally {
      if (detailReqIdRef.current === reqId) {
        setDetailLoading(false);
      }
    }
  }, []);

  // Lazy-load heavy real-geography nearby hospitals only when Location tab is opened
  useEffect(() => {
    if (!selectedIncidentId || incidentTab !== 'location' || selectedRealGeo) return;
    let active = true;
    crashcareService
      .getIncidentRealGeography(selectedIncidentId, { limit: 15, include_osrm_routes: false })
      .then((res) => {
        if (active) setSelectedRealGeo(res);
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, [selectedIncidentId, incidentTab, selectedRealGeo]);

  useEffect(() => {
    setGeoAddress(null);
    if (selectedIncidentId) {
      void loadSelectedDetail(selectedIncidentId);
    } else {
      setSelectedIntel(null);
      setSelectedAmbRec(null);
      setSelectedHospRec(null);
      setSelectedRealGeo(null);
      setSelectedHandover(null);
      setSelectedHospHandover(null);
    }
  }, [selectedIncidentId, loadSelectedDetail, refreshNonce]);

  const handleReverseGeocode = async () => {
    if (!selectedIncident) return;
    setGeoLoading(true);
    try {
      const res = await crashcareService.reverseGeocode(
        selectedIncident.latitude,
        selectedIncident.longitude
      );
      setGeoAddress(res);
    } catch (err) {
      pushToast({
        title: 'Reverse Geocode Unavailable',
        message: err instanceof Error ? err.message : 'Unable to query Nominatim',
        tone: 'warning',
      });
    } finally {
      setGeoLoading(false);
    }
  };

  const handleRunInlineMatch = async (kind: 'amb' | 'hosp') => {
    if (!selectedIncidentId) return;
    setRunningMatch(kind);
    try {
      if (kind === 'amb') {
        const res = await crashcareService.recommendAmbulance(selectedIncidentId);
        setSelectedAmbRec(res);
        pushToast({ title: 'Ambulance Evaluation Updated', message: res.status, tone: 'info' });
      } else {
        const res = await crashcareService.recommendHospitals(selectedIncidentId);
        setSelectedHospRec(res);
        pushToast({ title: 'Hospital Evaluation Updated', message: res.status, tone: 'info' });
      }
      await refreshGlobalState();
    } catch (err) {
      pushToast({
        title: 'Matching Failed',
        message: err instanceof Error ? err.message : 'Unable to evaluate matching',
        tone: 'error',
      });
    } finally {
      setRunningMatch(null);
    }
  };

  const evidenceCountByIncident = useMemo(() => {
    const map: Record<number, { count: number; verified: number; sources: Set<string> }> = {};
    for (const ev of allEvents) {
      const incRef = ev.linked_incident_id;
      if (incRef != null) {
        if (!map[incRef]) {
          map[incRef] = { count: 0, verified: 0, sources: new Set() };
        }
        map[incRef].count += 1;
        if (ev.processing_status === 'VERIFIED') map[incRef].verified += 1;
        map[incRef].sources.add(ev.source_type);
      }
    }
    return map;
  }, [allEvents]);

  const filteredIncidents = useMemo(() => {
    const q = search.trim().toLowerCase();
    const nowMs = Date.now();
    return incidents.filter((inc) => {
      if (priorityFilter !== 'ALL' && inc.priority.toUpperCase() !== priorityFilter) return false;
      if (statusFilter !== 'ALL' && inc.status.toUpperCase() !== statusFilter) return false;
      if (dateFilter !== 'ALL') {
        const ageHours = (nowMs - new Date(inc.created_at).getTime()) / 3600000;
        if (dateFilter === 'TODAY' && ageHours > 24) return false;
        if (dateFilter === '7D' && ageHours > 24 * 7) return false;
      }
      if (!q) return true;
      return (
        String(inc.id).includes(q) ||
        inc.incident_type.toLowerCase().includes(q) ||
        inc.status.toLowerCase().includes(q) ||
        `${inc.latitude.toFixed(4)},${inc.longitude.toFixed(4)}`.includes(q)
      );
    });
  }, [incidents, search, priorityFilter, statusFilter, dateFilter]);

  const linkedEvents = useMemo(
    () =>
      allEvents
        .filter((e) => e.linked_incident_id === selectedIncidentId)
        .sort((a, b) => new Date(a.event_timestamp).getTime() - new Date(b.event_timestamp).getTime()),
    [allEvents, selectedIncidentId]
  );

  const incidentAuditItems = useMemo(() => {
    if (!selectedIncidentId) return [];
    const items: Array<{ id: string; domain: string; action: string; actor: string; reason: string; timestamp: string }> = [];

    if (replay) {
      const groupIds = new Set(replay.groups.filter((g) => g.incident_id === selectedIncidentId).map((g) => g.group_id));
      for (const p of replay.proposals) {
        if (p.human_reviewer_decision && p.fusion_group_id && groupIds.has(p.fusion_group_id)) {
          const dec = p.human_reviewer_decision;
          items.push({
            id: `fus-${p.proposal_id}`,
            domain: 'FUSION',
            action: dec.decision,
            actor: dec.decided_by || dec.actor || 'authorized_reviewer',
            reason: dec.reason || 'Fusion proposal decision',
            timestamp: dec.timestamp || dec.created_at || p.created_at,
          });
        }
      }
    }

    const hc = (selectedHospHandover?.hospital_coordination || {}) as Record<string, unknown>;
    const decisions = (hc.dispatcher_decisions || []) as Array<Record<string, unknown>>;
    decisions.forEach((d, idx) => {
      items.push({
        id: `hosp-dec-${idx}`,
        domain: 'HOSPITAL',
        action: String(d.decision_type || 'DECISION'),
        actor: String(d.decided_by || 'dispatcher'),
        reason: String(d.reason || ''),
        timestamp: String(d.decided_at || selectedIncident?.updated_at || ''),
      });
    });

    items.sort((a, b) => new Date(b.timestamp).getTime() - new Date(a.timestamp).getTime());
    return items;
  }, [selectedIncidentId, replay, selectedHospHandover, selectedIncident]);

  const locationMapMarkers = useMemo<MapMarker[]>(() => {
    if (!selectedIncident) return [];
    const out: MapMarker[] = [
      {
        id: `ws-inc-${selectedIncident.id}`,
        label: `Incident #${selectedIncident.id}`,
        subtitle: selectedIncident.incident_type,
        kind: 'incident',
        latitude: selectedIncident.latitude,
        longitude: selectedIncident.longitude,
        selected: true,
        isSimulation: selectedIncident.simulation_mode,
      },
    ];
    for (const c of selectedRealGeo?.candidates || []) {
      out.push({
        id: `ws-${c.entity_key}`,
        label: c.name,
        subtitle: `${c.osm_source_id || c.data_source} · ${c.readiness_status}`,
        kind: 'hospital',
        latitude: c.latitude,
        longitude: c.longitude,
        eligible: c.eligible,
        isSimulation: c.is_simulation,
      });
    }
    return out;
  }, [selectedIncident, selectedRealGeo]);

  // Intake Handlers
  const handleWitnessSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!wDesc.trim()) return;
    setSubmittingIntake(true);
    try {
      const fd = new FormData();
      fd.append('description', wDesc.trim());
      fd.append('event_category', wCategory);
      fd.append('event_time', new Date().toISOString());
      if (wLat.trim()) fd.append('latitude', wLat.trim());
      if (wLon.trim()) fd.append('longitude', wLon.trim());
      if (wLocDesc.trim()) fd.append('location_description', wLocDesc.trim());
      if (wPhoto) fd.append('photo', wPhoto);

      const res = await crashcareService.submitWitnessReport(fd);
      pushToast({
        title: 'Witness Report Recorded (UNVERIFIED)',
        message: `${res.evidence_id}: ${res.message}`,
        tone: 'success',
      });
      setWDesc('');
      setWLocDesc('');
      setWPhoto(null);
      setActiveIntake('none');
      await refreshGlobalState();
    } catch (err) {
      pushToast({
        title: 'Witness Submission Failed',
        message: err instanceof Error ? err.message : 'Check input values',
        tone: 'error',
      });
    } finally {
      setSubmittingIntake(false);
    }
  };

  const handleCCTVAnalyze = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!cctvFile) return;
    setSubmittingIntake(true);
    setCctvResults(null);
    try {
      const fd = new FormData();
      fd.append('file', cctvFile);
      fd.append('sample_interval_seconds', '1.0');
      fd.append('confidence_threshold', '0.25');
      const job = await crashcareService.analyzeCCTVVideo(fd);
      pushToast({ title: 'CCTV Video Uploaded', message: `Job ${job.job_id}`, tone: 'info' });
      const st = await crashcareService.getCCTVJobStatus(job.job_id);
      setCctvJob(st);
      if (st.status === 'COMPLETED') {
        const res = await crashcareService.getCCTVJobResults(job.job_id);
        setCctvResults(res);
      }
    } catch (err) {
      pushToast({
        title: 'CCTV Upload Failed',
        message: err instanceof Error ? err.message : 'Invalid video file',
        tone: 'error',
      });
    } finally {
      setSubmittingIntake(false);
    }
  };

  const handleIngestCCTVCandidates = async () => {
    if (!cctvJob) return;
    setSubmittingIntake(true);
    try {
      const ingested = await crashcareService.ingestCCTVJobCandidates(cctvJob.job_id, {
        latitude: 11.6643,
        longitude: 78.1460,
        camera_id: 'CAM-SALEM-01',
      });
      pushToast({
        title: 'CCTV Evidence Ingested',
        message: `${ingested.length} candidate evidence record(s) queued.`,
        tone: 'success',
      });
      await refreshGlobalState();
    } catch (err) {
      pushToast({
        title: 'CCTV Ingestion Error',
        message: err instanceof Error ? err.message : 'Unable to ingest candidates',
        tone: 'error',
      });
    } finally {
      setSubmittingIntake(false);
    }
  };

  const handleQuickIoTSimulate = async () => {
    setSubmittingIntake(true);
    try {
      const res = await crashcareService.simulateIoTEvents({
        scenario: 'POSSIBLE_COLLISION',
        device_count: 1,
        events_per_device: 1,
        base_latitude: 11.6643,
        base_longitude: 78.1460,
        seed: 42,
      });
      pushToast({
        title: 'Simulated IoT Packet Ingested',
        message: `${res.ingested_count} packet(s) created in Salem corridor.`,
        tone: 'success',
      });
      await refreshGlobalState();
    } catch (err) {
      pushToast({
        title: 'IoT Simulation Failed',
        message: err instanceof Error ? err.message : 'Error invoking simulator',
        tone: 'error',
      });
    } finally {
      setSubmittingIntake(false);
    }
  };

  const handleExportWorkspaceHandover = () => {
    if (!selectedHandover) return;
    const blob = new Blob(
      [JSON.stringify({ incident_handover: selectedHandover, hospital_coordination: selectedHospHandover }, null, 2)],
      { type: 'application/json' }
    );
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `crashcare-incident-${selectedHandover.incident_id}-handover.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  if (loading && incidents.length === 0) {
    return <LoadingState message="Loading Incident Workspace..." />;
  }

  return (
    <div className="space-y-5">
      <SectionHeader
        title="Unified Incident Workspace"
        subtitle="Select an incident to investigate what happened, what is known, what remains uncertain, and what action is required next."
        action={
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => setActiveIntake(activeIntake === 'witness' ? 'none' : 'witness')}
              className="cc-btn-secondary text-xs py-2"
            >
              <MessageSquarePlus className="h-3.5 w-3.5" /> Report Witness
            </button>
            <button
              type="button"
              onClick={() => setActiveIntake(activeIntake === 'cctv' ? 'none' : 'cctv')}
              className="cc-btn-secondary text-xs py-2"
            >
              <FileVideo className="h-3.5 w-3.5" /> Analyze CCTV
            </button>
            <button
              type="button"
              onClick={() => void handleQuickIoTSimulate()}
              disabled={submittingIntake}
              className="cc-btn-teal text-xs py-2"
            >
              <Radio className="h-3.5 w-3.5" /> Ingest IoT Event
            </button>
          </div>
        }
      />

      {error && <ErrorState message={error} onRetry={() => void loadListData()} />}

      {/* Collapsible Evidence Intake Drawers */}
      {activeIntake === 'witness' && (
        <Card className="border-powder-blue bg-[#F9FCFE]">
          <h2 className="text-sm font-bold text-deep-navy mb-3">Submit Witness Report (Marked UNVERIFIED)</h2>
          <form onSubmit={handleWitnessSubmit} className="grid grid-cols-1 md:grid-cols-2 gap-3.5">
            <div className="md:col-span-2">
              <label htmlFor="w-desc" className="cc-label">Description</label>
              <textarea
                id="w-desc"
                rows={2}
                required
                value={wDesc}
                onChange={(e) => setWDesc(e.target.value)}
                placeholder="Describe visible vehicles, occupant state, or location cues..."
                className="cc-input"
              />
            </div>
            <div>
              <label htmlFor="w-cat" className="cc-label">Event Category</label>
              <select id="w-cat" value={wCategory} onChange={(e) => setWCategory(e.target.value)} className="cc-input">
                <option value="POSSIBLE_COLLISION">POSSIBLE_COLLISION</option>
                <option value="VEHICLE_OVERTURN">VEHICLE_OVERTURN</option>
                <option value="PEDESTRIAN_STRIKE">PEDESTRIAN_STRIKE</option>
                <option value="FIRE_OR_SMOKE">FIRE_OR_SMOKE</option>
              </select>
            </div>
            <div>
              <label htmlFor="w-photo" className="cc-label">Photo Evidence (Optional)</label>
              <input
                id="w-photo"
                type="file"
                accept=".jpg,.jpeg,.png,.webp"
                onChange={(e) => setWPhoto(e.target.files?.[0] || null)}
                className="cc-input py-1.5"
              />
            </div>
            <div>
              <label htmlFor="w-lat" className="cc-label">Latitude</label>
              <input id="w-lat" value={wLat} onChange={(e) => setWLat(e.target.value)} className="cc-input" />
            </div>
            <div>
              <label htmlFor="w-lon" className="cc-label">Longitude</label>
              <input id="w-lon" value={wLon} onChange={(e) => setWLon(e.target.value)} className="cc-input" />
            </div>
            <div className="md:col-span-2">
              <label htmlFor="w-locdesc" className="cc-label">Approximate Location Description (Optional)</label>
              <input
                id="w-locdesc"
                value={wLocDesc}
                onChange={(e) => setWLocDesc(e.target.value)}
                placeholder="e.g., Near NH-44 Bypass Flyover, Salem"
                className="cc-input"
              />
            </div>
            <div className="md:col-span-2 flex justify-end gap-2">
              <button type="button" onClick={() => setActiveIntake('none')} className="cc-btn-secondary text-xs">
                Cancel
              </button>
              <button type="submit" disabled={submittingIntake} className="cc-btn-primary text-xs">
                {submittingIntake ? 'Submitting...' : 'Submit Witness Report'}
              </button>
            </div>
          </form>
        </Card>
      )}

      {activeIntake === 'cctv' && (
        <Card className="border-powder-blue bg-[#F9FCFE]">
          <h2 className="text-sm font-bold text-deep-navy mb-2">Upload Road CCTV Clip (YOLOv8 Candidate Analysis)</h2>
          <form onSubmit={handleCCTVAnalyze} className="flex flex-wrap items-center gap-3">
            <input
              type="file"
              aria-label="Select CCTV video file"
              accept=".mp4,.avi,.mov,.mkv,.webm"
              onChange={(e) => setCctvFile(e.target.files?.[0] || null)}
              className="cc-input w-auto flex-1"
            />
            <button type="submit" disabled={!cctvFile || submittingIntake} className="cc-btn-primary text-xs">
              <Upload className="h-3.5 w-3.5" /> {submittingIntake ? 'Analyzing...' : 'Upload & Analyze'}
            </button>
            <button type="button" onClick={() => setActiveIntake('none')} className="cc-btn-secondary text-xs">
              Close
            </button>
          </form>
          {cctvJob && (
            <div className="mt-3 rounded-xl border border-[#DCEAF1] bg-white p-3.5 text-xs flex flex-wrap items-center justify-between gap-2">
              <div>
                <p className="font-bold text-deep-navy">
                  Job {cctvJob.job_id} · {cctvJob.status}
                </p>
                {cctvResults && (
                  <p className="text-charcoal/75 mt-0.5">
                    Candidates: {cctvResults.accident_candidates.length} · Detections: {cctvResults.detection_count}
                  </p>
                )}
              </div>
              {cctvResults && (
                <div className="flex gap-2">
                  <a
                    href={crashcareService.getCCTVAnnotatedVideoUrl(cctvJob.job_id)}
                    target="_blank"
                    rel="noreferrer"
                    className="cc-btn-secondary text-xs py-1.5"
                  >
                    <Camera className="h-3.5 w-3.5" /> Annotated Video
                  </a>
                  <button
                    type="button"
                    onClick={() => void handleIngestCCTVCandidates()}
                    className="cc-btn-teal text-xs py-1.5"
                  >
                    Send to Evidence Queue
                  </button>
                </div>
              )}
            </div>
          )}
        </Card>
      )}

      {/* Split Workspace: Incident Selector (Left 4 cols) + Unified A-H Workspace (Right 8 cols) */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
        <Card className="lg:col-span-4 p-4 space-y-3">
          <div className="relative">
            <Search className="h-4 w-4 text-charcoal/50 absolute left-3 top-2.5" aria-hidden="true" />
            <input
              type="text"
              aria-label="Filter incidents"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search ID, type, or coordinates..."
              className="cc-input pl-9 text-xs"
            />
          </div>

          <div className="grid grid-cols-3 gap-2">
            <select
              aria-label="Filter by priority"
              value={priorityFilter}
              onChange={(e) => setPriorityFilter(e.target.value)}
              className="cc-input text-xs py-1.5"
            >
              <option value="ALL">Priority: All</option>
              <option value="CRITICAL">CRITICAL</option>
              <option value="HIGH">HIGH</option>
              <option value="MEDIUM">MEDIUM</option>
              <option value="LOW">LOW</option>
            </select>
            <select
              aria-label="Filter by status"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="cc-input text-xs py-1.5"
            >
              <option value="ALL">Status: All</option>
              <option value="OPEN">OPEN</option>
              <option value="UNVERIFIED">UNVERIFIED</option>
              <option value="VERIFIED">VERIFIED</option>
            </select>
            <select
              aria-label="Filter by date"
              value={dateFilter}
              onChange={(e) => setDateFilter(e.target.value as 'ALL' | 'TODAY' | '7D')}
              className="cc-input text-xs py-1.5"
            >
              <option value="ALL">Date: All</option>
              <option value="TODAY">Last 24h</option>
              <option value="7D">Last 7d</option>
            </select>
          </div>

          {filteredIncidents.length === 0 ? (
            <EmptyState
              title="No Incidents Match Filters"
              description="Clear search or filters to view active records."
            />
          ) : (
            <div className="space-y-2 max-h-[620px] overflow-y-auto pr-1">
              {filteredIncidents.map((inc) => {
                const evStats = evidenceCountByIncident[inc.id] || { count: 0, verified: 0, sources: new Set() };
                const active = inc.id === selectedIncidentId;
                return (
                  <button
                    key={inc.id}
                    type="button"
                    onClick={() => setSelectedIncidentId(inc.id)}
                    className={`w-full text-left rounded-xl border p-3 transition-all ${
                      active
                        ? 'border-deep-navy bg-light-powder/60 shadow-soft'
                        : 'border-[#E2ECF2] bg-[#FAFDFE] hover:bg-light-powder/30'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-1.5 flex-wrap">
                        <span className="text-sm font-bold text-deep-navy">#{inc.id}</span>
                        <StatusBadge label={inc.priority} />
                        {inc.simulation_mode && <StatusBadge label="SIM" tone="amber" />}
                      </div>
                      <span className="text-[11px] text-charcoal/65">{formatRelativeAge(inc.updated_at)}</span>
                    </div>
                    <p className="text-xs font-medium text-deep-navy mt-1.5 truncate">{inc.incident_type}</p>
                    <div className="mt-1 flex items-center justify-between text-[11px] text-charcoal/70">
                      <span className="font-mono">{formatCoords(inc.latitude, inc.longitude)}</span>
                      <span>
                        {evStats.verified}/{evStats.count} verified
                      </span>
                    </div>
                  </button>
                );
              })}
            </div>
          )}
        </Card>

        {/* Right: Unified A-H Incident Workspace */}
        <div className="lg:col-span-8 space-y-4">
          {!selectedIncident ? (
            <EmptyState
              title="Select an Incident"
              description="Choose an incident on the left to inspect its full investigation workspace."
            />
          ) : (
            <>
              {/* Workspace Hero + Tabs */}
              <Card className="p-5 space-y-4">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <div className="flex items-center gap-2 flex-wrap">
                      <h2 className="text-xl font-bold text-deep-navy">
                        Incident #{selectedIncident.id} — {selectedIncident.incident_type.replace(/_/g, ' ')}
                      </h2>
                      <StatusBadge label={selectedIncident.priority} />
                      <StatusBadge label={selectedIncident.status} />
                      {selectedIncident.simulation_mode && <StatusBadge label="SIMULATION" tone="amber" />}
                    </div>
                    <p className="text-xs text-charcoal/75 mt-1 flex items-center gap-1.5 flex-wrap">
                      <Calendar className="h-3.5 w-3.5" aria-hidden="true" />
                      Recorded {formatUtcTimestamp(selectedIncident.created_at)} ·{' '}
                      <span className="font-mono">
                        {formatCoords(selectedIncident.latitude, selectedIncident.longitude)}
                      </span>
                    </p>
                  </div>
                </div>

                {/* Response Workflow Timeline */}
                <IncidentWorkflowStepper
                  incidentId={selectedIncident.id}
                  onNavigate={(sec) => {
                    if (sec === 'evidence') setIncidentTab('evidence');
                    else if (sec === 'injury') setIncidentTab('injury');
                    else if (sec === 'ambulances') setIncidentTab('ambulance');
                    else if (sec === 'hospitals') setIncidentTab('hospital');
                    else if (sec === 'handover') setIncidentTab('handover');
                    else setIncidentTab('overview');
                  }}
                  data={{
                    incidentStatus: selectedIncident.status,
                    evidenceTotalCount: linkedEvents.length,
                    evidenceVerifiedCount: linkedEvents.filter((e) => e.processing_status === 'VERIFIED').length,
                    clinicalReviewStatus: selectedIntel?.clinical_review_status,
                    ambulanceStatus: selectedAmbRec?.status,
                    hospitalStatus: selectedHospRec?.status,
                    preAlertStatus: selectedHospRec?.hospital_response_status,
                  }}
                />

                {/* A-H Section Tabs */}
                <div
                  role="tablist"
                  aria-label="Incident workspace sections"
                  className="flex flex-wrap gap-1.5 pt-2 border-t border-[#E2ECF2]"
                >
                  {WORKSPACE_TABS.map((t) => {
                    const active = incidentTab === t.id;
                    return (
                      <button
                        key={t.id}
                        role="tab"
                        aria-selected={active}
                        type="button"
                        onClick={() => setIncidentTab(t.id)}
                        className={`inline-flex items-center gap-1.5 rounded-xl px-3 py-1.5 text-xs font-semibold transition-all ${
                          active
                            ? 'bg-deep-navy text-white shadow-soft'
                            : 'bg-[#F6F9FB] text-charcoal/80 hover:bg-light-powder hover:text-deep-navy'
                        }`}
                      >
                        <span className="text-[10px] font-bold opacity-75">{t.code}.</span>
                        <span>{t.label}</span>
                      </button>
                    );
                  })}
                </div>
              </Card>

              {detailLoading ? (
                <LoadingState message={`Loading Incident #${selectedIncident.id} intelligence...`} />
              ) : detailError && !selectedIntel ? (
                <ErrorState
                  title={`Unable to Load Incident #${selectedIncident.id}`}
                  message={detailError}
                  onRetry={() => void loadSelectedDetail(selectedIncident.id)}
                />
              ) : (
                <>
                  {/* SECTION A: INCIDENT OVERVIEW */}
                  {incidentTab === 'overview' && (
                    <div className="space-y-4">
                      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                        <Card className="p-4 border-l-4 border-l-[#168C83]">
                          <p className="text-[11px] font-bold uppercase tracking-wider text-charcoal/65">
                            What Is Known
                          </p>
                          <p className="text-sm font-bold text-deep-navy mt-1">
                            {linkedEvents.filter((e) => e.processing_status === 'VERIFIED').length} Verified /{' '}
                            {linkedEvents.length} Total Evidence
                          </p>
                          <p className="text-xs text-charcoal/75 mt-1">
                            {selectedIntel?.confirmed_observations?.length
                              ? `${selectedIntel.confirmed_observations.length} confirmed observation(s)`
                              : 'Awaiting verified human/sensor confirmation.'}
                          </p>
                        </Card>
                        <Card className="p-4 border-l-4 border-l-amber-500">
                          <p className="text-[11px] font-bold uppercase tracking-wider text-charcoal/65">
                            What Is Uncertain
                          </p>
                          <p className="text-sm font-bold text-deep-navy mt-1">
                            {selectedIntel?.missing_information?.length ?? 0} Missing Clinical Field(s)
                          </p>
                          <p className="text-xs text-charcoal/75 mt-1 truncate">
                            {selectedIntel?.missing_information?.[0] || 'Core assessment fields available'}
                          </p>
                        </Card>
                        <Card className="p-4 border-l-4 border-l-deep-navy">
                          <p className="text-[11px] font-bold uppercase tracking-wider text-charcoal/65">
                            Recommended Next Action
                          </p>
                          <p className="text-sm font-bold text-deep-navy mt-1">
                            {selectedHospRec?.status === 'DESTINATION_SELECTED'
                              ? 'Confirm Hospital Arrival'
                              : selectedAmbRec?.status === 'NO_SUITABLE_AMBULANCE'
                                ? 'Dispatcher Ambulance Escalation'
                                : selectedHospRec?.status === 'NO_SUITABLE_HOSPITAL'
                                  ? 'Escalate Hospital Readiness'
                                  : 'Complete Clinical & Resource Matching'}
                          </p>
                          <button
                            type="button"
                            onClick={() =>
                              setIncidentTab(
                                selectedAmbRec?.status === 'NO_SUITABLE_AMBULANCE' ? 'ambulance' : 'hospital'
                              )
                            }
                            className="text-xs font-semibold text-[#168C83] hover:underline mt-1 inline-flex items-center gap-1"
                          >
                            Go to action <ArrowRight className="h-3 w-3" />
                          </button>
                        </Card>
                      </div>

                      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                        <Card className="p-4 space-y-2">
                          <h3 className="text-sm font-bold text-deep-navy flex items-center gap-2">
                            <HeartPulse className="h-4 w-4 text-red-700" /> Injury Signals
                          </h3>
                          {selectedIntel?.injury_concerns?.length ? (
                            <ul className="space-y-1 text-xs text-charcoal/85">
                              {selectedIntel.injury_concerns.map((c, i) => (
                                <li key={i}>
                                  • <strong>{c.category.replace(/_/g, ' ')}</strong> ({formatPercent(c.confidence)})
                                </li>
                              ))}
                            </ul>
                          ) : (
                            <p className="text-xs text-charcoal/70">No concerns flagged yet.</p>
                          )}
                        </Card>
                        <Card className="p-4 space-y-2">
                          <h3 className="text-sm font-bold text-deep-navy flex items-center gap-2">
                            <Ambulance className="h-4 w-4 text-[#168C83]" /> Resource Readiness Summary
                          </h3>
                          <div className="text-xs space-y-1.5">
                            <div className="flex items-center justify-between">
                              <span>Ambulance Status</span>
                              <StatusBadge label={selectedAmbRec?.status || 'NOT EVALUATED'} />
                            </div>
                            <div className="flex items-center justify-between">
                              <span>Hospital Status</span>
                              <StatusBadge label={selectedHospRec?.status || 'NOT EVALUATED'} />
                            </div>
                          </div>
                        </Card>
                      </div>
                    </div>
                  )}

                  {/* SECTION B: GEOGRAPHICAL LOCATION */}
                  {incidentTab === 'location' && (
                    <div className="space-y-4">
                      <Card className="p-4 flex flex-wrap items-center justify-between gap-3">
                        <div className="text-xs space-y-1">
                          <p className="font-bold text-deep-navy">
                            Stored Coordinates: <span className="font-mono">{formatCoords(selectedIncident.latitude, selectedIncident.longitude)}</span>
                          </p>
                          <p className="text-charcoal/70">
                            {geoAddress?.display_name ||
                              selectedRealGeo?.location_context?.address ||
                              'Trigger Nominatim reverse lookup to fetch human-readable address.'}
                          </p>
                        </div>
                        <button
                          type="button"
                          onClick={() => void handleReverseGeocode()}
                          disabled={geoLoading}
                          className="cc-btn-secondary text-xs py-1.5"
                        >
                          <MapPin className="h-3.5 w-3.5" />
                          {geoLoading ? 'Looking up...' : 'Lookup Address (Nominatim)'}
                        </button>
                      </Card>

                      <TacticalCoordinateMap
                        markers={locationMapMarkers}
                        height={320}
                        title={`Incident #${selectedIncident.id} Spatial Context`}
                        subtitle="Clustered nearby hospitals mapped from OpenStreetMap & clinical registry."
                      />
                    </div>
                  )}

                  {/* SECTION C: EVIDENCE TIMELINE */}
                  {incidentTab === 'evidence' && (
                    <Card className="p-5 space-y-4">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <h3 className="text-sm font-bold text-deep-navy flex items-center gap-2">
                          <Layers className="h-4 w-4 text-[#168C83]" /> Linked Evidence Timeline ({linkedEvents.length})
                        </h3>
                        <button
                          type="button"
                          onClick={() => setActiveSection('evidence')}
                          className="cc-btn-secondary text-xs py-1.5"
                        >
                          Open Full Evidence Console <ArrowRight className="h-3.5 w-3.5" />
                        </button>
                      </div>
                      {linkedEvents.length === 0 ? (
                        <EmptyState
                          title="No Evidence Linked Yet"
                          description="Submit or correlate CCTV, IoT, or witness evidence in Evidence Intelligence."
                        />
                      ) : (
                        <div className="space-y-3 border-l-2 border-powder-blue pl-4 ml-1.5">
                          {linkedEvents.map((ev) => (
                            <div key={ev.evidence_id} className="relative rounded-xl border border-[#E2ECF2] bg-[#FAFDFE] p-3.5">
                              <span className="absolute -left-[22px] top-4 h-2.5 w-2.5 rounded-full bg-deep-navy ring-2 ring-white" />
                              <div className="flex items-center justify-between gap-2 flex-wrap">
                                <div className="flex items-center gap-1.5 flex-wrap">
                                  <StatusBadge label={ev.source_type} />
                                  <StatusBadge label={epistemicLabel(ev)} />
                                </div>
                                <span className="text-[11px] text-charcoal/65">
                                  {formatUtcTimestamp(ev.event_timestamp)}
                                </span>
                              </div>
                              <p className="text-xs text-deep-navy font-medium mt-1.5">
                                {ev.description || ev.event_category}
                              </p>
                              <ExpandableDetail title="Technical metadata & coordinates" className="mt-2">
                                <p className="text-[11px] font-mono text-charcoal/75">
                                  ID: {ev.evidence_id} · GPS: {formatCoords(ev.latitude, ev.longitude)} · Confidence:{' '}
                                  {formatPercent(ev.confidence)}
                                </p>
                              </ExpandableDetail>
                            </div>
                          ))}
                        </div>
                      )}
                    </Card>
                  )}

                  {/* SECTION D: INJURY INTELLIGENCE */}
                  {incidentTab === 'injury' && (
                    <Card className="p-5 space-y-4">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <h3 className="text-sm font-bold text-deep-navy flex items-center gap-2">
                          <HeartPulse className="h-4 w-4 text-red-700" /> Preliminary Injury Awareness
                        </h3>
                        <button
                          type="button"
                          onClick={() => setActiveSection('injury')}
                          className="cc-btn-teal text-xs py-1.5"
                        >
                          Record Responder Assessment <ArrowRight className="h-3.5 w-3.5" />
                        </button>
                      </div>
                      <SafetyNoticeBanner
                        title="Non-Diagnostic Assessment"
                        tone="blue"
                        message="Injury signals highlight possible trauma concerns from reported cues and never constitute a medical diagnosis."
                      />
                      <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
                        <div className="rounded-xl border border-[#E2ECF2] bg-[#FAFDFE] p-3.5 space-y-1.5">
                          <p className="font-bold text-deep-navy">Possible Concerns</p>
                          {selectedIntel?.injury_concerns?.length ? (
                            selectedIntel.injury_concerns.map((c, i) => (
                              <p key={i}>
                                • <strong>{c.category.replace(/_/g, ' ')}</strong> ({formatPercent(c.confidence)})
                              </p>
                            ))
                          ) : (
                            <p className="text-charcoal/70">No concerns flagged yet.</p>
                          )}
                        </div>
                        <div className="rounded-xl border border-amber-200 bg-amber-50/45 p-3.5 space-y-1.5">
                          <p className="font-bold text-amber-900">Missing Clinical Information</p>
                          {selectedIntel?.missing_information?.length ? (
                            selectedIntel.missing_information.map((m, i) => <p key={i}>• {m}</p>)
                          ) : (
                            <p className="text-charcoal/75">Core responder checks provided.</p>
                          )}
                        </div>
                      </div>
                    </Card>
                  )}

                  {/* SECTION E: AMBULANCE COORDINATION */}
                  {incidentTab === 'ambulance' && (
                    <Card className="p-5 space-y-4">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <Ambulance className="h-4 w-4 text-deep-navy" />
                          <h3 className="text-sm font-bold text-deep-navy">Ambulance Matching & Allocation</h3>
                        </div>
                        <div className="flex gap-2">
                          <button
                            type="button"
                            onClick={() => void handleRunInlineMatch('amb')}
                            disabled={runningMatch === 'amb'}
                            className="cc-btn-secondary text-xs py-1.5"
                          >
                            <RefreshCw className={`h-3.5 w-3.5 ${runningMatch === 'amb' ? 'animate-spin' : ''}`} />
                            Re-evaluate
                          </button>
                          <button
                            type="button"
                            onClick={() => setActiveSection('ambulances')}
                            className="cc-btn-primary text-xs py-1.5"
                          >
                            Open Full Fleet Console <ArrowRight className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      </div>
                      {selectedAmbRec?.recommended_ambulance ? (
                        <div className="rounded-xl border border-[#9CE0D9] bg-ops-teal-soft/50 p-4 space-y-1">
                          <p className="text-sm font-bold text-[#116962]">
                            {selectedAmbRec.recommended_ambulance.vehicle_registration} (
                            {selectedAmbRec.recommended_ambulance.category})
                          </p>
                          <p className="text-xs text-charcoal/85">{selectedAmbRec.recommended_ambulance.explanation}</p>
                        </div>
                      ) : (
                        <div className="rounded-xl border border-red-200 bg-red-50/70 p-4 space-y-1.5">
                          <p className="text-xs font-bold text-red-900 flex items-center gap-1.5">
                            <AlertTriangle className="h-4 w-4" />
                            {selectedAmbRec?.status === 'NO_SUITABLE_AMBULANCE'
                              ? 'NO SUITABLE AMBULANCE AVAILABLE'
                              : 'Not Yet Evaluated'}
                          </p>
                          <p className="text-xs text-red-800">
                            {selectedAmbRec?.explanation_summary ||
                              'Open Full Fleet Console to evaluate capabilities or escalate to dispatcher.'}
                          </p>
                        </div>
                      )}
                    </Card>
                  )}

                  {/* SECTION F: HOSPITAL COORDINATION */}
                  {incidentTab === 'hospital' && (
                    <Card className="p-5 space-y-4">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <Building2 className="h-4 w-4 text-[#168C83]" />
                          <h3 className="text-sm font-bold text-deep-navy">Hospital Destination Matching</h3>
                        </div>
                        <div className="flex gap-2">
                          <button
                            type="button"
                            onClick={() => void handleRunInlineMatch('hosp')}
                            disabled={runningMatch === 'hosp'}
                            className="cc-btn-secondary text-xs py-1.5"
                          >
                            <RefreshCw className={`h-3.5 w-3.5 ${runningMatch === 'hosp' ? 'animate-spin' : ''}`} />
                            Run Matching
                          </button>
                          <button
                            type="button"
                            onClick={() => setActiveSection('hospitals')}
                            className="cc-btn-teal text-xs py-1.5"
                          >
                            Open Full Hospital Console <ArrowRight className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      </div>
                      {selectedHospRec?.recommended_hospital ? (
                        <div className="rounded-xl border border-[#9CE0D9] bg-ops-teal-soft/50 p-4 space-y-1">
                          <p className="text-sm font-bold text-[#116962]">
                            {selectedHospRec.recommended_hospital.name}
                          </p>
                          <p className="text-xs text-charcoal/85">{selectedHospRec.recommended_hospital.explanation}</p>
                        </div>
                      ) : (
                        <div className="rounded-xl border border-red-200 bg-red-50/70 p-4 space-y-1">
                          <p className="text-xs font-bold text-red-900">
                            {selectedHospRec?.status || 'NOT_EVALUATED'}
                          </p>
                          <p className="text-xs text-red-800">
                            {selectedHospRec?.explanation_summary ||
                              'Open Full Hospital Console to inspect OSM facilities, verified readiness, and escalation.'}
                          </p>
                        </div>
                      )}
                    </Card>
                  )}

                  {/* SECTION G: EMERGENCY HANDOVER */}
                  {incidentTab === 'handover' && (
                    <Card className="p-5 space-y-4">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <ClipboardCheck className="h-4 w-4 text-[#168C83]" />
                          <h3 className="text-sm font-bold text-deep-navy">
                            Emergency Handover Packet {selectedHandover ? `· ${selectedHandover.handover_id.slice(0, 12)}` : ''}
                          </h3>
                        </div>
                        <div className="flex gap-2">
                          {selectedHandover && (
                            <button
                              type="button"
                              onClick={handleExportWorkspaceHandover}
                              className="cc-btn-secondary text-xs py-1.5"
                            >
                              <Download className="h-3.5 w-3.5" /> Export JSON
                            </button>
                          )}
                          <button
                            type="button"
                            onClick={() => setActiveSection('handover')}
                            className="cc-btn-primary text-xs py-1.5"
                          >
                            Open Full Handover Report <ArrowRight className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      </div>
                      <p className="text-xs text-charcoal/80">
                        Generated {selectedHandover ? formatUtcTimestamp(selectedHandover.created_at) : 'N/A'} · Reflects strictly verified backend facts and explicit unknown clinical/hospital states.
                      </p>
                    </Card>
                  )}

                  {/* SECTION H: AUDIT HISTORY */}
                  {incidentTab === 'audit' && (
                    <Card className="p-5 space-y-3">
                      <div className="flex items-center justify-between">
                        <h3 className="text-sm font-bold text-deep-navy flex items-center gap-2">
                          <FileClock className="h-4 w-4 text-deep-navy" /> Incident #{selectedIncident.id} Audit History
                        </h3>
                        <button
                          type="button"
                          onClick={() => setActiveSection('audit')}
                          className="text-xs font-semibold text-[#168C83] hover:underline"
                        >
                          Full System Audit Log
                        </button>
                      </div>
                      {incidentAuditItems.length === 0 ? (
                        <EmptyState
                          title="No Decision Entries Recorded"
                          description="Approval, rejection, and coordination transitions for this incident appear here automatically."
                        />
                      ) : (
                        <div className="space-y-2 text-xs">
                          {incidentAuditItems.map((it) => (
                            <div
                              key={it.id}
                              className="rounded-xl border border-[#E2ECF2] bg-[#FAFDFE] p-3 flex flex-wrap items-center justify-between gap-2"
                            >
                              <div>
                                <div className="flex items-center gap-1.5">
                                  <StatusBadge label={it.domain} />
                                  <StatusBadge label={it.action} />
                                </div>
                                <p className="mt-1 text-charcoal/85">{it.reason || 'Recorded operator action'}</p>
                              </div>
                              <span className="text-[11px] text-charcoal/65">
                                {it.actor} · {formatUtcTimestamp(it.timestamp)}
                              </span>
                            </div>
                          ))}
                        </div>
                      )}
                    </Card>
                  )}
                </>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
}
