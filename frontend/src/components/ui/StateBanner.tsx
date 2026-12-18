'use client';

import React, { useState } from 'react';
import { Activity, AlertCircle, Info, Loader2, ShieldAlert } from 'lucide-react';
import {
  getDefaultApiBaseUrl,
  probeBackendConnection,
  setCustomApiBaseUrl,
  type BackendConnectionDiagnostics,
} from '@/services/apiClient';

export function LoadingState({ message = 'Loading operational data...' }: { message?: string }) {
  return (
    <div className="cc-card p-8 flex flex-col items-center justify-center text-center gap-3">
      <Loader2 className="h-7 w-7 animate-spin text-deep-navy" />
      <p className="text-sm font-medium text-charcoal/80">{message}</p>
    </div>
  );
}

export function ErrorState({
  title = 'Unable to load backend data',
  message,
  onRetry,
}: {
  title?: string;
  message: string;
  onRetry?: () => void;
}) {
  const [diag, setDiag] = useState<BackendConnectionDiagnostics | null>(null);
  const [checking, setChecking] = useState(false);

  const handleHealthProbe = async () => {
    setChecking(true);
    const res = await probeBackendConnection();
    setDiag(res);
    setChecking(false);
    if (res.reachable && onRetry) {
      onRetry();
    }
  };

  return (
    <div className="rounded-2xl border border-red-200 bg-red-50/75 p-5 space-y-3">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div className="flex items-start gap-3">
          <AlertCircle className="h-5 w-5 text-red-600 shrink-0 mt-0.5" />
          <div>
            <p className="text-sm font-bold text-red-900">{title}</p>
            <p className="text-xs text-red-800 mt-0.5 break-all">{message}</p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2 shrink-0">
          <button
            type="button"
            onClick={() => void handleHealthProbe()}
            disabled={checking}
            className="cc-btn-secondary text-xs py-1.5"
          >
            <Activity className={`h-3.5 w-3.5 ${checking ? 'animate-spin' : ''}`} />
            {checking ? 'Probing /health...' : 'Check Connection'}
          </button>
          <button
            type="button"
            onClick={() => {
              setCustomApiBaseUrl(getDefaultApiBaseUrl());
              if (onRetry) onRetry();
            }}
            className="cc-btn-secondary text-xs py-1.5"
          >
            Use Default ({getDefaultApiBaseUrl()})
          </button>
          {onRetry && (
            <button type="button" onClick={onRetry} className="cc-btn-primary text-xs py-1.5">
              Retry Request
            </button>
          )}
        </div>
      </div>

      {diag && (
        <div className="rounded-xl bg-white/90 border border-red-200 px-3.5 py-2.5 text-xs text-deep-navy space-y-1">
          <p className="font-bold">
            Health Probe ({diag.baseUrl}):{' '}
            <span className={diag.reachable ? 'text-teal-700' : 'text-red-700'}>
              {diag.reachable
                ? `CONNECTED (${diag.latencyMs}ms · root=${diag.rootStatus} · db=${diag.databaseStatus})`
                : 'UNREACHABLE'}
            </span>
          </p>
          <p className="text-[11px] text-charcoal/80">
            Frontend Origin: <code className="font-mono">{diag.frontendOrigin}</code>
          </p>
          {diag.errorDetail && <p className="text-[11px] text-red-800">{diag.errorDetail}</p>}
        </div>
      )}
    </div>
  );
}

export function EmptyState({
  title,
  description,
  action,
}: {
  title: string;
  description: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="cc-card p-7 text-center flex flex-col items-center justify-center gap-2">
      <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-light-powder text-deep-navy">
        <Info className="h-5 w-5" />
      </div>
      <h3 className="text-sm font-bold text-deep-navy mt-1">{title}</h3>
      <p className="text-xs text-charcoal/70 max-w-md">{description}</p>
      {action && <div className="mt-2">{action}</div>}
    </div>
  );
}

export function SafetyNoticeBanner({
  title,
  message,
  tone = 'blue',
}: {
  title: string;
  message: string;
  tone?: 'blue' | 'amber' | 'red';
}) {
  const palette =
    tone === 'red'
      ? 'bg-red-50/90 border-red-200 text-red-900 dark:bg-red-500/15 dark:border-red-400/35 dark:text-red-200'
      : tone === 'amber'
        ? 'bg-amber-50/90 border-amber-200 text-amber-900 dark:bg-amber-500/15 dark:border-amber-400/35 dark:text-amber-200'
        : 'bg-[#EEF6FA] border-[#CFE3EE] text-deep-navy dark:bg-[#17233B] dark:border-[#2A3F60] dark:text-slate-100';

  return (
    <div className={`rounded-xl border px-4 py-3 flex items-start gap-3 ${palette}`}>
      <ShieldAlert className="h-4 w-4 shrink-0 mt-0.5" />
      <div className="text-xs leading-relaxed">
        <span className="font-bold">{title}: </span>
        <span>{message}</span>
      </div>
    </div>
  );
}
