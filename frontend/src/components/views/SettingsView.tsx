'use client';

import React, { useEffect, useState } from 'react';
import { CheckCircle2, Database, KeyRound, RefreshCw, Server, ShieldCheck } from 'lucide-react';
import { useCommandCentre } from '@/context/CommandCentreContext';
import { crashcareService } from '@/services/crashcareService';
import type { DataProvenanceResponse } from '@/types/crashcare';
import {
  getDefaultApiBaseUrl,
  getReviewerToken,
  probeBackendConnection,
  setCustomApiBaseUrl,
  type BackendConnectionDiagnostics,
} from '@/services/apiClient';
import { formatUtcTimestamp } from '@/utils/formatters';
import { Card, SectionHeader } from '@/components/ui/Card';
import { SafetyNoticeBanner } from '@/components/ui/StateBanner';
import { StatusBadge } from '@/components/ui/StatusBadge';

export function SettingsView() {
  const {
    apiBaseUrl,
    health,
    summary,
    reviewerTokenPresent,
    updateReviewerToken,
    refreshGlobalState,
    pushToast,
  } = useCommandCentre();

  const [urlInput, setUrlInput] = useState(apiBaseUrl);
  const [tokenInput, setTokenInput] = useState(getReviewerToken());
  const [testing, setTesting] = useState(false);
  const [diagnostics, setDiagnostics] = useState<BackendConnectionDiagnostics | null>(null);
  const [syncingProviders, setSyncingProviders] = useState(false);
  const [provenance, setProvenance] = useState<DataProvenanceResponse | null>(null);

  const loadProvenance = () => {
    crashcareService
      .getDataProvenance()
      .then(setProvenance)
      .catch(() => setProvenance(null));
  };

  useEffect(() => {
    loadProvenance();
    void probeBackendConnection().then(setDiagnostics);
  }, [apiBaseUrl]);

  const handleSaveBackendUrl = async (e: React.FormEvent) => {
    e.preventDefault();
    setCustomApiBaseUrl(urlInput);
    setTesting(true);
    const targetUrl = urlInput.trim() || getDefaultApiBaseUrl();
    const diag = await probeBackendConnection(targetUrl);
    setDiagnostics(diag);
    await refreshGlobalState();
    setTesting(false);
    pushToast({
      title: diag.reachable ? 'Backend Connection Verified' : 'Backend Unreachable',
      message: diag.reachable
        ? `Connected to ${diag.baseUrl} in ${diag.latencyMs}ms (db=${diag.databaseStatus})`
        : diag.errorDetail || `Unable to reach ${targetUrl}`,
      tone: diag.reachable ? 'success' : 'error',
    });
  };

  const handleSaveToken = (e: React.FormEvent) => {
    e.preventDefault();
    updateReviewerToken(tokenInput);
    pushToast({
      title: tokenInput.trim() ? 'Reviewer Token Active' : 'Reviewer Token Cleared',
      message: 'Stored strictly in browser sessionStorage.',
      tone: tokenInput.trim() ? 'success' : 'info',
    });
  };

  const handleRefreshProviders = async () => {
    setSyncingProviders(true);
    try {
      await crashcareService.refreshExternalData({
        latitude: 11.6643,
        longitude: 78.1460,
        delta_deg: 0.05,
        refresh_overpass: true,
        refresh_data_gov_in: true,
      });
      loadProvenance();
      await refreshGlobalState();
      pushToast({
        title: 'External Providers Refreshed',
        message: 'OSM Overpass & MoRTH status re-checked cleanly.',
        tone: 'success',
      });
    } catch (err) {
      pushToast({
        title: 'Provider Refresh Warning',
        message: err instanceof Error ? err.message : 'External API refresh timed out',
        tone: 'warning',
      });
    } finally {
      setSyncingProviders(false);
    }
  };

  return (
    <div className="space-y-6">
      <SectionHeader
        title="Platform Settings & Provider Status"
        subtitle="Configure FastAPI endpoint URL, session-only authorized reviewer token, and external data provider health."
        action={
          <button
            type="button"
            onClick={() => void handleRefreshProviders()}
            disabled={syncingProviders}
            className="cc-btn-secondary text-xs py-2"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${syncingProviders ? 'animate-spin' : ''}`} />
            {syncingProviders ? 'Checking Providers...' : 'Sync External Providers'}
          </button>
        }
      />

      <SafetyNoticeBanner
        title="Credential & Simulation Integrity"
        tone="blue"
        message="CrashCare AI never hardcodes ADMIN_ACCESS_TOKEN in frontend bundles. Active data mode reflects SQLite configuration strictly."
      />

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <Card>
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-base font-bold text-deep-navy flex items-center gap-2">
              <Server className="h-4 w-4 text-teal-700" />
              Backend API Health
            </h3>
            <StatusBadge
              label={health?.status === 'healthy' ? 'CONNECTED' : 'UNREACHABLE'}
              tone={health?.status === 'healthy' ? 'teal' : 'red'}
            />
          </div>
          <p className="text-xs text-charcoal/75 mb-3">
            API URL: <code className="font-mono">{getDefaultApiBaseUrl()}</code> · Database:{' '}
            <strong>{health?.database === 'connected' ? 'connected' : 'checking'}</strong> · Data source:{' '}
            <strong>{summary?.simulation_mode ? 'SIMULATION + REAL GEO' : 'OPERATIONAL + REAL GEO'}</strong>
          </p>

          <form onSubmit={handleSaveBackendUrl} className="space-y-3">
            <div>
              <label className="cc-label">FastAPI Base URL</label>
              <input
                value={urlInput}
                onChange={(e) => setUrlInput(e.target.value)}
                placeholder="http://127.0.0.1:8009"
                className="cc-input font-mono text-xs"
              />
            </div>
            <div className="flex flex-wrap gap-2">
              <button type="submit" disabled={testing} className="cc-btn-primary text-xs">
                <RefreshCw className={`h-3.5 w-3.5 ${testing ? 'animate-spin' : ''}`} />
                {testing ? 'Testing /health...' : 'Save & Verify'}
              </button>
              <button
                type="button"
                onClick={() => {
                  const def = getDefaultApiBaseUrl();
                  setUrlInput(def);
                  setCustomApiBaseUrl('');
                  void refreshGlobalState();
                }}
                className="cc-btn-secondary text-xs"
              >
                Reset Default
              </button>
            </div>
          </form>

          {diagnostics && (
            <div
              className={`mt-3 text-xs rounded-xl border p-3 space-y-1 ${
                diagnostics.reachable
                  ? 'bg-ops-teal-soft border-teal-200 text-teal-900'
                  : 'bg-red-50 border-red-200 text-red-900'
              }`}
            >
              <div className="flex items-center justify-between gap-2 font-semibold">
                <span className="flex items-center gap-1.5">
                  <CheckCircle2 className="h-4 w-4 shrink-0" />
                  {diagnostics.reachable ? 'Live Probe Connected' : 'Live Probe Failed'}
                </span>
                {diagnostics.latencyMs != null && <span>{diagnostics.latencyMs} ms</span>}
              </div>
              <p className="text-[11px] font-mono">
                Target: {diagnostics.baseUrl} · Origin: {diagnostics.frontendOrigin}
              </p>
              <p className="text-[11px]">
                Root (/): <strong>{diagnostics.rootStatus ?? 'unreachable'}</strong> · Health (/health):{' '}
                <strong>{diagnostics.healthStatus ?? 'unreachable'}</strong> · Database:{' '}
                <strong>{diagnostics.databaseStatus ?? 'unknown'}</strong>
              </p>
              {diagnostics.errorDetail && (
                <p className="text-[11px] text-red-800 pt-0.5">{diagnostics.errorDetail}</p>
              )}
            </div>
          )}
        </Card>

        <Card>
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-base font-bold text-deep-navy flex items-center gap-2">
              <KeyRound className="h-4 w-4 text-amber-700" />
              Reviewer Access Session
            </h3>
            <StatusBadge
              label={reviewerTokenPresent ? 'AUTHORIZED SESSION' : 'READ-ONLY'}
              tone={reviewerTokenPresent ? 'teal' : 'slate'}
            />
          </div>
          <p className="text-xs text-charcoal/75 mb-3">
            Required by FastAPI to approve/reject fusion proposals, record responder assessments, approve dispatches, and send hospital pre-alerts.
          </p>

          <form onSubmit={handleSaveToken} className="space-y-3">
            <div>
              <label className="cc-label">X-Admin-Token (Session Only)</label>
              <input
                type="password"
                value={tokenInput}
                onChange={(e) => setTokenInput(e.target.value)}
                placeholder="Enter backend ADMIN_ACCESS_TOKEN..."
                className="cc-input font-mono text-xs"
              />
            </div>
            <div className="flex gap-2">
              <button type="submit" className="cc-btn-primary text-xs">
                Save Token
              </button>
              <button
                type="button"
                onClick={() => {
                  setTokenInput('');
                  updateReviewerToken('');
                }}
                className="cc-btn-secondary text-xs"
              >
                Clear Token
              </button>
            </div>
          </form>
        </Card>
      </div>

      {provenance && (
        <Card className="space-y-4">
          <div className="flex items-center justify-between flex-wrap gap-2">
            <h3 className="text-base font-bold text-deep-navy flex items-center gap-2">
              <Database className="h-4 w-4 text-teal-700" />
              External Data Providers &amp; Provenance Audit
            </h3>
            <span className="text-[11px] font-mono text-ops-muted">
              Checked: {formatUtcTimestamp(provenance.external_status.checked_at)}
            </span>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-3">
            {provenance.external_status.providers.map((p) => (
              <div key={p.provider_name} className="rounded-xl border border-[#DCEAF1] bg-[#FAFDFE] p-3 overflow-hidden">
                <div className="flex flex-wrap items-center justify-between gap-1.5">
                  <span className="text-[11px] font-bold text-deep-navy break-all">{p.provider_name}</span>
                  <StatusBadge label={p.status} />
                </div>
                <p className="text-[11px] text-charcoal/70 mt-1">
                  Cached: <strong>{p.cached_records_count}</strong>
                </p>
                <p className="text-[11px] text-charcoal/65 mt-0.5">
                  Last update:{' '}
                  <strong>{p.last_success_at ? formatUtcTimestamp(p.last_success_at) : 'Checked on demand'}</strong>
                </p>
                {p.last_error && (
                  <p className="text-[10px] text-red-700 mt-1 line-clamp-2">{p.last_error}</p>
                )}
              </div>
            ))}
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="border-b border-[#DCEAF1] text-[11px] font-bold uppercase text-charcoal/70">
                  <th className="py-2 pr-3">Domain</th>
                  <th className="py-2 pr-3">Provenance</th>
                  <th className="py-2 pr-3">Source</th>
                  <th className="py-2 pr-3">Count</th>
                  <th className="py-2">Notes</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#DCEAF1]">
                {provenance.datasets.map((d) => (
                  <tr key={d.domain}>
                    <td className="py-2.5 pr-3 font-semibold text-deep-navy">{d.domain}</td>
                    <td className="py-2.5 pr-3">
                      <StatusBadge label={d.provenance_type} />
                    </td>
                    <td className="py-2.5 pr-3 text-charcoal/85">{d.source_label}</td>
                    <td className="py-2.5 pr-3 font-mono">{d.record_count ?? 'N/A'}</td>
                    <td className="py-2.5 text-charcoal/75">{d.notes}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      {/* Honest Production Readiness Matrix */}
      <Card className="space-y-3 border-l-4 border-l-[#168C83]">
        <div className="flex items-center justify-between flex-wrap gap-2">
          <h3 className="text-sm font-bold text-deep-navy flex items-center gap-2">
            <Server className="h-4 w-4 text-[#168C83]" />
            Honest Production Readiness Matrix
          </h3>
          <StatusBadge label="TRANSPARENCY" tone="teal" />
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-xs">
            <thead>
              <tr className="border-b border-ops-border text-[11px] font-bold uppercase text-ops-muted">
                <th className="py-2 pr-3">Subsystem</th>
                <th className="py-2 pr-3">Current Integration</th>
                <th className="py-2">Production Deployment Target</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-ops-border">
              <tr>
                <td className="py-2 pr-3 font-semibold text-ops-text">Weather &amp; Road Geometry</td>
                <td className="py-2 pr-3"><StatusBadge label="LIVE KEYLESS" tone="teal" /></td>
                <td className="py-2 text-ops-muted">Open-Meteo + OSM Overpass (self-host Overpass for heavy volume)</td>
              </tr>
              <tr>
                <td className="py-2 pr-3 font-semibold text-ops-text">Routing &amp; Address</td>
                <td className="py-2 pr-3"><StatusBadge label="LIVE KEYLESS" tone="teal" /></td>
                <td className="py-2 text-ops-muted">Configured OSRM server + 1 req/s cached Nominatim</td>
              </tr>
              <tr>
                <td className="py-2 pr-3 font-semibold text-ops-text">Traffic Flow &amp; ABDM HFR</td>
                <td className="py-2 pr-3"><StatusBadge label="KEY-GATED READY" tone="amber" /></td>
                <td className="py-2 text-ops-muted">Enable via TOMTOM_API_KEY / HERE_API_KEY &amp; ABDM sandbox credentials</td>
              </tr>
              <tr>
                <td className="py-2 pr-3 font-semibold text-ops-text">Fleet CAD &amp; Hospital ICU</td>
                <td className="py-2 pr-3"><StatusBadge label="SIMULATION + REGISTRY" tone="amber" /></td>
                <td className="py-2 text-ops-muted">108/112 EMS CAD WebSocket &amp; verified hospital FHIR bed-check portal</td>
              </tr>
            </tbody>
          </table>
        </div>
      </Card>

      <Card>
        <h3 className="text-sm font-bold text-deep-navy flex items-center gap-2 mb-2.5">
          <ShieldCheck className="h-4 w-4 text-teal-700" />
          Enforced Platform Safeguards
        </h3>
        <ul className="grid grid-cols-1 md:grid-cols-2 gap-2 text-xs text-charcoal/85 list-disc pl-4">
          <li>Zero fabricated patient vitals, ICU beds, live ambulance telemetry, or coordinates.</li>
          <li>Non-diagnostic clinical support: AI concerns require qualified medical review.</li>
          <li>Capability-first ambulance & hospital filtering overrides simple distance matching.</li>
          <li>Human confirmation strictly gates fusion merge, dispatch reservation, and pre-alerts.</li>
        </ul>
      </Card>
    </div>
  );
}
