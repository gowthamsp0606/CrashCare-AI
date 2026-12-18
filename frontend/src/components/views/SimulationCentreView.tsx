'use client';

import React, { useState } from 'react';
import {
  ArrowRight,
  CheckCircle2,
  FlaskConical,
  Play,
  Radio,
  ShieldCheck,
} from 'lucide-react';
import { useCommandCentre } from '@/context/CommandCentreContext';
import { crashcareService } from '@/services/crashcareService';
import type { IoTScenario } from '@/types/crashcare';
import { Card, ExpandableDetail, SectionHeader } from '@/components/ui/Card';
import { SafetyNoticeBanner } from '@/components/ui/StateBanner';
import { StatusBadge } from '@/components/ui/StatusBadge';

interface ScenarioSpec {
  id: string;
  title: string;
  badge: string;
  description: string;
  expectedWorkflow: string;
  iotScenario: IoTScenario;
  witnessText: string;
  witnessOffsetLat: number;
  witnessOffsetLon: number;
  nextSection: 'evidence' | 'ambulances' | 'hospitals' | 'injury' | 'handover';
}

const SCENARIOS: ScenarioSpec[] = [
  {
    id: 'head-injury',
    title: 'Possible Head Injury — Capability-First Override',
    badge: 'ALS / NEURO TRAUMA',
    description:
      'Collision at Salem NH-44 where a nearby BLS unit lacks airway & monitor equipment, favoring a farther ALS unit and Neuro Trauma Centre.',
    expectedWorkflow: 'IoT + Witness -> Fusion Proposal -> ALS Match -> Neuro Trauma Match -> Handover',
    iotScenario: 'POSSIBLE_COLLISION',
    witnessText:
      '[SIMULATION] High-speed intersection collision; driver appears unconscious with minor head laceration.',
    witnessOffsetLat: 0.00015,
    witnessOffsetLon: 0.00015,
    nextSection: 'hospitals',
  },
  {
    id: 'multiple-trauma',
    title: 'Multiple Trauma — Critical Care Escalation',
    badge: 'MULTI-TRAUMA',
    description:
      'Multi-vehicle highway impact flagging urgent clinical assessment, ICU capability, blood bank, and emergency surgical readiness.',
    expectedWorkflow: 'IoT + Witness -> Multi-Trauma Flag -> ICU & Theatre Filter -> Handover',
    iotScenario: 'EMERGENCY_BUTTON',
    witnessText:
      '[SIMULATION] Multi-vehicle pileup; severe visible bleeding and suspected chest and femur trauma.',
    witnessOffsetLat: 0.0001,
    witnessOffsetLon: -0.0001,
    nextSection: 'injury',
  },
  {
    id: 'conflicting-evidence',
    title: 'Conflicting Evidence — Sensor vs Witness Disagreement',
    badge: 'CONFLICT_DETECTED',
    description:
      'High-G IoT impact conflicts with a bystander report claiming no injuries. Preserves conflict transparently without hiding either signal.',
    expectedWorkflow: 'IoT Collision + Non-Injury Witness -> Conflict Preserved -> Manual Clinical Review',
    iotScenario: 'POSSIBLE_COLLISION',
    witnessText:
      '[SIMULATION] Saw vehicle stop near junction; occupant walked away fine with no visible injury.',
    witnessOffsetLat: 0.0002,
    witnessOffsetLon: 0.0001,
    nextSection: 'evidence',
  },
  {
    id: 'false-match',
    title: 'False Evidence Match Prevention',
    badge: 'KEEP_SEPARATE',
    description:
      'Two reports separated geographically (~4 km across Salem) ensure EvidenceFusionEngine keeps unrelated events strictly unmerged.',
    expectedWorkflow: 'IoT North Salem + Witness South Salem -> Low Correlation -> Kept Separate',
    iotScenario: 'SUDDEN_BRAKING',
    witnessText: '[SIMULATION] Unrelated fender bender across south ring road bypass.',
    witnessOffsetLat: -0.035,
    witnessOffsetLon: -0.035,
    nextSection: 'evidence',
  },
  {
    id: 'insufficient-info',
    title: 'Insufficient Clinical Information',
    badge: 'INSUFFICIENT_INFO',
    description:
      'Emergency telemetry arrives without vitals or breathing confirmation. System refuses medical diagnosis and surfaces missing fields.',
    expectedWorkflow: 'IoT Telemetry Only -> Missing Vitals Highlighted -> Reviewer Prompted',
    iotScenario: 'WEAK_GPS_SIGNAL',
    witnessText: '[SIMULATION] Heard screeching tires near bypass ramp, could not see occupants.',
    witnessOffsetLat: 0.0003,
    witnessOffsetLon: -0.0002,
    nextSection: 'injury',
  },
  {
    id: 'no-ambulance',
    title: 'No Suitable Ambulance Escalation',
    badge: 'ESCALATION_FLOW',
    description:
      'Evaluates fleet when no available unit meets mandatory critical-care requirements, proving the engine never downgrades to under-equipped units.',
    expectedWorkflow: 'Capability Check -> Excludes Unqualified Units -> Mutual-Aid Escalation Banner',
    iotScenario: 'POSSIBLE_COLLISION',
    witnessText:
      '[SIMULATION] Unresponsive passenger trapped in cabin requiring ventilator & advanced airway kit.',
    witnessOffsetLat: 0.0001,
    witnessOffsetLon: 0.0002,
    nextSection: 'ambulances',
  },
  {
    id: 'no-hospital',
    title: 'No Suitable Hospital Escalation',
    badge: 'READINESS_GATE',
    description:
      'Demonstrates strict capability-first hospital filtering where unverified OSM hospitals and stale ICU records are excluded rather than assumed.',
    expectedWorkflow: 'OSM Discovery -> Readiness Gate -> Pre-Alert Blocked -> Escalation',
    iotScenario: 'EMERGENCY_BUTTON',
    witnessText:
      '[SIMULATION] Suspected spinal & neuro trauma near Omalur bypass; requires verified ICU and theatre.',
    witnessOffsetLat: 0.0004,
    witnessOffsetLon: 0.0002,
    nextSection: 'hospitals',
  },
  {
    id: 'full-handover',
    title: 'Complete Coordination & Handover Workflow',
    badge: 'END_TO_END',
    description:
      'Generates multi-source crash telemetry & witness cues across Salem to demonstrate fusion, ambulance matching, routing, and emergency handover.',
    expectedWorkflow: 'IoT + Witness -> Fusion -> Injury Review -> Transport -> Handover Packet',
    iotScenario: 'POSSIBLE_COLLISION',
    witnessText:
      '[SIMULATION] Side-impact collision at Salem Junction; conscious occupant reports chest tenderness.',
    witnessOffsetLat: 0.00012,
    witnessOffsetLon: 0.00012,
    nextSection: 'handover',
  },
];

export function SimulationCentreView() {
  const { setActiveSection, refreshGlobalState, pushToast } = useCommandCentre();

  const [selectedId, setSelectedId] = useState<string>(SCENARIOS[0].id);
  const [iotScenario, setIotScenario] = useState<IoTScenario>('POSSIBLE_COLLISION');
  const [deviceCount, setDeviceCount] = useState(1);
  const [seed, setSeed] = useState(42);
  const [busy, setBusy] = useState(false);
  const [lastExecution, setLastExecution] = useState<Record<string, unknown> | null>(null);
  const [executionLogs, setExecutionLogs] = useState<string[]>([]);

  const appendLog = (msg: string) =>
    setExecutionLogs((prev) => [`[${new Date().toLocaleTimeString()}] ${msg}`, ...prev].slice(0, 14));

  const runLiveScenario = async (spec: ScenarioSpec) => {
    setSelectedId(spec.id);
    setBusy(true);
    try {
      appendLog(`Running Scenario: ${spec.title} (Salem 11.6643, 78.1460)...`);
      const iot = await crashcareService.simulateIoTEvents({
        scenario: spec.iotScenario,
        device_count: 1,
        events_per_device: 1,
        base_latitude: 11.6643,
        base_longitude: 78.1460,
        seed: Math.floor(Date.now() % 100000),
      });

      const fd = new FormData();
      fd.append('description', spec.witnessText);
      fd.append('event_category', 'POSSIBLE_COLLISION');
      fd.append('event_time', new Date().toISOString());
      fd.append('latitude', (11.6643 + spec.witnessOffsetLat).toFixed(5));
      fd.append('longitude', (78.146 + spec.witnessOffsetLon).toFixed(5));
      fd.append('location_description', 'Salem NH-44 Bypass Corridor (SIMULATION)');
      const wit = await crashcareService.submitWitnessReport(fd);

      const fusion = await crashcareService.runFusion();
      const summaryPayload = {
        scenario: spec.title,
        simulation_label: iot.simulation_label,
        iot_ingested: iot.ingested_count,
        witness_evidence_id: wit.evidence_id,
        fusion_eligible_evidences: fusion.eligible_evidence_count,
        fusion_proposals_generated: fusion.proposals_count,
      };
      setLastExecution(summaryPayload);
      appendLog(
        `Done -> IoT: ${iot.ingested_count} · Witness: ${wit.evidence_id.slice(0, 10)} · Proposals: ${fusion.proposals_count}`
      );
      pushToast({
        title: `Executed: ${spec.title}`,
        message: `${fusion.proposals_count} fusion proposal(s) ready in Evidence Intelligence.`,
        tone: 'success',
      });
      await refreshGlobalState();
    } catch (err) {
      pushToast({
        title: 'Scenario Execution Error',
        message: err instanceof Error ? err.message : 'Unable to execute backend scenario',
        tone: 'error',
      });
    } finally {
      setBusy(false);
    }
  };

  const handleCustomIoTSimulate = async () => {
    setBusy(true);
    try {
      const res = await crashcareService.simulateIoTEvents({
        scenario: iotScenario,
        device_count: deviceCount,
        events_per_device: 1,
        base_latitude: 11.6643,
        base_longitude: 78.1460,
        seed,
      });
      setLastExecution(res as unknown as Record<string, unknown>);
      appendLog(
        `Custom IoT (${res.simulation_label}): ${res.scenario} -> ingested=${res.ingested_count}, duplicates=${res.duplicate_count}`
      );
      pushToast({
        title: `IoT Simulation: ${res.scenario}`,
        message: `${res.ingested_count} event(s) stored in SQLite.`,
        tone: 'success',
      });
      await refreshGlobalState();
    } catch (err) {
      pushToast({
        title: 'IoT Simulation Failed',
        message: err instanceof Error ? err.message : 'Error calling /events/iot/simulate',
        tone: 'error',
      });
    } finally {
      setBusy(false);
    }
  };

  const activeSpec = SCENARIOS.find((s) => s.id === selectedId) || SCENARIOS[0];

  return (
    <div className="space-y-6">
      <SectionHeader
        title="Simulation Lab"
        subtitle="Launch reproducible simulation scenarios through live FastAPI ingestion, fusion, injury intelligence, and coordination pipelines."
        action={
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={busy}
              onClick={() => {
                void (async () => {
                  setBusy(true);
                  try {
                    const res = await crashcareService.resetAndRunHeroScenario();
                    setLastExecution(res as unknown as Record<string, unknown>);
                    appendLog(`HERO RESET GREEN: Incident #${res.hero_incident_id} -> ${res.recommended_ambulance} -> ${res.recommended_hospital}`);
                    pushToast({
                      title: 'Hero Scenario Reset (GREEN)',
                      message: `Incident #${res.hero_incident_id}: ${res.recommended_ambulance} -> ${res.recommended_hospital}`,
                      tone: 'success',
                    });
                    await refreshGlobalState();
                  } catch (err) {
                    pushToast({
                      title: 'Hero Reset Failed',
                      message: err instanceof Error ? err.message : 'Unable to reset simulation scenario',
                      tone: 'error',
                    });
                  } finally {
                    setBusy(false);
                  }
                })();
              }}
              className="cc-btn-teal text-xs py-2"
            >
              <ShieldCheck className="h-3.5 w-3.5" />
              {busy ? 'Resetting...' : 'Reset & Run Hero Scenario'}
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => {
                void (async () => {
                  setBusy(true);
                  try {
                    const res = await crashcareService.runSafeFailureScenario();
                    setLastExecution(res as unknown as Record<string, unknown>);
                    appendLog(`SAFE-FAILURE ESCALATION: Incident #${res.incident_id} -> ${res.ambulance_status} / ${res.hospital_status}`);
                    pushToast({
                      title: 'Safe-Failure Scenario Triggered',
                      message: `${res.ambulance_status} & ${res.hospital_status} demonstrated cleanly.`,
                      tone: 'warning',
                    });
                    await refreshGlobalState();
                  } catch (err) {
                    pushToast({
                      title: 'Safe-Failure Run Failed',
                      message: err instanceof Error ? err.message : 'Unable to run safe-failure scenario',
                      tone: 'error',
                    });
                  } finally {
                    setBusy(false);
                  }
                })();
              }}
              className="cc-btn-secondary text-xs py-2"
            >
              <Radio className="h-3.5 w-3.5" />
              Safe-Failure Escalation
            </button>
          </div>
        }
      />

      <SafetyNoticeBanner
        title="Explicit Simulation Separation"
        tone="amber"
        message="Every scenario here runs against live backend ingestion & fusion services with is_simulation=true clearly tagged on all generated records."
      />

      {/* Selectable Scenario Cards */}
      <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
        {SCENARIOS.map((spec) => {
          const isSelected = spec.id === selectedId;
          return (
            <Card
              key={spec.id}
              interactive
              onClick={() => setSelectedId(spec.id)}
              className={`flex flex-col justify-between gap-4 ${
                isSelected ? 'ring-2 ring-deep-navy border-deep-navy bg-[#F9FCFE]' : ''
              }`}
            >
              <div className="space-y-2.5">
                <div className="flex items-center justify-between gap-2 flex-wrap">
                  <StatusBadge label="SIMULATION" tone="amber" />
                  <StatusBadge label={spec.badge} tone="navy" />
                </div>
                <h3 className="text-sm font-bold text-deep-navy">{spec.title}</h3>
                <p className="text-xs text-charcoal/80 leading-relaxed">{spec.description}</p>
                <div className="rounded-lg bg-[#F4F9FC] border border-[#DCEAF1] px-2.5 py-2 text-[11px] text-charcoal/80">
                  <strong className="text-deep-navy">Workflow:</strong> {spec.expectedWorkflow}
                </div>
              </div>

              <div className="flex items-center justify-between gap-2 pt-2 border-t border-[#DCEAF1]">
                <button
                  type="button"
                  disabled={busy}
                  onClick={(e) => {
                    e.stopPropagation();
                    void runLiveScenario(spec);
                  }}
                  className="cc-btn-primary text-xs py-1.5 flex-1"
                >
                  <Play className="h-3.5 w-3.5" /> {busy && isSelected ? 'Executing...' : 'Run Scenario'}
                </button>
                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    setActiveSection(spec.nextSection);
                  }}
                  className="cc-btn-secondary text-xs py-1.5 px-2.5"
                  title="Inspect target workspace"
                >
                  <ArrowRight className="h-3.5 w-3.5" />
                </button>
              </div>
            </Card>
          );
        })}
      </div>

      {/* Live Backend Execution Output */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        <Card className="lg:col-span-7 space-y-3">
          <div className="flex items-center justify-between flex-wrap gap-2">
            <h3 className="text-base font-bold text-deep-navy flex items-center gap-2">
              <FlaskConical className="h-4 w-4 text-teal-700" />
              Backend Execution Result
            </h3>
            <button
              type="button"
              onClick={() => setActiveSection('evidence')}
              className="cc-btn-teal text-xs py-1.5"
            >
              Inspect in Evidence Intelligence <ArrowRight className="h-3.5 w-3.5" />
            </button>
          </div>

          {lastExecution ? (
            <div className="space-y-3">
              <div className="rounded-xl border border-teal-200 bg-ops-teal-soft px-3.5 py-2.5 text-xs text-teal-900 flex items-center gap-2">
                <CheckCircle2 className="h-4 w-4 shrink-0" />
                <span>
                  Executed against live FastAPI backend. Open <strong>Evidence Intelligence</strong> to review and approve generated proposals.
                </span>
              </div>
              <pre className="rounded-xl bg-[#FAFDFE] border border-[#DCEAF1] p-3.5 text-xs font-mono text-deep-navy overflow-x-auto">
                {JSON.stringify(lastExecution, null, 2)}
              </pre>
            </div>
          ) : (
            <p className="text-xs text-charcoal/70 py-4">
              Select any scenario card above and click <strong>Run Scenario</strong> to execute real backend telemetry & fusion endpoints ({activeSpec.title}).
            </p>
          )}

          {executionLogs.length > 0 && (
            <ExpandableDetail title={`Execution Console (${executionLogs.length})`} defaultOpen>
              <div className="space-y-1 text-[11px] font-mono text-charcoal/85 pt-1">
                {executionLogs.map((l, i) => (
                  <p key={i}>{l}</p>
                ))}
              </div>
            </ExpandableDetail>
          )}
        </Card>

        {/* Preserved Batch IoT Simulator */}
        <Card className="lg:col-span-5 space-y-3">
          <h3 className="text-sm font-bold text-deep-navy flex items-center gap-2">
            <Radio className="h-4 w-4 text-deep-navy" />
            Custom IoT Telemetry Generator (Salem Default)
          </h3>
          <p className="text-xs text-charcoal/75">
            Run any of the 7 backend IoT scenarios directly into the validation & deduplication queue.
          </p>
          <div className="space-y-3">
            <div>
              <label className="cc-label">IoT Scenario</label>
              <select
                value={iotScenario}
                onChange={(e) => setIotScenario(e.target.value as IoTScenario)}
                className="cc-input text-xs"
              >
                <option value="POSSIBLE_COLLISION">POSSIBLE_COLLISION</option>
                <option value="EMERGENCY_BUTTON">EMERGENCY_BUTTON</option>
                <option value="SUDDEN_BRAKING">SUDDEN_BRAKING</option>
                <option value="NORMAL_MOVEMENT">NORMAL_MOVEMENT</option>
                <option value="SENSOR_MALFUNCTION">SENSOR_MALFUNCTION</option>
                <option value="DUPLICATE_EVENT">DUPLICATE_EVENT</option>
                <option value="WEAK_GPS_SIGNAL">WEAK_GPS_SIGNAL</option>
              </select>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="cc-label">Devices</label>
                <input
                  type="number"
                  min={1}
                  max={10}
                  value={deviceCount}
                  onChange={(e) => setDeviceCount(Number(e.target.value) || 1)}
                  className="cc-input text-xs"
                />
              </div>
              <div>
                <label className="cc-label">Deterministic Seed</label>
                <input
                  type="number"
                  value={seed}
                  onChange={(e) => setSeed(Number(e.target.value) || 42)}
                  className="cc-input text-xs"
                />
              </div>
            </div>
            <button
              type="button"
              disabled={busy}
              onClick={() => void handleCustomIoTSimulate()}
              className="cc-btn-secondary w-full text-xs"
            >
              <ShieldCheck className="h-3.5 w-3.5" /> Trigger IoT Packet Batch
            </button>
          </div>
        </Card>
      </div>
    </div>
  );
}
