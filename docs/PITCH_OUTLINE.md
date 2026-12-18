# CrashCare AI — Hackathon Pitch Outline (Novelty First, Then Solution)

> **Structure Note**: Follows hackathon track format `04 Pitch deck: Novelty first, then the solution` — opening immediately with what makes CrashCare AI fundamentally different before walking through architecture, validation, and rollout.

---

## Slide 1 — The Novelty Hook (What Existing Systems Get Wrong)
- **Nearest-first EMS dispatch is dangerous**: Sending the closest Basic Life Support (BLS) unit or general clinic to a head-trauma victim forces fatal secondary transfers when airway gear, CT, or Neuro ICU are missing.
- **Unchecked crash AI is unsafe**: Black-box crash apps treat object overlap or high G-force as a confirmed emergency and hallucinate clinical severity.
- **CrashCare AI's Core Innovation**: **Epistemic-aware, capability-first trauma coordination** — verifying *who can actually treat the suspected injury* before optimizing travel time, while separating `Confirmed`, `Witness-Reported`, `Sensor-Reported`, `AI-Inferred`, and `Conflicting` signals under human sign-off.

## Slide 2 — Three Concrete Differentiators
1. **Capability-First Dispatch Override**: Mandatory equipment & crew eligibility gates run *before* OSRM routing — rejecting closer BLS units (`TN-30-SIM-BLS`) in favor of qualified ALS/CCT units (`TN-30-SIM-ALS` / `TN-30-SIM-CCT`).
2. **Verified-Readiness-Only Hospital Matching (30-Min TTL)**: Discovers real OpenStreetMap hospitals without ever guessing specialties from facility names; enforces a `1800s` freshness window and fails safe (`NO_SUITABLE_HOSPITAL`) when readiness stales.
3. **Zero-Hallucination Clinical Intelligence**: Emits preliminary concerns (`POSSIBLE_HEAD_INJURY`) tied strictly to source observations while keeping unmeasured vitals marked **`UNKNOWN`**.

## Slide 3 — The Problem & Verified Baseline (MoRTH 2022)
- According to India's **Ministry of Road Transport & Highways (MoRTH 2022)** official dataset:
  - **461,312** road accidents and **168,491** fatalities nationwide (**36.5 deaths per 100 crashes**).
  - **64,105** accidents and **17,884** fatalities in **Tamil Nadu** alone.
- **Coordination Gap**: Fragmented CCTV/IoT/bystander inputs, missing handover context, and unverified facility readiness waste precious Golden Hour minutes.

## Slide 4 — The Solution: CrashCare AI Platform
- Single command workflow built for **EMS Dispatchers, Paramedics, Hospital Trauma Coordinators, and Clinical Reviewers**:
  - Ingests CCTV (`YOLOv8n`), IoT crash sensors, and privacy-masked witness reports (`/witness` mobile page + webhooks).
  - Produces canonical multi-source fusion proposals, non-diagnostic injury intelligence, capability-first ambulance & hospital rankings, OSRM routes, and a structured **SBAR Emergency Handover**.

## Slide 5 — How It Works & Live Context Architecture
- **Multi-Source Fusion**: Weighted compatibility (`Geo 30% + Time 25% + Category 20% + Quality 15% + Corroboration 10%`) with canonical unordered pair deduplication (`min_id < max_id`).
- **Live Context Layer (`SIMULATION | HYBRID | LIVE-CONTEXT`)**: Combines simulated emergency telemetry with real keyless APIs — **Open-Meteo** weather risk, **OSRM** road-network geometry/ETA, **Nominatim** 1 req/s privacy-safe reverse geocoding, **OSM Overpass** roads/POI/hospitals, and **MoRTH 2022** state/location baseline — with 3–5s timeouts, SQLite caching, circuit breakers, and `FALLBACK` resilience.

## Slide 6 — Hero Walkthrough (Salem NH-44 Case Study)
- Simulated NH-44 motorcycle crash (`6.92g` IoT telemetry + witness report of unconscious rider):
  - Flags `POSSIBLE_HEAD_INJURY`, requires `ALS`, marks 6 unmeasured vital/clinical items `UNKNOWN`.
  - Excludes closer BLS unit (`0.47 km` via OSRM, missing airway kit/monitor/paramedic) → recommends qualified ALS (`1.80 km / 2.93 min` OSRM estimate).
  - Matches **Salem Verified Neuro Trauma Centre** (CT, Neurosurgery, Neuro ICU fresh within TTL) → generates SBAR Handover with explicit human approval gates.

## Slide 7 — Proven Results & Safety Testing
- **88 / 88** backend `pytest` unit + integration cases passing (`test_live_context_adapters.py` through module foundation/CV/IoT/fusion/dispatch/hospital suites), offline-safe.
- **TypeScript + Next.js production build**: exit `0` across 12 views + mobile `/witness` route.
- Proven deterministic Hero reset latency, mocked outage graceful degradation, and safe-failure `NO_SUITABLE_AMBULANCE` / `NO_SUITABLE_HOSPITAL` refusal tests (`docs/TEST_RESULTS.md`).

## Slide 8 — Real-World Feasibility, Cost & Deployment Roadmap
- **PoC Cost = \$0**: Pure open-source stack + free/keyless open geospatial APIs; optional keyed upgrades (`TomTom/HERE`, `data.gov.in`, `ABDM HFR`) plug in cleanly via adapter registry.
- **Next Steps**: Self-hosted India OSRM instance, signed AIS-140 / MQTT ambulance telemetry, and district hospital readiness webhook/HL7 FHIR feeds in Tamil Nadu.
- **Team**: Gowtham SP · Samvreth G · Vishnu Varman V · Alex Angelo.
