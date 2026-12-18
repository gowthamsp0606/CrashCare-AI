# CrashCare AI — Hackathon Pitch Outline (9 Slides · 3-Minute Story)

> **Positioning**: *Not just crash detection — an injury-aware, capability-first emergency dispatch & trauma-coordination intelligence platform with strict human-in-the-loop safety.*

---

## Slide 1 — Title & 1-Line Pitch
- **CrashCare AI**: Injury-Aware Emergency Response & Trauma Coordination.
- Fuses CCTV AI, IoT crash sensors, and witness accounts into an audited emergency handover — choosing the right ambulance and clinically capable hospital, not just the closest one.

## Slide 2 — The Problem (Verified MoRTH 2022 Baseline)
- **Scale**: According to the Ministry of Road Transport & Highways (**MoRTH 2022**), India recorded **461,312 road accidents** and **168,491 fatalities** nationwide (severity: **36.5 deaths per 100 crashes**), including **64,105 crashes** in Tamil Nadu alone.
- **3 Operational Breakdowns During the Golden Hour**:
  1. Siloed CCTV, sensor, and bystander alerts conflict or duplicate.
  2. Nearest-first dispatch sends a Basic Life Support (BLS) unit or general clinic without CT/Neuro ICU, forcing fatal secondary transfers.
  3. Unchecked AI tools hallucinate crash confirmation or diagnoses from incomplete data.

## Slide 3 — Solution Overview: Epistemic & Safety First
- **Visible Epistemic Separation**: `Confirmed` vs `Witness-Reported` vs `Sensor-Reported` vs `AI-Inferred` vs `Conflicting`.
- **Non-Diagnostic Injury Support**: Surfaces preliminary concerns (*Possible Head Injury*) backed strictly by cited cues while keeping unmeasured vitals marked **`UNKNOWN`**.
- **Capability-First Routing + Human Control**: Authorized reviewers approve merges, dispatch reservations, and hospital pre-alerts into an immutable `AuditLog`.

## Slide 4 — System Architecture & Open Data Integration
- Multi-source Ingestion (`YOLOv8n + ByteTrack`, IoT Simulator, Privacy-Masked Witness Reports) → `EvidenceFusionEngine` → `InjuryIntelligenceEngine` → `AmbulanceMatchingEngine` + `HospitalMatchingEngine` → **OpenStreetMap Overpass** + **OSRM Road Network Routing** + **Nominatim** → **1-Page SBAR Handover**.
- Pure `$0` open-source & public open-data stack.

## Slide 5 — Innovation 1: Canonical Multi-Source Correlation & Conflict Preservation
- Weighted compatibility scoring (`Geo 30% + Time 25% + Category 20% + Quality 15% + Corroboration 10%`) with canonical unordered pair deduplication (`min_id < max_id`).
- Explains *why* signals align (`increasing_factors`) and preserves conflicts rather than hiding disagreement.

## Slide 6 — Innovation 2: Capability-First Ambulance Override (Hero Scenario)
- Salem NH-44 two-wheeler crash (`6.92g` impact + unconscious witness report):
- **Excludes closer BLS unit** (`TN-30-SIM-BLS`, lacking airway kit & cardiac monitor) and recommends **ALS unit `TN-30-SIM-ALS`** with OSRM route + ETA explanation.

## Slide 7 — Innovation 3: Verified Hospital Readiness + 30-Min TTL Freshness
- Real OpenStreetMap discovery identifies mapped hospitals without guessing capabilities from their name.
- Matches **Salem Verified Neuro Trauma Centre** on verified CT imaging, neurosurgery, and Neuro ICU readiness within an enforced **1800s (30 min)** freshness window; safely triggers **`NO_SUITABLE_HOSPITAL`** if readiness expires until re-verified.

## Slide 8 — Verification & Results
- **82 / 82** automated backend `pytest` cases passing (foundation, YOLOv8 CV, 7 IoT scenarios, fusion safety invariants, BLS/ALS exclusions, hospital staleness, Salem/Coimbatore geography).
- `next typecheck` & `next build` exit `0` across 12 views, Dark/Light Ops UI, real OSM slippy-tile basemap, and Story Mode.

## Slide 9 — Honest Scope, Next Steps & Team
- Clearly separates **SIMULATION** records and **MoRTH 2022** historical benchmarks from live municipal EMS feeds.
- **Next Deployment Path**: HL7 FHIR hospital bed feeds, AIS 140 vehicle crash telematics integration, and district-level Tamil Nadu EMS CAD trials.
- **Team**: Gowtham SP · Samvreth G · Vishnu Varman V · Alex Angelo.
