'use client';

import React from 'react';
import { AlertCircle, CheckCircle2, Circle, Clock } from 'lucide-react';
import type { NavSection } from '@/types/crashcare';

export type WorkflowStageState = 'COMPLETED' | 'ACTIVE' | 'PENDING' | 'BLOCKED';

export interface WorkflowStageInput {
  incidentStatus?: string | null;
  evidenceVerifiedCount?: number;
  evidenceTotalCount?: number;
  clinicalReviewStatus?: string | null;
  ambulanceStatus?: string | null;
  hospitalStatus?: string | null;
  preAlertStatus?: string | null;
}

interface StageItem {
  id: string;
  label: string;
  target: NavSection;
  state: WorkflowStageState;
  detail: string;
}

export function IncidentWorkflowStepper({
  incidentId,
  data,
  onNavigate,
  large = false,
}: {
  incidentId: number | null;
  data: WorkflowStageInput;
  onNavigate?: (section: NavSection) => void;
  large?: boolean;
}) {
  if (!incidentId) return null;

  const evDone = (data.evidenceTotalCount ?? 0) > 0 && (data.evidenceVerifiedCount ?? 0) > 0;
  const clinDone = data.clinicalReviewStatus === 'CLINICAL_REVIEW_RECORDED';

  const ambState: WorkflowStageState =
    data.ambulanceStatus === 'NO_SUITABLE_AMBULANCE'
      ? 'BLOCKED'
      : ['RESERVED', 'DISPATCHED', 'EN_ROUTE', 'ARRIVED_AT_SCENE', 'PATIENT_ONBOARD', 'TRANSPORTING', 'COMPLETED'].includes(
            String(data.ambulanceStatus || '')
          )
        ? 'COMPLETED'
        : data.ambulanceStatus === 'DISPATCH_PENDING_APPROVAL'
          ? 'ACTIVE'
          : 'PENDING';

  const hospState: WorkflowStageState =
    data.hospitalStatus === 'NO_SUITABLE_HOSPITAL'
      ? 'BLOCKED'
      : ['ACCEPTED', 'CONDITIONALLY_ACCEPTED', 'ARRIVAL_CONFIRMED'].includes(String(data.preAlertStatus || '')) ||
          data.hospitalStatus === 'DESTINATION_SELECTED'
        ? 'COMPLETED'
        : data.hospitalStatus === 'DESTINATION_PENDING_APPROVAL'
          ? 'ACTIVE'
          : 'PENDING';

  const handoverState: WorkflowStageState =
    data.preAlertStatus === 'ARRIVAL_CONFIRMED'
      ? 'COMPLETED'
      : hospState === 'COMPLETED'
        ? 'ACTIVE'
        : 'PENDING';

  const stages: StageItem[] = [
    {
      id: 'received',
      label: 'Incident Received',
      target: 'incidents',
      state: 'COMPLETED',
      detail: `#${incidentId}`,
    },
    {
      id: 'evidence',
      label: 'Evidence Review',
      target: 'evidence',
      state: evDone ? 'COMPLETED' : (data.evidenceTotalCount ?? 0) > 0 ? 'ACTIVE' : 'PENDING',
      detail: `${data.evidenceVerifiedCount ?? 0}/${data.evidenceTotalCount ?? 0} verified`,
    },
    {
      id: 'injury',
      label: 'Injury Assessment',
      target: 'injury',
      state: clinDone ? 'COMPLETED' : 'ACTIVE',
      detail: clinDone ? 'Clinician reviewed' : 'Review pending',
    },
    {
      id: 'ambulance',
      label: 'Ambulance Allocation',
      target: 'ambulances',
      state: ambState,
      detail: data.ambulanceStatus ? data.ambulanceStatus.replace(/_/g, ' ') : 'Not evaluated',
    },
    {
      id: 'hospital',
      label: 'Hospital Coordination',
      target: 'hospitals',
      state: hospState,
      detail: data.hospitalStatus ? data.hospitalStatus.replace(/_/g, ' ') : 'Not evaluated',
    },
    {
      id: 'handover',
      label: 'Emergency Handover',
      target: 'handover',
      state: handoverState,
      detail: data.preAlertStatus === 'ARRIVAL_CONFIRMED' ? 'Arrived' : 'Packet ready',
    },
  ];

  const badgeStyle = (state: WorkflowStageState) => {
    if (state === 'COMPLETED') return 'border-[#9CE0D9] bg-ops-teal-soft text-[#116962]';
    if (state === 'BLOCKED') return 'border-red-200 bg-red-50 text-red-900';
    if (state === 'ACTIVE') return 'border-powder-blue bg-light-powder text-deep-navy';
    return 'border-[#E2ECF2] bg-white text-charcoal/75';
  };

  const renderIcon = (state: WorkflowStageState) => {
    if (state === 'COMPLETED') return <CheckCircle2 className="h-3.5 w-3.5 text-[#168C83] shrink-0" />;
    if (state === 'BLOCKED') return <AlertCircle className="h-3.5 w-3.5 text-red-700 shrink-0" />;
    if (state === 'ACTIVE') return <Clock className="h-3.5 w-3.5 text-deep-navy shrink-0" />;
    return <Circle className="h-3.5 w-3.5 text-charcoal/40 shrink-0" />;
  };

  return (
    <div className="cc-card px-4 py-3.5">
      <div className="flex items-center justify-between gap-2 mb-2.5">
        <span className="text-[11px] font-bold uppercase tracking-wider text-charcoal/70">
          Response Coordination Pipeline — Incident #{incidentId}
        </span>
      </div>
      <div className="grid grid-cols-2 sm:grid-cols-3 xl:grid-cols-6 gap-2.5">
        {stages.map((st, idx) => (
          <button
            key={st.id}
            type="button"
            onClick={() => onNavigate?.(st.target)}
            className={`rounded-xl border text-left transition-all hover:shadow-soft ${
              large ? 'px-3.5 py-3' : 'px-3 py-2'
            } ${badgeStyle(st.state)}`}
          >
            <div className="flex items-center justify-between gap-1.5">
              <span className="text-[10px] font-bold uppercase opacity-70">0{idx + 1}</span>
              {renderIcon(st.state)}
            </div>
            <p className={`${large ? 'text-sm' : 'text-[11px] xl:text-xs'} font-bold mt-1 leading-tight`}>
              {st.label}
            </p>
            <p className={`${large ? 'text-xs' : 'text-[10px]'} opacity-85 truncate mt-0.5 capitalize`}>
              {st.detail}
            </p>
          </button>
        ))}
      </div>
    </div>
  );
}
