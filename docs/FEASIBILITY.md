# CrashCare AI — Real-World Feasibility, Deployment & Cost Architecture

> **Honest Engineering Disclosure**: CrashCare AI separates live open-data context from simulated operational fleets and never blurs the line between real external APIs and seeded hackathon scenarios.

---

## 1. Data & Capability Matrix: Real Today vs. Production Target

| Domain | Today (PoC / Live Context Layer) | Production Deployment Path | Safeguard Preserved |
|---|---|---|---|
| **Weather & Visibility** | **LIVE Keyless** (`Open-Meteo` Forecast API, 10 min TTL) | Commercial Open-Meteo plan / IMD automated warnings feed | Situational risk only; never alters clinical triage |
| **Road Geometry, POIs & Facilities** | **LIVE Keyless** (`OpenStreetMap Overpass API`, 24h corridor tile cache) | Self-hosted Overpass / PostGIS extract updated nightly via geofabrik | OSM tags locate facilities/roads; NEVER infer CT/ICU readiness |
| **Reverse Geocoding** | **LIVE Keyless** (`OSM Nominatim`, strict 1 req/s + SQLite cache) | Dedicated Photon / Pelias geocoder or self-hosted Nominatim | Zero patient-identifying info sent in coordinates queries |
| **Road Routing & ETAs** | **LIVE Keyless** (`OSRM`, configurable `OSRM_BASE_URL`) | Self-hosted regional OSRM (`router` Docker container on 4 GB RAM VPS) | Labeled `"no live traffic"` unless Traffic Flow is configured |
| **Traffic Flow & Congestion** | **Keyed Optional** (`TomTom Flow v4` or `HERE Flow v7`, 3 min TTL; `NOT_CONFIGURED` cleanly offline) | Freemium or municipality traffic feed feeding ETA multiplier | Degrades to plain OSRM if quota or key absent |
| **Historical Area Baseline** | **Verified Benchmark** (`MoRTH 2022` official stats + OSM road geometry) + optional `data.gov.in` OGD key | Periodic district-level iRAD / eDAR historical black-spot imports | Explicitly labeled `"HISTORICAL / ESTIMATED — NOT LIVE"` |
| **Hospital Clinical Directory & Readiness** | `SIMULATION` verified hospitals + `ABDM HFR` optional adapter (`NOT_CONFIGURED` without sandbox creds) | ABDM HFR API (identity) + lightweight 1-click **Hospital Readiness Portal** (real ED/CT/ICU TTL) | 1800s (30 min) TTL expiration -> blocks unsafe routing on stale feeds |
| **Vehicle Telemetry (IoT)** | Seeded 7-scenario simulator + hardened webhook (`POST /api/v1/ingest/webhook/iot` w/ `X-Ingest-Key`, `HMAC-SHA256`, `Idempotency-Key`) | AIS-140 / OEM eCall MQTT broker bridged via `webhook/iot` | Deduplicated, tagged `SENSOR_REPORTED`, human-reviewed |
| **Ambulance CAD Dispatch** | `SIMULATION` BLS/ALS/CCT registry (`TN-30-SIM-*`) | 108 / 112 State EMS CAD REST/WebSocket sync | Capability-first filter + mandatory dispatcher approval |
| **CCTV Video Analytics** | Pretrained CPU YOLOv8n (`ai/detection.py`) + experimental motion heuristics | RTSP municipal traffic NVR worker queue (Celery/Redis) | Remains `AI-INFERRED / UNVERIFIED` until human/sensor corroboration |
| **Witness Intake** | Mobile-ready `/witness` PWA page (opt-in browser GPS + camera photo) | Authenticated citizen emergency portal / 112 call-taker form | PII redacted from public endpoints; explicit GPS consent required |

---

## 2. Resilience Architecture (Adapters, Cache, Fallbacks & Human Gate)

```mermaid
flowchart TB
    subgraph Adapters["backend/app/data_sources/ Adapters"]
        W["Open-Meteo\n(4s timeout, 10m TTL)"]
        O["OSM Overpass Roads & POIs\n(24h tile cache)"]
        N["Nominatim Reverse Geo\n(1 req/s mutex, 24h cache)"]
        R["OSRM Routing\n(Configurable Base URL)"]
        T["TomTom / HERE Traffic\n(Keyed, 3m TTL, NOT_CONFIGURED ok)"]
        M["MoRTH 2022 Black-Spot\n(Static Estimate + OGD key)"]
    end

    Adapters --> CB{"Circuit Breaker\n(3 failures -> OPEN 90s)\n& Exp Backoff Retries"}
    CB -->|"200 OK"| LIVE["NormalizedResult: LIVE"]
    CB -->|"Fresh Cache Hit"| CACHED["NormalizedResult: CACHED"]
    CB -->|"Upstream Fail + Expired Cache"| STALE["NormalizedResult: STALE (Greyed UI)"]
    CB -->|"Upstream Fail + Empty Cache"| FALL["NormalizedResult: FALLBACK"]

    LIVE --> MEM[("In-Memory + SQLite\nExternalContextCache")]
    MEM --> CTX["Command Centre Live Context Rail\n(Context Risk + Weather + Route ETA)"]
    CTX -->|"Situational Only\n(Zero Clinical/Matching Override)"| GATE["Authorized Human Gate\n(X-Admin-Token -> AuditLog)"]
```

---

## 3. Infrastructure & Cost Model

| Deployment Stage | Compute & Storage | External APIs | Estimated Monthly Cost |
|---|---|---|---|
| **Hackathon / District Pilot** | FastAPI + SQLite + Next.js static/SSR on Hugging Face Free Docker (16 GB RAM) + GitHub Pages | Open-Meteo CC BY 4.0, OSM Overpass, OSRM demo, Nominatim 1 req/s, TomTom Free Eval (2,500 req/day) | **$0 / month** |
| **City-Scale Production (~500 crashes/day)** | 2× App containers (4 vCPU, 8 GB RAM) + Managed Postgres/PostGIS + Redis + **Self-hosted India OSRM** (~4 GB RAM) | Self-hosted OSRM ($0 API fees), Open-Meteo Commercial / IMD, TomTom/HERE paid tier only if live traffic SLA required | **~$45–$120 / month** |

---

## 4. Privacy, Consent & Data Retention

1. **Witness Privacy**: `POST /api/v1/events/witness` and `/witness` collect contact info strictly optionally and NEVER return `contact_info` or raw payloads on public endpoints (`EvidencePublicRead`). Mobile `/witness` enforces an explicit opt-in checkbox before calling `navigator.geolocation`.
2. **External Provider Privacy**: Outbound requests to Nominatim, Open-Meteo, Overpass, and OSRM transmit only rounded scene coordinates — NEVER victim names, phone numbers, descriptions, or clinical symptoms.
3. **Retention Policy (Recommended for Production)**:
   - Unlinked noisy CCTV clips purged after 7 days; promoted incident clips archived encrypted for 90 days.
   - `ExternalContextCache` rows overwrite in-place on refresh (no unbounded table growth).
   - `AuditLog`, `FusionDecision`, `DispatchAuditHistory`, and `HospitalAuditHistory` remain append-only for clinical/legal traceability.

---

## 5. Scalability & Queuing Notes

- **Adapter Caching**: In-memory lock cache protects SQLite/Postgres from burst reloads; quantized coordinate tiles (`~1.1 km` weather/corridor cells) achieve >95% cache hit rates across recurring requests.
- **Ingest Hardening**: `POST /api/v1/ingest/webhook/iot` supports horizontal webhook scaling via persisted `IngestIdempotencyRecord` keys, sliding-window rate limits, optional `X-Ingest-Key`, and `X-CrashCare-Signature` HMAC-SHA256 verification. High-volume telematics (AIS-140 / MQTT) can sit behind an async broker (EMQX/Mosquitto -> worker -> `/ingest/webhook/iot`).
- **Tab Visibility Throttling**: Frontend Live Context polling pauses automatically whenever `document.hidden === true`.
