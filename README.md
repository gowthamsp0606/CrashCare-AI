# CrashCare AI

**Epistemic-aware, capability-first trauma & emergency response coordination platform fusing CCTV AI, IoT crash telemetry, witness reports, and live open geospatial context.**

[![CI Status](https://github.com/gowthamsp0606/CrashCare-AI/actions/workflows/ci.yml/badge.svg)](https://github.com/gowthamsp0606/CrashCare-AI/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](backend/requirements.txt)
[![Node 20+](https://img.shields.io/badge/Node-20%2B-339933?logo=node.js&logoColor=white)](frontend/package.json)

![CrashCare AI Command Centre](docs/screenshots/01-command-centre.png)

> **Reviewer Quick Start**:  
> Jump straight to **[Setup & Run](#4-setup-and-run)** · **[Measured Results](#6-results)** · **[Demo & Pitch Links](#7-demo-and-pitch-links)**  
> **For judges (5-minute path)**: Run `make setup && make demo` (or `docker compose up --build`), open [`http://localhost:3000`](http://localhost:3000), and trigger **Reset & Run Hero Scenario** to watch a closer BLS ambulance get excluded in favor of an ALS unit routed on real OpenStreetMap roads to a verified Trauma Centre.

<!-- TODO(human): Verify repository visibility is set to Public on GitHub and add recommended GitHub topics: road-safety, emergency-response, fastapi, nextjs, hackathon -->

---

## 1. Theme and Problem

**Hackathon Theme**: Road Safety & Intelligent Post-Crash Emergency Response

Every delay or mismatch during the post-crash *Golden Hour* costs survivable trauma patients their lives. According to official **Ministry of Road Transport & Highways (MoRTH 2022)** statistics ([`data/morth_road_accidents_india.csv`](data/morth_road_accidents_india.csv) / [morth.gov.in](https://morth.gov.in/)), India recorded **461,312 road accidents**, **168,491 fatalities**, and **443,366 injuries** in 2022 (severity: **36.5 deaths per 100 crashes**), with **64,105 crashes** and **17,884 fatalities** in **Tamil Nadu** alone.

Real-world response fails along three coordination gaps:
1. **Fragmented, Conflicting Alerts**: CCTV cameras, in-vehicle IoT crash sensors, and bystander reports arrive separately, duplicate events, or disagree on severity and injury cues.
2. **Dangerous Nearest-First Dispatch**: Closest-vehicle routing frequently dispatches a Basic Life Support (BLS) ambulance lacking airway gear/paramedics to a severe head trauma patient, or transports the patient to a general clinic without CT imaging or Neuro ICU — forcing fatal secondary transfers.
3. **Unchecked AI Hallucination**: Black-box crash apps treat vehicle bounding-box overlap or high G-force as confirmed truth and invent medical certainty from absent vital signs.

---

## 2. Solution Overview

**CrashCare AI** coordinates the post-crash workflow for four distinct operational users:
- **EMS Dispatchers** reviewing multi-source evidence merges and approving capability-qualified ambulance selection.
- **Paramedics & Ambulance Crews** receiving turn-by-turn road context and pre-arrival clinical awareness.
- **Hospital Trauma Coordinators** receiving verified capability-matched pre-alerts and structured SBAR handovers.
- **Clinical Reviewers** inspecting preliminary injury signals and unmeasured patient gaps.

### Key Novelty & Differentiators
- **Capability-First Ambulance Matching**: Evaluates mandatory equipment (`emergency_airway_equipment`, `patient_monitor`, `ventilator`) and crew (`PARAMEDIC`, `ALS_TRAINED`, `CCT_SPECIALIST`) as Stage-A hard gates *before* optimizing OSRM driving ETA.
- **Verified-Readiness-Only Hospital Matching**: Discovers real mapped hospitals via OpenStreetMap Overpass but enforces a strict **1800s (30-min) readiness freshness window** (`900s` matcher default) and explicit verified specialties — failing safely with `NO_SUITABLE_HOSPITAL` rather than guessing.
- **Visible Epistemic Separation**: Keeps `Confirmed`, `Witness-Reported`, `Sensor-Reported`, `AI-Inferred`, and `Conflicting` signals visually separated across the pipeline and database.
- **Audited Human-in-the-Loop Control**: Every evidence merge, dispatch approval, hospital pre-alert, and handover export is written to an immutable `AuditLog`.

### What It Will Never Do
- **Never diagnose** head injury, internal bleeding, spinal injury, or cardiac conditions — unmeasured vitals always stay marked **`UNKNOWN`**.
- **Never auto-dispatch** an ambulance or auto-confirm a crash from raw CCTV/IoT signals alone.
- **Never infer clinical readiness** (CT, Neuro ICU, trauma capability) from a hospital's OpenStreetMap name or tags.

---

## 3. How It Works

### Architecture Overview

```mermaid
flowchart TB
    subgraph Ingest["1. Multi-Source Ingest"]
        CCTV["CCTV Video\n(YOLOv8n + ByteTrack)"]
        IOT["IoT Telemetry & Webhook\n(API Key + HMAC-SHA256 + Idempotency)"]
        WIT["Mobile Witness Form\n(/witness GPS + Photo)"]
    end

    subgraph Intel["2. Fusion & Injury Intelligence"]
        NORM["Evidence Normalization\n(Epistemic Field States)"]
        FUSE["Canonical Pair Correlation\n(min_id < max_id)"]
        INJ["Injury Intelligence\n(Advisory Cues + UNKNOWN Vitals)"]
    end

    subgraph Match["3. Capability-First Dispatch & Hospital Coordination"]
        AMB["Stage-A Hard Gates -> Stage-B OSRM Rank\n(Ambulances: BLS / ALS / CCT)"]
        HOSP["Stage-A Fresh Readiness -> Stage-B OSRM Rank\n(Hospitals: CT / Neuro / ICU)"]
        SBAR["SBAR Handover Packet + AuditLog"]
    end

    subgraph Live["4. Live Context Adapters (Add-On A)"]
        ADAPT["DataSourceRegistry\n(Timeouts, Circuit Breaker, SQLite Cache)"]
        PUB["Open-Meteo · OSRM · Nominatim · Overpass · MoRTH 2022\n(+ Optional TomTom/HERE & ABDM HFR)"]
    end

    UI["Next.js 14 Command Centre\n(SIMULATION | HYBRID | LIVE-CONTEXT)"]

    CCTV & IOT & WIT --> NORM --> FUSE --> INJ
    INJ --> AMB & HOSP
    AMB & HOSP --> SBAR
    PUB --> ADAPT --> AMB & HOSP & UI
    SBAR --> UI
```

### End-to-End Decision Pipeline

```mermaid
flowchart LR
    E["Raw Evidence"] --> P["Canonical Correlation Proposals"]
    P -->|"Human Approval"| I["Incident + Preliminary Injury Cues"]
    I --> G["Stage-A Eligibility Gates\n(Gear, Crew, Verified Readiness)"]
    G --> R["Stage-B OSRM Weighted Score"]
    R -->|"Dispatcher Approval"| H["Reserved Unit + Pre-Alert + SBAR Handover"]
```

### Scoring Logic & AI Transparency

- **Multi-Source Correlation** ([`ai/fusion_engine.py`](ai/fusion_engine.py), `FusionConfig`): Weighted score across Geographic Proximity (`0.30`), Temporal Compatibility (`0.25`), Canonical Event Category (`0.20`), Evidence Quality (`0.15`), and Independent Source Corroboration (`0.10`), using canonical unordered deduplication (`min_id < max_id`). Thresholds: `>= 0.80` (`STRONG_MATCH_CANDIDATE`), `0.60–0.79` (`MANUAL_REVIEW`), `< 0.60` (`KEEP_SEPARATE`).
- **Ambulance & Hospital Ranking** ([`ai/ambulance_matching.py`](ai/ambulance_matching.py), [`ai/hospital_matching.py`](ai/hospital_matching.py)): Stage-A eliminates non-compliant vehicles or stale/unverified hospitals first; Stage-B ranks qualified candidates across capability (`0.30`), facility/equipment (`0.20`), crew/acceptance (`0.20`/`0.15`), OSRM road ETA (`0.20`), freshness (`0.10`), and readiness (`0.05`). All settings live in [`backend/app/config.py`](backend/app/config.py).
- **Live Context Adapters** ([`backend/app/data_sources/`](backend/app/data_sources/)): Real keyless Open-Meteo weather risk, OSRM driving geometry, Nominatim reverse geocoding (strict 1 req/s, zero PII), and OSM Overpass hospitals/roads run behind 3–5s timeouts, circuit breakers, and SQLite TTL caches with explicit `LIVE / CACHED / FALLBACK` provenance badges.
- **Models & Heuristics**: CrashCare AI trains **zero black-box medical or crash classifiers** — it pairs pretrained CPU `yolov8n.pt` + ByteTrack with deterministic, auditable kinematic and clinical-safety rules. See [`docs/models.md`](docs/models.md) and [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

---

## 4. Setup and Run

**Prerequisites**: Python `3.11+` (`3.14.7` verified locally), Node.js `20+`, and optionally Docker Desktop (`docker compose`).

### (a) One-Command Docker Run

```bash
docker compose up --build
```

### (b) Manual Local Setup (Zero API Keys Required)

**Windows PowerShell:**
```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r backend\requirements.txt
copy .env.example .env
cd frontend; npm ci; cd ..

# Terminal 1 — FastAPI Backend
$env:ADMIN_ACCESS_TOKEN = "crashcare-demo-token"
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8009

# Terminal 2 — Next.js Frontend
cd frontend; npm run dev
```

**macOS / Linux:**
```bash
bash scripts/setup.sh
# Terminal 1
ADMIN_ACCESS_TOKEN=crashcare-demo-token .venv/bin/python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8009
# Terminal 2
cd frontend && npm run dev
```

### (c) Load Sample Data & Run Hero Scenario

```bash
python scripts/run_demo.py    # or: make demo
```

This resets and executes the idempotent **Salem NH-44 Hero Scenario** (`TN-30-SIM-BLS` excluded -> `TN-30-SIM-ALS` selected -> **Salem Verified Neuro Trauma Centre** matched -> SBAR handover generated), automatically using either the live backend at `127.0.0.1:8009` or offline FastAPI `TestClient`.

### (d) Key URLs

| Service | URL |
|---|---|
| **Command Centre UI** | [`http://127.0.0.1:3000`](http://127.0.0.1:3000) |
| **Mobile Witness Form (PWA / Geolocation)** | [`http://127.0.0.1:3000/witness`](http://127.0.0.1:3000/witness) |
| **FastAPI Interactive Swagger Docs** | [`http://127.0.0.1:8009/docs`](http://127.0.0.1:8009/docs) |
| **Live Data Source Status JSON** | [`http://127.0.0.1:8009/api/data-sources/status`](http://127.0.0.1:8009/api/data-sources/status) |

### (e) Keyless vs Keyed Configuration

| Integration | Keys Needed? | Default Mode Behavior | Env Variable |
|---|---|---|---|
| Core Fusion, Dispatch, Hospital Matching & Hero Demo | **No** | Runs fully offline on SQLite + simulation fixtures | `SIMULATION_MODE=true` |
| Open-Meteo Weather, OSRM Routing, Nominatim, Overpass, MoRTH 2022 | **No** | Active in `HYBRID` & `LIVE-CONTEXT` with `CACHED`/`FALLBACK` | *(Keyless defaults in `.env.example`)* |
| IoT Signed Webhook Verification | Optional | Demo token / optional HMAC secret | `INGEST_API_KEYS`, `INGEST_HMAC_SECRET` |
| Live Traffic Flow / Automated OGD Sync / ABDM HFR | **Yes** | Displays clean `NOT_CONFIGURED` status chip without crashing | `TOMTOM_API_KEY`, `DATA_GOV_IN_API_KEY`, `ABDM_CLIENT_ID` |

### Troubleshooting
1. **Frontend shows "Unable to reach CrashCare backend at 127.0.0.1:8009"**: Ensure Uvicorn is running on port `8009` and open Settings in UI to verify the API Base URL matches (`http://127.0.0.1:8009`).
2. **Public Overpass or OSRM timeouts**: External public endpoints throttle intermittently; CrashCare AI catches timeouts (`OPENSTREETMAP_ROAD_CONTEXT -> FALLBACK`) cleanly via SQLite cache and circuit breakers without breaking the Hero Scenario.
3. **PowerShell syntax error with `&&`**: Windows PowerShell 5.1 uses `;` instead of `&&` (all PowerShell examples above use `;`).
4. **First YOLO video inference pulls `yolov8n.pt`**: Requires outbound internet once (~6 MB) to download pretrained Ultralytics weights, cached locally afterwards (`*.pt` is gitignored).
5. **Admin token mismatch (`401/403` on reset/approve actions)**: Export `ADMIN_ACCESS_TOKEN=crashcare-demo-token` before starting Uvicorn and verify the matching token in UI Settings.

> *Verified on Windows 11 (Python `3.14.7`, Node `v24.20.0`) on `2026-12-18`. Docker Compose and Ubuntu GitHub Actions manifests target Python `3.11` and Node `20` (Docker daemon was not installed locally for container execution).*

---

## 5. Data or Components

All datasets, public APIs, pretrained weights, and simulation modules used in CrashCare AI (see full audit in [`docs/DATA_PROVENANCE.md`](docs/DATA_PROVENANCE.md)):

| Component / Dataset | Source & License | Real vs Simulated | Cost (PoC Demo / Prod Estimate) |
|---|---|---|---|
| **MoRTH 2022 Road Accidents CSV** | Ministry of Road Transport & Highways (`data/morth_road_accidents_india.csv`, GODL) | **Real historical baseline** (`2022`) | `\$0` |
| **OSM Overpass (Hospitals & Roads)** | OpenStreetMap contributors (`ODbL`) | **Real public map geometry/tags** | `\$0` *(free public API; ~\$10–30/mo self-hosted bbox mirror)* |
| **OSRM Road Routing** | Project OSRM (`ODbL`) | **Real road-network distance/ETA** *(no live traffic)* | `\$0` *(public demo; ~\$20–40/mo self-hosted India car profile VPS)* |
| **Nominatim & Open-Meteo** | OSM (`ODbL`) & Open-Meteo (`CC BY 4.0`) | **Real geocoding & live weather** | `\$0` *(non-commercial tier)* |
| **Pretrained YOLOv8n (`yolov8n.pt`)** | Ultralytics COCO pretrained (`AGPL-3.0`) | **Real inference weights** | `\$0` *(CPU execution)* |
| **CrashCare Simulation Fixtures** | [`simulation/`](simulation/) | **`SIMULATION` test fixtures** (`TN-30-SIM-*`, Salem trauma/clinics) | `\$0` |
| **Traffic Flow & Hospital Bed Feeds** | TomTom/HERE, NHA ABDM HFR | `NOT_CONFIGURED` unless keyed | `\$0` *(free dev tier when enabled; institutional MOU for ABDM)* |

**Total PoC Hardware/Cloud Cost**: **`\$0`** — runs completely on open-source software, CPU inference, and free/keyless open geospatial APIs.

---

## 6. Results

Full observed benchmarks, logs, and exact command outputs are documented in [`docs/TEST_RESULTS.md`](docs/TEST_RESULTS.md).

| Verification Check | Exact Command | Observed Result (`2026-12-18`) |
|---|---|---|
| **Backend Automated Test Suite** | `.\.venv\Scripts\python.exe -m pytest -v` | **`88 passed`**, `0 failed`, `0 skipped` (offline-safe) |
| **Backend Test Coverage** | `.\.venv\Scripts\python.exe -m coverage --version` | **`not measured`** (`coverage` package not installed in `.venv`) |
| **Frontend Typecheck & Build** | `cd frontend && npm run typecheck && npm run build` | Exit `0` (`/` bundle `222 kB`, `/witness` `10.2 kB`) |
| **Hero Reset Latency (10 Runs HTTP)** | `POST /api/v1/simulation/hero/reset` (10x loop) | **Min `0.1185 s` · Median `0.1205 s` · Max `0.1322 s`** |
| **Capability-First Ambulance Score** | `GET /api/v1/dispatch/incidents/1/recommendation` | **BLS excluded** (`0.467 km` closer) · **ALS `0.9702`** (`1.80 km`) · **CCT `0.9544`** (`4.694 km`) |
| **Verified Hospital Matching Score** | `POST /api/v1/hospital-matching/incidents/1/recommend` | **Salem Neuro Trauma `0.995`** (`0.626 km` / `1.53 min`) · General Clinic excluded |
| **Safe-Failure Refusal Mode** | `POST /api/v1/simulation/safe-failure` | Returns `NO_SUITABLE_AMBULANCE` & `NO_SUITABLE_HOSPITAL` cleanly |
| **Canonical Correlation Deduplication** | `GET /api/v1/intelligence/fusion/proposals` | Reduced `171` audit duplicates down to **`16` unique pairs** (`2` Strong, `14` Separate, `0` mirrors) |
| **Live Context Cache & Outage Test** | `GET /api/v1/context/incidents/1` (5x + mocked `ConnectTimeout`) | **Warm median `15.93 ms`** · Outage returns **`HTTP 200`** with `FALLBACK`/`CACHED` |
| **Lighthouse Web Score** | `npx --no-install lighthouse --version` | **`not measured`** (Lighthouse CLI not installed offline) |

### Where It Fails / Current Limitations
1. **No Real-Time Hospital Bed or Specialist Telemetry**: Without an institutional HL7 FHIR / district EMS integration, live bed counts and verified clinical specialties come from explicit admin entries or `SIMULATION` fixtures; real OSM clinics lack clinical capability fields.
2. **Static Public OSRM Travel Times**: Public `router.project-osrm.org` computes free-flow OSM road estimates without live congestion unless `TOMTOM_API_KEY` / `HERE_API_KEY` is supplied.
3. **Experimental CCTV Candidate Precision**: CPU `yolov8n.pt` + motion heuristics (`ai/accident_analysis.py`) detects vehicles/persons well in clear daylight, but suffers on severe motion blur, night glare, heavy rain, or occluded viewpoints and cannot confirm impacts alone.
4. **Unvalidated Engineering Weights**: Correlation (`FusionConfig`) and ranking weights are initial transparent parameters, not clinically validated trauma triage thresholds.
5. **Public Overpass Throttling**: Overpass API queries may time out under public load (`OPENSTREETMAP_ROAD_CONTEXT -> FALLBACK`), gracefully degrading via cached tiles rather than failing requests.

---

## 7. Demo and Pitch Links

- **Demo Video (<= 2 minutes)**: <!-- TODO(human): record and upload <=2 min demo video following docs/DEMO_SCRIPT.md and paste link here --> *(TODO — pending recording)*
- **Pitch Deck (Novelty First, Then Solution)**: <!-- TODO(human): export pitch slides following docs/PITCH_OUTLINE.md and paste link here --> *(TODO — pending slide link)*
- **Hosted Preview**: Configured via GitHub Pages workflow [`.github/workflows/deploy-pages.yml`](.github/workflows/deploy-pages.yml) + Docker backend (`Dockerfile`) — <!-- TODO(human): verify live GitHub Pages / HF Space URLs or note local-only evaluation --> *(TODO — confirm public deployment link if enabled)*

Supporting demo guides & visual captures:
- [`docs/DEMO_SCRIPT.md`](docs/DEMO_SCRIPT.md) — Exact `0:00–2:00` one-take walkthrough script
- [`docs/PITCH_OUTLINE.md`](docs/PITCH_OUTLINE.md) — Novelty-first 8-slide narrative
- UI Previews: [Hospital Coordination](docs/screenshots/02-hospital-coordination.png) · [Ambulance Exclusion](docs/screenshots/03-ambulance-coordination.png) · [Presentation Mode](docs/screenshots/04-presentation-mode.png)

---

## 8. Team

| Member | Role | What They Built | Links / Contact |
|---|---|---|---|
| **Gowtham SP** | Team Lead & Full-Stack AI Systems Architect | FastAPI backend, SQLite models, evidence fusion & injury intelligence, BLS/ALS/CCT & hospital matchers, Live Context adapters, Next.js Command Centre UI, and `88`-case automated test suite | [@gowthamsp0606](https://github.com/gowthamsp0606) · `gowtham06062007@gmail.com` <!-- TODO(human): add LinkedIn URL --> |
| **Samvreth G** | Computer Vision & Telemetry Engineer | YOLOv8n + ByteTrack CCTV processing pipeline (`ai/detection.py`, `ai/video_processor.py`, `ai/accident_analysis.py`), IoT scenario simulation & webhook payload design | <!-- TODO(human): add GitHub/LinkedIn handle for Samvreth G --> *(TODO)* |
| **Vishnu Varman V** | Geospatial Routing & Open-Data Integration | OpenStreetMap Overpass facility discovery, OSRM route geometry & ETA pipeline, Nominatim privacy-safe geocoding, and MoRTH 2022 baseline datasets | <!-- TODO(human): add GitHub/LinkedIn handle for Vishnu Varman V --> *(TODO)* |
| **Alex Angelo** | Frontend Experience, Handover Workflow & QA | Command Centre usability workflows, SBAR Emergency Handover views, mobile `/witness` reporting UX, documentation & end-to-end validation | <!-- TODO(human): add GitHub/LinkedIn handle for Alex Angelo --> *(TODO)* |

---

## Responsible AI, Roadmap & Attributions

- **Responsible AI & Safety Charter**: [`docs/RESPONSIBLE_AI.md`](docs/RESPONSIBLE_AI.md) · **Hardcoding Hygiene Audit**: [`docs/HARDCODING_AUDIT.md`](docs/HARDCODING_AUDIT.md)
- **Next Deployment Roadmap**: Self-hosted India OSRM server, signed AIS-140 / MQTT ambulance telemetry ingestion, and authorized Tamil Nadu hospital readiness feeds.
- **Data Attributions**: Map & facility data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright) (ODbL); Routing via [OSRM](https://project-osrm.org/); Weather by [Open-Meteo.com](https://open-meteo.com/) (CC BY 4.0); Historical road crash baseline from [MoRTH 2022 / data.gov.in](https://morth.gov.in/).
- **License**: Released under the [MIT License](LICENSE) (`<!-- TODO(human): confirm final license type -->`).
