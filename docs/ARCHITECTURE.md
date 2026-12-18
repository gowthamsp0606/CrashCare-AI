# CrashCare AI — System Architecture

## 1. End-to-End Platform Architecture

```mermaid
flowchart TB
    subgraph Ingest["1. Multi-Source Evidence Ingest"]
        CCTV["CCTV Video Upload\n(YOLOv8n + ByteTrack + Temporal Heuristics)"]
        IOT["IoT Crash Sensors & Webhook\n(/api/v1/events/iot, /api/v1/ingest/webhook/iot\nAPI Key + HMAC-SHA256 + Idempotency)"]
        WIT["Witness Mobile / Browser Form\n(/witness + GPS + Photo)"]
    end

    subgraph Intel["2. Evidence Fusion & Injury Intelligence"]
        NORM["Evidence Normalization\n(VERIFIED / UNVERIFIED / INFERRED / UNKNOWN / CONFLICTING)"]
        FUSE["Canonical Pair Correlation\n(FusionConfig: Geo 30%, Time 25%, Cat 20%, Qual 15%, Corrob 10%)"]
        INJ["Injury Intelligence Engine\n(Non-diagnostic concerns + explicit UNKNOWN vitals)"]
    end

    subgraph Dispatch["3. Capability-First Coordination"]
        AMB["Ambulance Matching\n(BLS / ALS / CCT eligibility gates BEFORE OSRM ETA)"]
        HOSP["Hospital Matching\n(Verified readiness + TTL freshness BEFORE OSRM ETA)"]
        SBAR["SBAR Emergency Handover + AuditLog"]
    end

    subgraph LiveContext["4. Live Context Adapter Layer (Add-On A)"]
        REG["DataSourceRegistry\n(Timeout, Circuit Breaker, SQLite Cache)"]
        METEO["Open-Meteo Weather\n(10m cache)"]
        OSRM["OSRM Road Routing\n(GeoJSON + ETA)"]
        NOM["Nominatim Geocoder\n(1 req/s, zero PII)"]
        OVP["OSM Overpass\n(Hospitals & Roads)"]
        MORTH["MoRTH 2022 CSV\n+ Optional Keyed APIs\n(TomTom/HERE, data.gov.in, ABDM HFR)"]
    end

    UI["Next.js 14 Command Centre\n(SIMULATION | HYBRID | LIVE-CONTEXT)"]

    CCTV & IOT & WIT --> NORM --> FUSE --> INJ
    INJ --> AMB & HOSP
    AMB & HOSP --> SBAR
    LiveContext --> REG
    REG --> HOSP & AMB & UI
    SBAR --> UI
```

## 2. Core Data & Approval Pipeline

```mermaid
flowchart LR
    A["Raw Evidence\n(CCTV / IoT / Witness)"] --> B["NormalizedEvidence\n(Raw payload preserved)"]
    B --> C["Canonical Proposals\n(min_id < max_id)"]
    C -->|"Human Reviewer Approves"| D["Incident + Injury Concerns\n(UNKNOWN vitals preserved)"]
    D --> E["Stage-A Hard Gates\n(Mandatory Gear, Crew & Fresh Readiness)"]
    E --> F["Stage-B OSRM Weighted Ranking\n(Recommended + Excluded Reasons)"]
    F -->|"Human Dispatcher Approves"| G["Ambulance Reservation + Hospital Pre-Alert"]
    G --> H["Structured SBAR Handover Packet\n+ Immutable AuditLog"]
```

## 3. Configurable Weights & Where They Live

| Component | File | Configurable Parameters |
|---|---|---|
| Global Runtime & Providers | [`backend/app/config.py`](../backend/app/config.py) & [`.env.example`](../.env.example) | `SIMULATION_MODE`, `AUTO_SEED_DEMO`, `DATA_MODE`, `DEFAULT_DEMO_CITY`, `OSRM_BASE_URL`, `OVERPASS_URL`, `NOMINATIM_BASE_URL`, `OPEN_METEO_BASE_URL` |
| Multi-Source Correlation | [`ai/fusion_engine.py`](../ai/fusion_engine.py) (`FusionConfig`) | `weight_geo=0.30`, `weight_time=0.25`, `weight_category=0.20`, `weight_quality=0.15`, `weight_corroboration=0.10`; `strong_threshold=0.80`, `manual_review_threshold=0.60`, `max_distance_meters=350` |
| Ambulance Capability & Ranking | [`ai/ambulance_matching.py`](../ai/ambulance_matching.py) (`DispatchRankingConfig`) | Stage-A hard gear/crew/availability gates via `ai/capability_registry.py`; Stage-B weights: `capability=0.30`, `equipment=0.20`, `crew=0.20`, `travel_time=0.20`, `freshness=0.10`, `stale_location_seconds=300` |
| Hospital Capability & Ranking | [`ai/hospital_matching.py`](../ai/hospital_matching.py) (`HospitalRankingConfig`) | Stage-A verified specialty/facility/TTL gate; Stage-B weights: `capability=0.30`, `facility=0.20`, `acceptance=0.15`, `travel_time=0.20`, `freshness=0.10`, `readiness=0.05` |

## 4. Resilience & Degradation Model (Add-On A)

Every live external dependency in [`backend/app/data_sources/`](../backend/app/data_sources/) returns a normalized envelope containing `source`, `fetched_at`, `ttl_seconds`, and explicit `status` (`LIVE`, `CACHED`, `FALLBACK`, `HISTORICAL_READY`, or `NOT_CONFIGURED`):

- **Timeouts & Circuit Breakers**: Calls fail cleanly without blocking incident triage.
- **SQLite Response Cache**: Stale or previously cached responses return `CACHED`; complete network outage returns explicit `FALLBACK` without guessing live conditions.
- **Offline Hero Safety**: Resetting and running the Salem NH-44 Hero Scenario operates end-to-end with external APIs unavailable.
