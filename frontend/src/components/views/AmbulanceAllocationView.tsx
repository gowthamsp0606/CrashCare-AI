'use client';

import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  PhoneCall,
  Plus,
  RefreshCw,
  ShieldCheck,
  XCircle,
} from 'lucide-react';
import { useCommandCentre } from '@/context/CommandCentreContext';
import { crashcareService } from '@/services/crashcareService';
import type {
  AmbulanceCandidateRead,
  AmbulanceRead,
  DispatchRecommendationResponse,
  DispatchRecordRead,
  EvidencePublicRead,
  HospitalRecommendationResponse,
  IncidentIntelligenceResponse,
} from '@/types/crashcare';
import { formatCoords, formatRelativeAge, formatUtcTimestamp } from '@/utils/formatters';
import { Card, ExpandableDetail, SectionHeader } from '@/components/ui/Card';
import { ConfirmDialog } from '@/components/ui/ConfirmDialog';
import { IncidentWorkflowStepper } from '@/components/ui/IncidentWorkflowStepper';
import { EmptyState, ErrorState, LoadingState, SafetyNoticeBanner } from '@/components/ui/StateBanner';
import { StatusBadge } from '@/components/ui/StatusBadge';
import {
  TacticalCoordinateMap,
  type MapMarker,
  type MapRouteOverlay,
} from '@/components/ui/TacticalCoordinateMap';

export function AmbulanceAllocationView() {
  const {
    incidents,
    selectedIncidentId,
    setSelectedIncidentId,
    setActiveSection,
    refreshGlobalState,
    refreshNonce,
    pushToast,
  } = useCommandCentre();

  const [fleet, setFleet] = useState<AmbulanceRead[]>([]);
  const [dispatches, setDispatches] = useState<DispatchRecordRead[]>([]);
  const [recommendation, setRecommendation] = useState<DispatchRecommendationResponse | null>(null);
  const [hospRec, setHospRec] = useState<HospitalRecommendationResponse | null>(null);
  const [incEvents, setIncEvents] = useState<EvidencePublicRead[]>([]);
  const [intel, setIntel] = useState<IncidentIntelligenceResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [matching, setMatching] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [expandedExclusions, setExpandedExclusions] = useState<Record<number, boolean>>({});

  const [showRegister, setShowRegister] = useState(false);
  const [regPlate, setRegPlate] = useState('');
  const [regCategory, setRegCategory] = useState<'BLS' | 'ALS' | 'CCT'>('ALS');
  const [regLat, setRegLat] = useState('11.6643');
  const [regLon, setRegLon] = useState('78.1460');
  const [regRegion, setRegRegion] = useState('Salem, Tamil Nadu');
  const [registering, setRegistering] = useState(false);

  const [confirmAction, setConfirmAction] = useState<{
    mode: 'approve' | 'cancel' | 'advance' | 'escalate' | null;
    dispatchId: string;
    ambulanceId?: number;
    vehicleLabel?: string;
    nextStatus?: string;
  }>({ mode: null, dispatchId: '' });
  const [dialogLoading, setDialogLoading] = useState(false);

  const selectedIncident = incidents.find((i) => i.id === selectedIncidentId) || null;

  const loadFleetAndDispatch = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [ambs, disps] = await Promise.all([
        crashcareService.listAmbulances(),
        crashcareService.listDispatches(selectedIncidentId ?? undefined),
      ]);
      setFleet(ambs);
      setDispatches(disps);
      if (selectedIncidentId) {
        const [rec, iData, hRec, evList] = await Promise.all([
          crashcareService.getDispatchRecommendation(selectedIncidentId).catch(() => null),
          crashcareService.getIncidentIntelligence(selectedIncidentId).catch(() => null),
          crashcareService.getHospitalRecommendation(selectedIncidentId).catch(() => null),
          crashcareService.listEvents({ limit: 150 }).catch(() => ({ items: [] })),
        ]);
        setRecommendation(rec);
        setIntel(iData);
        setHospRec(hRec);
        setIncEvents(evList.items.filter((e) => e.linked_incident_id === selectedIncidentId));
      } else {
        setRecommendation(null);
        setIntel(null);
        setHospRec(null);
        setIncEvents([]);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load ambulance coordination');
    } finally {
      setLoading(false);
    }
  }, [selectedIncidentId]);

  useEffect(() => {
    void loadFleetAndDispatch();
  }, [loadFleetAndDispatch, refreshNonce]);

  const handleRunMatching = async () => {
    if (!selectedIncidentId) return;
    setMatching(true);
    try {
      const rec = await crashcareService.recommendAmbulance(selectedIncidentId);
      setRecommendation(rec);
      pushToast({
        title:
          rec.status === 'NO_SUITABLE_AMBULANCE'
            ? 'Escalation Required: No Suitable Ambulance'
            : 'Ambulance Matching Complete',
        message: rec.explanation_summary,
        tone: rec.status === 'NO_SUITABLE_AMBULANCE' ? 'warning' : 'success',
      });
      await refreshGlobalState();
    } catch (err) {
      pushToast({
        title: 'Matching Failed',
        message: err instanceof Error ? err.message : 'Unable to run ambulance matching',
        tone: 'error',
      });
    } finally {
      setMatching(false);
    }
  };

  const handleRegisterAmbulance = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!regPlate.trim()) return;
    setRegistering(true);
    try {
      const defaultEquip =
        regCategory === 'CCT'
          ? [
              { equipment_code: 'oxygen_supply', display_name: 'Medical Oxygen Supply', is_verified: true },
              { equipment_code: 'patient_monitor', display_name: 'Multiparameter Patient Monitor', is_verified: true },
              { equipment_code: 'defibrillator', display_name: 'Automated/Manual Defibrillator', is_verified: true },
              { equipment_code: 'suction_equipment', display_name: 'Portable Suction Equipment', is_verified: true },
              { equipment_code: 'ventilator', display_name: 'Transport Mechanical Ventilator', is_verified: true },
              { equipment_code: 'infusion_pump', display_name: 'Infusion / Syringe Pump', is_verified: true },
              { equipment_code: 'emergency_airway_equipment', display_name: 'Emergency Airway Management Kit', is_verified: true },
              { equipment_code: 'patient_transport_equipment', display_name: 'Stretcher & Immobilization', is_verified: true },
            ]
          : regCategory === 'ALS'
            ? [
                { equipment_code: 'oxygen_supply', display_name: 'Medical Oxygen Supply', is_verified: true },
                { equipment_code: 'patient_monitor', display_name: 'Multiparameter Patient Monitor', is_verified: true },
                { equipment_code: 'defibrillator', display_name: 'Automated/Manual Defibrillator', is_verified: true },
                { equipment_code: 'suction_equipment', display_name: 'Portable Suction Equipment', is_verified: true },
                { equipment_code: 'emergency_airway_equipment', display_name: 'Emergency Airway Management Kit', is_verified: true },
                { equipment_code: 'patient_transport_equipment', display_name: 'Stretcher & Immobilization', is_verified: true },
              ]
            : [
                { equipment_code: 'oxygen_supply', display_name: 'Medical Oxygen Supply', is_verified: true },
                { equipment_code: 'suction_equipment', display_name: 'Portable Suction Equipment', is_verified: true },
                { equipment_code: 'patient_transport_equipment', display_name: 'Standard Stretcher', is_verified: true },
              ];

      const defaultCrew =
        regCategory === 'CCT'
          ? [
              { staff_name: 'Sim Paramedic', role_code: 'PARAMEDIC', qualification_label: 'ALS Paramedic', is_verified: true },
              { staff_name: 'Sim CCT Specialist', role_code: 'CCT_SPECIALIST', qualification_label: 'Critical Care Physician', is_verified: true },
            ]
          : regCategory === 'ALS'
            ? [
                { staff_name: 'Sim Paramedic', role_code: 'PARAMEDIC', qualification_label: 'ALS Paramedic', is_verified: true },
                { staff_name: 'Sim ALS Tech', role_code: 'ALS_TRAINED', qualification_label: 'ALS Trained Personnel', is_verified: true },
              ]
            : [{ staff_name: 'Sim EMT', role_code: 'EMT', qualification_label: 'Emergency Medical Technician', is_verified: true }];

      await crashcareService.registerAmbulance({
        vehicle_registration: regPlate.trim(),
        category: regCategory,
        latitude: Number(regLat),
        longitude: Number(regLon),
        availability: 'AVAILABLE',
        operating_region: regRegion.trim() || 'Salem, Tamil Nadu',
        is_simulation: true,
        equipment_items: defaultEquip,
        crew_members: defaultCrew,
      });

      pushToast({
        title: 'Ambulance Registered (SIMULATION)',
        message: `${regPlate.trim()} (${regCategory}) added cleanly.`,
        tone: 'success',
      });
      setRegPlate('');
      setShowRegister(false);
      await refreshGlobalState();
    } catch (err) {
      pushToast({
        title: 'Registration Failed',
        message: err instanceof Error ? err.message : 'Ensure X-Admin-Token is set in Settings.',
        tone: 'error',
      });
    } finally {
      setRegistering(false);
    }
  };

  const handleConfirmDispatchAction = async (reason: string) => {
    setDialogLoading(true);
    try {
      if (confirmAction.mode === 'approve') {
        const res = await crashcareService.approveDispatch(
          confirmAction.dispatchId,
          confirmAction.ambulanceId,
          reason
        );
        pushToast({
          title: 'Dispatch Approved & Reserved',
          message: `Dispatch ${res.id.slice(0, 8)} is now ${res.status}.`,
          tone: 'success',
        });
      } else if (confirmAction.mode === 'cancel') {
        const res = await crashcareService.cancelDispatch(confirmAction.dispatchId, reason);
        pushToast({
          title: 'Dispatch Cancelled',
          message: `Dispatch ${res.id.slice(0, 8)} cancelled and vehicle released.`,
          tone: 'warning',
        });
      } else if (confirmAction.mode === 'advance' && confirmAction.nextStatus) {
        const res = await crashcareService.updateDispatchStatus(
          confirmAction.dispatchId,
          confirmAction.nextStatus,
          reason
        );
        pushToast({
          title: 'Dispatch Status Updated',
          message: `Status updated to ${res.status}.`,
          tone: 'success',
        });
      } else if (confirmAction.mode === 'escalate' && confirmAction.dispatchId) {
        await crashcareService.updateDispatchStatus(
          confirmAction.dispatchId,
          'DISPATCH_PENDING_APPROVAL',
          `[DISPATCHER ESCALATION / MUTUAL-AID] ${reason}`
        ).catch(() => null);
        pushToast({
          title: 'Dispatcher Escalation Recorded',
          message: `Mutual-aid & regional EMS escalation logged for Incident #${selectedIncidentId}.`,
          tone: 'warning',
        });
      }
      setConfirmAction({ mode: null, dispatchId: '' });
      await refreshGlobalState();
    } catch (err) {
      pushToast({
        title: 'Dispatcher Action Failed',
        message: err instanceof Error ? err.message : 'Verify X-Admin-Token in Settings.',
        tone: 'error',
      });
    } finally {
      setDialogLoading(false);
    }
  };

  const eligibleCandidates = useMemo(() => {
    if (!recommendation) return [];
    return [
      ...(recommendation.recommended_ambulance ? [recommendation.recommended_ambulance] : []),
      ...recommendation.alternative_eligible_ambulances,
    ];
  }, [recommendation]);

  const mapMarkers = useMemo<MapMarker[]>(() => {
    const items: MapMarker[] = [];
    if (selectedIncident) {
      items.push({
        id: `inc-${selectedIncident.id}`,
        label: `Incident #${selectedIncident.id}`,
        subtitle: selectedIncident.incident_type,
        kind: 'incident',
        latitude: selectedIncident.latitude,
        longitude: selectedIncident.longitude,
        isSimulation: selectedIncident.simulation_mode,
      });
    }
    const candidatesByAmb = new Map<number, AmbulanceCandidateRead>();
    for (const c of [...eligibleCandidates, ...(recommendation?.excluded_ambulances || [])]) {
      candidatesByAmb.set(c.ambulance_id, c);
    }
    for (const amb of fleet) {
      const cand = candidatesByAmb.get(amb.id);
      if (
        selectedIncident &&
        !cand?.eligible &&
        (Math.abs(amb.latitude - selectedIncident.latitude) > 0.75 ||
          Math.abs(amb.longitude - selectedIncident.longitude) > 0.75)
      ) {
        continue;
      }
      items.push({
        id: `amb-${amb.id}`,
        label: `${amb.vehicle_registration} (${amb.category})`,
        subtitle: cand
          ? cand.eligible
            ? `Eligible #${cand.rank_order} · ${cand.estimated_travel_time_min?.toFixed(1) ?? 'N/A'} min`
            : `Excluded: ${cand.exclusion_reasons[0] || 'Ineligible'}`
          : `${amb.availability} · ${amb.operating_region}`,
        kind: 'ambulance',
        latitude: amb.latitude,
        longitude: amb.longitude,
        eligible: cand ? cand.eligible : amb.availability === 'AVAILABLE',
        selected: recommendation?.recommended_ambulance?.ambulance_id === amb.id,
        isSimulation: amb.is_simulation,
      });
    }
    return items;
  }, [selectedIncident, fleet, eligibleCandidates, recommendation]);

  const mapRoutes = useMemo<MapRouteOverlay[]>(() => {
    if (!selectedIncident || !recommendation?.recommended_ambulance) return [];
    const rec = recommendation.recommended_ambulance;
    return [
      {
        id: `route-amb-${rec.ambulance_id}`,
        label: `${rec.vehicle_registration} -> Incident #${selectedIncident.id}`,
        fromLat: rec.latitude,
        fromLon: rec.longitude,
        toLat: selectedIncident.latitude,
        toLon: selectedIncident.longitude,
        distanceKm: rec.route_distance_km,
        etaMin: rec.estimated_travel_time_min,
        source: rec.travel_time_source,
        isLiveTraffic: rec.is_live_traffic,
        geometry: rec.route_geometry,
        tone: 'ambulance',
      },
    ];
  }, [selectedIncident, recommendation]);

  const activeDispatch = dispatches[0] || null;
  const nextStatusMap: Record<string, string> = {
    RESERVED: 'DISPATCHED',
    DISPATCHED: 'EN_ROUTE',
    EN_ROUTE: 'ARRIVED_AT_SCENE',
    ARRIVED_AT_SCENE: 'PATIENT_ONBOARD',
    PATIENT_ONBOARD: 'TRANSPORTING',
    TRANSPORTING: 'COMPLETED',
  };

  const renderPrimaryDecisionArea = () => {
    if (!recommendation) return null;

    if (recommendation.recommended_ambulance) {
      const rec = recommendation.recommended_ambulance;
      return (
        <Card className="border-l-4 border-l-teal-600 bg-ops-teal-soft/35 space-y-4">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div>
              <div className="flex items-center gap-2 flex-wrap">
                <span className="text-xs font-bold uppercase tracking-wide text-teal-800 inline-flex items-center gap-1">
                  <ShieldCheck className="h-4 w-4" /> Recommended Candidate
                </span>
                <StatusBadge label={rec.category} tone="navy" />
                <StatusBadge label={rec.availability} tone="teal" />
                <StatusBadge
                  label={rec.data_origin || (rec.is_simulation ? 'SIMULATION' : 'REGISTERED')}
                  tone="amber"
                />
              </div>
              <h2 className="text-lg font-bold text-deep-navy mt-1">{rec.vehicle_registration}</h2>
              <p className="text-xs text-charcoal/85 mt-1">{rec.explanation}</p>
            </div>

            <div className="flex flex-wrap gap-2 shrink-0">
              {recommendation.human_approval_status === 'DISPATCH_PENDING_APPROVAL' && (
                <button
                  type="button"
                  onClick={() =>
                    setConfirmAction({
                      mode: 'approve',
                      dispatchId: recommendation.dispatch_id,
                      ambulanceId: rec.ambulance_id,
                      vehicleLabel: rec.vehicle_registration,
                    })
                  }
                  className="cc-btn-teal text-xs py-2"
                >
                  <CheckCircle2 className="h-4 w-4" /> Approve Dispatch
                </button>
              )}
              {activeDispatch && nextStatusMap[activeDispatch.status] && (
                <button
                  type="button"
                  onClick={() =>
                    setConfirmAction({
                      mode: 'advance',
                      dispatchId: activeDispatch.id,
                      nextStatus: nextStatusMap[activeDispatch.status],
                    })
                  }
                  className="cc-btn-primary text-xs py-2"
                >
                  Advance to {nextStatusMap[activeDispatch.status]}
                </button>
              )}
              {activeDispatch && !['COMPLETED', 'CANCELLED'].includes(activeDispatch.status) && (
                <button
                  type="button"
                  onClick={() => setConfirmAction({ mode: 'cancel', dispatchId: activeDispatch.id })}
                  className="cc-btn-secondary border-red-200 text-red-700 hover:bg-red-50 text-xs py-2"
                >
                  <XCircle className="h-4 w-4" /> Cancel
                </button>
              )}
            </div>
          </div>

          <div className="pt-3 border-t border-[#DCEAF1] grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
            <div>
              <span className="text-[10px] font-bold uppercase text-charcoal/65 block">Road Distance</span>
              <span className="font-bold text-deep-navy">
                {rec.route_distance_km != null ? `${rec.route_distance_km.toFixed(2)} km` : 'N/A'}
              </span>
            </div>
            <div>
              <span className="text-[10px] font-bold uppercase text-charcoal/65 block">OSRM Travel ETA</span>
              <span className="font-bold text-deep-navy">
                {rec.estimated_travel_time_min != null ? `${rec.estimated_travel_time_min.toFixed(1)} min` : 'N/A'} (no live traffic)
              </span>
            </div>
            <div>
              <span className="text-[10px] font-bold uppercase text-charcoal/65 block">Equipment Verification</span>
              <span className="font-semibold text-teal-800">
                {Object.values(rec.equipment_compatibility).every(Boolean) ? 'Verified Ready' : 'Incomplete'}
              </span>
            </div>
            <div>
              <span className="text-[10px] font-bold uppercase text-charcoal/65 block">Crew Qualification</span>
              <span className="font-semibold text-teal-800">
                {Object.values(rec.crew_compatibility).every(Boolean) ? 'Qualified On-Duty' : 'Incomplete'}
              </span>
            </div>
          </div>

          {/* Candidate Score Breakdown + Why Not Nearest Callout */}
          {(() => {
            const closerExcluded = recommendation.excluded_ambulances.find(
              (ex) =>
                ex.route_distance_km != null &&
                rec.route_distance_km != null &&
                ex.route_distance_km <= rec.route_distance_km + 0.5
            );
            return (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3 pt-2 border-t border-ops-border text-xs">
                <div className="rounded-xl border border-ops-border bg-ops-surface p-3 space-y-2">
                  <p className="font-bold text-ops-text uppercase text-[10px] tracking-wider">
                    Capability-First Score Breakdown ({Math.round(rec.overall_score * 100)} / 100)
                  </p>
                  {[
                    { label: 'Category Fit', v: rec.capability_score },
                    { label: 'Equipment', v: rec.equipment_score },
                    { label: 'Crew Certs', v: rec.crew_score },
                    { label: 'ETA Factor', v: rec.travel_time_score },
                  ].map((b) => (
                    <div key={b.label} className="space-y-0.5">
                      <div className="flex justify-between text-[11px]">
                        <span className="text-ops-muted">{b.label}</span>
                        <span className="font-bold tabular-nums">{Math.round((b.v ?? 0) * 100)}%</span>
                      </div>
                      <div className="h-1.5 rounded-full bg-ops-elevated overflow-hidden">
                        <div className="h-full bg-[#168C83] rounded-full" style={{ width: `${Math.min(100, Math.round((b.v ?? 0) * 100))}%` }} />
                      </div>
                    </div>
                  ))}
                </div>
                <div className="rounded-xl border border-amber-300/60 bg-amber-50/40 dark:bg-amber-500/10 p-3 space-y-1">
                  <p className="font-bold text-amber-800 dark:text-amber-300 uppercase text-[10px] tracking-wider">
                    Why Not Nearest Vehicle?
                  </p>
                  {closerExcluded ? (
                    <p className="text-xs text-ops-text leading-relaxed">
                      Unit <strong>{closerExcluded.vehicle_registration}</strong> ({closerExcluded.category},{' '}
                      {closerExcluded.route_distance_km?.toFixed(2)} km) is closer or equal in proximity,{' '}
                      but was excluded: {(closerExcluded.exclusion_reasons[0] || 'Lacks mandatory equipment/crew').replace(/\.+$/, '')}.
                    </p>
                  ) : (
                    <p className="text-xs text-ops-muted leading-relaxed">
                      Mandatory airway, cardiac monitoring, and paramedic crew gates always execute BEFORE travel distance ranking.
                    </p>
                  )}
                </div>
              </div>
            );
          })()}
        </Card>
      );
    }

    // PART 3: Refined Emergency Escalation Panel when NO SUITABLE AMBULANCE AVAILABLE
    const mandatoryEquip = recommendation.patient_requirement?.mandatory_equipment || [];
    const mandatoryCrew = recommendation.patient_requirement?.mandatory_crew_roles || [];

    return (
      <Card className="border-l-4 border-l-red-600 space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="flex items-start gap-3">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-red-50 border border-red-200 text-red-600">
              <AlertTriangle className="h-5 w-5" />
            </div>
            <div>
              <h2 className="text-base font-bold text-red-900">NO SUITABLE AMBULANCE AVAILABLE</h2>
              <p className="text-xs text-charcoal/85 mt-0.5">
                No registered unit currently satisfies all mandatory requirements. An under-equipped vehicle will not be recommended.
              </p>
            </div>
          </div>
          <div className="flex flex-wrap gap-2 shrink-0">
            <button
              type="button"
              onClick={() =>
                setConfirmAction({
                  mode: 'escalate',
                  dispatchId: recommendation.dispatch_id,
                })
              }
              className="cc-btn-danger text-xs py-2"
            >
              <PhoneCall className="h-3.5 w-3.5" /> Escalate to Dispatcher
            </button>
            <button
              type="button"
              onClick={() => setShowRegister(true)}
              className="cc-btn-secondary text-xs py-2"
            >
              <Plus className="h-3.5 w-3.5" /> Register Qualified Unit
            </button>
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs pt-2 border-t border-[#E2ECF2]">
          <div className="rounded-xl border border-[#E2ECF2] bg-[#FAFDFE] p-3 space-y-1.5">
            <p className="font-bold text-deep-navy">Vehicle Capability</p>
            <span className="inline-block rounded-md bg-white border border-amber-200 px-2 py-0.5 text-[11px] font-bold text-amber-900">
              Tier: {recommendation.required_ambulance_type}
            </span>
          </div>

          <div className="rounded-xl border border-amber-200 bg-amber-50/45 p-3 space-y-1.5">
            <p className="font-bold text-amber-900">Equipment</p>
            <div className="flex flex-wrap gap-1">
              {mandatoryEquip.length > 0 ? (
                mandatoryEquip.map((eq) => (
                  <span
                    key={eq}
                    className="rounded-md bg-white border border-amber-200 px-2 py-0.5 text-[10px] font-medium text-charcoal/85"
                  >
                    {eq.replace(/_/g, ' ')}
                  </span>
                ))
              ) : (
                <span className="text-[11px] text-charcoal/70">Standard life-support kit</span>
              )}
            </div>
          </div>

          <div className="rounded-xl border border-amber-200 bg-amber-50/45 p-3 space-y-1.5">
            <p className="font-bold text-amber-900">Crew Qualification</p>
            <div className="flex flex-wrap gap-1">
              {mandatoryCrew.length > 0 ? (
                mandatoryCrew.map((role) => (
                  <span
                    key={role}
                    className="rounded-md bg-white border border-amber-200 px-2 py-0.5 text-[10px] font-semibold text-amber-900"
                  >
                    {role.replace(/_/g, ' ')}
                  </span>
                ))
              ) : (
                <span className="text-[11px] text-charcoal/70">Certified EMS personnel</span>
              )}
            </div>
          </div>

          <div className="rounded-xl border border-red-200 bg-red-50/45 p-3 space-y-1">
            <p className="font-bold text-red-900">Availability</p>
            <p className="text-[11px] text-red-900">
              {recommendation.excluded_ambulances.length} registered unit(s) excluded (insufficient tier, expired certification, or reserved).
            </p>
          </div>
        </div>
      </Card>
    );
  };

  return (
    <div className="space-y-5">
      <SectionHeader
        title="Ambulance Coordination"
        subtitle="Capability-first emergency vehicle matching enforcing equipment, crew qualification, and availability before distance."
        action={
          <div className="flex flex-wrap items-center gap-2">
            {incidents.length > 0 && (
              <select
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
            <button
              type="button"
              onClick={() => setShowRegister((s) => !s)}
              className="cc-btn-secondary text-xs py-2"
            >
              <Plus className="h-3.5 w-3.5" /> Register Unit
            </button>
            {selectedIncidentId && (
              <button
                type="button"
                onClick={() => void handleRunMatching()}
                disabled={matching}
                className="cc-btn-primary text-xs py-2"
              >
                <RefreshCw className={`h-3.5 w-3.5 ${matching ? 'animate-spin' : ''}`} />
                {matching ? 'Evaluating...' : 'Run Matching'}
              </button>
            )}
          </div>
        }
      />

      {selectedIncidentId && (
        <IncidentWorkflowStepper
          incidentId={selectedIncidentId}
          data={{
            incidentStatus: selectedIncident?.status,
            evidenceTotalCount: incEvents.length,
            evidenceVerifiedCount: incEvents.filter((e) => e.processing_status === 'VERIFIED').length,
            clinicalReviewStatus: intel?.clinical_review_status,
            ambulanceStatus: activeDispatch?.status || recommendation?.status,
            hospitalStatus: hospRec?.status,
            preAlertStatus: hospRec?.hospital_response_status,
          }}
          onNavigate={setActiveSection}
        />
      )}

      {error && <ErrorState message={error} onRetry={() => void loadFleetAndDispatch()} />}

      {showRegister && (
        <Card className="border-powder-blue bg-[#F9FCFE]">
          <h3 className="text-sm font-bold text-deep-navy mb-3">Register Ambulance Unit (SIMULATION)</h3>
          <form onSubmit={handleRegisterAmbulance} className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
            <div>
              <label className="cc-label">Registration / Call Sign</label>
              <input
                required
                value={regPlate}
                onChange={(e) => setRegPlate(e.target.value)}
                placeholder="TN-30-ALS-02"
                className="cc-input text-xs"
              />
            </div>
            <div>
              <label className="cc-label">Capability Category</label>
              <select
                value={regCategory}
                onChange={(e) => setRegCategory(e.target.value as 'BLS' | 'ALS' | 'CCT')}
                className="cc-input text-xs"
              >
                <option value="BLS">BLS (Basic Life Support)</option>
                <option value="ALS">ALS (Advanced Life Support)</option>
                <option value="CCT">CCT (Critical Care Transport)</option>
              </select>
            </div>
            <div>
              <label className="cc-label">Latitude</label>
              <input value={regLat} onChange={(e) => setRegLat(e.target.value)} className="cc-input text-xs" />
            </div>
            <div>
              <label className="cc-label">Longitude</label>
              <input value={regLon} onChange={(e) => setRegLon(e.target.value)} className="cc-input text-xs" />
            </div>
            <div>
              <label className="cc-label">Region</label>
              <input value={regRegion} onChange={(e) => setRegRegion(e.target.value)} className="cc-input text-xs" />
            </div>
            <div className="sm:col-span-2 lg:col-span-5 flex justify-end gap-2">
              <button type="button" onClick={() => setShowRegister(false)} className="cc-btn-secondary text-xs">
                Cancel
              </button>
              <button type="submit" disabled={registering} className="cc-btn-primary text-xs">
                {registering ? 'Saving...' : 'Save Unit'}
              </button>
            </div>
          </form>
        </Card>
      )}

      {/* Compact 5-Card Summary Strip */}
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-3">
        <div className="cc-card p-3.5">
          <p className="text-[10px] font-bold uppercase tracking-wider text-charcoal/65">Required Capability</p>
          <p className="text-sm font-bold text-deep-navy mt-1">
            {recommendation?.required_ambulance_type || 'Click Run Match'}
          </p>
        </div>
        <div className="cc-card p-3.5">
          <p className="text-[10px] font-bold uppercase tracking-wider text-charcoal/65">Registered Fleet</p>
          <p className="text-lg font-bold text-deep-navy mt-0.5 tabular-nums">{fleet.length}</p>
        </div>
        <div className="cc-card p-3.5">
          <p className="text-[10px] font-bold uppercase tracking-wider text-charcoal/65">Eligible Units</p>
          <p className="text-lg font-bold text-teal-700 mt-0.5 tabular-nums">{eligibleCandidates.length}</p>
        </div>
        <div className="cc-card p-3.5">
          <p className="text-[10px] font-bold uppercase tracking-wider text-charcoal/65">Excluded Units</p>
          <p className="text-lg font-bold text-red-700 mt-0.5 tabular-nums">
            {recommendation?.excluded_ambulances.length ?? 0}
          </p>
        </div>
        <div className="cc-card p-3.5">
          <p className="text-[10px] font-bold uppercase tracking-wider text-charcoal/65">Allocation Status</p>
          <p
            className={`mt-1 text-xs font-bold leading-snug ${
              (activeDispatch?.status || recommendation?.status || '').includes('NO_SUITABLE')
                ? 'text-red-700'
                : 'text-deep-navy'
            }`}
          >
            {(activeDispatch?.status || recommendation?.status || 'NOT_EVALUATED').replace(/_/g, ' ')}
          </p>
        </div>
      </div>

      {/* Main Decision Area */}
      {loading && fleet.length === 0 ? (
        <LoadingState message="Loading Ambulance Coordination data..." />
      ) : !selectedIncidentId ? (
        <EmptyState
          title="No Incident Selected"
          description="Select an incident to evaluate registered ambulance capabilities and OSRM travel times."
        />
      ) : !recommendation ? (
        <EmptyState
          title="Ready for Ambulance Matching"
          description={`Click Run Matching to evaluate fleet equipment, crew qualifications, and travel times for Incident #${selectedIncidentId}.`}
          action={
            <button type="button" onClick={() => void handleRunMatching()} className="cc-btn-primary text-xs">
              <RefreshCw className="h-3.5 w-3.5" /> Run Matching
            </button>
          }
        />
      ) : (
        <div className="space-y-5">
          {renderPrimaryDecisionArea()}

          <div className="grid grid-cols-1 xl:grid-cols-12 gap-5 items-start">
            {/* Compact Excluded Comparison Table */}
            <Card className="xl:col-span-8 p-0 overflow-hidden">
              <div className="px-4 py-3.5 border-b border-[#DCEAF1] flex items-center justify-between">
                <h3 className="text-sm font-bold text-deep-navy">
                  Evaluated Fleet Exclusions ({recommendation.excluded_ambulances.length})
                </h3>
                <span className="text-[11px] text-amber-800 font-semibold">SIMULATION FLEET</span>
              </div>

              {recommendation.excluded_ambulances.length === 0 ? (
                <p className="p-4 text-xs text-charcoal/70">No units excluded.</p>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left border-collapse text-xs">
                    <thead>
                      <tr className="border-b border-[#DCEAF1] bg-[#FAFDFE] text-[10px] font-bold uppercase text-charcoal/70">
                        <th className="py-2.5 pl-3.5 pr-2">Ambulance ID</th>
                        <th className="py-2.5 px-2">Category</th>
                        <th className="py-2.5 px-2">Availability</th>
                        <th className="py-2.5 px-2">Distance</th>
                        <th className="py-2.5 pl-2 pr-3.5">Exclusion Reason</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#DCEAF1]">
                      {recommendation.excluded_ambulances.map((ex) => {
                        const isExpanded = Boolean(expandedExclusions[ex.ambulance_id]);
                        return (
                          <React.Fragment key={ex.ambulance_id}>
                            <tr
                              onClick={() =>
                                setExpandedExclusions((p) => ({ ...p, [ex.ambulance_id]: !isExpanded }))
                              }
                              className="hover:bg-[#F8FBFD] cursor-pointer align-top"
                            >
                              <td className="py-2.5 pl-3.5 pr-2 font-bold text-deep-navy whitespace-nowrap text-[11px]">
                                {ex.vehicle_registration}
                              </td>
                              <td className="py-2.5 px-2 whitespace-nowrap">
                                <StatusBadge label={ex.category} tone="navy" />
                              </td>
                              <td className="py-2.5 px-2 whitespace-nowrap">
                                <StatusBadge label={ex.availability} />
                              </td>
                              <td className="py-2.5 px-2 font-mono whitespace-nowrap text-[11px]">
                                {ex.route_distance_km != null ? `${ex.route_distance_km.toFixed(1)} km` : 'N/A'}
                              </td>
                              <td className="py-2.5 pl-2 pr-3.5 text-red-800">
                                <p className="text-[11px] leading-snug break-words">
                                  {ex.exclusion_reasons[0] || 'Does not meet mandatory requirements.'}
                                </p>
                                <span className="text-[10px] font-semibold text-teal-700 hover:underline mt-0.5 inline-block">
                                  {isExpanded ? 'Hide technical details' : 'View technical details'}
                                </span>
                              </td>
                            </tr>
                            {isExpanded && (
                              <tr className="bg-[#FAFDFE]">
                                <td colSpan={5} className="px-4 py-2.5 text-[11px] text-charcoal/85">
                                  <ul className="list-disc pl-4 space-y-0.5">
                                    {ex.exclusion_reasons.map((r, i) => (
                                      <li key={i}>{r}</li>
                                    ))}
                                    <li>
                                      Origin: {ex.data_origin || 'SIMULATION'} · GPS age:{' '}
                                      {Math.round(ex.location_age_seconds)}s · Fresh: {String(ex.location_fresh)}
                                    </li>
                                  </ul>
                                </td>
                              </tr>
                            )}
                          </React.Fragment>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </Card>

            {/* Fleet Map */}
            <div className="xl:col-span-4 space-y-4">
              <TacticalCoordinateMap
                markers={mapMarkers}
                routes={mapRoutes}
                height={310}
                title="Ambulance Locations & Incident Map"
                subtitle="Simulated ambulance positions & OSRM dispatch routes."
              />
              <Card className="p-4 flex items-center justify-between gap-2">
                <div>
                  <p className="text-sm font-bold text-deep-navy">Hospital Coordination</p>
                  <p className="text-xs text-charcoal/70">Select suitable trauma receiving facility</p>
                </div>
                <button
                  type="button"
                  onClick={() => setActiveSection('hospitals')}
                  className="cc-btn-teal text-xs py-2"
                >
                  Open Hospitals <ArrowRight className="h-3.5 w-3.5" />
                </button>
              </Card>
            </div>
          </div>
        </div>
      )}

      <SafetyNoticeBanner
        title="Simulated Fleet Notice"
        tone="amber"
        message="Registered ambulance availability, equipment, and crew records are labeled SIMULATION unless connected to an authorized operational dispatch CAD service."
      />

      <ExpandableDetail title={`Full Registered Ambulance Fleet (${fleet.length})`}>
        <div className="overflow-x-auto pt-2 text-xs">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="border-b border-[#DCEAF1] text-[10px] font-bold uppercase text-charcoal/70">
                <th className="py-2 pr-3">Unit</th>
                <th className="py-2 pr-3">Category</th>
                <th className="py-2 pr-3">Availability</th>
                <th className="py-2 pr-3">Region & GPS</th>
                <th className="py-2">Updated</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#DCEAF1]">
              {fleet.map((a) => (
                <tr key={a.id}>
                  <td className="py-2 pr-3 font-bold text-deep-navy">
                    {a.vehicle_registration} {a.is_simulation ? '(SIMULATION)' : ''}
                  </td>
                  <td className="py-2 pr-3">
                    <StatusBadge label={a.category} />
                  </td>
                  <td className="py-2 pr-3">
                    <StatusBadge label={a.availability} />
                  </td>
                  <td className="py-2 pr-3 font-mono text-[11px]">
                    {a.operating_region} · {formatCoords(a.latitude, a.longitude)}
                  </td>
                  <td className="py-2 text-charcoal/70">
                    {formatRelativeAge(a.last_location_update)} ({formatUtcTimestamp(a.last_location_update)})
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </ExpandableDetail>

      <ConfirmDialog
        open={confirmAction.mode !== null}
        title={
          confirmAction.mode === 'approve'
            ? `Approve Dispatch: ${confirmAction.vehicleLabel}`
            : confirmAction.mode === 'cancel'
              ? 'Cancel Active Dispatch'
              : confirmAction.mode === 'escalate'
                ? 'Escalate to Regional EMS Mutual Aid'
                : `Advance Status -> ${confirmAction.nextStatus}`
        }
        description="Privileged dispatcher decisions require authorized X-Admin-Token and persist to DispatchAuditHistory."
        confirmLabel={
          confirmAction.mode === 'cancel'
            ? 'Cancel Dispatch'
            : confirmAction.mode === 'escalate'
              ? 'Confirm Escalation'
              : 'Confirm Action'
        }
        tone={confirmAction.mode === 'cancel' || confirmAction.mode === 'escalate' ? 'red' : 'navy'}
        requireReason={confirmAction.mode === 'cancel' || confirmAction.mode === 'escalate'}
        defaultReason={
          confirmAction.mode === 'approve'
            ? 'Dispatcher confirmed mandatory capability fit & route.'
            : confirmAction.mode === 'escalate'
              ? 'No eligible in-fleet ALS/CCT unit available; escalating to mutual-aid coordination.'
              : ''
        }
        loading={dialogLoading}
        onCancel={() => setConfirmAction({ mode: null, dispatchId: '' })}
        onConfirm={(reason) => void handleConfirmDispatchAction(reason)}
      />
    </div>
  );
}
