'use client';

import React from 'react';

export function SkeletonBlock({ className = 'h-4 w-full' }: { className?: string }) {
  return (
    <div
      aria-hidden="true"
      className={`animate-pulse rounded-lg bg-[#E2ECF2] dark:bg-[#1E2E47] ${className}`}
    />
  );
}

export function MetricCardSkeleton() {
  return (
    <div className="cc-card p-4 sm:p-5 space-y-2.5" aria-hidden="true">
      <SkeletonBlock className="h-3 w-24" />
      <SkeletonBlock className="h-8 w-16" />
      <SkeletonBlock className="h-3 w-36" />
    </div>
  );
}

export function PanelSkeleton({ rows = 4 }: { rows?: number }) {
  return (
    <div className="cc-card p-5 space-y-3" aria-hidden="true">
      <SkeletonBlock className="h-5 w-48" />
      {Array.from({ length: rows }).map((_, i) => (
        <SkeletonBlock key={i} className="h-10 w-full" />
      ))}
    </div>
  );
}
