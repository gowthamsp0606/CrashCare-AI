'use client';

import React from 'react';
import { CommandCentreProvider, useCommandCentre } from '@/context/CommandCentreContext';
import { CommandShell } from '@/components/layout/CommandShell';
import { OverviewView } from '@/components/views/OverviewView';
import { LiveIncidentsView } from '@/components/views/LiveIncidentsView';
import { EvidenceIntelligenceView } from '@/components/views/EvidenceIntelligenceView';
import { InjuryIntelligenceView } from '@/components/views/InjuryIntelligenceView';
import { AmbulanceAllocationView } from '@/components/views/AmbulanceAllocationView';
import { HospitalMatchingView } from '@/components/views/HospitalMatchingView';
import { EmergencyHandoverView } from '@/components/views/EmergencyHandoverView';
import { SimulationCentreView } from '@/components/views/SimulationCentreView';
import { AnalyticsView } from '@/components/views/AnalyticsView';
import { AuditTrailView } from '@/components/views/AuditTrailView';
import { ResponsibleAIView } from '@/components/views/ResponsibleAIView';
import { SettingsView } from '@/components/views/SettingsView';
import { PresentationWorkspace } from '@/components/views/PresentationWorkspace';

function CrashCareWorkspace() {
  const { activeSection, presentationMode } = useCommandCentre();

  if (presentationMode) {
    return <PresentationWorkspace />;
  }

  switch (activeSection) {
    case 'overview':
      return <OverviewView />;
    case 'incidents':
      return <LiveIncidentsView />;
    case 'evidence':
      return <EvidenceIntelligenceView />;
    case 'injury':
      return <InjuryIntelligenceView />;
    case 'ambulances':
      return <AmbulanceAllocationView />;
    case 'hospitals':
      return <HospitalMatchingView />;
    case 'handover':
      return <EmergencyHandoverView />;
    case 'simulation':
      return <SimulationCentreView />;
    case 'analytics':
      return <AnalyticsView />;
    case 'audit':
      return <AuditTrailView />;
    case 'responsible-ai':
      return <ResponsibleAIView />;
    case 'settings':
      return <SettingsView />;
    default:
      return <OverviewView />;
  }
}

export default function HomePage() {
  return (
    <CommandCentreProvider>
      <CommandShell>
        <CrashCareWorkspace />
      </CommandShell>
    </CommandCentreProvider>
  );
}
