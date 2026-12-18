'use client';

import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { ChevronDown, Download, FileClock, Filter, Search } from 'lucide-react';
import { useCommandCentre } from '@/context/CommandCentreContext';
import { crashcareService } from '@/services/crashcareService';
import { formatUtcTimestamp } from '@/utils/formatters';
import { Card, SectionHeader } from '@/components/ui/Card';
import { EmptyState, ErrorState, LoadingState, SafetyNoticeBanner } from '@/components/ui/StateBanner';
import { StatusBadge } from '@/components/ui/StatusBadge';

interface ConsolidatedAuditRow {
  id: string;
  domain: 'FUSION' | 'DISPATCH' | 'HOSPITAL';
  entityRef: string;
  incidentId?: number | null;
  action: string;
  actor: string;
  details: string;
  timestamp: string;
}

export function AuditTrailView() {
  const { summary, incidents, refreshNonce, openIncidentWorkspace } = useCommandCentre();
  const [rows, setRows] = useState<ConsolidatedAuditRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [domainFilter, setDomainFilter] = useState<'ALL' | 'FUSION' | 'DISPATCH' | 'HOSPITAL'>('ALL');
  const [search, setSearch] = useState('');
  const [expandedRowId, setExpandedRowId] = useState<string | null>(null);

  const loadAuditSources = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [replay, dispatches, ambulances] = await Promise.all([
        crashcareService.getFusionReplay(),
        crashcareService.listDispatches(),
        crashcareService.listAmbulances(),
      ]);

      const collected: ConsolidatedAuditRow[] = [];

      const groupIncidentMap = new Map<string, number>();
      for (const g of replay.groups) {
        if (g.incident_id != null) groupIncidentMap.set(g.group_id, g.incident_id);
      }

      for (const prop of replay.proposals) {
        if (prop.human_reviewer_decision) {
          const dec = prop.human_reviewer_decision;
          collected.push({
            id: `fus-${prop.proposal_id}`,
            domain: 'FUSION',
            entityRef: `Proposal ${prop.proposal_id.slice(0, 10)}`,
            incidentId:
              dec.resulting_incident_id ??
              (prop.fusion_group_id ? (groupIncidentMap.get(prop.fusion_group_id) ?? null) : null),
            action: dec.decision,
            actor: dec.decided_by || dec.actor || 'authorized_reviewer',
            details: dec.reason || 'Fusion proposal decision',
            timestamp: dec.timestamp || dec.created_at || prop.created_at,
          });
        }
      }

      const ambHistories = await Promise.all(
        ambulances.slice(0, 12).map((a) => crashcareService.getAmbulanceHistory(a.id).catch(() => null))
      );
      for (const h of ambHistories) {
        if (!h) continue;
        for (let idx = 0; idx < h.dispatch_audit_history.length; idx++) {
          const item = h.dispatch_audit_history[idx];
          collected.push({
            id: `amb-${h.ambulance_id}-${idx}`,
            domain: 'DISPATCH',
            entityRef: `${h.vehicle_registration} (Dispatch ${String(item.dispatch_id || '').slice(0, 8)})`,
            incidentId: typeof item.incident_id === 'number' ? item.incident_id : null,
            action: String(item.action || 'STATUS_CHANGE'),
            actor: String(item.actor || 'system'),
            details: String(item.notes || `${item.previous_status || ''} -> ${item.new_status || ''}`),
            timestamp: String(item.created_at || item.timestamp || new Date().toISOString()),
          });
        }
      }

      if (ambHistories.every((h) => !h || h.dispatch_audit_history.length === 0)) {
        for (const d of dispatches) {
          collected.push({
            id: `disp-${d.id}`,
            domain: 'DISPATCH',
            entityRef: `Dispatch ${d.id.slice(0, 8)}`,
            incidentId: d.incident_id,
            action: d.status,
            actor: d.approved_by || d.cancelled_by || d.requested_by || 'system',
            details: d.cancellation_reason || `Ambulance #${d.ambulance_id ?? d.recommended_ambulance_id ?? 'Unassigned'}`,
            timestamp: d.updated_at,
          });
        }
      }

      const topIncidents = incidents.slice(0, 8);
      const hospHands = await Promise.all(
        topIncidents.map((inc) => crashcareService.getHospitalHandover(inc.id).catch(() => null))
      );
      for (let i = 0; i < topIncidents.length; i++) {
        const hh = hospHands[i];
        if (!hh) continue;
        const hc = hh.hospital_coordination as Record<string, unknown> | undefined;
        if (hc?.pre_alert_id) {
          collected.push({
            id: `hosp-alert-${String(hc.pre_alert_id)}`,
            domain: 'HOSPITAL',
            entityRef: `${String(
              hc.selected_hospital_name ||
                (hc.selected_hospital_id ? `Hospital #${String(hc.selected_hospital_id)}` : 'Hospital Selection Cleared')
            )}`,
            incidentId: topIncidents[i].id,
            action: `PRE_ALERT_${String(hc.pre_alert_status || 'UPDATED')}`,
            actor: 'dispatcher / hospital',
            details: `Coordination: ${String(hc.coordination_status || '')}`,
            timestamp: topIncidents[i].updated_at,
          });
        }
        const decs = (hc?.dispatcher_decisions as Array<Record<string, unknown>>) || [];
        for (let idx = 0; idx < decs.length; idx++) {
          const dec = decs[idx];
          collected.push({
            id: `hosp-dec-${topIncidents[i].id}-${idx}`,
            domain: 'HOSPITAL',
            entityRef: String(hc?.selected_hospital_name || 'Hospital Recommendation'),
            incidentId: topIncidents[i].id,
            action: String(dec.decision_type || 'DECISION'),
            actor: String(dec.decided_by || 'authorized_reviewer'),
            details: String(dec.reason || ''),
            timestamp: String(dec.decided_at || topIncidents[i].updated_at),
          });
        }
      }

      collected.sort((a, b) => new Date(b.timestamp).getTime() - new Date(a.timestamp).getTime());
      setRows(collected);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to fetch audit trail');
    } finally {
      setLoading(false);
    }
  }, [incidents]);

  useEffect(() => {
    void loadAuditSources();
  }, [loadAuditSources, refreshNonce]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return rows.filter((r) => {
      if (domainFilter !== 'ALL' && r.domain !== domainFilter) return false;
      if (!q) return true;
      return (
        r.action.toLowerCase().includes(q) ||
        r.actor.toLowerCase().includes(q) ||
        r.details.toLowerCase().includes(q) ||
        r.entityRef.toLowerCase().includes(q) ||
        String(r.incidentId || '').includes(q)
      );
    });
  }, [rows, domainFilter, search]);

  return (
    <div className="space-y-6">
      <SectionHeader
        title="Audit & History"
        subtitle={`Chronological human & system decision ledger across Evidence Fusion, Ambulance Dispatch, and Hospital Pre-Alerts (${summary?.total_audit_logs ?? 0} total DB records).`}
        action={
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => {
                const headers = ['timestamp', 'domain', 'incidentId', 'action', 'actor', 'entityRef', 'details'];
                const csv = [
                  headers.join(','),
                  ...filtered.map((r) =>
                    [
                      r.timestamp,
                      r.domain,
                      r.incidentId ?? '',
                      r.action,
                      r.actor,
                      `"${r.entityRef.replace(/"/g, '""')}"`,
                      `"${r.details.replace(/"/g, '""')}"`,
                    ].join(',')
                  ),
                ].join('\n');
                const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' });
                const url = URL.createObjectURL(blob);
                const a = document.createElement('a');
                a.href = url;
                a.download = `crashcare-audit-log-${Date.now()}.csv`;
                a.click();
                URL.revokeObjectURL(url);
              }}
              className="cc-btn-secondary text-xs py-1.5"
            >
              <Download className="h-3.5 w-3.5" /> Export CSV
            </button>
            <button
              type="button"
              onClick={() => {
                const blob = new Blob([JSON.stringify(filtered, null, 2)], { type: 'application/json' });
                const url = URL.createObjectURL(blob);
                const a = document.createElement('a');
                a.href = url;
                a.download = `crashcare-audit-log-${Date.now()}.json`;
                a.click();
                URL.revokeObjectURL(url);
              }}
              className="cc-btn-secondary text-xs py-1.5"
            >
              <Download className="h-3.5 w-3.5" /> Export JSON
            </button>
          </div>
        }
      />

      <SafetyNoticeBanner
        title="Accountable Human-in-the-Loop Ledger"
        tone="blue"
        message="Every proposal approval, rejection, clinical override, ambulance reservation, and destination decision records the actor, timestamp, and reason."
      />

      {error && <ErrorState message={error} onRetry={() => void loadAuditSources()} />}

      <Card className="p-0 overflow-hidden">
        <div className="p-4 border-b border-[#DCEAF1] flex flex-wrap items-center justify-between gap-3">
          <div className="relative w-full sm:w-72">
            <Search className="h-4 w-4 text-charcoal/50 absolute left-3 top-2.5" />
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search action, actor, incident..."
              className="cc-input pl-9 text-xs py-1.5"
            />
          </div>
          <div className="flex items-center gap-1.5 flex-wrap">
            <Filter className="h-3.5 w-3.5 text-charcoal/60 mr-1" />
            {(['ALL', 'FUSION', 'DISPATCH', 'HOSPITAL'] as const).map((tab) => (
              <button
                key={tab}
                type="button"
                onClick={() => setDomainFilter(tab)}
                className={`rounded-lg px-2.5 py-1 text-xs font-semibold transition-colors ${
                  domainFilter === tab
                    ? 'bg-deep-navy text-white'
                    : 'bg-[#F4F9FC] text-charcoal hover:bg-light-powder'
                }`}
              >
                {tab}
              </button>
            ))}
          </div>
        </div>

        {loading && rows.length === 0 ? (
          <div className="p-6">
            <LoadingState message="Assembling chronological audit trail..." />
          </div>
        ) : filtered.length === 0 ? (
          <div className="p-6">
            <EmptyState
              title="No Audit Records Match"
              description="Execute approvals, dispatches, or hospital pre-alerts to inspect immutable decision records."
            />
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="border-b border-[#DCEAF1] bg-[#FAFDFE] text-[11px] font-bold uppercase text-charcoal/70">
                  <th className="py-3 px-4">Timestamp</th>
                  <th className="py-3 px-4">Source Domain</th>
                  <th className="py-3 px-4">Incident</th>
                  <th className="py-3 px-4">Action / Result</th>
                  <th className="py-3 px-4">Actor / System</th>
                  <th className="py-3 px-4">Decision & Entity Details</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#DCEAF1]">
                {filtered.map((row) => {
                  const isExp = expandedRowId === row.id;
                  return (
                    <React.Fragment key={row.id}>
                      <tr
                        onClick={() => setExpandedRowId((cur) => (cur === row.id ? null : row.id))}
                        className="hover:bg-[#FAFDFE] cursor-pointer"
                      >
                        <td className="py-3 px-4 text-charcoal/70 whitespace-nowrap font-mono text-[11px]">
                          <span className="inline-flex items-center gap-1">
                            <ChevronDown className={`h-3.5 w-3.5 transition-transform ${isExp ? 'rotate-180' : ''}`} />
                            <FileClock className="h-3.5 w-3.5 text-charcoal/50" />
                            {formatUtcTimestamp(row.timestamp)}
                          </span>
                        </td>
                        <td className="py-3 px-4">
                          <StatusBadge label={row.domain} tone="navy" />
                        </td>
                        <td className="py-3 px-4">
                          {row.incidentId ? (
                            <button
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation();
                                openIncidentWorkspace(row.incidentId!, 'audit');
                              }}
                              className="rounded-md bg-light-powder px-2 py-0.5 font-bold text-deep-navy hover:bg-powder-blue"
                            >
                              #{row.incidentId}
                            </button>
                          ) : (
                            <span className="text-charcoal/55">—</span>
                          )}
                        </td>
                        <td className="py-3 px-4">
                          <StatusBadge label={row.action} />
                        </td>
                        <td className="py-3 px-4 font-semibold text-deep-navy">{row.actor}</td>
                        <td className="py-3 px-4 max-w-md">
                          <p className="font-semibold text-deep-navy">{row.entityRef}</p>
                          <p className="text-charcoal/75 line-clamp-1">{row.details}</p>
                        </td>
                      </tr>
                      {isExp && (
                        <tr className="bg-ops-elevated/40">
                          <td colSpan={6} className="px-6 py-3 text-xs text-ops-text">
                            <p className="font-bold text-[11px] uppercase tracking-wider text-ops-muted mb-1">
                              Full Rationale &amp; Context
                            </p>
                            <p className="whitespace-pre-wrap">{row.details}</p>
                          </td>
                        </tr>
                      )}
                    </React.Fragment>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}
