'use client';

import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { BarChart3, RefreshCw } from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Pie,
  PieChart,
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
  DispatchRecordRead,
  EvidencePublicRead,
  FusionReplayResponse,
  HospitalRead,
} from '@/types/crashcare';
import { Card, SectionHeader } from '@/components/ui/Card';
import { EmptyState, ErrorState, LoadingState } from '@/components/ui/StateBanner';
import { StatusBadge } from '@/components/ui/StatusBadge';

export function AnalyticsView() {
  const { incidents, summary, refreshNonce } = useCommandCentre();
  const [events, setEvents] = useState<EvidencePublicRead[]>([]);
  const [ambulances, setAmbulances] = useState<AmbulanceRead[]>([]);
  const [hospitals, setHospitals] = useState<HospitalRead[]>([]);
  const [dispatches, setDispatches] = useState<DispatchRecordRead[]>([]);
  const [replay, setReplay] = useState<FusionReplayResponse | null>(null);
  const [morthStats, setMorthStats] = useState<AccidentStatisticsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadAnalytics = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [ev, amb, hosp, disp, rep, morth] = await Promise.all([
        crashcareService.listEvents({ limit: 300 }),
        crashcareService.listAmbulances(),
        crashcareService.listHospitals(),
        crashcareService.listDispatches(),
        crashcareService.getFusionReplay(),
        crashcareService.getAccidentStatistics().catch(() => null),
      ]);
      setEvents(ev.items);
      setAmbulances(amb);
      setHospitals(hosp);
      setDispatches(disp);
      setReplay(rep);
      setMorthStats(morth);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load analytics metrics');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadAnalytics();
  }, [loadAnalytics, refreshNonce]);

  const evidenceMixData = useMemo(() => {
    const counts = { CCTV: 0, IOT: 0, WITNESS: 0 };
    events.forEach((e) => {
      if (e.source_type === 'CCTV') counts.CCTV += 1;
      else if (e.source_type === 'IOT') counts.IOT += 1;
      else if (e.source_type === 'WITNESS') counts.WITNESS += 1;
    });
    return [
      { name: 'CCTV', value: counts.CCTV, fill: '#38BDF8' },
      { name: 'IoT Telemetry', value: counts.IOT, fill: '#14B8A6' },
      { name: 'Witness', value: counts.WITNESS, fill: '#818CF8' },
    ];
  }, [events]);

  const verificationOutcomeData = useMemo(() => {
    const map: Record<string, number> = {};
    events.forEach((e) => {
      const st = e.processing_status || 'UNKNOWN';
      map[st] = (map[st] || 0) + 1;
    });
    return Object.entries(map).map(([status, count]) => ({ status, count }));
  }, [events]);

  const ambulanceData = useMemo(() => {
    const cats = ['BLS', 'ALS', 'CCT'];
    return cats.map((cat) => ({
      category: cat,
      Available: ambulances.filter((a) => a.category === cat && a.availability === 'AVAILABLE').length,
      ReservedOrOther: ambulances.filter((a) => a.category === cat && a.availability !== 'AVAILABLE').length,
    }));
  }, [ambulances]);

  const workflowData = useMemo(
    () => [
      { stage: 'Approved Incidents', count: incidents.length },
      { stage: 'Verified Evidence', count: events.filter((e) => e.processing_status === 'VERIFIED').length },
      { stage: 'Active Dispatches', count: dispatches.length },
      { stage: 'Verified Hospitals', count: hospitals.filter((h) => h.readiness_status === 'VERIFIED_AVAILABLE').length },
    ],
    [incidents, events, dispatches, hospitals]
  );

  const decisionMetrics = useMemo(() => {
    const verifiedHospCount = hospitals.filter((h) => h.readiness_status === 'VERIFIED_AVAILABLE').length;
    const hospRate = hospitals.length > 0 ? Math.round((verifiedHospCount / hospitals.length) * 100) : 0;
    const reviewedProps = (replay?.proposals || []).filter((p) => p.approval_status !== 'PENDING');
    const approvedProps = reviewedProps.filter((p) => p.approval_status === 'APPROVED');
    const approvalPrecision =
      reviewedProps.length > 0 ? Math.round((approvedProps.length / reviewedProps.length) * 100) : null;
    const conflictCount = events.filter((e) => e.processing_status === 'CONFLICTING').length;
    const conflictRate = events.length > 0 ? Math.round((conflictCount / events.length) * 100) : 0;
    return { hospRate, verifiedHospCount, approvalPrecision, approvedCount: approvedProps.length, conflictCount, conflictRate };
  }, [hospitals, replay, events]);

  const incidentPriorityData = useMemo(() => {
    const counts: Record<string, number> = { CRITICAL: 0, HIGH: 0, MEDIUM: 0, LOW: 0 };
    incidents.forEach((inc) => {
      const p = inc.priority.toUpperCase();
      counts[p] = (counts[p] || 0) + 1;
    });
    return Object.entries(counts).map(([priority, count]) => ({ priority, count }));
  }, [incidents]);

  const hospitalReadinessData = useMemo(() => {
    const map: Record<string, number> = {};
    hospitals.forEach((h) => {
      const key = h.readiness_status || 'UNKNOWN';
      map[key] = (map[key] || 0) + 1;
    });
    return Object.entries(map).map(([status, count]) => ({
      status: status.replace(/_/g, ' '),
      count,
    }));
  }, [hospitals]);

  if (loading && !summary) {
    return <LoadingState message="Computing operational analytics from SQLite..." />;
  }

  if (error) {
    return <ErrorState message={error} onRetry={() => void loadAnalytics()} />;
  }

  return (
    <div className="space-y-6">
      <SectionHeader
        title="Platform Analytics & Historical Context"
        subtitle="Every chart reflects actual SQLite records alongside labeled MoRTH 2022 historical baseline statistics."
        action={
          <button type="button" onClick={() => void loadAnalytics()} className="cc-btn-secondary text-xs py-2">
            <RefreshCw className="h-3.5 w-3.5" /> Refresh Charts
          </button>
        }
      />

      {/* Decision-Quality Metrics Strip */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <Card className="p-4">
          <p className="text-[11px] font-bold uppercase tracking-wider text-ops-muted">Verified Hospital Ratio</p>
          <p className="text-2xl font-bold text-[#168C83] mt-1 tabular-nums">{decisionMetrics.hospRate}%</p>
          <p className="text-xs text-ops-muted mt-0.5">
            {decisionMetrics.verifiedHospCount} of {hospitals.length} registered facilities holding fresh verification
          </p>
        </Card>
        <Card className="p-4">
          <p className="text-[11px] font-bold uppercase tracking-wider text-ops-muted">Fusion Review Acceptance</p>
          <p className="text-2xl font-bold text-ops-text mt-1 tabular-nums">
            {decisionMetrics.approvalPrecision !== null ? `${decisionMetrics.approvalPrecision}%` : 'Pending'}
          </p>
          <p className="text-xs text-ops-muted mt-0.5">
            {decisionMetrics.approvedCount} approved out of reviewed pairs ({replay?.proposals.length ?? 0} stored proposals)
          </p>
        </Card>
        <Card className="p-4">
          <p className="text-[11px] font-bold uppercase tracking-wider text-ops-muted">Conflict Preservation Rate</p>
          <p className="text-2xl font-bold text-amber-600 dark:text-amber-300 mt-1 tabular-nums">{decisionMetrics.conflictRate}%</p>
          <p className="text-xs text-ops-muted mt-0.5">
            {decisionMetrics.conflictCount} conflicting evidence record(s) visibly quarantined
          </p>
        </Card>
      </div>

      {/* Charts Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <Card>
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-sm font-bold text-deep-navy">Evidence Source Distribution</h3>
            <StatusBadge label="SQLite Live" tone="navy" />
          </div>
          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie
                  data={evidenceMixData}
                  dataKey="value"
                  nameKey="name"
                  cx="50%"
                  cy="45%"
                  outerRadius={76}
                  label={({ name, percent }) => `${name} (${Math.round((percent || 0) * 100)}%)`}
                >
                  {evidenceMixData.map((item, i) => (
                    <Cell key={i} fill={item.fill} />
                  ))}
                </Pie>
                <Legend verticalAlign="bottom" height={28} />
                <Tooltip cursor={{ fill: 'rgba(148, 163, 184, 0.12)' }} contentStyle={{ borderRadius: '10px', borderColor: 'var(--ops-border)', backgroundColor: 'var(--ops-surface)', color: 'var(--ops-text)', fontSize: 12 }} />
              </PieChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <Card>
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-sm font-bold text-deep-navy">Evidence Verification Outcomes</h3>
            <StatusBadge label="Audit Driven" tone="teal" />
          </div>
          <div className="h-56 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={verificationOutcomeData} margin={{ top: 8, right: 12, left: -12, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#64748B" strokeOpacity={0.25} />
                <XAxis dataKey="status" tick={{ fill: '#94A3B8', fontSize: 11 }} />
                <YAxis allowDecimals={false} tick={{ fill: '#94A3B8', fontSize: 11 }} />
                <Tooltip cursor={{ fill: 'rgba(148, 163, 184, 0.12)' }} contentStyle={{ borderRadius: '10px', borderColor: 'var(--ops-border)', backgroundColor: 'var(--ops-surface)', color: 'var(--ops-text)', fontSize: 12 }} />
                <Bar dataKey="count" fill="#14B8A6" radius={[6, 6, 0, 0]} name="Items" />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <Card>
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-sm font-bold text-deep-navy">Ambulance Fleet Eligibility by Tier</h3>
            <StatusBadge label="SIMULATION" tone="amber" />
          </div>
          <div className="h-56 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={ambulanceData} margin={{ top: 8, right: 12, left: -12, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#64748B" strokeOpacity={0.25} />
                <XAxis dataKey="category" tick={{ fill: '#94A3B8', fontSize: 11 }} />
                <YAxis allowDecimals={false} tick={{ fill: '#94A3B8', fontSize: 11 }} />
                <Tooltip cursor={{ fill: 'rgba(148, 163, 184, 0.12)' }} contentStyle={{ borderRadius: '10px', borderColor: 'var(--ops-border)', backgroundColor: 'var(--ops-surface)', color: 'var(--ops-text)', fontSize: 12 }} />
                <Bar dataKey="Available" fill="#14B8A6" radius={[5, 5, 0, 0]} />
                <Bar dataKey="ReservedOrOther" fill="#94A3B8" radius={[5, 5, 0, 0]} name="Reserved / Unavailable" />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <Card>
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-sm font-bold text-deep-navy">Response Workflow Funnel</h3>
            <StatusBadge label="End-to-End DB" tone="navy" />
          </div>
          <div className="h-56 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={workflowData} margin={{ top: 8, right: 12, left: -12, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#64748B" strokeOpacity={0.25} />
                <XAxis dataKey="stage" tick={{ fill: '#94A3B8', fontSize: 10.5 }} />
                <YAxis allowDecimals={false} tick={{ fill: '#94A3B8', fontSize: 11 }} />
                <Tooltip cursor={{ fill: 'rgba(148, 163, 184, 0.12)' }} contentStyle={{ borderRadius: '10px', borderColor: 'var(--ops-border)', backgroundColor: 'var(--ops-surface)', color: 'var(--ops-text)', fontSize: 12 }} />
                <Bar dataKey="count" fill="#38BDF8" radius={[6, 6, 0, 0]} name="Records" />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <Card>
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-sm font-bold text-deep-navy">Incident Priority Distribution</h3>
            <StatusBadge label={incidents.some((i) => i.simulation_mode) ? 'SIMULATION + LIVE' : 'LIVE DB'} tone="amber" />
          </div>
          <div className="h-56 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={incidentPriorityData} margin={{ top: 8, right: 12, left: -12, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#64748B" strokeOpacity={0.25} />
                <XAxis dataKey="priority" tick={{ fill: '#94A3B8', fontSize: 11 }} />
                <YAxis allowDecimals={false} tick={{ fill: '#94A3B8', fontSize: 11 }} />
                <Tooltip cursor={{ fill: 'rgba(148, 163, 184, 0.12)' }} contentStyle={{ borderRadius: '10px', borderColor: 'var(--ops-border)', backgroundColor: 'var(--ops-surface)', color: 'var(--ops-text)', fontSize: 12 }} />
                <Bar dataKey="count" fill="#60A5FA" radius={[6, 6, 0, 0]} name="Incidents" />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <Card>
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-sm font-bold text-deep-navy">Hospital Verification Status</h3>
            <StatusBadge label="Clinical Registry" tone="teal" />
          </div>
          <div className="h-56 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={hospitalReadinessData} margin={{ top: 8, right: 12, left: -12, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#64748B" strokeOpacity={0.25} />
                <XAxis dataKey="status" tick={{ fill: '#94A3B8', fontSize: 10 }} />
                <YAxis allowDecimals={false} tick={{ fill: '#94A3B8', fontSize: 11 }} />
                <Tooltip cursor={{ fill: 'rgba(148, 163, 184, 0.12)' }} contentStyle={{ borderRadius: '10px', borderColor: 'var(--ops-border)', backgroundColor: 'var(--ops-surface)', color: 'var(--ops-text)', fontSize: 12 }} />
                <Bar dataKey="count" fill="#2DD4BF" radius={[6, 6, 0, 0]} name="Hospitals" />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>
      </div>

      {/* Historical Road Accident Data (MoRTH 2022) */}
      <Card>
        <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
          <div className="flex items-center gap-2 flex-wrap">
            <BarChart3 className="h-4 w-4 text-deep-navy" />
            <h3 className="text-base font-bold text-deep-navy">
              Indian Road Accident Historical Benchmark (MoRTH 2022)
            </h3>
            <StatusBadge label="Historical statistics — MoRTH" tone="slate" />
            <StatusBadge label="NOT REAL-TIME ALERTS" tone="amber" />
          </div>
        </div>

        {!morthStats || morthStats.records.length === 0 ? (
          <EmptyState
            title="No Historical MoRTH Data Loaded"
            description="Refresh external datasets in Settings to load the MoRTH 2022 CSV baseline."
          />
        ) : (
          <div className="space-y-4">
            <p className="text-xs text-charcoal/75">{morthStats.disclaimer}</p>
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-xs">
                <thead>
                  <tr className="border-b border-[#DCEAF1] bg-[#FAFDFE] text-[11px] font-bold uppercase text-charcoal/70">
                    <th className="py-2.5 px-3">State / UT</th>
                    <th className="py-2.5 px-3">Year</th>
                    <th className="py-2.5 px-3">Total Accidents</th>
                    <th className="py-2.5 px-3">Fatalities</th>
                    <th className="py-2.5 px-3">Severity / 100 Crashes</th>
                    <th className="py-2.5 px-3">Primary Factor</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#DCEAF1]">
                  {morthStats.records.map((rec) => (
                    <tr key={rec.id} className="hover:bg-[#F8FBFD]">
                      <td className="py-2.5 px-3 font-bold text-deep-navy">{rec.state_ut}</td>
                      <td className="py-2.5 px-3">{rec.year}</td>
                      <td className="py-2.5 px-3 font-mono">{rec.total_accidents.toLocaleString()}</td>
                      <td className="py-2.5 px-3 font-mono text-red-700">{rec.persons_killed.toLocaleString()}</td>
                      <td className="py-2.5 px-3 font-mono">{rec.severity_per_100 ?? 'N/A'}</td>
                      <td className="py-2.5 px-3 text-charcoal/80">{rec.primary_cause || rec.road_category}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </Card>
    </div>
  );
}
