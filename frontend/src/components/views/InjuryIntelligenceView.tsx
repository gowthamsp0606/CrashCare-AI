'use client';

import React, { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  ClipboardPlus,
  Eye,
  HeartPulse,
  HelpCircle,
  ShieldAlert,
  Sparkles,
  Stethoscope,
} from 'lucide-react';
import { useCommandCentre } from '@/context/CommandCentreContext';
import { crashcareService } from '@/services/crashcareService';
import type {
  DispatchRecommendationResponse,
  EmergencyRecommendationResponse,
  EvidencePublicRead,
  HospitalRecommendationResponse,
  IncidentIntelligenceResponse,
} from '@/types/crashcare';
import { formatPercent } from '@/utils/formatters';
import { Card, ExpandableDetail, SectionHeader } from '@/components/ui/Card';
import { ConfidenceMeter } from '@/components/ui/ConfidenceMeter';
import { EvidenceSourceChip } from '@/components/ui/EvidenceSourceChip';
import { IncidentWorkflowStepper } from '@/components/ui/IncidentWorkflowStepper';
import { EmptyState, ErrorState, LoadingState, SafetyNoticeBanner } from '@/components/ui/StateBanner';
import { StatusBadge } from '@/components/ui/StatusBadge';

function formatObsItem(item: Record<string, unknown> | string): string {
  if (typeof item === 'string') return item;
  return String(item.description || item.observation || item.category || JSON.stringify(item));
}

export function InjuryIntelligenceView() {
  const {
    incidents,
    selectedIncidentId,
    setSelectedIncidentId,
    setActiveSection,
    refreshGlobalState,
    refreshNonce,
    pushToast,
  } = useCommandCentre();

  const [intel, setIntel] = useState<IncidentIntelligenceResponse | null>(null);
  const [rec, setRec] = useState<EmergencyRecommendationResponse | null>(null);
  const [ambRec, setAmbRec] = useState<DispatchRecommendationResponse | null>(null);
  const [hospRec, setHospRec] = useState<HospitalRecommendationResponse | null>(null);
  const [incEvents, setIncEvents] = useState<EvidencePublicRead[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [showAssessForm, setShowAssessForm] = useState(false);
  const [patientRef, setPatientRef] = useState('PAT-001');
  const [consciousness, setConsciousness] = useState('UNKNOWN');
  const [breathing, setBreathing] = useState('UNKNOWN');
  const [bleeding, setBleeding] = useState('UNKNOWN');
  const [entrapment, setEntrapment] = useState('UNKNOWN');
  const [injuryAreas, setInjuryAreas] = useState('');
  const [symptoms, setSymptoms] = useState('');
  const [spo2, setSpo2] = useState('');
  const [hr, setHr] = useState('');
  const [sbp, setSbp] = useState('');
  const [notes, setNotes] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const loadIntelligence = useCallback(async (incId: number) => {
    setLoading(true);
    setError(null);
    try {
      const [iData, rData, dRec, hRec, evRes] = await Promise.all([
        crashcareService.getIncidentIntelligence(incId),
        crashcareService.getIncidentRecommendations(incId),
        crashcareService.getDispatchRecommendation(incId).catch(() => null),
        crashcareService.getHospitalRecommendation(incId).catch(() => null),
        crashcareService.listEvents({ limit: 150 }).catch(() => ({ items: [] })),
      ]);
      setIntel(iData);
      setRec(rData);
      setAmbRec(dRec);
      setHospRec(hRec);
      setIncEvents(evRes.items.filter((e) => e.linked_incident_id === incId));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to fetch injury intelligence');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (selectedIncidentId) {
      void loadIntelligence(selectedIncidentId);
    } else {
      setIntel(null);
      setRec(null);
    }
  }, [selectedIncidentId, loadIntelligence, refreshNonce]);

  const handleSubmitAssessment = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedIncidentId) return;
    setSubmitting(true);
    try {
      const vital_signs: Record<string, number> = {};
      if (spo2.trim()) vital_signs.spo2 = Number(spo2);
      if (hr.trim()) vital_signs.hr = Number(hr);
      if (sbp.trim()) vital_signs.sbp = Number(sbp);

      await crashcareService.assessIncidentPatient(selectedIncidentId, {
        patient_reference: patientRef.trim() || 'PAT-001',
        consciousness_status: consciousness,
        breathing_status: breathing,
        major_visible_bleeding: bleeding,
        entrapment_status: entrapment,
        suspected_injury_areas: injuryAreas
          .split(',')
          .map((s) => s.trim())
          .filter(Boolean),
        reported_symptoms: symptoms
          .split(',')
          .map((s) => s.trim())
          .filter(Boolean),
        vital_signs: Object.keys(vital_signs).length > 0 ? vital_signs : null,
        assessment_source: 'RESPONDER_COMMAND_CONSOLE',
        clinical_review_status: 'CLINICAL_REVIEW_RECORDED',
        notes: notes.trim() || null,
      });

      pushToast({
        title: 'Responder Clinical Assessment Recorded',
        message: 'Urgency flags and transport requirements updated.',
        tone: 'success',
      });
      setShowAssessForm(false);
      await refreshGlobalState();
    } catch (err) {
      pushToast({
        title: 'Assessment Submission Failed',
        message: err instanceof Error ? err.message : 'Requires authorized X-Admin-Token.',
        tone: 'error',
      });
    } finally {
      setSubmitting(false);
    }
  };

  const selectedIncident = incidents.find((i) => i.id === selectedIncidentId);
  const directObservations = [
    ...(intel?.confirmed_observations || []),
    ...(intel?.reported_observations || []),
  ];

  return (
    <div className="space-y-5">
      <SectionHeader
        title="Injury Intelligence"
        subtitle="Clinically responsible trauma-awareness separating reported observations, AI-inferred possibilities, and missing patient data."
        action={
          <div className="flex flex-wrap items-center gap-2">
            {incidents.length > 0 && (
              <select
                aria-label="Select incident for injury review"
                value={selectedIncidentId ?? ''}
                onChange={(e) => setSelectedIncidentId(Number(e.target.value))}
                className="cc-input w-auto text-xs py-2"
              >
                {incidents.map((inc) => (
                  <option key={inc.id} value={inc.id}>
                    Incident #{inc.id} · {inc.incident_type}
                  </option>
                ))}
              </select>
            )}
            {selectedIncidentId && (
              <button
                type="button"
                onClick={() => setShowAssessForm((v) => !v)}
                className="cc-btn-teal text-xs py-2"
              >
                <ClipboardPlus className="h-4 w-4" />
                {showAssessForm ? 'Hide Assessment Form' : 'Record Responder Assessment'}
              </button>
            )}
          </div>
        }
      />

      {selectedIncidentId && selectedIncident && (
        <IncidentWorkflowStepper
          incidentId={selectedIncidentId}
          onNavigate={setActiveSection}
          data={{
            incidentStatus: selectedIncident.status,
            evidenceTotalCount: incEvents.length,
            evidenceVerifiedCount: incEvents.filter((e) => e.processing_status === 'VERIFIED').length,
            clinicalReviewStatus: intel?.clinical_review_status,
            ambulanceStatus: ambRec?.status,
            hospitalStatus: hospRec?.status,
            preAlertStatus: hospRec?.hospital_response_status,
          }}
        />
      )}

      <SafetyNoticeBanner
        title="Clinical Safety Boundary — Non-Diagnostic Tool"
        tone="amber"
        message={
          intel?.medical_safety_disclaimer ||
          'CrashCare AI highlights possible injury concerns from observed crash cues—it never diagnoses head, spinal, cardiac, or internal injuries. Qualified clinicians must perform patient evaluation.'
        }
      />

      {error && (
        <ErrorState
          message={error}
          onRetry={() => selectedIncidentId && void loadIntelligence(selectedIncidentId)}
        />
      )}

      {showAssessForm && selectedIncidentId && (
        <Card className="border-powder-blue bg-[#F9FCFE]">
          <h2 className="text-base font-bold text-deep-navy mb-3 flex items-center gap-2">
            <Stethoscope className="h-4 w-4 text-[#168C83]" />
            Responder Patient Assessment — Incident #{selectedIncidentId}
          </h2>
          <form onSubmit={handleSubmitAssessment} className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3.5">
            <div>
              <label htmlFor="inj-pat" className="cc-label">Patient Reference</label>
              <input id="inj-pat" value={patientRef} onChange={(e) => setPatientRef(e.target.value)} className="cc-input" />
            </div>
            <div>
              <label htmlFor="inj-cons" className="cc-label">Consciousness</label>
              <select id="inj-cons" value={consciousness} onChange={(e) => setConsciousness(e.target.value)} className="cc-input">
                <option value="UNKNOWN">UNKNOWN</option>
                <option value="ALERT">ALERT</option>
                <option value="VERBAL_RESPONSE">VERBAL_RESPONSE</option>
                <option value="PAIN_RESPONSE">PAIN_RESPONSE</option>
                <option value="UNRESPONSIVE">UNRESPONSIVE</option>
              </select>
            </div>
            <div>
              <label htmlFor="inj-breath" className="cc-label">Breathing Status</label>
              <select id="inj-breath" value={breathing} onChange={(e) => setBreathing(e.target.value)} className="cc-input">
                <option value="UNKNOWN">UNKNOWN</option>
                <option value="NORMAL">NORMAL</option>
                <option value="LABORED">LABORED</option>
                <option value="ABNORMAL">ABNORMAL</option>
                <option value="ABSENT">ABSENT</option>
              </select>
            </div>
            <div>
              <label htmlFor="inj-bleed" className="cc-label">Major Visible Bleeding</label>
              <select id="inj-bleed" value={bleeding} onChange={(e) => setBleeding(e.target.value)} className="cc-input">
                <option value="UNKNOWN">UNKNOWN</option>
                <option value="NONE">NONE</option>
                <option value="MODERATE">MODERATE</option>
                <option value="SEVERE">SEVERE</option>
              </select>
            </div>
            <div>
              <label htmlFor="inj-trap" className="cc-label">Entrapment Status</label>
              <select id="inj-trap" value={entrapment} onChange={(e) => setEntrapment(e.target.value)} className="cc-input">
                <option value="UNKNOWN">UNKNOWN</option>
                <option value="NOT_TRAPPED">NOT_TRAPPED</option>
                <option value="TRAPPED">TRAPPED</option>
              </select>
            </div>
            <div>
              <label htmlFor="inj-areas" className="cc-label">Suspected Injury Areas</label>
              <input
                id="inj-areas"
                value={injuryAreas}
                onChange={(e) => setInjuryAreas(e.target.value)}
                placeholder="e.g., Head, Chest"
                className="cc-input"
              />
            </div>
            <div>
              <label htmlFor="inj-symp" className="cc-label">Reported Symptoms</label>
              <input
                id="inj-symp"
                value={symptoms}
                onChange={(e) => setSymptoms(e.target.value)}
                placeholder="e.g., dizziness, headache"
                className="cc-input"
              />
            </div>
            <div className="grid grid-cols-3 gap-2">
              <div>
                <label htmlFor="inj-spo2" className="cc-label">SpO2%</label>
                <input id="inj-spo2" type="number" value={spo2} onChange={(e) => setSpo2(e.target.value)} placeholder="—" className="cc-input" />
              </div>
              <div>
                <label htmlFor="inj-hr" className="cc-label">HR</label>
                <input id="inj-hr" type="number" value={hr} onChange={(e) => setHr(e.target.value)} placeholder="—" className="cc-input" />
              </div>
              <div>
                <label htmlFor="inj-sbp" className="cc-label">SBP</label>
                <input id="inj-sbp" type="number" value={sbp} onChange={(e) => setSbp(e.target.value)} placeholder="—" className="cc-input" />
              </div>
            </div>
            <div>
              <label htmlFor="inj-notes" className="cc-label">Clinical Notes</label>
              <input id="inj-notes" value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="Responder observations..." className="cc-input" />
            </div>
            <div className="sm:col-span-2 lg:col-span-3 flex justify-end gap-2 pt-2">
              <button type="button" onClick={() => setShowAssessForm(false)} className="cc-btn-secondary text-xs">
                Cancel
              </button>
              <button type="submit" disabled={submitting} className="cc-btn-teal text-xs">
                {submitting ? 'Saving...' : 'Submit Clinical Assessment'}
              </button>
            </div>
          </form>
        </Card>
      )}

      {!selectedIncidentId ? (
        <EmptyState
          title="No Incident Selected"
          description="Select an active incident to inspect possible injury concerns and clinical uncertainty."
        />
      ) : loading && !intel ? (
        <LoadingState message={`Loading clinical support intelligence for Incident #${selectedIncidentId}...`} />
      ) : intel ? (
        <div className="space-y-6">
          {/* Urgency Header */}
          <Card className="flex flex-wrap items-center justify-between gap-4">
            <div className="flex items-center gap-3 flex-wrap">
              <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-red-50 border border-red-200 text-red-700">
                <HeartPulse className="h-6 w-6" />
              </div>
              <div>
                <div className="flex items-center gap-2 flex-wrap">
                  <h2 className="text-lg font-bold text-deep-navy">Incident #{intel.incident_id}</h2>
                  <StatusBadge label={intel.urgency_flag} />
                  <StatusBadge label={intel.clinical_review_status} />
                </div>
                <p className="text-xs text-charcoal/75 mt-0.5">
                  {intel.urgency_reasons[0] || rec?.incident_summary || intel.incident_type}
                </p>
              </div>
            </div>
            <div className="flex gap-2">
              <button
                type="button"
                onClick={() => setActiveSection('ambulances')}
                className="cc-btn-primary text-xs py-2"
              >
                Coordinate Ambulance <ArrowRight className="h-3.5 w-3.5" />
              </button>
              <button
                type="button"
                onClick={() => setActiveSection('hospitals')}
                className="cc-btn-secondary text-xs py-2"
              >
                Coordinate Hospital
              </button>
            </div>
          </Card>

          {/* Known / Inferred / Unknown Epistemic Triad + Non-Diagnostic Body-Region Concern Map */}
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            <Card className="p-3.5 border-l-4 border-l-[#168C83]">
              <EvidenceSourceChip kind="Confirmed" label="KNOWN (Direct Observations)" />
              <p className="text-lg font-bold text-ops-text mt-1 tabular-nums">{directObservations.length} cue(s)</p>
              <p className="text-[11px] text-ops-muted">Supplied by responder or corroborated sensor input</p>
            </Card>
            <Card className="p-3.5 border-l-4 border-l-amber-500">
              <EvidenceSourceChip kind="AI-Inferred" label="INFERRED (Non-Diagnostic)" />
              <p className="text-lg font-bold text-ops-text mt-1 tabular-nums">{intel.injury_concerns.length} concern(s)</p>
              <p className="text-[11px] text-ops-muted">Advisory triage signals requiring clinician check</p>
            </Card>
            <Card className="p-3.5 border-l-4 border-l-red-500">
              <EvidenceSourceChip kind="Conflicting" label="UNKNOWN (Unrecorded Vitals)" />
              <p className="text-lg font-bold text-red-600 dark:text-red-300 mt-1 tabular-nums">
                {intel.missing_information.length} field(s)
              </p>
              <p className="text-[11px] text-ops-muted">Vitals never fabricated when omitted by responders</p>
            </Card>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-stretch">
            <Card className="lg:col-span-4 flex flex-col items-center justify-center p-4">
              <p className="text-xs font-bold uppercase tracking-wider text-ops-muted mb-2">
                Implicated Anatomical Concern Zones
              </p>
              {(() => {
                const catsJoined = intel.injury_concerns.map((c) => c.category.toUpperCase()).join(' ');
                const headFlag = catsJoined.includes('HEAD') || catsJoined.includes('MULTI');
                const chestFlag = catsJoined.includes('CHEST') || catsJoined.includes('CARDIAC') || catsJoined.includes('MULTI');
                const spineFlag = catsJoined.includes('SPINE') || catsJoined.includes('BACK');
                const limbFlag = catsJoined.includes('BLEED') || catsJoined.includes('FRACTURE') || catsJoined.includes('LIMB') || catsJoined.includes('MULTI');
                return (
                  <svg viewBox="0 0 180 210" className="w-40 h-44" role="img" aria-label="Body region concern indicators">
                    {/* Silhouette outline */}
                    <circle cx="90" cy="30" r="18" fill={headFlag ? 'rgba(239,68,68,0.28)' : 'rgba(148,163,184,0.18)'} stroke={headFlag ? '#EF4444' : '#64748B'} strokeWidth="2" />
                    <rect x="64" y="54" width="52" height="58" rx="10" fill={chestFlag ? 'rgba(245,158,11,0.28)' : 'rgba(148,163,184,0.18)'} stroke={chestFlag ? '#F59E0B' : '#64748B'} strokeWidth="2" />
                    <line x1="90" y1="56" x2="90" y2="112" stroke={spineFlag ? '#EF4444' : '#94A3B8'} strokeWidth={spineFlag ? 4 : 2} strokeDasharray="4 2" />
                    <rect x="44" y="58" width="14" height="52" rx="6" fill={limbFlag ? 'rgba(245,158,11,0.22)' : 'rgba(148,163,184,0.14)'} stroke="#64748B" strokeWidth="1.5" />
                    <rect x="122" y="58" width="14" height="52" rx="6" fill={limbFlag ? 'rgba(245,158,11,0.22)' : 'rgba(148,163,184,0.14)'} stroke="#64748B" strokeWidth="1.5" />
                    <rect x="67" y="118" width="18" height="68" rx="7" fill={limbFlag ? 'rgba(245,158,11,0.28)' : 'rgba(148,163,184,0.18)'} stroke={limbFlag ? '#F59E0B' : '#64748B'} strokeWidth="1.8" />
                    <rect x="95" y="118" width="18" height="68" rx="7" fill={limbFlag ? 'rgba(245,158,11,0.28)' : 'rgba(148,163,184,0.18)'} stroke={limbFlag ? '#F59E0B' : '#64748B'} strokeWidth="1.8" />
                    <text x="90" y="202" textAnchor="middle" fontSize="9.5" fill="currentColor" className="opacity-70">
                      {headFlag ? 'Head zone flagged · ' : ''}{chestFlag ? 'Thorax · ' : ''}{limbFlag ? 'Extremities' : 'Verify on scene'}
                    </text>
                  </svg>
                );
              })()}
            </Card>

            {/* Direct Observations vs AI Inference Separation */}
            <div className="lg:col-span-8 grid grid-cols-1 md:grid-cols-2 gap-4">
              <Card className="p-4 border-l-4 border-l-[#168C83] space-y-2">
                <div className="flex items-center justify-between">
                  <h3 className="text-sm font-bold text-deep-navy flex items-center gap-2">
                    <Eye className="h-4 w-4 text-[#168C83]" /> Confirmed &amp; Sensor/Witness Cues
                  </h3>
                  <StatusBadge label="DIRECT OBSERVATION" tone="teal" />
                </div>
                {directObservations.length === 0 ? (
                  <p className="text-xs text-charcoal/70">No direct responder or corroborated observations yet.</p>
                ) : (
                  <ul className="space-y-1.5 text-xs text-charcoal/85 list-disc pl-4">
                    {directObservations.map((obs, idx) => (
                      <li key={idx}>{formatObsItem(obs)}</li>
                    ))}
                  </ul>
                )}
              </Card>

              <Card className="p-4 border-l-4 border-l-amber-500 space-y-2">
                <div className="flex items-center justify-between">
                  <h3 className="text-sm font-bold text-deep-navy flex items-center gap-2">
                    <Sparkles className="h-4 w-4 text-amber-700" /> AI-Inferred Preliminary Signals
                  </h3>
                  <StatusBadge label="AI-INFERRED" tone="amber" />
                </div>
                {intel.inferred_observations.length === 0 ? (
                  <p className="text-xs text-charcoal/70">No standalone AI inferences flagged.</p>
                ) : (
                  <ul className="space-y-1.5 text-xs text-charcoal/85 list-disc pl-4">
                    {intel.inferred_observations.map((obs, idx) => (
                      <li key={idx}>{formatObsItem(obs)}</li>
                    ))}
                  </ul>
                )}
              </Card>
            </div>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
            {/* Possible Injury Concerns */}
            <Card className="lg:col-span-7 space-y-3">
              <h3 className="text-base font-bold text-deep-navy">
                Possible Injury Concerns ({intel.injury_concerns.length})
              </h3>
              {intel.injury_concerns.length === 0 ? (
                <p className="text-xs text-charcoal/70">No possible injury concerns flagged from current evidence.</p>
              ) : (
                <div className="space-y-3">
                  {intel.injury_concerns.map((concern, idx) => (
                    <div key={idx} className="rounded-xl border border-[#E2ECF2] bg-[#FAFDFE] p-4">
                      <div className="flex items-center justify-between gap-2 flex-wrap">
                        <span className="text-sm font-bold text-deep-navy">
                          {concern.category.replace(/_/g, ' ')}
                        </span>
                        <div className="flex items-center gap-1.5">
                          <StatusBadge label={`Confidence ${formatPercent(concern.confidence)}`} tone="navy" />
                          {concern.status && <StatusBadge label={concern.status} />}
                        </div>
                      </div>
                      <p className="text-xs text-charcoal/85 mt-1.5">{concern.explanation}</p>
                      <div className="mt-2.5 max-w-xs">
                        <ConfidenceMeter
                          compact
                          value={concern.confidence}
                          label="Signal Confidence"
                          uncertain={intel.clinical_review_status !== 'CLINICAL_REVIEW_RECORDED'}
                        />
                      </div>
                      <ExpandableDetail title="Supporting cues & uncertainty notes" className="mt-3">
                        <ul className="text-xs text-charcoal/80 space-y-1 list-disc pl-4">
                          {(concern.supporting_evidence || []).map((obs, oIdx) => (
                            <li key={oIdx}>{obs}</li>
                          ))}
                          {concern.uncertainty_note && (
                            <li className="text-amber-800">Uncertainty: {concern.uncertainty_note}</li>
                          )}
                        </ul>
                      </ExpandableDetail>
                    </div>
                  ))}
                </div>
              )}
            </Card>

            {/* Missing Clinical Information & Professional Review */}
            <div className="lg:col-span-5 space-y-5">
              <Card>
                <h3 className="text-sm font-bold text-deep-navy flex items-center gap-2 mb-3">
                  <HelpCircle className="h-4 w-4 text-amber-700" />
                  Missing Clinical Information ({intel.missing_information.length})
                </h3>
                {intel.missing_information.length === 0 ? (
                  <p className="text-xs text-[#116962] font-medium">
                    Baseline consciousness, breathing, and responder assessment supplied.
                  </p>
                ) : (
                  <ul className="space-y-1.5 text-xs text-amber-900 bg-amber-50/70 border border-amber-200 rounded-xl p-3">
                    {intel.missing_information.map((m, i) => (
                      <li key={i}>• {m}</li>
                    ))}
                  </ul>
                )}

                {intel.conflicting_observations.length > 0 && (
                  <div className="mt-3 rounded-xl border border-red-200 bg-red-50/70 p-3 text-xs text-red-900">
                    <p className="font-bold flex items-center gap-1.5 mb-1">
                      <AlertTriangle className="h-3.5 w-3.5 text-red-700" /> Conflicting Observations
                    </p>
                    <ul className="space-y-1 list-disc pl-4">
                      {intel.conflicting_observations.map((c, i) => (
                        <li key={i}>{formatObsItem(c)}</li>
                      ))}
                    </ul>
                  </div>
                )}
              </Card>

              {rec && (
                <Card>
                  <h3 className="text-sm font-bold text-deep-navy flex items-center gap-2 mb-2.5">
                    <ShieldAlert className="h-4 w-4 text-deep-navy" />
                    Recommended Professional Assessment
                  </h3>
                  <ul className="space-y-2 text-xs text-charcoal/85">
                    {rec.recommended_actions.map((act, i) => (
                      <li key={i} className="rounded-xl border border-[#E2ECF2] bg-[#FAFDFE] p-3">
                        {typeof act === 'string' ? (
                          <span className="font-semibold text-deep-navy block">{act}</span>
                        ) : (
                          <>
                            <span className="font-bold text-deep-navy block">{act.action || 'Action'}</span>
                            {act.rationale && <span className="text-charcoal/75">{act.rationale}</span>}
                          </>
                        )}
                      </li>
                    ))}
                  </ul>
                </Card>
              )}
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}
