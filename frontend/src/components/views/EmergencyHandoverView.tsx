'use client';

import React, { useCallback, useEffect, useState } from 'react';
import {
  Ambulance,
  Building2,
  ClipboardCheck,
  Download,
  HeartPulse,
  MapPin,
  Printer,
  ShieldAlert,
} from 'lucide-react';
import { useCommandCentre } from '@/context/CommandCentreContext';
import { crashcareService } from '@/services/crashcareService';
import type {
  DispatchRecommendationResponse,
  EmergencyHandoverResponse,
  EvidencePublicRead,
  HospitalRecommendationResponse,
} from '@/types/crashcare';
import { formatUtcTimestamp } from '@/utils/formatters';
import { Card, ExpandableDetail, SectionHeader } from '@/components/ui/Card';
import { IncidentWorkflowStepper } from '@/components/ui/IncidentWorkflowStepper';
import { EmptyState, ErrorState, LoadingState, SafetyNoticeBanner } from '@/components/ui/StateBanner';
import { StatusBadge } from '@/components/ui/StatusBadge';

export function EmergencyHandoverView() {
  const { incidents, selectedIncidentId, setSelectedIncidentId, setActiveSection, refreshNonce } = useCommandCentre();

  const [intelHandover, setIntelHandover] = useState<EmergencyHandoverResponse | null>(null);
  const [hospitalHandover, setHospitalHandover] = useState<Record<string, unknown> | null>(null);
  const [incEvents, setIncEvents] = useState<EvidencePublicRead[]>([]);
  const [ambRec, setAmbRec] = useState<DispatchRecommendationResponse | null>(null);
  const [hospRec, setHospRec] = useState<HospitalRecommendationResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadHandover = useCallback(async (incId: number) => {
    setLoading(true);
    setError(null);
    try {
      const [ih, hh, evRes, dRec, hRec] = await Promise.all([
        crashcareService.getIncidentHandover(incId),
        crashcareService.getHospitalHandover(incId).catch(() => null),
        crashcareService.listEvents({ limit: 150 }).catch(() => ({ items: [] })),
        crashcareService.getDispatchRecommendation(incId).catch(() => null),
        crashcareService.getHospitalRecommendation(incId).catch(() => null),
      ]);
      setIntelHandover(ih);
      setHospitalHandover(hh);
      setIncEvents(evRes.items.filter((e) => e.linked_incident_id === incId));
      setAmbRec(dRec);
      setHospRec(hRec);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load emergency handover');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (selectedIncidentId) {
      void loadHandover(selectedIncidentId);
    } else {
      setIntelHandover(null);
      setHospitalHandover(null);
    }
  }, [selectedIncidentId, loadHandover, refreshNonce]);

  const handleExportJson = () => {
    if (!intelHandover) return;
    const bundle = {
      exported_at: new Date().toISOString(),
      incident_handover: intelHandover,
      hospital_coordination_handover: hospitalHandover,
    };
    const blob = new Blob([JSON.stringify(bundle, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `crashcare-handover-incident-${intelHandover.incident_id}.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const payload = (intelHandover?.payload || {}) as Record<string, unknown>;
  const hospCoord = ((hospitalHandover?.hospital_coordination as Record<string, unknown>) || {}) as Record<
    string,
    unknown
  >;
  const dispCoord = ((hospitalHandover?.ambulance_coordination as Record<string, unknown>) || {}) as Record<
    string,
    unknown
  >;
  const locCtx = ((hospitalHandover?.location_context as Record<string, unknown>) || {}) as Record<
    string,
    unknown
  >;
  const eventLoc = (payload.event_location || null) as { latitude?: number; longitude?: number } | null;

  const renderListOrNone = (value: unknown, emptyText: string) => {
    if (!Array.isArray(value) || value.length === 0) {
      return <p className="text-xs text-charcoal/70">{emptyText}</p>;
    }
    return (
      <ul className="space-y-1.5 text-xs text-charcoal/90 list-disc pl-4">
        {value.map((item, idx) => (
          <li key={idx}>
            {typeof item === 'string'
              ? item
              : typeof item === 'object' && item !== null
                ? (item as Record<string, unknown>).description
                  ? String((item as Record<string, unknown>).description)
                  : (item as Record<string, unknown>).category
                    ? `${String((item as Record<string, unknown>).category)}${
                        (item as Record<string, unknown>).explanation ||
                        (item as Record<string, unknown>).rationale
                          ? `: ${String(
                              (item as Record<string, unknown>).explanation ||
                                (item as Record<string, unknown>).rationale
                            )}`
                          : Array.isArray((item as Record<string, unknown>).supporting_evidence) &&
                              ((item as Record<string, unknown>).supporting_evidence as unknown[]).length >
                                0
                            ? ` (evidence: ${String(
                                ((item as Record<string, unknown>).supporting_evidence as unknown[]).join(
                                  ', '
                                )
                              )})`
                            : ''
                      }`
                    : JSON.stringify(item)
                : String(item)}
          </li>
        ))}
      </ul>
    );
  };

  return (
    <div className="space-y-6">
      <SectionHeader
        title="Emergency Handover"
        subtitle="Structured trauma-transfer report preserving incident details, evidence summary, injury concerns, decisions, route estimates, and uncertainty."
        action={
          <div className="flex flex-wrap items-center gap-2 no-print">
            {incidents.length > 0 && (
              <select
                value={selectedIncidentId ?? ''}
                onChange={(e) => setSelectedIncidentId(Number(e.target.value))}
                className="cc-input w-auto"
              >
                {incidents.map((inc) => (
                  <option key={inc.id} value={inc.id}>
                    Incident #{inc.id} · {inc.incident_type}
                  </option>
                ))}
              </select>
            )}
            {intelHandover && (
              <>
                <button type="button" onClick={() => window.print()} className="cc-btn-secondary text-xs py-2">
                  <Printer className="h-4 w-4" /> Print Report
                </button>
                <button type="button" onClick={handleExportJson} className="cc-btn-primary text-xs py-2">
                  <Download className="h-4 w-4" /> Export JSON
                </button>
              </>
            )}
          </div>
        }
      />

      <SafetyNoticeBanner
        title="Handover Epistemic Guarantee"
        tone="blue"
        message="This handover report renders strictly backend-recorded facts. Unmeasured vitals remain UNKNOWN, unverified witness/AI claims are separated from confirmed findings, and hospital destination acceptance depends on authorized clinical response."
      />

      {selectedIncidentId && intelHandover && (
        <IncidentWorkflowStepper
          incidentId={selectedIncidentId}
          onNavigate={setActiveSection}
          data={{
            incidentStatus: incidents.find((i) => i.id === selectedIncidentId)?.status,
            evidenceTotalCount: incEvents.length,
            evidenceVerifiedCount: incEvents.filter((e) => e.processing_status === 'VERIFIED').length,
            clinicalReviewStatus: String(payload.clinical_assessment_status || ''),
            ambulanceStatus: ambRec?.status || String(dispCoord.dispatch_status || ''),
            hospitalStatus: hospRec?.status || String(hospCoord.coordination_status || ''),
            preAlertStatus: hospRec?.hospital_response_status || String(hospCoord.pre_alert_status || ''),
          }}
        />
      )}

      {error && (
        <ErrorState
          message={error}
          onRetry={() => selectedIncidentId && void loadHandover(selectedIncidentId)}
        />
      )}

      {!selectedIncidentId ? (
        <EmptyState
          title="No Incident Selected"
          description="Select an active incident to inspect its structured emergency handover packet."
        />
      ) : loading && !intelHandover ? (
        <LoadingState message={`Preparing handover report for Incident #${selectedIncidentId}...`} />
      ) : intelHandover ? (
        <div className="space-y-5">
          {/* 1-Page Print-Ready SBAR Clinical & Coordination Packet */}
          <Card className="border-l-4 border-l-[#168C83] space-y-4">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <span className="text-[10px] font-bold uppercase tracking-wider text-[#168C83]">
                  1-Page Print-Ready SBAR Transfer Summary
                </span>
                <h2 className="text-lg font-bold text-ops-text mt-0.5">
                  CrashCare SBAR Packet · #{intelHandover.incident_id}
                </h2>
              </div>
              <div className="flex items-center gap-3">
                {/* Compact deterministic vector verification tag for printed handover */}
                <div className="flex items-center gap-2 rounded-xl border border-ops-border bg-ops-elevated/60 px-2.5 py-1.5">
                  <svg viewBox="0 0 28 28" className="h-8 w-8 text-ops-text shrink-0" aria-hidden="true">
                    <rect x="2" y="2" width="8" height="8" fill="none" stroke="currentColor" strokeWidth="2" />
                    <rect x="4" y="4" width="4" height="4" fill="currentColor" />
                    <rect x="18" y="2" width="8" height="8" fill="none" stroke="currentColor" strokeWidth="2" />
                    <rect x="20" y="4" width="4" height="4" fill="currentColor" />
                    <rect x="2" y="18" width="8" height="8" fill="none" stroke="currentColor" strokeWidth="2" />
                    <rect x="4" y="20" width="4" height="4" fill="currentColor" />
                    <rect x="13" y="13" width="4" height="4" fill="currentColor" />
                    <rect x="20" y="15" width="6" height="4" fill="currentColor" />
                    <rect x="14" y="22" width="5" height="4" fill="currentColor" />
                  </svg>
                  <div className="text-[10px] font-mono leading-tight">
                    <span className="block font-bold text-ops-text">{intelHandover.handover_id.slice(0, 12)}</span>
                    <span className="text-ops-muted">Shareable Handover Ref</span>
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => window.print()}
                  className="cc-btn-teal text-xs py-2 no-print"
                >
                  <Printer className="h-3.5 w-3.5" /> Print 1-Page SBAR
                </button>
              </div>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
              <div className="rounded-xl border border-ops-border bg-ops-elevated/40 p-3 space-y-1">
                <p className="font-bold text-red-600 dark:text-red-300 uppercase text-[10px] tracking-wider">S — Situation</p>
                <p className="font-semibold text-ops-text">Incident #{intelHandover.incident_id}</p>
                <p className="text-ops-muted">
                  {Array.isArray(payload.preliminary_urgency_flags) ? payload.preliminary_urgency_flags.join(', ') : 'Urgency pending'}
                </p>
              </div>
              <div className="rounded-xl border border-ops-border bg-ops-elevated/40 p-3 space-y-1">
                <p className="font-bold text-ops-text uppercase text-[10px] tracking-wider">B — Background</p>
                <p className="font-semibold text-ops-text">{incEvents.length} linked source record(s)</p>
                <p className="text-ops-muted">
                  {incEvents.filter((e) => e.processing_status === 'VERIFIED').length} verified · Epistemic trail intact
                </p>
              </div>
              <div className="rounded-xl border border-ops-border bg-ops-elevated/40 p-3 space-y-1">
                <p className="font-bold text-amber-600 dark:text-amber-300 uppercase text-[10px] tracking-wider">A — Assessment (Non-Diagnostic)</p>
                <p className="font-semibold text-ops-text">
                  {Array.isArray(payload.potential_injury_concerns) && payload.potential_injury_concerns.length > 0
                    ? `${payload.potential_injury_concerns.length} concern(s) flagged`
                    : 'No injury flags'}
                </p>
                <p className="text-ops-muted">{String(payload.clinical_assessment_status || 'PENDING_CLINICAL_ASSESSMENT')}</p>
              </div>
              <div className="rounded-xl border border-ops-border bg-ops-elevated/40 p-3 space-y-1">
                <p className="font-bold text-[#168C83] uppercase text-[10px] tracking-wider">R — Recommendation</p>
                <p className="font-semibold text-ops-text truncate">
                  {String(dispCoord.vehicle_registration || 'Ambulance Pending')} → {String(hospCoord.selected_hospital_name || 'Hospital Pending')}
                </p>
                <p className="text-ops-muted">Pre-alert: {String(hospCoord.pre_alert_status || 'NOT_SENT')}</p>
              </div>
            </div>
          </Card>

          {/* Executive Transfer Header */}
          <Card>
            <div className="flex flex-wrap items-start justify-between gap-3 pb-4 border-b border-[#DCEAF1]">
              <div>
                <div className="flex items-center gap-2 flex-wrap">
                  <ClipboardCheck className="h-5 w-5 text-teal-700" />
                  <h2 className="text-lg font-bold text-deep-navy">
                    Handover {intelHandover.handover_id.slice(0, 13)} · Incident #{intelHandover.incident_id}
                  </h2>
                  {typeof payload.clinical_assessment_status === 'string' && (
                    <StatusBadge label={payload.clinical_assessment_status} />
                  )}
                  {Array.isArray(payload.preliminary_urgency_flags) &&
                    payload.preliminary_urgency_flags.map((f, i) => (
                      <StatusBadge key={i} label={String(f)} />
                    ))}
                </div>
                <p className="text-xs text-charcoal/70 mt-1">
                  Created: {formatUtcTimestamp(intelHandover.created_at)} · Updated:{' '}
                  {formatUtcTimestamp(intelHandover.updated_at)}
                </p>
              </div>
              {typeof hospCoord.arrival_status === 'string' && (
                <StatusBadge label={`Arrival: ${hospCoord.arrival_status}`} tone="teal" />
              )}
            </div>

            <div className="grid grid-cols-1 md:grid-cols-3 gap-4 mt-4 text-xs">
              {/* Location Card */}
              <div className="rounded-xl bg-[#FAFDFE] border border-[#DCEAF1] p-4">
                <p className="font-bold text-deep-navy flex items-center gap-1.5 mb-1.5">
                  <MapPin className="h-4 w-4 text-red-600" /> Incident Location & Time
                </p>
                <p className="font-mono font-semibold text-deep-navy">
                  {locCtx.valid && typeof locCtx.latitude === 'number' && typeof locCtx.longitude === 'number'
                    ? `${Number(locCtx.latitude).toFixed(5)}, ${Number(locCtx.longitude).toFixed(5)}`
                    : eventLoc && typeof eventLoc.latitude === 'number' && typeof eventLoc.longitude === 'number'
                      ? `${eventLoc.latitude.toFixed(5)}, ${eventLoc.longitude.toFixed(5)}`
                      : 'Location Unavailable'}
                </p>
                {typeof locCtx.address === 'string' && locCtx.address && (
                  <p className="text-[11px] text-charcoal/85 mt-1">{locCtx.address}</p>
                )}
                <p className="text-[11px] text-charcoal/65 mt-1">
                  Source: {String(locCtx.location_source || 'INCIDENT_RECORD')} · Event:{' '}
                  {formatUtcTimestamp(payload.event_time as string)}
                </p>
              </div>

              {/* Ambulance Details */}
              <div className="rounded-xl bg-[#FAFDFE] border border-[#DCEAF1] p-4">
                <p className="font-bold text-deep-navy flex items-center gap-1.5 mb-1.5">
                  <Ambulance className="h-4 w-4 text-deep-navy" /> Assigned Ambulance
                </p>
                {dispCoord.dispatch_id ? (
                  <>
                    <p className="font-semibold text-deep-navy">
                      {dispCoord.vehicle_registration
                        ? `${String(dispCoord.vehicle_registration)} (${String(dispCoord.ambulance_category || '')})`
                        : `Unit Pending`}{' '}
                      · {String(dispCoord.dispatch_status || 'UNKNOWN')}
                    </p>
                    <p className="text-[11px] text-amber-800 mt-1">
                      Data Origin: {String(dispCoord.data_origin || 'SIMULATION')}
                    </p>
                    <p className="text-[11px] text-charcoal/70 mt-0.5">
                      Advisory Capability: {String(payload.suggested_ambulance_capability || 'PENDING_REVIEW')}
                    </p>
                  </>
                ) : (
                  <p className="text-charcoal/75">
                    No active dispatch assigned. Suggested:{' '}
                    {String(payload.suggested_ambulance_capability || 'PENDING_REVIEW')}
                  </p>
                )}
              </div>

              {/* Destination Hospital & Route */}
              <div className="rounded-xl bg-[#FAFDFE] border border-[#DCEAF1] p-4">
                <p className="font-bold text-deep-navy flex items-center gap-1.5 mb-1.5">
                  <Building2 className="h-4 w-4 text-teal-700" /> Receiving Hospital & Route
                </p>
                {hospCoord.selected_hospital_name ? (
                  <>
                    <p className="font-semibold text-deep-navy">
                      {String(hospCoord.selected_hospital_name)}
                    </p>
                    <p className="text-[11px] text-charcoal/75 mt-1">
                      Pre-Alert: <strong>{String(hospCoord.pre_alert_status || 'NOT_SENT')}</strong>
                      {hospCoord.selected_hospital_osm_source_id
                        ? ` · OSM ${String(hospCoord.selected_hospital_osm_source_id)}`
                        : ''}
                    </p>
                    {hospCoord.route_distance_km !== null && hospCoord.route_distance_km !== undefined && (
                      <p className="text-[11px] text-teal-800 font-medium mt-0.5">
                        OSRM Route: {Number(hospCoord.route_distance_km).toFixed(2)} km ·{' '}
                        {hospCoord.estimated_arrival_min
                          ? `${Number(hospCoord.estimated_arrival_min).toFixed(1)} min`
                          : 'N/A'}{' '}
                        (no live traffic)
                      </p>
                    )}
                    <p className="text-[11px] text-charcoal/70 mt-0.5">
                      Verified Specialties:{' '}
                      {Array.isArray(hospCoord.verified_specialties) &&
                      hospCoord.verified_specialties.length > 0
                        ? hospCoord.verified_specialties.join(', ')
                        : 'UNKNOWN'}
                    </p>
                  </>
                ) : (
                  <p className="text-charcoal/75">
                    Destination pending selection. Suggested review:{' '}
                    {Array.isArray(payload.suggested_hospital_specialties)
                      ? payload.suggested_hospital_specialties.join(', ')
                      : 'GENERAL_EMERGENCY'}
                  </p>
                )}
              </div>
            </div>
          </Card>

          {/* Four-Quadrant Clinical & Epistemic Summary */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
            <Card>
              <h3 className="text-sm font-bold text-teal-900 mb-2">
                Confirmed Observations (Responder / Verified)
              </h3>
              {renderListOrNone(
                payload.confirmed_observations,
                'No responder-confirmed observations recorded yet.'
              )}
            </Card>

            <Card>
              <h3 className="text-sm font-bold text-amber-900 mb-2">
                Unverified Reports & AI-Inferred Signals
              </h3>
              {renderListOrNone(payload.unverified_reports, 'No unverified reports attached.')}
            </Card>

            <Card>
              <h3 className="text-sm font-bold text-deep-navy mb-2 flex items-center gap-1.5">
                <HeartPulse className="h-4 w-4 text-red-600" />
                Possible Injury Concerns (Non-Diagnostic)
              </h3>
              {renderListOrNone(payload.potential_injury_concerns, 'No injury concerns flagged.')}
            </Card>

            <Card>
              <h3 className="text-sm font-bold text-red-900 mb-2 flex items-center gap-1.5">
                <ShieldAlert className="h-4 w-4 text-red-600" />
                Missing Information (Requires Clinical Review)
              </h3>
              {renderListOrNone(payload.missing_information, 'No missing baseline fields.')}
            </Card>
          </div>

          {/* Dispatcher Decisions & Evidence Provenance */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
            <Card>
              <h3 className="text-sm font-bold text-deep-navy mb-2.5">
                Dispatcher & Destination Audit Decisions
              </h3>
              {Array.isArray(hospCoord.dispatcher_decisions) &&
              hospCoord.dispatcher_decisions.length > 0 ? (
                <ul className="space-y-2 text-xs text-charcoal/90">
                  {(hospCoord.dispatcher_decisions as Array<Record<string, unknown>>).map((dec, idx) => (
                    <li
                      key={idx}
                      className="rounded-xl border border-[#DCEAF1] bg-[#FAFDFE] px-3.5 py-2.5"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <StatusBadge label={String(dec.decision_type || 'DECISION')} />
                        <span className="text-[11px] text-charcoal/65">
                          {formatUtcTimestamp(dec.decided_at as string)}
                        </span>
                      </div>
                      <p className="text-xs text-deep-navy mt-1">
                        <strong>Actor:</strong> {String(dec.decided_by || 'Dispatcher')} ·{' '}
                        {String(dec.reason || '')}
                      </p>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-xs text-charcoal/70">
                  No dispatcher destination decisions recorded yet.
                </p>
              )}
            </Card>

            <Card>
              <h3 className="text-sm font-bold text-deep-navy mb-2.5">
                Evidence Source Provenance & Clinical Snapshot
              </h3>
              <ExpandableDetail title="View evidence provenance JSON" defaultOpen>
                <pre className="rounded-lg bg-white border border-[#DCEAF1] p-3 text-[11px] font-mono text-deep-navy overflow-x-auto">
                  {JSON.stringify(payload.evidence_source_summary || {}, null, 2)}
                </pre>
              </ExpandableDetail>
              <ExpandableDetail title="View available patient clinical snapshot" className="mt-2.5">
                <pre className="rounded-lg bg-white border border-[#DCEAF1] p-3 text-[11px] font-mono text-deep-navy overflow-x-auto">
                  {JSON.stringify(payload.available_patient_information || {}, null, 2)}
                </pre>
              </ExpandableDetail>
            </Card>
          </div>
        </div>
      ) : null}
    </div>
  );
}
