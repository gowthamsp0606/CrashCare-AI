'use client';

import React from 'react';
import {
  AlertOctagon,
  Camera,
  CheckCircle2,
  Cpu,
  MessageSquareText,
  Sparkles,
} from 'lucide-react';

export type EpistemicSourceKind =
  | 'Confirmed'
  | 'Witness-Reported'
  | 'Sensor-Reported'
  | 'AI-Inferred'
  | 'Conflicting';

const CHIP_STYLES: Record<
  EpistemicSourceKind,
  {
    wrapper: string;
    icon: React.ComponentType<{ className?: string }>;
  }
> = {
  Confirmed: {
    wrapper:
      'bg-teal-50 text-[#116962] border-[#9CE0D9] dark:bg-teal-500/15 dark:text-teal-300 dark:border-teal-400/40',
    icon: CheckCircle2,
  },
  'Sensor-Reported': {
    wrapper:
      'bg-sky-50 text-sky-900 border-sky-200 dark:bg-sky-500/15 dark:text-sky-300 dark:border-sky-400/40',
    icon: Cpu,
  },
  'Witness-Reported': {
    wrapper:
      'bg-indigo-50 text-indigo-900 border-indigo-200 dark:bg-indigo-500/15 dark:text-indigo-300 dark:border-indigo-400/40',
    icon: MessageSquareText,
  },
  'AI-Inferred': {
    wrapper:
      'bg-amber-50 text-amber-900 border-amber-200 dark:bg-amber-500/15 dark:text-amber-300 dark:border-amber-400/40',
    icon: Sparkles,
  },
  Conflicting: {
    wrapper:
      'bg-red-50 text-red-900 border-red-200 dark:bg-red-500/15 dark:text-red-300 dark:border-red-400/40',
    icon: AlertOctagon,
  },
};

export function inferEpistemicKind(sourceType?: string | null, status?: string | null): EpistemicSourceKind {
  const st = (status || '').toUpperCase();
  const src = (sourceType || '').toUpperCase();
  if (st.includes('CONFLICT')) return 'Conflicting';
  if (st === 'VERIFIED' || st === 'CONFIRMED') return 'Confirmed';
  if (src === 'CCTV') return 'AI-Inferred';
  if (src === 'IOT') return 'Sensor-Reported';
  if (src === 'WITNESS') return 'Witness-Reported';
  return 'AI-Inferred';
}

export function EvidenceSourceChip({
  kind,
  sourceType,
  label,
}: {
  kind: EpistemicSourceKind;
  sourceType?: string;
  label?: string;
}) {
  const style = CHIP_STYLES[kind];
  const Icon = sourceType?.toUpperCase() === 'CCTV' && kind === 'AI-Inferred' ? Camera : style.icon;
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-semibold leading-tight ${style.wrapper}`}
    >
      <Icon className="h-3 w-3 shrink-0" aria-hidden="true" />
      <span>{label || kind}</span>
    </span>
  );
}
