# CrashCare AI

**CrashCare AI** is an AI-powered injury-aware post-crash emergency response and trauma coordination platform combining multi-source accident evidence fusion, capability-first ambulance & hospital matching, and real-geography OSRM/OpenStreetMap routing.

## Live Demo & Free Cloud Hosting

- **GitHub Repository**: https://github.com/gowthamsp0606/CrashCare-AI
- **Frontend (GitHub Pages — Static Next.js Workflow Included)**: `https://gowthamsp0606.github.io/CrashCare-AI/`
  - Workflow file: [`.github/workflows/deploy-pages.yml`](.github/workflows/deploy-pages.yml)
  - Enable once in GitHub: **Repository Settings → Pages → Source: GitHub Actions**.
  - Set optional repository variable **`NEXT_PUBLIC_API_BASE_URL`** in **Settings → Secrets and variables → Actions → Variables** to point the hosted frontend to your live FastAPI URL (or pass `?api=<BACKEND_URL>` in the browser address bar, or update it in the **Settings** tab inside the app).
- **Backend (`FastAPI + YOLOv8 + SQLite` — Free 16 GB RAM Docker Host via Hugging Face Spaces)**:
  - GitHub Pages serves static HTML/JS/CSS only and cannot execute Python, FastAPI, SQLite, or YOLOv8.
  - Because `ultralytics` + PyTorch requires more than typical 512 MB free tiers, host the root [`Dockerfile`](Dockerfile) for **free (16 GB RAM / 2 vCPU)** on **[Hugging Face Spaces](https://huggingface.co/spaces)**:
    1. Create a new Space → SDK: **Docker (Blank)** → Public.
    2. Push or mirror this repository (includes `Dockerfile`, port `7860`, `AUTO_SEED_DEMO=true`, CPU PyTorch, and CORS pre-configured for `*.github.io` & `*.vercel.app`).
    3. Copy the Space URL (`https://<username>-<space-name>.hf.space`) into GitHub repo variable `NEXT_PUBLIC_API_BASE_URL` (or deploy [`frontend/`](frontend) free on **Vercel** with `NEXT_PUBLIC_API_BASE_URL` set).
- **Judge Reviewer Access Token (Demo Mode)**: `crashcare-demo-token` (or set `ADMIN_ACCESS_TOKEN` in your backend host environment). Enter it in **Settings → Reviewer Access Session** to test human-in-the-loop approvals, responder assessments, dispatch approvals, and pre-alerts.

## Architecture Overview

CrashCare AI follows a modular layered architecture separating API routing, database persistence, AI vision/fusion pipelines, and simulation tooling:

- **FastAPI Backend (`backend/app/`)**: Serves REST endpoints, automatic OpenAPI/Swagger documentation, centralized exception handling, CORS configuration, and environment-driven settings.
- **SQLite + SQLAlchemy (`backend/app/models/`, `backend/app/database.py`)**: Persistent relational schema covering `Incident`, `Evidence`, `Ambulance`, `Hospital`, and `AuditLog` with foreign-key enforcement and a migration-ready `MetaData` naming convention.
- **Modular Routers (`backend/app/routes/`)**: Dedicated routers for `incidents`, `events`, `ambulances`, `hospitals`, and `analytics`.
- **Future Modules (`ai/`, `simulation/`, `backend/app/websocket/`)**: Reserved scaffolds for YOLO/OpenCV detection, evidence fusion, IoT simulation, and WebSocket command-centre streaming.

## Requirements

- Windows 10/11
- Python 3.11+ (verified with Python 3.14.7)
- `pip` and `venv`

## Windows Installation & Setup

### 1. Create and Activate Virtual Environment

From the project root:

```powershell
python -m venv .venv
.venv\Scripts\activate
```

### 2. Install Dependencies

```powershell
pip install -r backend\requirements.txt
```

### 3. Configure Environment Variables

Copy `.env.example` to `.env` if you want to customize local settings:

```powershell
copy .env.example .env
```

## Running the Backend Server

Ensure the virtual environment is active, then run from the project root:

```powershell
.venv\Scripts\activate
python -m uvicorn backend.app.main:app --reload
```

## API & Documentation URLs

Once the server is running (default `127.0.0.1:8000`):

- **Root Endpoint**: http://127.0.0.1:8000/
- **Health Check (Live DB Probe)**: http://127.0.0.1:8000/health
- **Swagger UI**: http://127.0.0.1:8000/docs
- **ReDoc**: http://127.0.0.1:8000/redoc
- **OpenAPI Schema**: http://127.0.0.1:8000/openapi.json
- **Incidents**: http://127.0.0.1:8000/api/v1/incidents
- **Evidence Events (Filtered & Paginated)**: http://127.0.0.1:8000/api/v1/events
- **IoT Ingestion / Simulation / Devices**:
  - `POST http://127.0.0.1:8000/api/v1/events/iot`
  - `POST http://127.0.0.1:8000/api/v1/events/iot/simulate`
  - `GET http://127.0.0.1:8000/api/v1/events/iot/devices`
- **Witness Reporting**:
  - `POST http://127.0.0.1:8000/api/v1/events/witness`
  - `GET http://127.0.0.1:8000/api/v1/events/witness`
- **CCTV Analysis & Evidence Ingestion**:
  - `POST http://127.0.0.1:8000/api/v1/cctv/analyze`
  - `GET http://127.0.0.1:8000/api/v1/cctv/jobs/{job_id}`
  - `GET http://127.0.0.1:8000/api/v1/cctv/jobs/{job_id}/results`
  - `GET http://127.0.0.1:8000/api/v1/cctv/jobs/{job_id}/annotated-video`
  - `POST http://127.0.0.1:8000/api/v1/events/cctv/jobs/{job_id}/ingest`
- **Intelligence, Evidence Fusion & Handover (Module 4)**:
  - `POST http://127.0.0.1:8000/api/v1/intelligence/fusion/run`
  - `GET http://127.0.0.1:8000/api/v1/intelligence/fusion/proposals`
  - `GET http://127.0.0.1:8000/api/v1/intelligence/fusion/replay`
  - `POST http://127.0.0.1:8000/api/v1/intelligence/fusion/proposals/{proposal_id}/approve`
  - `POST http://127.0.0.1:8000/api/v1/intelligence/fusion/proposals/{proposal_id}/reject`
  - `GET http://127.0.0.1:8000/api/v1/intelligence/incidents/{incident_id}`
  - `POST http://127.0.0.1:8000/api/v1/intelligence/incidents/{incident_id}/assess`
  - `GET http://127.0.0.1:8000/api/v1/intelligence/incidents/{incident_id}/recommendations`
  - `GET http://127.0.0.1:8000/api/v1/intelligence/incidents/{incident_id}/handover`
- **Ambulances & Capability Registry (Module 5)**:
  - `POST http://127.0.0.1:8000/api/v1/ambulances`
  - `GET http://127.0.0.1:8000/api/v1/ambulances`
  - `GET http://127.0.0.1:8000/api/v1/ambulances/{ambulance_id}`
  - `PATCH http://127.0.0.1:8000/api/v1/ambulances/{ambulance_id}`
  - `POST http://127.0.0.1:8000/api/v1/ambulances/{ambulance_id}/location`
  - `POST http://127.0.0.1:8000/api/v1/ambulances/{ambulance_id}/capabilities`
  - `GET http://127.0.0.1:8000/api/v1/ambulances/{ambulance_id}/history`
- **Dispatch & Critical-Care Allocation (Module 5)**:
  - `POST http://127.0.0.1:8000/api/v1/dispatch/incidents/{incident_id}/recommend`
  - `GET http://127.0.0.1:8000/api/v1/dispatch/incidents/{incident_id}/candidates`
  - `GET http://127.0.0.1:8000/api/v1/dispatch/incidents/{incident_id}/recommendation`
  - `POST http://127.0.0.1:8000/api/v1/dispatch/{dispatch_id}/approve`
  - `POST http://127.0.0.1:8000/api/v1/dispatch/{dispatch_id}/cancel`
  - `PATCH http://127.0.0.1:8000/api/v1/dispatch/{dispatch_id}/status`
  - `GET http://127.0.0.1:8000/api/v1/dispatch`
- **Hospitals & Capability Registry (Module 6)**:
  - `POST http://127.0.0.1:8000/api/v1/hospitals`
  - `GET http://127.0.0.1:8000/api/v1/hospitals`
  - `GET http://127.0.0.1:8000/api/v1/hospitals/{hospital_id}`
  - `PATCH http://127.0.0.1:8000/api/v1/hospitals/{hospital_id}`
  - `POST http://127.0.0.1:8000/api/v1/hospitals/{hospital_id}/capabilities`
  - `POST http://127.0.0.1:8000/api/v1/hospitals/{hospital_id}/availability`
  - `GET http://127.0.0.1:8000/api/v1/hospitals/{hospital_id}/readiness`
- **Hospital Matching & Pre-Alerts (Module 6)**:
  - `POST http://127.0.0.1:8000/api/v1/hospital-matching/incidents/{incident_id}/recommend`
  - `GET http://127.0.0.1:8000/api/v1/hospital-matching/incidents/{incident_id}/candidates`
  - `GET http://127.0.0.1:8000/api/v1/hospital-matching/incidents/{incident_id}/recommendation`
  - `POST http://127.0.0.1:8000/api/v1/hospital-matching/incidents/{incident_id}/select`
  - `POST http://127.0.0.1:8000/api/v1/hospital-alerts/{alert_id}/send`
  - `POST http://127.0.0.1:8000/api/v1/hospital-alerts/{alert_id}/respond`
  - `GET http://127.0.0.1:8000/api/v1/hospital-alerts/{alert_id}`
  - `POST http://127.0.0.1:8000/api/v1/hospital-matching/incidents/{incident_id}/change-destination`
  - `POST http://127.0.0.1:8000/api/v1/hospital-matching/incidents/{incident_id}/arrival`
  - `GET http://127.0.0.1:8000/api/v1/hospital-matching/incidents/{incident_id}/handover`
- **Analytics Summary**: http://127.0.0.1:8000/api/v1/analytics/summary

## Running the Frontend Command Centre

Requires Node.js 18+ (`npm`).

```powershell
cd frontend
copy .env.local.example .env.local
npm install
npm run dev
```

Open `http://127.0.0.1:3000` in your browser. If FastAPI is running on a custom port, adjust `NEXT_PUBLIC_API_BASE_URL` in `frontend/.env.local` or change it directly in the UI **Settings** view.

## Running Tests

```powershell
.venv\Scripts\activate
python -m pytest -v
```

## Project Structure

```text
.
├── backend/
│   ├── app/
│   │   ├── __init__.py
│   │   ├── main.py
│   │   ├── config.py
│   │   ├── database.py
│   │   ├── models/
│   │   ├── schemas/
│   │   ├── routes/
│   │   ├── services/
│   │   └── websocket/
│   └── requirements.txt
├── ai/
│   ├── detection.py
│   ├── video_processor.py
│   ├── accident_analysis.py
│   └── fusion_engine.py
├── simulation/
│   ├── iot_simulator.py
│   └── seed_data.py
├── tests/
│   ├── conftest.py
│   └── test_foundation.py
├── reports/
├── docs/
├── demo/
├── uploads/
├── .env.example
├── .gitignore
└── README.md
```

## Current Development Status

- **Module 1 (Project Foundation)**: Complete — FastAPI application, environment-based configuration, SQLite/SQLAlchemy schema & initialization, modular routers, health checks, and automated pytest suite.
- **Module 2 (Computer Vision & Accident Candidate Detection)**: Complete — Pretrained YOLO object detection (`ai/detection.py`), OpenCV video metadata/annotation/JSON pipeline (`ai/video_processor.py`), experimental temporal accident-candidate analysis (`ai/accident_analysis.py`), asynchronous `/api/v1/cctv/*` endpoints, and `demo/run_cctv_demo.py`.
- **Module 3 (Multi-Source Evidence Collection)**: Complete — Unified `Evidence` schema (`CCTV`, `IOT`, `WITNESS`), software IoT simulator (`simulation/iot_simulator.py`), IoT & witness ingestion APIs, CCTV candidate-to-evidence ingestion, duplicate detection, privacy-protected witness contact handling, audit logging, and status review controls.
- **Module 4 (Intelligent Evidence Fusion & Injury Intelligence Engine)**: Complete — Explainable `EvidenceFusionEngine` (`ai/fusion_engine.py`), non-diagnostic `InjuryIntelligenceEngine` (`ai/injury_intelligence.py`), `EmergencyRecommendationEngine` (`ai/emergency_recommendation.py`), Fusion Replay & clinical handover endpoints, and seeded simulation scenarios (`simulation/seed_data.py`).
- **Module 5 (Intelligent Ambulance Allocation & Critical-Care Transport)**: Complete — BLS/ALS/CCT capability registry (`ai/capability_registry.py`), `PatientTransportRequirementEngine` & capability-first `AmbulanceMatchingEngine` (`ai/ambulance_matching.py`), OSRM + fallback routing (`backend/app/services/routing_service.py`), transactional reservation & dispatch state machine (`backend/app/routes/dispatch.py`), and simulation scenarios A–E (`simulation/ambulance_scenarios.py`).
- **Module 6 (Intelligent Hospital Matching & Trauma-Care Coordination)**: Complete — Hospital specialty/facility/readiness registry (`backend/app/routes/hospitals.py`), `HospitalRequirementEngine` (`ai/hospital_requirement.py`), two-stage `HospitalMatchingEngine` (`ai/hospital_matching.py`), pre-alert & acceptance/rejection/destination-change workflow (`backend/app/routes/hospital_matching.py`), and simulation scenarios A–H (`simulation/hospital_scenarios.py`).
- **Module 7 (Command-Centre Frontend UI)**: Complete — Next.js 14 / TypeScript / Tailwind / Framer Motion / Recharts web command centre under `frontend/` covering Overview, Live Incidents, Evidence Intelligence, Injury Intelligence, Ambulance Allocation, Hospital Matching, Emergency Handover, Simulation Centre, Audit Trail, and Settings.
