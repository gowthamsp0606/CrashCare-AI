'use client';

import React, { useEffect, useState } from 'react';
import { motion } from 'framer-motion';
import type { LucideIcon } from 'lucide-react';

interface MetricCardProps {
  title: string;
  value: number | string;
  subtitle?: string;
  icon: LucideIcon;
  tone?: 'navy' | 'red' | 'amber' | 'green' | 'teal' | 'blue';
  badge?: string;
  sourceLabel?: string;
  onClick?: () => void;
}

const ICON_BG: Record<NonNullable<MetricCardProps['tone']>, string> = {
  navy: 'bg-light-powder text-deep-navy border-powder-blue',
  red: 'bg-red-50 text-red-600 border-red-200',
  amber: 'bg-amber-50 text-amber-700 border-amber-200',
  green: 'bg-teal-50 text-teal-700 border-teal-200',
  teal: 'bg-teal-50 text-teal-700 border-teal-200',
  blue: 'bg-sky-50 text-sky-700 border-sky-200',
};

export function MetricCard({
  title,
  value,
  subtitle,
  icon: Icon,
  tone = 'navy',
  badge,
  sourceLabel,
  onClick,
}: MetricCardProps) {
  const [displayNum, setDisplayNum] = useState<number | null>(
    typeof value === 'number' ? value : null
  );

  useEffect(() => {
    if (typeof value !== 'number') {
      setDisplayNum(null);
      return;
    }
    const start = displayNum ?? 0;
    const end = value;
    if (start === end) return;
    const durationMs = 300;
    const startTime = performance.now();
    let rafId = 0;

    const tick = (now: number) => {
      const progress = Math.min((now - startTime) / durationMs, 1);
      setDisplayNum(Math.round(start + (end - start) * progress));
      if (progress < 1) rafId = requestAnimationFrame(tick);
    };
    rafId = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(rafId);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [value]);

  return (
    <motion.div
      initial={{ opacity: 0, y: 6 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.22 }}
      role={onClick ? 'button' : undefined}
      tabIndex={onClick ? 0 : undefined}
      onClick={onClick}
      onKeyDown={
        onClick
          ? (e) => {
              if (e.key === 'Enter' || e.key === ' ') {
                e.preventDefault();
                onClick();
              }
            }
          : undefined
      }
      className={`${onClick ? 'cc-card-interactive cursor-pointer' : 'cc-card'} p-4 sm:p-5 flex items-start justify-between gap-3`}
    >
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-1.5 flex-wrap">
          <p className="text-[11px] font-bold uppercase tracking-wider text-charcoal/70">{title}</p>
          {badge && (
            <span className="rounded-md bg-light-powder px-1.5 py-0.5 text-[10px] font-bold text-deep-navy">
              {badge}
            </span>
          )}
        </div>
        <p className="mt-1.5 text-2xl sm:text-3xl font-bold tracking-tight text-deep-navy tabular-nums">
          {displayNum !== null ? displayNum : value}
        </p>
        {subtitle && <p className="mt-1 text-xs text-charcoal/70 leading-snug">{subtitle}</p>}
        {sourceLabel && (
          <p className="mt-1.5 text-[10px] font-semibold uppercase tracking-wide text-charcoal/55">
            {sourceLabel}
          </p>
        )}
      </div>
      <div
        className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border ${ICON_BG[tone]}`}
      >
        <Icon className="h-5 w-5" />
      </div>
    </motion.div>
  );
}
