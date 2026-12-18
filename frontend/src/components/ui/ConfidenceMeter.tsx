'use client';

import React from 'react';

interface ConfidenceMeterProps {
  value: number | null | undefined;
  label?: string;
  uncertain?: boolean;
  compact?: boolean;
}

export function ConfidenceMeter({
  value,
  label = 'Calibrated Confidence',
  uncertain = false,
  compact = false,
}: ConfidenceMeterProps) {
  const valid = typeof value === 'number' && !Number.isNaN(value);
  const pct = valid ? Math.max(0, Math.min(100, value <= 1 ? Math.round(value * 100) : Math.round(value))) : null;

  const barTone = !valid
    ? 'bg-slate-400'
    : pct! >= 78
      ? 'bg-[#168C83]'
      : pct! >= 55
        ? 'bg-amber-500'
        : 'bg-red-500';

  return (
    <div className={compact ? 'space-y-1' : 'space-y-1.5'}>
      <div className="flex items-center justify-between gap-2 text-[11px]">
        <span className="font-semibold text-ops-muted">{label}</span>
        <span className="font-bold tabular-nums text-ops-text">
          {pct !== null ? `${pct}%` : 'UNKNOWN'}
          {uncertain ? ' · Uncertain' : ''}
        </span>
      </div>
      <div
        role="progressbar"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={pct ?? 0}
        aria-label={`${label}: ${pct !== null ? `${pct}%` : 'Unknown'}`}
        className="h-1.5 w-full overflow-hidden rounded-full bg-[#DCEAF1] dark:bg-[#1E2E47]"
      >
        <div
          className={`h-full rounded-full transition-all duration-300 ${barTone}`}
          style={{ width: `${pct ?? 0}%` }}
        />
      </div>
    </div>
  );
}
