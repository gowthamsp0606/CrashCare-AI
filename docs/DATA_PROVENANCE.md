# CrashCare AI — Data Provenance & Source Registry

Every datum displayed in CrashCare AI preserves its origin, license/terms, update cadence, and distinction between **real public data**, **historical government statistics**, and **simulation fixtures**.

## 1. External & Local Data Sources

| Source | Provider / Endpoint | License / Terms | Purpose in CrashCare AI | Status / Freshness | Real vs Simulation |
|---|---|---|---|---|---|
| **India Road Accidents 2022 Baseline** | Ministry of Road Transport & Highways (`MoRTH 2022`, [`data/morth_road_accidents_india.csv`](../data/morth_road_accidents_india.csv)) via [data.gov.in](https://data.gov.in/) | Government Open Data India (GODL) | National (`461,312` crashes / `168,491` deaths) & Tamil Nadu (`64,105` crashes / `17,884` deaths) historical severity context | `HISTORICAL_READY` (`2022` baseline) | **Real historical stats** (never shown as live alerts) |
| **OpenStreetMap Hospitals & Roads** | [Overpass API](https://overpass-api.de/api/interpreter) (`overpass-api.de`, mirror configurable) | Open Database License (**ODbL**), © OpenStreetMap contributors | Discovers real mapped hospitals, police/fuel POIs, speed limits, lanes, surface, and junctions in bounding boxes `<= 0.25°` | `LIVE / CACHED / FALLBACK` (`3600s` hospital / `86400s` road cache) | **Real map tags** (clinical readiness never inferred) |
| **Road Network Routing & Geometry** | [Project OSRM](https://router.project-osrm.org/) (configurable `OSRM_BASE_URL`) | Open-source OSRM + OSM data (ODbL) | Driving distance, estimated travel duration, and `GeoJSON` route lines (labelled *"OSRM road-network estimate — live traffic not included"*) | `HEALTHY / CACHED / FALLBACK` (`300s` cache) | **Real road-network estimate** (no live traffic) |
| **Reverse Geocoding** | [Nominatim](https://nominatim.openstreetmap.org/reverse) | © OpenStreetMap contributors (ODbL); strict 1 req/s policy | Converts incident `(lat, lon)` to human-readable street/district context with custom `User-Agent`; zero PII sent | `HEALTHY / CACHED / FALLBACK` (`86400s` cache) | **Real geocoding** |
| **Weather & Visibility Context** | [Open-Meteo API](https://api.open-meteo.com/v1/forecast) | CC BY 4.0 (non-commercial free tier) | Rain, precipitation, wind speed, visibility, and road weather risk factor at incident coordinates | `LIVE / CACHED / FALLBACK` (`600s` cache) | **Real weather observation** |
| **Traffic Flow (Optional Keyed)** | TomTom Traffic / HERE Flow APIs | Developer free tier (`TOMTOM_API_KEY` / `HERE_API_KEY`) | Real-time congestion ratio near incident when configured | `NOT_CONFIGURED` by default (`180s` TTL when keyed) | **Optional external live feed** |
| **ABDM Health Facility Registry (Optional)** | NHA ABDM Sandbox (`ABDM_CLIENT_ID` / `ABDM_CLIENT_SECRET`) | Authorized sandbox credentials required | Facility identity/metadata enrichment only; **never** supplies live bed/specialist availability | `NOT_CONFIGURED` by default | **Optional institutional identity** |
| **Pretrained Vehicle/Person Detector** | Ultralytics `yolov8n.pt` (COCO classes 0,1,2,3,5,7) | AGPL-3.0 (Ultralytics) | Extracts tracked bounding boxes across sampled CCTV video frames | Pretrained weights (CPU) | **Real open-source model inference** |
| **Hero Scenario & Stress Fleet/Hospitals** | [`simulation/`](../simulation/) (`seed_data.py`, `iot_simulator.py`, `ambulance_scenarios.py`, `hospital_scenarios.py`) | Project License | Deterministic NH-44 crash, `TN-30-SIM-BLS`/`ALS`/`CCT`, Salem trauma & clinic scenarios | `SIMULATION` (`is_simulation=true`) | **Simulated test fixtures** (explicitly badged) |

## 2. Hard Provenance Guarantees

1. **Mapped ≠ Verified**: An OpenStreetMap hospital tag confirms only location and basic metadata; specialty capability and ICU/CT availability remain `UNKNOWN` unless supplied by an explicit verified registry record within TTL (`1800s` demo window).
2. **Global Mode Transparency**: The UI top bar exposes `SIMULATION | HYBRID | LIVE-CONTEXT`. In `LIVE-CONTEXT`, seeded simulation incidents and fleets are filtered out so only genuine ingested telemetry + live context adapters appear.
3. **Runtime Status Inspection**: `GET /api/data-sources/status` reports live circuit breaker state, last latency (ms), cache age, and any upstream errors for every registered adapter.
