'use client';

import React, { useEffect, useState } from 'react';
import { ExternalLink, RefreshCw, ShieldCheck } from 'lucide-react';
import { crashcareService } from '@/services/crashcareService';
import type { DataSourcesStatusResponse } from '@/types/crashcare';
import { Drawer } from '@/components/ui/Drawer';
import { SourceChip } from '@/components/ui/SourceChip';

export function AboutDataDrawer({
  open,
  onClose,
}: {
  open: boolean;
  onClose: () => void;
}) {
  const [statusData, setStatusData] = useState<DataSourcesStatusResponse | null>(null);
  const [loading, setLoading] = useState(false);

  const load = async () => {
    setLoading(true);
    try {
      const res = await crashcareService.getDataSourcesStatus();
      setStatusData(res);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (open) void load();
  }, [open]);

  return (
    <Drawer
      open={open}
      onClose={onClose}
      title="About External & Live Data Sources"
      subtitle="Full provenance, license attribution, cache TTL cadence, and non-diagnostic boundaries."
    >
      <div className="space-y-4">
        <div className="rounded-xl border border-ops-border bg-ops-elevated/60 p-3 text-xs text-ops-text flex items-start gap-2.5">
          <ShieldCheck className="h-4 w-4 text-[#168C83] shrink-0 mt-0.5" />
          <p className="text-ops-muted leading-relaxed">
            Real data enriches location, weather, road attributes, and route ETAs. It{' '}
            <strong className="text-ops-text">never</strong> guesses clinical hospital ICU readiness,
            ambulance equipment, or patient medical diagnoses.
          </p>
        </div>

        <div className="flex items-center justify-between">
          <span className="text-xs font-bold uppercase tracking-wider text-ops-muted">
            Registered Adapters ({statusData?.adapters.length ?? 0})
          </span>
          <button
            type="button"
            onClick={() => void load()}
            disabled={loading}
            className="cc-btn-secondary py-1 px-2.5 text-xs"
          >
            <RefreshCw className={`h-3 w-3 ${loading ? 'animate-spin' : ''}`} />
            Refresh
          </button>
        </div>

        <div className="space-y-2.5">
          {(statusData?.adapters || []).map((ad) => (
            <div key={ad.provider_name} className="rounded-xl border border-ops-border bg-ops-surface p-3 space-y-1.5 text-xs">
              <div className="flex items-center justify-between gap-2 flex-wrap">
                <span className="font-bold text-ops-text">{ad.display_name}</span>
                <SourceChip
                  source={ad.requires_key ? 'Keyed' : 'Open'}
                  status={ad.status}
                  ageSeconds={ad.cache_age_seconds}
                  fetchedAt={ad.last_success}
                  attribution={ad.attribution}
                  attributionUrl={ad.attribution_url}
                />
              </div>
              <p className="text-[11px] text-ops-muted">{ad.attribution}</p>
              <div className="flex flex-wrap items-center justify-between gap-2 text-[10px] text-ops-muted pt-1 border-t border-ops-border/60">
                <span>
                  TTL: {Math.round(ad.ttl_seconds / 60)} min · Circuit: {ad.circuit_state} · {ad.rate_limit_state}
                </span>
                {ad.attribution_url && (
                  <a
                    href={ad.attribution_url}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1 font-semibold text-[#168C83] hover:underline"
                  >
                    Terms &amp; Docs <ExternalLink className="h-2.5 w-2.5" />
                  </a>
                )}
              </div>
            </div>
          ))}
        </div>

        <div className="rounded-xl border border-ops-border bg-ops-elevated/40 p-3 text-[11px] text-ops-muted space-y-1">
          <p className="font-bold text-ops-text">Mandatory Open-Data Attributions</p>
          <p>© OpenStreetMap contributors (ODbL) — Overpass facilities, road corridor attributes, &amp; Nominatim.</p>
          <p>Weather data by Open-Meteo.com (CC BY 4.0). Historical crash benchmark: MoRTH 2022 Transport Research Wing.</p>
        </div>
      </div>
    </Drawer>
  );
}
