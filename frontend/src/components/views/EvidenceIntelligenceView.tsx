'use client';

import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  CopyCheck,
  GitMerge,
  Layers,
  Link2,
  Play,
  ShieldAlert,
  Split,
  XCircle,
} from 'lucide-react';
import { useCommandCentre } from '@/context/CommandCentreContext';
import { crashcareService } from '@/services/crashcareService';
import type { EvidencePublicRead, FusionProposalRead, FusionReplayResponse } from '@/types/crashcare';
import { formatCoords, formatPercent, formatUtcTimestamp } from '@/utils/formatters';
import { Card, ExpandableDetail, SectionHeader } from '@/components/ui/Card';
import { ConfirmDialog } from '@/components/ui/ConfirmDialog';
import { EmptyState, ErrorState, LoadingState, SafetyNoticeBanner } from '@/components/ui/StateBanner';
import { StatusBadge } from '@/components/ui/StatusBadge';

type EvidenceFilterTab = 'ALL' | 'CCTV' | 'IOT' | 'WITNESS' | 'MANUAL' | 'CONFLICTS';

function epistemicBadgeLabel(ev: EvidencePublicRead): string {
  if (ev.processing_status === 'CONFLICTING') return 'CONFLICTING';
  if (ev.processing_status === 'VERIFIED') return 'CONFIRMED';
  if (ev.source_type === 'CCTV') return 'AI-INFERRED';
  if (ev.source_type === 'IOT') return 'SENSOR REPORTED';
  if (ev.source_type === 'WITNESS') return 'WITNESS REPORTED';
  return ev.processing_status || 'UNKNOWN';
}

export function EvidenceIntelligenceView() {
  const {
    refreshGlobalState,
    refreshNonce,
    pushToast,
    openIncidentWorkspace,
  } = useCommandCentre();

  const [events, setEvents] = useState<EvidencePublicRead[]>([]);
  const [replay, setReplay] = useState<FusionReplayResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [runningFusion, setRunningFusion] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [sourceGroupTab, setSourceGroupTab] = useState<EvidenceFilterTab>('ALL');
  const [selectedProposal, setSelectedProposal] = useState<FusionProposalRead | null>(null);
  const [selectedForLink, setSelectedForLink] = useState<string[]>([]);
  const [selectedProposalIds, setSelectedProposalIds] = useState<string[]>([]);
  const [showNoiseProposals, setShowNoiseProposals] = useState<boolean>(false);
  const [showSimilarCollapsed, setShowSimilarCollapsed] = useState<boolean>(true);
  const [rawDetailsMap, setRawDetailsMap] = useState<Record<string, Record<string, unknown>>>({});

  const [dialogState, setDialogState] = useState<{
    mode: 'approve' | 'reject' | 'review-status' | 'unmerge' | null;
    targetId: string;
    incidentId?: number | null;
    newStatus?: string;
  }>({ mode: null, targetId: '' });
  const [actionLoading, setActionLoading] = useState(false);

  const loadEvidenceAndFusion = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [evRes, repRes] = await Promise.all([
        crashcareService.listEvents({ limit: 300 }),
        crashcareService.getFusionReplay(),
      ]);
      setEvents(evRes.items);
      setReplay(repRes);
      if (repRes.proposals.length > 0) {
        setSelectedProposal((prev) =>
          prev
            ? repRes.proposals.find((p) => p.proposal_id === prev.proposal_id) || repRes.proposals[0]
            : repRes.proposals[0]
        );
      } else {
        setSelectedProposal(null);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load evidence intelligence');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadEvidenceAndFusion();
  }, [loadEvidenceAndFusion, refreshNonce]);

  const groupedCounts = useMemo(() => {
    const counts: Record<EvidenceFilterTab, number> = {
      ALL: events.length,
      CCTV: 0,
      IOT: 0,
      WITNESS: 0,
      MANUAL: 0,
      CONFLICTS: 0,
    };
    for (const ev of events) {
      if (ev.source_type === 'CCTV') counts.CCTV += 1;
      else if (ev.source_type === 'IOT') counts.IOT += 1;
      else if (ev.source_type === 'WITNESS') counts.WITNESS += 1;
      if (ev.processing_status === 'VERIFIED') counts.MANUAL += 1;
      if (ev.processing_status === 'CONFLICTING' || ev.processing_status === 'DUPLICATE') counts.CONFLICTS += 1;
    }
    return counts;
  }, [events]);

  const displayedEvents = useMemo(() => {
    const list = events.filter((e) => {
      if (sourceGroupTab === 'ALL') return true;
      if (sourceGroupTab === 'MANUAL') return e.processing_status === 'VERIFIED';
      if (sourceGroupTab === 'CONFLICTS') {
        return e.processing_status === 'CONFLICTING' || e.processing_status === 'DUPLICATE';
      }
      return e.source_type === sourceGroupTab;
    });
    return [...list].sort(
      (a, b) => new Date(b.event_timestamp).getTime() - new Date(a.event_timestamp).getTime()
    );
  }, [events, sourceGroupTab]);

  const duplicateEvents = useMemo(
    () => events.filter((e) => e.processing_status === 'DUPLICATE'),
    [events]
  );

  const handleInspectOriginal = async (evidenceId: string) => {
    if (rawDetailsMap[evidenceId]) return;
    try {
      const detail = await crashcareService.getEventDetail(evidenceId, false);
      setRawDetailsMap((prev) => ({ ...prev, [evidenceId]: detail }));
    } catch (err) {
      pushToast({
        title: 'Detail Lookup Failed',
        message: err instanceof Error ? err.message : 'Unable to fetch evidence detail',
        tone: 'warning',
      });
    }
  };

  const handleRunFusion = async () => {
    setRunningFusion(true);
    try {
      const res = await crashcareService.runFusion();
      pushToast({
        title: 'Multi-Source Evidence Fusion Executed',
        message: `Analyzed ${res.eligible_evidence_count} evidence items -> ${res.proposals_count} proposal(s).`,
        tone: 'success',
      });
      await refreshGlobalState();
    } catch (err) {
      pushToast({
        title: 'Fusion Run Failed',
        message: err instanceof Error ? err.message : 'Unable to run fusion',
        tone: 'error',
      });
    } finally {
      setRunningFusion(false);
    }
  };

  const handleManualLink = async () => {
    if (selectedForLink.length < 1) return;
    setActionLoading(true);
    try {
      const res = await crashcareService.manualLinkEvidences({
        evidence_ids: selectedForLink,
        reason: 'Manual operator correlation from Evidence Intelligence workspace',
      });
      pushToast({ title: 'Manual Link Applied', message: res.message, tone: 'success' });
      setSelectedForLink([]);
      await refreshGlobalState();
    } catch (err) {
      pushToast({
        title: 'Reviewer Authorization Required',
        message: err instanceof Error ? err.message : 'Set X-Admin-Token in Settings.',
        tone: 'error',
      });
    } finally {
      setActionLoading(false);
    }
  };

  const handleConfirmAction = async (reason: string) => {
    if (!dialogState.mode) return;
    setActionLoading(true);
    try {
      if (dialogState.mode === 'approve') {
        const res = await crashcareService.approveFusionProposal(dialogState.targetId, reason);
        pushToast({ title: 'Fusion Proposal Approved', message: res.message, tone: 'success' });
        if (res.incident_id) openIncidentWorkspace(res.incident_id, 'evidence');
      } else if (dialogState.mode === 'reject') {
        const res = await crashcareService.rejectFusionProposal(dialogState.targetId, reason);
        pushToast({ title: 'Fusion Proposal Rejected', message: res.message, tone: 'info' });
      } else if (dialogState.mode === 'review-status' && dialogState.newStatus) {
        await crashcareService.updateEvidenceStatus(
          dialogState.targetId,
          dialogState.newStatus,
          reason
        );
        pushToast({
          title: 'Evidence Status Updated',
          message: `${dialogState.targetId} -> ${dialogState.newStatus}`,
          tone: 'success',
        });
      } else if (dialogState.mode === 'unmerge' && dialogState.incidentId) {
        const res = await crashcareService.unmergeIncidentEvidence(dialogState.incidentId, { reason });
        pushToast({ title: 'Incident Unmerged', message: res.message, tone: 'warning' });
      }
      setDialogState({ mode: null, targetId: '' });
      await refreshGlobalState();
    } catch (err) {
      pushToast({
        title: 'Reviewer Action Failed',
        message: err instanceof Error ? err.message : 'Verify X-Admin-Token in Settings.',
        tone: 'error',
      });
    } finally {
      setActionLoading(false);
    }
  };

  const handleBulkDecision = async (mode: 'approve' | 'reject') => {
    if (selectedProposalIds.length === 0) return;
    setActionLoading(true);
    let ok = 0;
    try {
      for (const pid of selectedProposalIds) {
        if (mode === 'approve') {
          await crashcareService.approveFusionProposal(pid, 'Bulk reviewer approval');
        } else {
          await crashcareService.rejectFusionProposal(pid, 'Bulk reviewer rejection');
        }
        ok += 1;
      }
      pushToast({
        title: `Bulk ${mode === 'approve' ? 'Approved' : 'Rejected'} ${ok} Proposal(s)`,
        message: 'Immutable AuditLog entries recorded.',
        tone: 'success',
      });
      setSelectedProposalIds([]);
      await refreshGlobalState();
    } catch (err) {
      pushToast({
        title: 'Bulk Review Error',
        message: err instanceof Error ? err.message : 'Ensure X-Admin-Token is set in Settings.',
        tone: 'error',
      });
    } finally {
      setActionLoading(false);
    }
  };

  if (loading && events.length === 0 && !replay) {
    return <LoadingState message="Loading Evidence Timeline & Fusion Engine..." />;
  }

  const filterLabels: Array<{ id: EvidenceFilterTab; label: string }> = [
    { id: 'ALL', label: 'All' },
    { id: 'CCTV', label: 'CCTV' },
    { id: 'IOT', label: 'IoT' },
    { id: 'WITNESS', label: 'Witness' },
    { id: 'MANUAL', label: 'Manual Verification' },
    { id: 'CONFLICTS', label: 'Conflicts & Duplicates' },
  ];

  return (
    <div className="space-y-6">
      <SectionHeader
        title="Evidence Intelligence"
        subtitle="Chronological multi-source investigation separating Confirmed, Witness Reported, Sensor Reported, AI-Inferred, and Conflicting observations."
        action={
          <div className="flex flex-wrap gap-2">
            {selectedForLink.length > 0 && (
              <button
                type="button"
                onClick={() => void handleManualLink()}
                disabled={actionLoading}
                className="cc-btn-secondary text-xs py-2"
              >
                <Link2 className="h-4 w-4" /> Manual Link ({selectedForLink.length})
              </button>
            )}
            <button
              type="button"
              onClick={() => void handleRunFusion()}
              disabled={runningFusion}
              className="cc-btn-teal text-xs py-2"
            >
              <Play className="h-4 w-4" /> {runningFusion ? 'Running Correlation...' : 'Run Evidence Fusion'}
            </button>
          </div>
        }
      />

      <SafetyNoticeBanner
        title="Epistemic & Correlation Integrity"
        tone="blue"
        message="Correlation proposals require human approval before grouping incidents. Machine-generated CCTV inferences and witness accounts are never elevated automatically into confirmed clinical or crash facts."
      />

      {duplicateEvents.length > 0 && (
        <div className="rounded-xl border border-amber-200 bg-amber-50/70 px-4 py-3 flex flex-wrap items-center justify-between gap-2 text-xs text-amber-900">
          <span className="inline-flex items-center gap-2 font-semibold">
            <CopyCheck className="h-4 w-4 shrink-0" />
            Duplicate Detection Active: {duplicateEvents.length} deduplicated submission(s) preserved in audit registry.
          </span>
          <button
            type="button"
            onClick={() => setSourceGroupTab('CONFLICTS')}
            className="font-bold underline hover:text-amber-950"
          >
            Inspect duplicates
          </button>
        </div>
      )}

      {error && <ErrorState message={error} onRetry={() => void loadEvidenceAndFusion()} />}

      <div className="grid grid-cols-1 xl:grid-cols-12 gap-6 items-start">
        {/* Left: Structured Visual Timeline */}
        <Card className="xl:col-span-7 space-y-4">
          <div className="space-y-3">
            <h2 className="text-base font-bold text-deep-navy flex items-center gap-2">
              <Layers className="h-4 w-4 text-[#168C83]" />
              Evidence Timeline ({displayedEvents.length})
            </h2>
            <div className="flex flex-wrap gap-1.5" role="tablist" aria-label="Filter evidence by source">
              {filterLabels.map((tab) => (
                <button
                  key={tab.id}
                  type="button"
                  role="tab"
                  aria-selected={sourceGroupTab === tab.id}
                  onClick={() => setSourceGroupTab(tab.id)}
                  className={`rounded-xl px-2.5 py-1.5 text-xs font-semibold transition-colors ${
                    sourceGroupTab === tab.id
                      ? 'bg-deep-navy text-white'
                      : 'bg-[#F6F9FB] text-charcoal hover:bg-light-powder'
                  }`}
                >
                  {tab.label} ({groupedCounts[tab.id]})
                </button>
              ))}
            </div>
          </div>

          {displayedEvents.length === 0 ? (
            <EmptyState
              title="No Evidence Items in Category"
              description="Switch filters or ingest CCTV, IoT, or witness reports from Incidents or Simulation Lab."
            />
          ) : (
            <div className="space-y-3 max-h-[640px] overflow-y-auto pr-1">
              {displayedEvents.map((ev) => {
                const checked = selectedForLink.includes(ev.evidence_id);
                const epistemic = epistemicBadgeLabel(ev);
                const relatedInc = ev.linked_incident_id;
                const detail = rawDetailsMap[ev.evidence_id];
                return (
                  <div
                    key={ev.evidence_id}
                    className={`rounded-xl border p-4 transition-colors ${
                      checked
                        ? 'border-deep-navy bg-light-powder/40'
                        : 'border-[#E2ECF2] bg-[#FAFDFE]'
                    }`}
                  >
                    <div className="flex items-start justify-between gap-3">
                      <label className="flex items-start gap-2.5 cursor-pointer min-w-0">
                        <input
                          type="checkbox"
                          aria-label={`Select ${ev.evidence_id} for manual link`}
                          checked={checked}
                          onChange={(e) =>
                            setSelectedForLink((prev) =>
                              e.target.checked
                                ? [...prev, ev.evidence_id]
                                : prev.filter((id) => id !== ev.evidence_id)
                            )
                          }
                          className="mt-1 rounded border-powder-blue text-deep-navy"
                        />
                        <div className="min-w-0">
                          <div className="flex items-center gap-1.5 flex-wrap">
                            <StatusBadge label={ev.source_type} />
                            <StatusBadge label={epistemic} />
                            {ev.confidence != null && (
                              <span className="text-[11px] font-semibold text-charcoal/75">
                                {formatPercent(ev.confidence)} confidence
                              </span>
                            )}
                            {ev.is_simulation && <StatusBadge label="SIMULATION" tone="amber" />}
                            {relatedInc && (
                              <button
                                type="button"
                                onClick={() => openIncidentWorkspace(relatedInc, 'evidence')}
                                className="rounded-md bg-light-powder px-2 py-0.5 text-[11px] font-bold text-deep-navy hover:bg-powder-blue"
                              >
                                Incident #{relatedInc}
                              </button>
                            )}
                          </div>
                          <p className="text-sm text-deep-navy font-medium mt-1.5">
                            {ev.description || ev.event_category}
                          </p>
                        </div>
                      </label>
                      <span className="text-[11px] text-charcoal/65 shrink-0">
                        {formatUtcTimestamp(ev.event_timestamp)}
                      </span>
                    </div>

                    <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-xs">
                      <span className="text-[11px] text-charcoal/70 font-mono">
                        GPS: {formatCoords(ev.latitude, ev.longitude)}
                      </span>
                      <div className="flex items-center gap-1.5 flex-wrap">
                        <button
                          type="button"
                          onClick={() =>
                            setDialogState({
                              mode: 'review-status',
                              targetId: ev.evidence_id,
                              newStatus: 'VERIFIED',
                            })
                          }
                          className="rounded-lg border border-[#9CE0D9] bg-ops-teal-soft px-2.5 py-1 text-[11px] font-semibold text-[#116962] hover:bg-[#D4F5F0]"
                        >
                          Approve
                        </button>
                        <button
                          type="button"
                          onClick={() =>
                            setDialogState({
                              mode: 'review-status',
                              targetId: ev.evidence_id,
                              newStatus: 'CONFLICTING',
                            })
                          }
                          className="rounded-lg border border-amber-200 bg-amber-50 px-2.5 py-1 text-[11px] font-semibold text-amber-800 hover:bg-amber-100"
                        >
                          Flag Conflict
                        </button>
                        <button
                          type="button"
                          onClick={() =>
                            setDialogState({
                              mode: 'review-status',
                              targetId: ev.evidence_id,
                              newStatus: 'REJECTED',
                            })
                          }
                          className="rounded-lg border border-red-200 bg-red-50 px-2.5 py-1 text-[11px] font-semibold text-red-700 hover:bg-red-100"
                        >
                          Reject
                        </button>
                      </div>
                    </div>

                    <ExpandableDetail title="View original evidence details & metadata" className="mt-3">
                      <div className="text-xs text-charcoal/85 space-y-2 pt-1">
                        <p className="font-mono text-[11px]">
                          ID: {ev.evidence_id} · Status: {ev.processing_status} · Accuracy:{' '}
                          {ev.location_accuracy ? `±${ev.location_accuracy}m` : 'UNKNOWN'}
                          {ev.device_id ? ` · Device: ${ev.device_id}` : ''}
                        </p>
                        {!detail ? (
                          <button
                            type="button"
                            onClick={() => void handleInspectOriginal(ev.evidence_id)}
                            className="cc-btn-secondary text-[11px] py-1 px-2.5"
                          >
                            Load Original Source Record
                          </button>
                        ) : (
                          <pre className="rounded-lg bg-white border border-[#E2ECF2] p-2.5 text-[11px] font-mono overflow-x-auto max-h-48">
                            {JSON.stringify(detail, null, 2)}
                          </pre>
                        )}
                      </div>
                    </ExpandableDetail>
                  </div>
                );
              })}
            </div>
          )}
        </Card>

        {/* Right: Multi-Source Fusion & Conflict Resolution */}
        <Card className="xl:col-span-5 space-y-4">
          <div className="flex items-center justify-between flex-wrap gap-2">
            <h2 className="text-base font-bold text-deep-navy flex items-center gap-2">
              <GitMerge className="h-4 w-4 text-deep-navy" />
              Correlation Proposals ({replay?.proposals.length ?? 0})
            </h2>
            <div className="flex items-center gap-2 text-[11px]">
              <label className="inline-flex items-center gap-1 cursor-pointer text-ops-muted">
                <input
                  type="checkbox"
                  checked={showNoiseProposals}
                  onChange={(e) => setShowNoiseProposals(e.target.checked)}
                />
                Show Keep-Separate
              </label>
            </div>
          </div>

          {selectedProposalIds.length > 0 && (
            <div className="rounded-xl border border-ops-border bg-ops-elevated px-3 py-2 flex flex-wrap items-center justify-between gap-2 text-xs">
              <span className="font-semibold text-ops-text">{selectedProposalIds.length} selected</span>
              <div className="flex gap-1.5">
                <button
                  type="button"
                  disabled={actionLoading}
                  onClick={() => void handleBulkDecision('approve')}
                  className="cc-btn-teal py-1 px-2.5 text-[11px]"
                >
                  Bulk Approve
                </button>
                <button
                  type="button"
                  disabled={actionLoading}
                  onClick={() => void handleBulkDecision('reject')}
                  className="cc-btn-secondary py-1 px-2.5 text-[11px] text-red-700"
                >
                  Bulk Reject
                </button>
              </div>
            </div>
          )}

          {!replay || replay.proposals.length === 0 ? (
            <EmptyState
              title="No Correlation Proposals"
              description="Run Evidence Fusion to score cross-source geographic and temporal compatibility."
            />
          ) : (() => {
            const visibleProps = showNoiseProposals
              ? replay.proposals
              : replay.proposals.filter((p) => p.classification !== 'KEEP_SEPARATE');
            const displayProps = visibleProps.length > 0 ? visibleProps : replay.proposals;
            // Group collapsed near-identical proposals sharing exact classification + rounded score + approval status
            const buckets = new Map<string, FusionProposalRead[]>();
            for (const p of displayProps) {
              const key = `${p.classification}:${Math.round(p.match_score * 20)}:${p.approval_status}`;
              if (!buckets.has(key)) buckets.set(key, []);
              buckets.get(key)!.push(p);
            }
            const collapsedRows = Array.from(buckets.values());

            return (
              <>
                <div className="flex items-center justify-between text-[11px] text-ops-muted">
                  <span>Showing {showSimilarCollapsed ? collapsedRows.length : displayProps.length} proposal group(s)</span>
                  <button
                    type="button"
                    onClick={() => setShowSimilarCollapsed((s) => !s)}
                    className="font-semibold text-[#168C83] hover:underline"
                  >
                    {showSimilarCollapsed ? `Expand all (${displayProps.length})` : 'Collapse similar'}
                  </button>
                </div>

                <div className="space-y-2 max-h-60 overflow-y-auto pr-1">
                  {(showSimilarCollapsed ? collapsedRows.map((g) => ({ head: g[0], similar: g.length - 1 })) : displayProps.map((p) => ({ head: p, similar: 0 }))).map(
                    ({ head: prop, similar }) => {
                      const active = selectedProposal?.proposal_id === prop.proposal_id;
                      const boxChecked = selectedProposalIds.includes(prop.proposal_id);
                      const isPending = prop.approval_status.includes('PENDING') || prop.approval_status === 'MANUAL_REVIEW';
                      return (
                        <div
                          key={prop.proposal_id}
                          onClick={() => setSelectedProposal(prop)}
                          className={`cursor-pointer rounded-xl border p-3 transition-all ${
                            active
                              ? 'border-[#168C83] bg-light-powder/55'
                              : 'border-[#E2ECF2] bg-white hover:bg-[#F6F9FB]'
                          }`}
                        >
                          <div className="flex items-center justify-between gap-2">
                            <div className="flex items-center gap-2 min-w-0">
                              {isPending && (
                                <input
                                  type="checkbox"
                                  checked={boxChecked}
                                  aria-label={`Select proposal ${prop.proposal_id}`}
                                  onClick={(e) => e.stopPropagation()}
                                  onChange={(e) =>
                                    setSelectedProposalIds((prev) =>
                                      e.target.checked
                                        ? [...prev, prop.proposal_id]
                                        : prev.filter((id) => id !== prop.proposal_id)
                                    )
                                  }
                                />
                              )}
                              <span className="text-xs font-bold text-deep-navy truncate">
                                {Array.from(new Set(prop.contributing_evidences.map((c) => c.source_type))).join(' + ')} ·{' '}
                                {formatPercent(prop.match_score)}
                              </span>
                            </div>
                            <div className="flex items-center gap-1 shrink-0">
                              {similar > 0 && (
                                <span className="rounded-md bg-ops-elevated px-1.5 py-0.5 text-[10px] font-bold text-ops-muted">
                                  +{similar} similar
                                </span>
                              )}
                              <StatusBadge label={prop.approval_status} />
                            </div>
                          </div>
                          <p className="text-[11px] text-charcoal/70 mt-1">
                            {prop.contributing_evidences.length} items · {prop.classification.replace(/_/g, ' ')}
                          </p>
                        </div>
                      );
                    }
                  )}
                </div>

                {selectedProposal && (
                  <div className="rounded-2xl border border-[#E2ECF2] bg-[#FAFDFE] p-4 space-y-3">
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <p className="text-sm font-bold text-deep-navy">
                          Correlation Score: {formatPercent(selectedProposal.match_score)}
                        </p>
                        <p className="text-xs text-charcoal/75">{selectedProposal.classification.replace(/_/g, ' ')}</p>
                      </div>
                      <StatusBadge label={selectedProposal.approval_status} />
                    </div>

                    {/* Side-by-Side Source Comparison */}
                    {selectedProposal.contributing_evidences.length >= 2 && (
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-[11px]">
                        {selectedProposal.contributing_evidences.slice(0, 2).map((ce, idx) => (
                          <div key={ce.evidence_id} className="rounded-lg border border-ops-border bg-ops-surface p-2.5">
                            <p className="font-bold text-ops-text">
                              Source {idx === 0 ? 'A' : 'B'}: {ce.source_type}
                            </p>
                            <p className="text-ops-muted font-mono truncate">{ce.evidence_id}</p>
                            <p className="text-ops-muted mt-0.5">{ce.event_category}</p>
                          </div>
                        ))}
                      </div>
                    )}

                  {selectedProposal.conflicting_observations.length > 0 && (
                    <div className="rounded-xl border border-red-200 bg-red-50/80 p-3 text-xs text-red-900">
                      <p className="font-bold flex items-center gap-1.5">
                        <AlertTriangle className="h-4 w-4 text-red-700" /> Conflicting Observations
                      </p>
                      <ul className="mt-1 space-y-0.5 list-disc pl-4">
                        {selectedProposal.conflicting_observations.map((c, idx) => (
                          <li key={idx}>{typeof c === 'string' ? c : JSON.stringify(c)}</li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {selectedProposal.missing_information.length > 0 && (
                    <div className="rounded-xl border border-amber-200 bg-amber-50/80 p-3 text-xs text-amber-900">
                      <p className="font-bold flex items-center gap-1.5">
                        <ShieldAlert className="h-4 w-4" /> Missing Correlation Fields
                      </p>
                      <p className="mt-0.5">{selectedProposal.missing_information.join(', ')}</p>
                    </div>
                  )}

                  <ExpandableDetail title="Technical scoring weights & explanation JSON">
                    <div className="text-xs text-charcoal/85 space-y-2 pt-1">
                      <ul className="space-y-1 list-disc pl-4">
                        {(selectedProposal.matching_explanation?.increasing_factors || []).map((f, i) => (
                          <li key={`inc-${i}`}>{f}</li>
                        ))}
                        {(selectedProposal.matching_explanation?.decreasing_factors || []).map((f, i) => (
                          <li key={`red-${i}`} className="text-amber-800">
                            Penalty: {f}
                          </li>
                        ))}
                      </ul>
                      <pre className="rounded-lg bg-white border border-[#E2ECF2] p-2 text-[11px] font-mono overflow-x-auto">
                        {JSON.stringify(selectedProposal.matching_explanation || {}, null, 2)}
                      </pre>
                    </div>
                  </ExpandableDetail>

                  <div className="pt-2 border-t border-[#E2ECF2] flex flex-wrap gap-2">
                    {selectedProposal.approval_status === 'PENDING_REVIEW' && (
                      <>
                        <button
                          type="button"
                          onClick={() =>
                            setDialogState({ mode: 'approve', targetId: selectedProposal.proposal_id })
                          }
                          className="cc-btn-teal text-xs py-2 flex-1"
                        >
                          <CheckCircle2 className="h-3.5 w-3.5" /> Approve Match
                        </button>
                        <button
                          type="button"
                          onClick={() =>
                            setDialogState({ mode: 'reject', targetId: selectedProposal.proposal_id })
                          }
                          className="cc-btn-secondary border-red-200 text-red-700 hover:bg-red-50 text-xs py-2"
                        >
                          <XCircle className="h-3.5 w-3.5" /> Reject
                        </button>
                      </>
                    )}
                    {(() => {
                      const linkedIncId = selectedProposal.fusion_group_id
                        ? replay.groups.find((g) => g.group_id === selectedProposal.fusion_group_id)?.incident_id ??
                          null
                        : null;
                      return linkedIncId ? (
                        <button
                          type="button"
                          onClick={() =>
                            setDialogState({
                              mode: 'unmerge',
                              targetId: selectedProposal.proposal_id,
                              incidentId: linkedIncId,
                            })
                          }
                          className="cc-btn-secondary text-xs py-2"
                        >
                          <Split className="h-3.5 w-3.5" /> Unmerge Incident #{linkedIncId}
                        </button>
                      ) : null;
                    })()}
                  </div>
                  </div>
                )}
              </>
            );
          })()}
        </Card>
      </div>

      <ConfirmDialog
        open={dialogState.mode !== null}
        title={
          dialogState.mode === 'approve'
            ? 'Approve Evidence Correlation Proposal'
            : dialogState.mode === 'reject'
              ? 'Reject Correlation Proposal'
              : dialogState.mode === 'unmerge'
                ? 'Unmerge Incident Evidence'
                : `Update Evidence Status -> ${dialogState.newStatus}`
        }
        description="This human reviewer action writes a permanent entry to AuditLog (requires authorized X-Admin-Token in Settings)."
        confirmLabel="Confirm Decision"
        tone={dialogState.mode === 'reject' || dialogState.newStatus === 'REJECTED' ? 'red' : 'navy'}
        requireReason
        loading={actionLoading}
        onCancel={() => setDialogState({ mode: null, targetId: '' })}
        onConfirm={handleConfirmAction}
      />
    </div>
  );
}
