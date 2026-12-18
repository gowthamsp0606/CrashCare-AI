# CrashCare AI — Injury-Aware Emergency Response & Trauma Coordination

> **Proof of Concept (PoC)**: Multi-source road-accident evidence fusion, non-diagnostic injury intelligence, capability-first ambulance & hospital matching, and real-geography OSRM routing with human-in-the-loop auditability.

[![Backend Tests](https://img.shields.io/badge/pytest-77%20passed-168C83)](#6-results)
[![Frontend Build](https://img.shields.io/badge/Next.js%2014-typecheck%20%26%20build%20passing-1B3A52)](#6-results)
[![License & Stack](https://img.shields.io/badge/PoC%20Cost-%240%20Open--Source%20Stack-0D9488)](#5-data-or-components)

---

## 1. Theme and Problem

**Theme**: Smart Mobility, Emergency Healthcare Logistics & AI-Assisted Post-Crash Trauma Coordination (Zero-Cost Public Safety PoC).

**Problem Definition**:
Every minute of delay or clinical mismatch after a road collision sharply increases preventable trauma fatalities. Current post-crash response suffers from three critical operational gaps:

1. **Fragmented, Uncorrelated Signals**: Traffic CCTV alerts, vehicle/roadside IoT crash sensors, and bystander phone calls arrive in separate silos with missing GPS, clock drift, duplicates, or conflicting witness claims.
2. **Proximity-Only ("Nearest-First") Dispatch**: Dispatching the nearest Basic Life Support (BLS) ambulance or nearest general clinic—without checking airway equipment, paramedic credentials, CT scanners, neurosurgery, or ICU readiness—forces secondary transfers during the golden hour.
3. **Unsafe Black-Box AI Claims**: Naïve CV detectors classify vehicle bounding-box overlap as a confirmed crash or hallucinate medical diagnoses from video frames or G-force peaks without clinical review.

---

## 2. Solution Overview

**CrashCare AI** is a coordinated **Emergency Response Intelligence Platform** that connects multi-source crash detection to clinical capability matching and hospital pre-alerts under strict human oversight.

### What It Does
- **Multi-Source Evidence Ingestion & Fusion**: Collects **CCTV** candidate detections (YOLOv8 + ByteTrack), **IoT telemetry** (accelerometer/gyroscope/impact/emergency button), and **human witness reports** (with optional photos & contact privacy), deduplicating and scoring temporal/spatial compatibility into explainable correlation proposals.
- **Clinically Responsible Injury Intelligence**: Surfaces *possible injury concerns* (e.g., `POSSIBLE_HEAD_INJURY`, `POSSIBLE_MULTIPLE_TRAUMA`) backed strictly by cited cues, separates **Direct/Confirmed Observations** from **AI-Inferred Signals**, highlights missing vitals (`SpO2`, breathing, consciousness), and **never claims medical diagnoses**.
- **Capability-First Resource Coordination**:
  - Evaluates **BLS / ALS / CCT ambulances** on mandatory equipment & crew certification *before* distance.
  - Combines **OpenStreetMap Overpass facility discovery** with explicit **clinical verification registries** (`VERIFIED_AVAILABLE`, `VERIFIED_UNAVAILABLE`, `UNKNOWN`, `STALE_INFORMATION`)—never inferring trauma/ICU capabilities from hospital names.
  - Computes real road distance & travel time geometry via **OSRM** (`router.project-osrm.org`).
- **Human-in-the-Loop Governance & Handover**: Gates fusion merges, dispatch approval, hospital destination selection, and pre-alert transmission behind authorized reviewer confirmation (`X-Admin-Token`) with an immutable `AuditLog` and structured emergency handover packet export.

### Who Uses It
| Role | Primary Workflow in CrashCare AI |
|---|---|
| **Emergency Command Dispatcher** | Monitors the **Command Centre**, inspects multi-source correlations in **Evidence Intelligence**, approves ambulance dispatch & hospital pre-alerts. |
| **Pre-Hospital Responder / Paramedic** | Logs bedside observations (`Injury Intelligence`), tracks ambulance mission state (`RESERVED` -> `EN_ROUTE` -> `COMPLETED`), exports clinical handover. |
| **Receiving Hospital Coordinator** | Reviews incoming pre-alerts (`PENDING`, `ACCEPTED`, `CONDITIONALLY_ACCEPTED`, `REJECTED`), maintains verified ICU/specialist readiness. |
| **Evaluator / Judge / Auditor** | Runs deterministic scenarios in **Simulation Lab**, inspects **Presentation Mode**, and audits every decision in **Audit & History**. |

---

## 3. How It Works

### System Architecture

```mermaid
flowchart LR
    CCTV["CCTV Video Stream\n(YOLOv8n + ByteTrack)"] --> EV["Unified Evidence Store\n(UTC + Raw Payload Preserved)"]
    IOT["IoT Crash Telemetry\n(7 Simulation Scenarios)"] --> EV
    WIT["Witness Reports & Photos\n(Privacy Protected)"] --> EV

    EV --> FUS["EvidenceFusionEngine\n(Geo 30% + Time 25% + Cat 20% + Qual 15% + Corrob 10%)"]
    FUS -->|"Human Approval Gate"| INC["Incident Intelligence\n(InjuryIntelligenceEngine)"]

    INC --> AMB["AmbulanceMatchingEngine\n(Capability-First: BLS / ALS / CCT)"]
    INC --> HOSP["HospitalMatchingEngine\n(2-Stage Eligibility + Freshness Filter)"]

    GEO["External Open Data\n(Overpass OSM, OSRM Routes, Nominatim, MoRTH CSV)"] --> AMB
    GEO --> HOSP

    AMB --> DISP["Dispatcher Approval\n& Pre-Alert Handover"]
    HOSP --> DISP
    DISP --> UI["Next.js 14 Command Centre\n(Workspace A-H + Presentation Mode)"]
```

### Core Components & Repository Layout

| Layer | Directory / Key Files | Responsibility |
|---|---|---|
| **Computer Vision & AI** | [`ai/detection.py`](ai/detection.py), [`ai/video_processor.py`](ai/video_processor.py), [`ai/accident_analysis.py`](ai/accident_analysis.py) | Pretrained YOLOv8 object detection (`yolov8n.pt` on CPU), OpenCV frame sampling & annotation, experimental motion/proximity candidate analysis. |
| **Fusion & Injury AI** | [`ai/fusion_engine.py`](ai/fusion_engine.py), [`ai/injury_intelligence.py`](ai/injury_intelligence.py), [`ai/emergency_recommendation.py`](ai/emergency_recommendation.py) | Epistemic state tracking, multi-source correlation scoring with conflict preservation, non-diagnostic trauma concern flagging. |
| **Matching Engines** | [`ai/capability_registry.py`](ai/capability_registry.py), [`ai/ambulance_matching.py`](ai/ambulance_matching.py), [`ai/hospital_requirement.py`](ai/hospital_requirement.py), [`ai/hospital_matching.py`](ai/hospital_matching.py) | Hard capability/freshness eligibility filters and configurable weighted ranking for fleets and hospitals. |
| **FastAPI Backend** | [`backend/app/main.py`](backend/app/main.py), [`backend/app/models/`](backend/app/models), [`backend/app/routes/`](backend/app/routes), [`backend/app/services/`](backend/app/services) | REST API (`/api/v1/*`), SQLite/SQLAlchemy ORM schema, OSRM/Overpass/Nominatim integration, token-gated reviewer actions, audit ledger. |
| **Command Centre UI** | [`frontend/src/`](frontend/src) (`OverviewView`, `LiveIncidentsView`, `EvidenceIntelligenceView`, `InjuryIntelligenceView`, `AmbulanceAllocationView`, `HospitalMatchingView`, `EmergencyHandoverView`, `SimulationCentreView`, `AnalyticsView`, `AuditTrailView`, `SettingsView`, `PresentationWorkspace`) | Accessible light-navy/powder-blue Next.js 14 command UI with clustered coordinate mapping, OSRM polylines, Unified Incident Workspace (`A–H` tabs), and Presentation Mode. |
| **Simulators & Demos** | [`simulation/`](simulation), [`demo/`](demo) | Reproducible IoT, ambulance, hospital, Salem real-geography, and CCTV demo pipelines. |
| **Automated Tests** | [`tests/`](tests) | 8 pytest modules (77 test cases) verifying ingestion, CV, fusion, clinical safety boundaries, ambulance/hospital matching, parity, and offline fallbacks. |

### UI Screenshots (Verified Desktop E2E Captures)

| Command Centre | Hospital Coordination (Clustered Map & Parity) |
|---|---|
| ![CrashCare AI Command Centre](docs/screenshots/01-command-centre.png) | ![Hospital Coordination](docs/screenshots/02-hospital-coordination.png) |

| Ambulance Coordination & Exclusions | Presentation Mode (OSRM Route + Stepper) |
|---|---|
| ![Ambulance Exclusions](docs/screenshots/03-ambulance-coordination.png) | ![Presentation Mode](docs/screenshots/04-presentation-mode.png) |

---

## 4. Setup and Run

### Prerequisites
- **Python**: `3.11+` (verified on Python `3.14.7`)
- **Node.js**: `18+` (verified on Node `20+` / Next.js `14.2.15`)

### Quick Start (Windows PowerShell)

#### 1. Backend Setup & Startup
```powershell
# From repository root
python -m venv .venv
.venv\Scripts\activate
pip install -r backend\requirements.txt
copy .env.example .env

# Set reviewer token for human approval endpoints and start FastAPI on port 8009
$env:ADMIN_ACCESS_TOKEN = "crashcare-demo-token"
python -m uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8009
```
*(Linux/macOS equivalent: `source .venv/bin/activate`, `cp .env.example .env`, `export ADMIN_ACCESS_TOKEN=crashcare-demo-token`)*

#### 2. Frontend Setup & Startup
```powershell
cd frontend
copy .env.local.example .env.local
npm install
npm run dev -- -p 3000
```
- **Web App**: `http://127.0.0.1:3000`
- **Swagger / OpenAPI Docs**: `http://127.0.0.1:8009/docs`
- **Health Check**: `http://127.0.0.1:8009/health`
- **Demo Reviewer Token**: Enter `crashcare-demo-token` under **Settings → Reviewer Access Session** in the UI to perform approvals, clinical assessments, dispatches, and pre-alerts.

#### 3. Seed & Run Reproducible End-to-End Demo (Optional)
```powershell
.venv\Scripts\activate
# Full Salem, Tamil Nadu real-geography demo (OSM Overpass + OSRM + Simulation fleet)
python demo\run_salem_real_geography_demo.py --base-url http://127.0.0.1:8009 --admin-token crashcare-demo-token

# Sample CCTV analysis on included test clip (downloads yolov8n.pt ~6.5MB on first run if absent)
python demo\run_cctv_demo.py --video demo\sample_head_injury_cctv.mp4
```

### Free Cloud Deployment Configuration (GitHub Pages + Hugging Face Spaces)
- **GitHub Pages (Frontend Static Export)**: Workflow at [`.github/workflows/deploy-pages.yml`](.github/workflows/deploy-pages.yml) builds `frontend/` cleanly when `GITHUB_PAGES=true`. Enable under **Repository Settings → Pages → Source: GitHub Actions** and optionally set repository variable `NEXT_PUBLIC_API_BASE_URL` (or pass `?api=https://<your-backend-url>` in the browser URL).
- **Hugging Face Spaces / Docker (16 GB RAM Free Backend)**: Root [`Dockerfile`](Dockerfile) builds CPU PyTorch + FastAPI on port `7860` with `AUTO_SEED_DEMO=true` so empty containers auto-populate baseline scenarios for evaluators.

---

## 5. Data or Components

Because CrashCare AI is a pure software + open-data platform, total PoC infrastructure and software licensing cost is **$0**.

### Datasets, Pretrained Models & Sample Artifacts Included
| Asset | Location / Source | Role & Notes |
|---|---|---|
| **MoRTH Historical Accident Dataset** | [`data/morth_road_accidents_india.csv`](data/morth_road_accidents_india.csv) | Official Indian Ministry of Road Transport & Highways (2022) state-level accident & severity benchmark (`Historical Baseline`, clearly separated from live alerts). |
| **Sample CCTV Test Video** | [`demo/sample_head_injury_cctv.mp4`](demo/sample_head_injury_cctv.mp4) | Included 113 KB road surveillance clip for deterministic YOLOv8 pipeline verification. |
| **Pretrained YOLOv8n Weights** | Ultralytics COCO `yolov8n.pt` (CPU-ready) | Auto-fetched by [`ai/detection.py`](ai/detection.py) (~6.5 MB, kept out of Git via `*.pt` in `.gitignore`) for vehicle & pedestrian bounding-box tracking. |
| **Synthetic & Seed Generators** | [`simulation/iot_simulator.py`](simulation/iot_simulator.py), [`simulation/seed_data.py`](simulation/seed_data.py), [`simulation/ambulance_scenarios.py`](simulation/ambulance_scenarios.py), [`simulation/hospital_scenarios.py`](simulation/hospital_scenarios.py) | Deterministic seeded scenarios (`NORMAL_MOVEMENT`, `POSSIBLE_COLLISION`, `EMERGENCY_BUTTON`, `WEAK_GPS_SIGNAL`, `SENSOR_MALFUNCTION`, BLS/ALS/CCT capability profiles, ICU staleness cases). |

### Software Stack & External APIs (Cost Breakdown)
| Component | Technology / Provider | Cost |
|---|---|---|
| **Backend & ORM** | Python 3.11+, FastAPI, Uvicorn, SQLAlchemy 2.0, Pydantic v2, SQLite | $0 (Open Source) |
| **Computer Vision** | Ultralytics YOLOv8n, OpenCV (`opencv-python`), NumPy, `lap` | $0 (Open Source) |
| **Frontend Command UI** | Next.js 14, React 18, TypeScript, Tailwind CSS, Framer Motion, Recharts, Lucide | $0 (Open Source) |
| **Geospatial & Routing** | OpenStreetMap Overpass API, OSRM (`router.project-osrm.org`), Nominatim | $0 (Public Open Data APIs) |
| **Free Hosting Targets** | GitHub Pages (Static Frontend) + Hugging Face Spaces Docker (16 GB RAM Free Backend) | $0 (Free Public Tiers) |

---

## 6. Results

### Verified Automated Test Suite (`pytest`)
Command executed after the final backend & configuration updates:
```powershell
.\.venv\Scripts\python.exe -m pytest -v
```
- **Total**: **77 passed in 56.16s** (`0` failed, `0` skipped) on Windows 11 / Python 3.14.7 with isolated SQLite databases and deterministic mocked external providers in CI tests:
  - [`tests/test_foundation.py`](tests/test_foundation.py): Health/DB probe, idempotent init, CORS, Swagger/OpenAPI, centralized error handling (10 cases).
  - [`tests/test_cctv.py`](tests/test_cctv.py): Metadata extraction, invalid uploads, YOLOv8 structure, motion candidate logic, annotated video/JSON output (11 cases).
  - [`tests/test_evidence_collection.py`](tests/test_evidence_collection.py): All 7 IoT scenarios, duplicate prevention, missing/invalid GPS, witness privacy masking, audit logs (20 cases).
  - [`tests/test_intelligence.py`](tests/test_intelligence.py): Quality state normalization, 3-source correlation, negative keep-separate cases, injury non-diagnostic safety rules, handover/unmerge (7 cases).
  - [`tests/test_dispatch.py`](tests/test_dispatch.py): Capability-first BLS vs ALS exclusion, stale GPS penalties, escalation, concurrency/cancellation (8 cases).
  - [`tests/test_hospital_matching.py`](tests/test_hospital_matching.py): Requirement derivation, nearer general vs farther verified neuro trauma, unknown/stale ICU exclusion, pre-alert lifecycle (6 cases).
  - [`tests/test_external_integration.py`](tests/test_external_integration.py) & [`tests/test_real_geography.py`](tests/test_real_geography.py): Overpass/OSRM/Nominatim parsing & outages, MoRTH baseline provenance, Salem & Coimbatore E2E scenarios, eligibility parity & `409` stale pre-alert block (9 cases).

### Verified Frontend Build & Browser Checks
- **TypeScript & Next.js Production Build**:
  - `npm run typecheck` (`tsc --noEmit`) & `npm run build`: **Exited 0** (`0` TypeScript or ESLint errors).
  - `GITHUB_PAGES=true npm run build`: **Exited 0** (generated static export `frontend/out/index.html`).
- **Live Browser E2E Verification (`http://127.0.0.1:3000` <-> `http://127.0.0.1:8009`)**:
  - Tested across `1440x900`, `1280x800`, and `390x844` mobile viewports across all 11 views, Unified Incident Workspace (`A–H` tabs), and **Presentation Mode**.
  - Observed **`0` console errors** and **`0` failed HTTP requests (4xx/5xx)**.
  - Verified live Salem hospital discovery (`25` OSM mapped facilities, `4` verified simulation registry hospitals) and OSRM route geometry (`0.64 km / 0.7 min` on Incident `#3` to Salem Verified Neuro Trauma Centre).

### Where It Fails / Known Limitations
Honest operational boundaries documented for evaluators:
1. **No Live EMS CAD or Hospital EMR Feed**: Fleet GPS telemetry, equipment certifications, and ICU bed readiness rely on explicitly labeled `SIMULATION` records or cached OpenStreetMap data. When a hospital's simulated readiness exceeds its 900s freshness window (`STALE_INFORMATION`), the engine drops eligible matches to `0` (`NO_SUITABLE_HOSPITAL`) instead of guessing availability.
2. **Experimental CCTV Collision Heuristics**: `ai/accident_analysis.py` evaluates multi-frame trajectory convergence and abrupt stops on clear daytime road clips, but accuracy degrades under severe camera shake, heavy rain/nighttime glare, or heavy visual occlusion—hence CCTV candidates stay `UNVERIFIED` until human or IoT/witness corroboration.
3. **Public OSM / OSRM / Nominatim Quotas & Offline Maps**: Public Overpass and Nominatim enforce strict rate limits (1 req/sec on Nominatim) and occasional timeouts; failures fall back safely to cached records (`osm_is_stale=true`), while OSRM estimates exclude real-time traffic congestion. Map visualization uses a self-contained SVG coordinate canvas (clustering + OSRM polylines) rather than third-party raster street tiles.
4. **Ephemeral Storage on Free Containers**: Deploying to stateless free-tier Docker hosts resets SQLite `crashcare.db` on container restart unless mounted to persistent storage (`AUTO_SEED_DEMO=true` repopulates baseline demo records cleanly on startup).

---

## 7. Demo and Pitch Links

- **GitHub Repository**: https://github.com/gowthamsp0606/CrashCare-AI
- **Hosted Frontend Workflow (GitHub Pages)**: `https://gowthamsp0606.github.io/CrashCare-AI/` *(requires enabling GitHub Pages Source = GitHub Actions in repository settings + connecting backend URL)*
- **Demo Video**: `[Add unlisted YouTube / Loom walkthrough URL here before submission]`
- **Pitch Deck**: `[Add Google Slides / Canva / PDF deck link here before submission]`
- **Included Executable Demo Scripts**:
  - Real-geography Salem E2E demo: [`demo/run_salem_real_geography_demo.py`](demo/run_salem_real_geography_demo.py)
  - Full hackathon multi-scenario script: [`demo/run_hackathon_e2e_demo.py`](demo/run_hackathon_e2e_demo.py)
  - CCTV object-tracking & annotation demo: [`demo/run_cctv_demo.py`](demo/run_cctv_demo.py) + [`demo/sample_head_injury_cctv.mp4`](demo/sample_head_injury_cctv.mp4)

---

## 8. Team

| Member | Role | Project Contributions |
|---|---|---|
| **Gowtham SP** | Lead Architect & Full-Stack Engineer ([@gowthamsp0606](https://github.com/gowthamsp0606)) | System architecture, FastAPI backend, SQLite/SQLAlchemy schemas, Evidence Fusion & Injury Intelligence integration, Next.js 14 Command Centre UI, and deployment configuration. |
| **Samvreth G** | Computer Vision & AI Engineer | YOLOv8n/OpenCV detection & tracking pipeline (`ai/detection.py`, `ai/video_processor.py`), temporal accident-candidate analysis (`ai/accident_analysis.py`), and CCTV ingestion workflows. |
| **Vishnu Varman V** | Geospatial & Coordination Engineer | OpenStreetMap Overpass facility discovery, OSRM road routing & Nominatim geocoding, capability-first BLS/ALS/CCT ambulance & hospital matching engines, and Salem real-geography coordination. |
| **Alex Angelo** | Simulation, Safety & QA Engineer | Multi-scenario IoT telemetry simulator, witness reporting & privacy safeguards, MoRTH baseline analytics, handover verification, and automated `pytest` & E2E validation. |
