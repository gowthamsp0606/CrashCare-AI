'use client';

import React from 'react';
import {
  AlertOctagon,
  Ambulance,
  Building2,
  Database,
  HeartPulse,
  Lock,
  Scale,
  ShieldCheck,
} from 'lucide-react';
import { Card, SectionHeader } from '@/components/ui/Card';
import { EvidenceSourceChip } from '@/components/ui/EvidenceSourceChip';
import { StatusBadge } from '@/components/ui/StatusBadge';

export function ResponsibleAIView() {
  const pillars = [
    {
      icon: HeartPulse,
      badge: 'NON-DIAGNOSTIC GUARANTEE',
      tone: 'red' as const,
      title: 'Clinical Decision Support — Never Autonomous Diagnosis',
      body: 'Injury Intelligence maps crash physics and reported observations to preliminary risk categories (e.g., Possible Head Injury) strictly for clinician review. Vital signs that were not recorded by an authorized responder remain visibly marked UNKNOWN.',
    },
    {
      icon: Scale,
      badge: 'EPISTEMIC SEPARATION',
      tone: 'amber' as const,
      title: 'Provenance Preserved at Every Step',
      body: 'Raw telemetry, witness accounts, CCTV AI detections, and responder clinical confirmation are never merged into a single blended score without traceability. Conflicting reports (e.g., high-G impact vs walking witness) remain visible side-by-side.',
    },
    {
      icon: Ambulance,
      badge: 'CAPABILITY-FIRST DISPATCH',
      tone: 'navy' as const,
      title: 'Equipment & Crew Outrank Raw Proximity',
      body: 'An under-equipped Basic Life Support (BLS) ambulance 1 km away is explicitly excluded when patient risk indicates airway/monitor gear. CrashCare AI prefers escalating NO_SUITABLE_AMBULANCE over sending an unsafe match.',
    },
    {
      icon: Building2,
      badge: 'OSM NON-INFERENCE & TTL',
      tone: 'teal' as const,
      title: 'Hospital Readiness Is Never Guessed from Map Tags',
      body: 'OpenStreetMap names and emergency tags only locate facilities. Clinical CT, neurosurgery, and Neuro ICU readiness require explicit registry verification and expire automatically after 30 minutes (1800s TTL).',
    },
    {
      icon: Database,
      badge: 'HONEST DATA & SIMULATION',
      tone: 'amber' as const,
      title: 'Zero Fabricated Real-Time Claims',
      body: 'Simulation scenarios always carry is_simulation=true and clear amber badges. Road routes explicitly note OSRM estimation without live traffic. National baselines are attributed strictly to MoRTH 2022 official data.',
    },
    {
      icon: Lock,
      badge: 'HUMAN GATE & PRIVACY',
      tone: 'navy' as const,
      title: 'Authorized Reviewer Control & Witness PII Protection',
      body: 'Fusion merges, dispatch reservations, destination pre-alerts, and hospital responses require authorized X-Admin-Token review and append immutable AuditLog records. Public endpoints redact witness contact details.',
    },
  ];

  return (
    <div className="space-y-6">
      <SectionHeader
        title="Responsible AI & Clinical Boundaries"
        subtitle="Architectural safeguards that keep humans in command and distinguish sensor hints from clinical truth."
      />

      <Card className="space-y-3 border-l-4 border-l-[#168C83]">
        <div className="flex items-center justify-between flex-wrap gap-2">
          <h2 className="text-sm font-bold text-ops-text flex items-center gap-2">
            <ShieldCheck className="h-4 w-4 text-[#168C83]" />
            Epistemic State Legend Enforced Across All Screens
          </h2>
          <StatusBadge label="SAFETY INVARIANT" tone="teal" />
        </div>
        <div className="flex flex-wrap gap-2">
          <EvidenceSourceChip kind="Confirmed" label="Confirmed (Human / Clinical Verified)" />
          <EvidenceSourceChip kind="Sensor-Reported" label="Sensor-Reported (IoT Telemetry)" />
          <EvidenceSourceChip kind="Witness-Reported" label="Witness-Reported (Unverified Account)" />
          <EvidenceSourceChip kind="AI-Inferred" label="AI-Inferred (CCTV / Model Signal)" />
          <EvidenceSourceChip kind="Conflicting" label="Conflicting (Preserved for Review)" />
        </div>
      </Card>

      <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
        {pillars.map((p) => {
          const Icon = p.icon;
          return (
            <Card key={p.title} className="space-y-2.5 flex flex-col justify-between">
              <div className="space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <div className="flex h-9 w-9 items-center justify-center rounded-xl border border-ops-border bg-ops-elevated text-[#168C83]">
                    <Icon className="h-4 w-4" />
                  </div>
                  <StatusBadge label={p.badge} tone={p.tone} />
                </div>
                <h3 className="text-sm font-bold text-ops-text">{p.title}</h3>
                <p className="text-xs text-ops-muted leading-relaxed">{p.body}</p>
              </div>
            </Card>
          );
        })}
      </div>

      <Card className="p-4 border-amber-300/60 bg-amber-50/40 dark:bg-amber-500/10 flex items-start gap-3">
        <AlertOctagon className="h-5 w-5 text-amber-600 dark:text-amber-300 shrink-0 mt-0.5" />
        <div className="text-xs text-ops-text space-y-1">
          <p className="font-bold">When CrashCare AI Intentionally Refuses to Recommend</p>
          <p className="text-ops-muted">
            Safe-failure escalation (NO_SUITABLE_AMBULANCE / NO_SUITABLE_HOSPITAL) is a first-class safety outcome,
            never a suppressed error. You can trigger and verify this invariant directly from Simulation Lab.
          </p>
        </div>
      </Card>
    </div>
  );
}
