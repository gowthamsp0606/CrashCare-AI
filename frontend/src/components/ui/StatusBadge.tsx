'use client';

import React from 'react';

type BadgeTone = 'red' | 'amber' | 'green' | 'teal' | 'blue' | 'slate' | 'navy';

const TONE_CLASSES: Record<BadgeTone, string> = {
  red: 'bg-red-50 text-red-800 border-red-200',
  amber: 'bg-amber-50 text-amber-800 border-amber-200',
  green: 'bg-ops-teal-soft text-[#116962] border-[#9CE0D9]',
  teal: 'bg-ops-teal-soft text-[#116962] border-[#9CE0D9]',
  blue: 'bg-light-powder text-deep-navy border-powder-blue',
  slate: 'bg-slate-100 text-charcoal border-slate-200',
  navy: 'bg-[#E6F3F8] text-deep-navy border-[#B0D4E3]',
};

export function inferStatusTone(value: string | null | undefined): BadgeTone {
  const s = (value || '').toUpperCase().replace(/\s+/g, '_');
  if (
    [
      'CRITICAL',
      'HIGH',
      'HIGH_PRIORITY_CLINICAL_REVIEW',
      'URGENT_ASSESSMENT_REQUIRED',
      'REJECTED',
      'VERIFIED_UNAVAILABLE',
      'NO_SUITABLE_AMBULANCE',
      'NO_SUITABLE_HOSPITAL',
      'NO_VERIFIED_ELIGIBLE_HOSPITAL',
      'SENSOR_MALFUNCTION',
      'OUT_OF_SERVICE',
      'NOT_ACCEPTING',
      'DIVERTING',
      'FAILED',
      'CONFLICTING',
      'BLOCKED',
    ].some((k) => s.includes(k))
  ) {
    return 'red';
  }
  if (
    [
      'PENDING',
      'UNVERIFIED',
      'UNKNOWN',
      'STALE',
      'MANUAL_REVIEW',
      'INSUFFICIENT',
      'INFERRED',
      'AI-INFERRED',
      'CONDITIONALLY_ACCEPTED',
      'DISPATCH_PENDING',
      'DESTINATION_PENDING',
      'EXPIRED',
      'LIMITED',
      'DUPLICATE',
      'SIMULATION',
    ].some((k) => s.includes(k))
  ) {
    return 'amber';
  }
  if (
    [
      'VERIFIED_AVAILABLE',
      'VERIFIED',
      'ACCEPTED',
      'APPROVED',
      'COMPLETED',
      'AVAILABLE',
      'STRONG_MATCH',
      'HEALTHY',
      'CONNECTED',
      'OPEN',
      'OPERATIONAL',
      'ARRIVAL_CONFIRMED',
      'CLINICAL_REVIEW_RECORDED',
      'CONFIRMED',
      'OSRM_OK',
      'SELECTED',
      'ELIGIBLE',
    ].some((k) => s.includes(k))
  ) {
    return 'teal';
  }
  if (
    ['DISPATCHED', 'EN_ROUTE', 'ARRIVED', 'TRANSPORTING', 'WITNESS', 'SENSOR', 'IOT'].some((k) =>
      s.includes(k)
    )
  ) {
    return 'blue';
  }
  if (s === 'BLS' || s === 'ALS' || s === 'CCT') {
    return 'navy';
  }
  return 'slate';
}

interface StatusBadgeProps {
  label: string;
  tone?: BadgeTone;
  className?: string;
}

export function StatusBadge({ label, tone, className = '' }: StatusBadgeProps) {
  const resolved = tone || inferStatusTone(label);
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-semibold tracking-wide whitespace-nowrap ${TONE_CLASSES[resolved]} ${className}`}
    >
      {label}
    </span>
  );
}
