# CrashCare AI — Injury-Aware Emergency Response & Trauma Coordination

> **One-Line Pitch**: CrashCare AI fuses CCTV AI, IoT crash sensors, and witness accounts into a clinician-safe triage summary, matching **capability-verified ambulances and hospitals over real road networks** — never sending an under-equipped unit just because it is closest.

[![Backend Tests](https://img.shields.io/badge/pytest-82%20passed-168C83)](#6-results)
[![Frontend Build](https://img.shields.io/badge/Next.js%2014-typecheck%20%26%20build%20passing-1B3A52)](#6-results)
[![PoC Infrastructure](https://img.shields.io/badge/PoC%20Cost-%240%20Open--Source%20Stack-0D9488)](#5-data-or-components)

---

## 1. Theme and Problem

**Theme**: Smart Mobility, Post-Crash Emergency Healthcare Logistics & Human-Centered Safety AI.

**Verified Problem Context (MoRTH 2022 Official Baseline)**:
According to the Ministry of Road Transport & Highways (**MoRTH Transport Research Wing — Road Accidents in India 2022**, included verbatim in [`data/morth_road_accidents_india.csv`](data/morth_road_accidents_india.csv)):
- **461,312 road accidents** and **168,491 fatalities** occurred across India in **2022** (national severity index: **36.5 fatalities per 100 crashes**).
- **Tamil Nadu** recorded **64,105 crashes** and **17,884 fatalities** in 2022 across National/State corridors.
*(Note: Displayed inside the platform strictly as `Historical statistics — MoRTH 2022`, never as live crash alerts.)*

**Why Current Response Fails During the Golden Hour**:
1. **Fragmented Multi-Source Signals**: CCTV alerts, vehicle IoT accelerometers, and bystander calls arrive separately with missing GPS, clock drift, duplicates, or conflicting observations.
2. **Dangerous "Nearest-First" Dispatch**: Routing the closest Basic Life Support (BLS) ambulance or nearest general clinic without verifying airway gear, paramedic credentials, CT imaging, or ICU readiness forces secondary transfers.
3. **Black-Box AI Overreach**: Conventional detectors treat two nearby vehicles as a confirmed crash or hallucinate clinical diagnoses without responder measurements.

---

## 2. Solution Overview

### What CrashCare AI Does
- **Epistemic Source Separation**: Every view preserves explicit distinctions between **Confirmed**, **Witness-Reported**, **Sensor-Reported**, **AI-Inferred**, and **Conflicting** data — never hiding disagreement.
- **Canonical Multi-Source Evidence Fusion**: Normalizes UTC timestamps and GPS accuracy, deduplicates mirrored pairs canonically (`min_id < max_id`), and scores cross-source matches with human-readable factor breakdowns.
- **Non-Diagnostic Injury Intelligence**: Maps crash physics and scene descriptions into preliminary risk flags (*Possible Head Injury*) while surfacing missing fields (`SpO2`, consciousness, breathing) strictly as **`UNKNOWN`**.
- **Capability-First Fleet & Verified Hospital Coordination**: Evaluates mandatory equipment and crew credentials before travel distance; combines **OpenStreetMap Overpass** discovery with a **1800s (30 min)** verified readiness TTL (and explicit `NO_SUITABLE_AMBULANCE` / `NO_SUITABLE_HOSPITAL` safe-failure escalation).
- **Real-Geography OSRM Routing & SBAR Handover**: Draws OSRM road geometries over live OpenStreetMap tiles (Dark Ops-Room & Light Clinical themes) and outputs a **1-page print-ready SBAR handover packet** with immutable audit logging.

### Who Uses It
| Operator Role | Workflow Supported in CrashCare AI |
|---|---|
| **Emergency Command Dispatcher** | Monitors the OSM Command Centre, reviews canonical fusion proposals, approves ALS/CCT dispatch overrides & pre-alerts, or triggers safe-failure escalation. |
| **Pre-Hospital Responder / Paramedic** | Records verified scene vitals (`Injury Intelligence`), tracks dispatch lifecycle (`RESERVED` → `COMPLETED`), prints/exports 1-page SBAR packet. |
| **Receiving Hospital Coordinator** | Maintains explicit specialty/CT/ICU readiness verification within the 30-min freshness window and responds to incoming pre-alerts (`ACCEPTED` / `REJECTED`). |
| **Hackathon Evaluator / Judge** | Uses 1-click **Reset Hero Demo** / **Safe-Failure Escalation**, keyboard **Story Mode** (`←` `→` / `1–5`), and inspects **Responsible AI** & **Audit Export**. |

---

## 3. How It Works

### System Architecture

```mermaid
flowchart LR
    CCTV["CCTV Surveillance\n(YOLOv8n + ByteTrack)"] --> EV["Unified Evidence Store\n(UTC + Raw Payload + PII Mask)"]
    IOT["IoT Telemetry Simulator\n(7 Seeded Scenarios)"] --> EV
    WIT["Witness Reports & Photos\n(Private Contact Redacted)"] --> EV

    EV --> FUS["Canonical EvidenceFusionEngine\n(Geo 30% + Time 25% + Cat 20% + Qual 15% + Corrob 10%)"]
    FUS -->|"X-Admin-Token Approval Gate"| INC["Incident & Injury Intelligence\n(Known / Inferred / UNKNOWN Triad)"]

    INC --> AMB["AmbulanceMatchingEngine\n(BLS/ALS/CCT Capability-First Gate)"]
    INC --> HOSP["HospitalMatchingEngine\n(Verified CT/ICU + 1800s Freshness TTL)"]

    GEO["Public Open Geography\n(Overpass OSM + OSRM Routes + Nominatim + MoRTH 2022)"] --> AMB
    GEO --> HOSP

    AMB --> SBAR["1-Page Print SBAR Handover\n& Immutable AuditLog Ledger"]
    HOSP --> SBAR
    SBAR --> UI["Next.js 14 Ops Command Centre\n(Dark/Light Theme · Real OSM Tiles · Story Mode)"]
```

### Core Repository Modules

| Layer | Key Files | Purpose |
|---|---|---|
| **Computer Vision** | [`ai/detection.py`](ai/detection.py), [`ai/video_processor.py`](ai/video_processor.py), [`ai/accident_analysis.py`](ai/accident_analysis.py) | Pretrained CPU YOLOv8 detection, OpenCV frame sampling & annotation, experimental trajectory/stop heuristics. |
| **Intelligence & Matchers** | [`ai/fusion_engine.py`](ai/fusion_engine.py), [`ai/injury_intelligence.py`](ai/injury_intelligence.py), [`ai/ambulance_matching.py`](ai/ambulance_matching.py), [`ai/hospital_matching.py`](ai/hospital_matching.py) | Canonical correlation scoring, non-diagnostic injury engine, capability-first fleet & verified-readiness hospital engines. |
| **FastAPI Backend** | [`backend/app/main.py`](backend/app/main.py), [`backend/app/routes/simulation.py`](backend/app/routes/simulation.py), [`backend/app/services/demo_service.py`](backend/app/services/demo_service.py) | `/api/v1/*` API, SQLite ORM, `/health` & `/health/details`, repeatable Hero Reset, Safe-Failure scenario, Readiness Re-verify. |
| **Next.js 14 Command UI** | [`frontend/src/components/views/`](frontend/src/components/views) (`OverviewView`, `LiveIncidentsView`, `EvidenceIntelligenceView`, `InjuryIntelligenceView`, `AmbulanceAllocationView`, `HospitalMatchingView`, `EmergencyHandoverView`, `SimulationCentreView`, `AnalyticsView`, `AuditTrailView`, `ResponsibleAIView`, `SettingsView`, `PresentationWorkspace`) | Dark/Light theme system, real OSM slippy-tile map (`TacticalCoordinateMap.tsx`), Unified Workspace, SBAR Print Handover, Keyboard Story Mode. |
| **Automated Tests** | [`tests/`](tests) (9 modules, 82 tests) | Covers foundation, CCTV, IoT/witness, canonical fusion, clinical safety, dispatch, hospital readiness TTL, external APIs, Hero reset & safe-failure. |

### UI Screenshots (Live Salem Command Centre Captures)

| Command Centre (Dark Ops + OSM Tiles) | Hospital Coordination & Readiness Freshness |
|---|---|
| ![CrashCare AI Command Centre](docs/screenshots/01-command-centre.png) | ![Hospital Coordination](docs/screenshots/02-hospital-coordination.png) |

| Ambulance Score Breakdown & Exclusions | 1-Page SBAR Handover / Story Mode |
|---|---|
| ![Ambulance Coordination](docs/screenshots/03-ambulance-coordination.png) | ![Presentation Mode](docs/screenshots/04-presentation-mode.png) |

---

## 4. Setup and Run (< 5 Commands)

### Prerequisites
- **Python 3.11+** (verified on Python `3.14.7`) & **Node.js 18+**

### Quick Start (Windows PowerShell)

```powershell
# 1. Backend environment & dependencies
python -m venv .venv ; .\.venv\Scripts\activate ; pip install -r backend\requirements.txt ; copy .env.example .env

# 2. Start FastAPI backend with reviewer token (port 8009)
$env:ADMIN_ACCESS_TOKEN = "crashcare-demo-token" ; python -m uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8009

# 3. Start Next.js Command Centre (in a second terminal, port 3000)
cd frontend ; copy .env.local.example .env.local ; npm install ; npm run dev -- -p 3000
```

- **Command Centre Web App**: `http://127.0.0.1:3000`
- **Swagger / OpenAPI Docs**: `http://127.0.0.1:8009/docs`
- **Health & Dependency Status**: `http://127.0.0.1:8009/health` & `http://127.0.0.1:8009/health/details`
- **Reviewer Token (UI)**: Enter `crashcare-demo-token` once under **Settings → Reviewer Access Session**.

### 3-Minute Timed Judge Demo Path
1. **`0:00 – 0:30` Command Centre & One-Click Hero Reset**: Click **Reset Hero Demo** in the Command Centre header (calls `POST /api/v1/simulation/hero/reset`). Observe Salem NH-44 incident on live OpenStreetMap tiles with OSRM routes, consistent pending review queue KPI, and horizontal 6-stage stepper in green.
2. **`0:30 – 1:15` Evidence Trust & Canonical Fusion**: Open **Evidence Intelligence** to inspect `Sensor-Reported`, `Witness-Reported`, `AI-Inferred`, and `Conflicting` separation, collapsed similar proposals, side-by-side comparison, and bulk review controls.
3. **`1:15 – 2:00` Injury Triad & Capability-First Ambulance Override**: Open **Injury Intelligence** (view Known/Inferred/UNKNOWN triad + SVG concern zones) → **Ambulances** (see why closer `TN-30-SIM-BLS` was excluded while `TN-30-SIM-ALS` won on airway/monitor capability).
4. **`2:00 – 2:35` Verified Hospital Readiness + Freshness TTL**: Open **Hospitals** (see `Salem Verified Neuro Trauma Centre` freshness badge valid for 30 min, OSRM ETA, and OSM attribution without name inference).
5. **`2:35 – 3:00` Safe-Failure Escalation & 1-Page SBAR Handover**: Trigger **Safe-Failure Escalation** in **Simulation Lab** to see honest refusal (`NO_SUITABLE_AMBULANCE` + `NO_SUITABLE_HOSPITAL`), click **Re-verify Readiness** to recover, and print/export the **1-Page SBAR Handover** or launch **Story Mode** (`←` `→`).

---

## 5. Data & Components (`$0` Open Stack)

| Asset / Provider | File / Endpoint | Role & Attribution | Cost |
|---|---|---|---|
| **MoRTH 2022 CSV** | [`data/morth_road_accidents_india.csv`](data/morth_road_accidents_india.csv) | Official Transport Research Wing annual state crash benchmark | $0 |
| **Sample Road Clip** | [`demo/sample_head_injury_cctv.mp4`](demo/sample_head_injury_cctv.mp4) | Included 113 KB road clip for CPU YOLOv8 verification | $0 |
| **YOLOv8n Weights** | `yolov8n.pt` (auto-cached locally, gitignored) | CPU object detection & tracking via `ai/detection.py` | $0 |
| **OSM / OSRM / Nominatim** | `overpass-api.de`, `router.project-osrm.org`, `nominatim.openstreetmap.org` | Mapped facility coordinates, road geometry/ETA, reverse geocode | $0 |

---

## 6. Results & Honest Limitations

### Automated Verification
- **Backend Test Suite**: `.\.venv\Scripts\python.exe -m pytest -q` → **82 passed, 0 failed, 0 skipped** across foundation, CV, IoT/witness, canonical fusion dedupe, clinical safety boundaries, dispatch, hospital readiness TTL, Salem/Coimbatore real-geography, Hero reset idempotency, and safe-failure escalation.
- **Frontend Build**: `npm run typecheck` (`tsc --noEmit`) & `npm run build` (`Next.js 14.2.15`) → **Exit 0**, zero TypeScript or bundler errors.

### Honest Limitations ("Where It Fails")
1. **No Live Municipal CAD / Hospital EMR Feed**: Fleet locations, equipment lists, and ICU availability use explicitly tagged `SIMULATION` data or cached OpenStreetMap tags. If verification exceeds the **1800s (30 min)** TTL (`STALE_INFORMATION`), the engine returns `NO_SUITABLE_HOSPITAL` cleanly instead of guessing.
2. **OSRM Estimates Exclude Live Traffic**: Road distances & durations are computed over real OpenStreetMap road networks via OSRM, explicitly labeled `no live traffic`.
3. **Experimental CCTV Heuristics**: `ai/accident_analysis.py` trajectory-change cues degrade under severe rain, camera shake, or night glare, so CCTV detections stay `UNVERIFIED` until human or multi-source corroboration.
4. **Public Overpass / Nominatim Quotas**: Public OpenStreetMap services enforce strict rate limits (1 req/sec on Nominatim); transient network errors safely fall back to cached SQLite rows.

---

## 7. Demo and Pitch Links

- **GitHub Repository**: https://github.com/gowthamsp0606/CrashCare-AI
- **Pitch Deck Outline**: [`docs/PITCH_OUTLINE.md`](docs/PITCH_OUTLINE.md) (9 slides)
- **Live Hosted Frontend Workflow (GitHub Pages)**: `.github/workflows/deploy-pages.yml` (`https://gowthamsp0606.github.io/CrashCare-AI/`)
- **Demo Automation Scripts**: [`demo/run_salem_real_geography_demo.py`](demo/run_salem_real_geography_demo.py) · [`demo/run_hackathon_e2e_demo.py`](demo/run_hackathon_e2e_demo.py) · [`demo/run_cctv_demo.py`](demo/run_cctv_demo.py)

---

## 8. Team

| Member | Role | Project Contributions |
|---|---|---|
| **Gowtham SP** | Lead Architect & Full-Stack Engineer ([@gowthamsp0606](https://github.com/gowthamsp0606)) | System architecture, FastAPI backend, SQLite/SQLAlchemy schemas, Canonical Evidence Fusion, Next.js 14 Dark/Light Ops Command Centre UI, and deployment configuration. |
| **Samvreth G** | Computer Vision & AI Engineer | YOLOv8n/OpenCV detection & tracking pipeline (`ai/detection.py`, `ai/video_processor.py`), temporal accident-candidate analysis (`ai/accident_analysis.py`), and CCTV ingestion workflows. |
| **Vishnu Varman V** | Geospatial & Coordination Engineer | OpenStreetMap Slippy-Tile & Overpass facility discovery, OSRM road routing & Nominatim geocoding, capability-first BLS/ALS/CCT ambulance & hospital matching engines, and Salem real-geography coordination. |
| **Alex Angelo** | Simulation, Safety & QA Engineer | Repeatable Hero Reset & Safe-Failure Escalation scenarios, MoRTH 2022 baseline analytics, SBAR handover & Responsible AI safeguards, and automated `pytest` + E2E QA validation. |

---

## 9. Live Context Integration Changelog (Real-Data Layer)

- **Feasibility & Production Roadmap**: See [`docs/FEASIBILITY.md`](docs/FEASIBILITY.md).
- **Mobile Field Intake**: [`/witness`](frontend/src/app/witness/page.tsx) (browser GPS with consent + camera photo upload).
- **Hardened Webhook / MQTT / ESP32 Simulator**: `POST /api/v1/ingest/webhook/iot` + [`simulation/send_real_ingest.py`](simulation/send_real_ingest.py) (`X-Ingest-Key`, `HMAC-SHA256`, `Idempotency-Key`).
- **Integrated Data Sources (`backend/app/data_sources/`)**:
  - **Keyless / Active Today**: **Open-Meteo** (weather/precipitation/visibility/WMO code), **OSM Overpass** (hospitals + bounded corridor road tags + Police & Fuel POIs), **OSRM** (configurable self-hosted/public routing), **Nominatim** (1 req/s cached reverse geocoding), **MoRTH 2022 CSV** (baseline + road-context historical area risk estimate).
  - **Key-Gated Optional (Degrades cleanly to `NOT_CONFIGURED`)**: **TomTom Flow v4 / HERE Traffic Flow v7** (`TOMTOM_API_KEY` / `HERE_API_KEY`), **data.gov.in OGD API** (`DATA_GOV_IN_API_KEY`), **ABDM Health Facility Registry** (`ABDM_CLIENT_ID` / `ABDM_CLIENT_SECRET` — sandbox registration at `sandbox.abdm.gov.in` required; no unauthenticated public ABDM lookup endpoint exists, so OSM Overpass remains active for facility discovery).
  - **Explicitly Simulated Today**: Patient trauma assessments/vitals (`UNKNOWN` until entered), `BLS / ALS / CCT` ambulance fleet live GPS/crew, hospital Neuro ICU/CT bed availability (subject to 1800s TTL staleness enforcement), and seeded scenario crash events (filtered out automatically when switching the global header toggle from `HYBRID` / `SIMULATION` to `LIVE-CONTEXT`).
