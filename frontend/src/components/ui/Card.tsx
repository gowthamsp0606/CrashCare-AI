'use client';

import React, { useState } from 'react';
import { ChevronDown } from 'lucide-react';

interface CardProps {
  children: React.ReactNode;
  className?: string;
  interactive?: boolean;
  onClick?: () => void;
}

export function Card({ children, className = '', interactive = false, onClick }: CardProps) {
  return (
    <div
      onClick={onClick}
      className={`${interactive ? 'cc-card-interactive cursor-pointer' : 'cc-card'} p-5 ${className}`}
    >
      {children}
    </div>
  );
}

interface SectionHeaderProps {
  title: string;
  subtitle?: string;
  action?: React.ReactNode;
}

export function SectionHeader({ title, subtitle, action }: SectionHeaderProps) {
  return (
    <div className="flex flex-col gap-3 xl:flex-row xl:items-center xl:justify-between">
      <div className="min-w-0">
        <h1 className="text-xl sm:text-2xl font-bold tracking-tight text-deep-navy">{title}</h1>
        {subtitle && <p className="mt-1 text-sm text-charcoal/75 max-w-3xl">{subtitle}</p>}
      </div>
      {action && <div className="flex flex-wrap items-center gap-2 min-w-0">{action}</div>}
    </div>
  );
}

interface ExpandableDetailProps {
  title: string;
  subtitle?: string;
  defaultOpen?: boolean;
  children: React.ReactNode;
  className?: string;
}

export function ExpandableDetail({
  title,
  subtitle,
  defaultOpen = false,
  children,
  className = '',
}: ExpandableDetailProps) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <div className={`rounded-xl border border-[#DCEAF1] bg-[#F8FBFD] ${className}`}>
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        className="w-full flex items-center justify-between gap-3 px-3.5 py-2.5 text-left hover:bg-[#EDF5FA] rounded-xl transition-colors"
      >
        <div>
          <span className="text-xs font-semibold text-deep-navy">{title}</span>
          {subtitle && <span className="ml-2 text-[11px] text-charcoal/65">{subtitle}</span>}
        </div>
        <ChevronDown
          className={`h-4 w-4 text-charcoal/65 shrink-0 transition-transform duration-200 ${
            open ? 'rotate-180' : ''
          }`}
        />
      </button>
      {open && <div className="px-3.5 pb-3 pt-1 border-t border-[#DCEAF1]/80">{children}</div>}
    </div>
  );
}
