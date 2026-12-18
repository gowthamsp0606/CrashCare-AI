'use client';

import React, { useState } from 'react';
import { ExternalLink, Info } from 'lucide-react';
import type { AdapterStatus } from '@/types/crashcare';

const CHIP_THEME: Record<AdapterStatus, { wrapper: string; dot: string; label: string }> = {
  LIVE: {
    wrapper:
      'bg-teal-50 border-teal-300 text-[#116962] dark:bg-teal-500/15 dark:border-teal-400/40 dark:text-teal-300',
    dot: 'bg-teal-500',
    label: 'LIVE',
  },
  CACHED: {
    wrapper:
      'bg-sky-50 border-sky-200 text-sky-900 dark:bg-sky-500/15 dark:border-sky-400/35 dark:text-sky-300',
    dot: 'bg-sky-400',
    label: 'CACHED',
  },
  FALLBACK: {
    wrapper:
      'bg-amber-50 border-amber-300 text-amber-900 dark:bg-amber-500/15 dark:border-amber-400/35 dark:text-amber-300',
    dot: 'bg-amber-400',
    label: 'FALLBACK',
  },
  STALE: {
    wrapper:
      'bg-slate-100 border-dashed border-slate-300 text-slate-600 opacity-85 dark:bg-slate-800/70 dark:border-slate-600 dark:text-slate-400',
    dot: 'bg-slate-400',
    label: 'STALE',
  },
  SIMULATION: {
    wrapper:
      'bg-amber-50 border-amber-300 text-amber-900 dark:bg-amber-500/15 dark:border-amber-400/35 dark:text-amber-300',
    dot: 'bg-amber-500',
    label: 'SIMULATION',
  },
  NOT_CONFIGURED: {
    wrapper:
      'bg-slate-50 border-slate-200 text-slate-600 dark:bg-slate-800/50 dark:border-slate-700 dark:text-slate-400',
    dot: 'bg-slate-400',
    label: 'NOT CONFIGURED',
  },
  READY: {
    wrapper:
      'bg-sky-50 border-sky-200 text-sky-900 dark:bg-sky-500/15 dark:border-sky-400/35 dark:text-sky-300',
    dot: 'bg-sky-400',
    label: 'READY',
  },
  ERROR: {
    wrapper:
      'bg-red-50 border-red-200 text-red-900 dark:bg-red-500/15 dark:border-red-400/40 dark:text-red-300',
    dot: 'bg-red-500',
    label: 'ERROR',
  },
};

function formatAgeLabel(ageSeconds?: number | null, fetchedAt?: string | null): string {
  if (typeof ageSeconds === 'number' && !Number.isNaN(ageSeconds)) {
    if (ageSeconds < 60) return `${Math.max(0, Math.round(ageSeconds))}s ago`;
    if (ageSeconds < 3600) return `${Math.round(ageSeconds / 60)}m ago`;
    return `${Math.round(ageSeconds / 3600)}h ago`;
  }
  if (fetchedAt) {
    const deltaS = Math.max(0, Math.round((Date.now() - new Date(fetchedAt).getTime()) / 1000));
    if (deltaS < 60) return `${deltaS}s ago`;
    if (deltaS < 3600) return `${Math.round(deltaS / 60)}m ago`;
    return `${Math.round(deltaS / 3600)}h ago`;
  }
  return '';
}

export function SourceChip({
  source,
  status,
  ageSeconds,
  fetchedAt,
  method,
  attribution,
  attributionUrl,
}: {
  source: string;
  status: AdapterStatus | string;
  ageSeconds?: number | null;
  fetchedAt?: string | null;
  method?: string;
  attribution?: string;
  attributionUrl?: string;
}) {
  const [open, setOpen] = useState(false);
  const normStatus = (status in CHIP_THEME ? status : 'CACHED') as AdapterStatus;
  const style = CHIP_THEME[normStatus];
  const ageStr =
    normStatus === 'NOT_CONFIGURED' || normStatus === 'SIMULATION'
      ? ''
      : formatAgeLabel(ageSeconds, fetchedAt);

  return (
    <span className="relative inline-flex items-center">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        onMouseEnter={() => setOpen(true)}
        onMouseLeave={() => setOpen(false)}
        className={`inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-[10px] font-bold tracking-tight transition-opacity ${style.wrapper}`}
        aria-label={`${source} status ${style.label} ${ageStr}`}
      >
        <span className={`h-1.5 w-1.5 rounded-full ${style.dot}`} aria-hidden="true" />
        <span>
          {source} · {style.label}
          {ageStr ? ` · ${ageStr}` : ''}
        </span>
        {(method || attributionUrl) && <Info className="h-2.5 w-2.5 opacity-70" aria-hidden="true" />}
      </button>

      {open && (method || attribution || attributionUrl) && (
        <div
          role="tooltip"
          className="absolute bottom-full left-0 z-50 mb-1.5 w-64 rounded-xl border border-ops-border bg-ops-surface p-2.5 text-left text-[11px] text-ops-text shadow-2xl"
        >
          <p className="font-bold">{source}</p>
          {method && <p className="text-ops-muted mt-0.5">{method}</p>}
          {attribution && <p className="text-ops-muted mt-1 text-[10px]">{attribution}</p>}
          {attributionUrl && (
            <a
              href={attributionUrl}
              target="_blank"
              rel="noreferrer"
              className="mt-1 inline-flex items-center gap-1 text-[10px] font-semibold text-[#168C83] hover:underline"
            >
              Provider attribution <ExternalLink className="h-2.5 w-2.5" />
            </a>
          )}
        </div>
      )}
    </span>
  );
}
