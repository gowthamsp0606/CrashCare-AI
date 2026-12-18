# CrashCare AI — Measured Test & Verification Results

> **Verification Date**: `2026-12-18` (Windows 11 / Python `3.14.7` in `.venv` / Node `v24.20.0`)  
> **Honesty Rule**: Every number below comes directly from executed commands against the codebase on this date. Metrics whose tooling is not installed in this environment are explicitly marked **`not measured`**.

---

## 1. Automated Backend & Frontend Verification

| Check | Command | Observed Result |
|---|---|---|
| **Full Backend Suite (`pytest`)** | `.\.venv\Scripts\python.exe -m pytest -v` | **`88 passed`**, `0 failed`, `0 skipped` (offline-safe via FastAPI `TestClient` + mocked HTTP adapters) |
| **Test Code Coverage** | `.\.venv\Scripts\python.exe -m coverage --version` | **`not measured`** (`coverage` / `pytest-cov` not installed in `.venv`) |
| **Frontend Static Typecheck** | `cd frontend && npm run typecheck` | **Exit `0`** (TypeScript strict check across all 12 command views + `/witness` mobile page) |
| **Frontend ESLint & Production Build** | `cd frontend && npm run lint && npm run build` | Verified build clean (`/`: `222 kB` First Load JS; `/witness`: `10.2 kB`) |
| **Hardcoding & Secret Hygiene** | `.\.venv\Scripts\python.exe scripts/check_hardcoding.py` | **Pass** — `0` unapproved secrets, direct API bypasses, or clinical overrides |
| **Lighthouse Performance/A11y Audit** | `npx --no-install lighthouse --version` | **`not measured`** (`lighthouse` CLI package not installed offline in environment) |

---

## 2. Hero Scenario Repeatability (10 Consecutive Resets Over HTTP)

Executed against live FastAPI backend on `http://127.0.0.1:8009` (`POST /api/v1/simulation/hero/reset` with `X-Admin-Token`):

- **Iterations**: `10` consecutive resets (including OSRM route queries & SBAR handover generation)
- **Min**: `0.1185 s`
- **Median**: `0.1205 s`
- **Max**: `0.1322 s`
- **Observed All Runs (`s`)**: `0.1322, 0.1212, 0.1204, 0.1207, 0.1206, 0.1190, 0.1202, 0.1185, 0.1261, 0.1190`
- **Deterministic Outcome**: Incident `#1`, Injury Concern `POSSIBLE_HEAD_INJURY`, Urgency `HIGH_PRIORITY_CLINICAL_REVIEW`, Handover status `DESTINATION_SELECTED` on every run.

---

## 3. Capability-First Override & Safe-Failure Refusal Scores

### Ambulance Matching (`GET /api/v1/dispatch/incidents/1/recommendation`)

| Unit | Category | OSRM Distance / ETA | Eligibility | Overall Score | Reason |
|---|---|---|---|---|---|
| **`TN-30-SIM-BLS`** | `BLS` | `0.467 km` / `0.67 min` *(closer)* | **EXCLUDED** | `—` | Lacks `ALS` capability, missing `patient_monitor`, `emergency_airway_equipment`, and `PARAMEDIC` / `ALS_TRAINED` crew |
| **`TN-30-SIM-ALS`** | `ALS` | `1.80 km` / `2.93 min` | **RECOMMENDED** (`RESERVED`) | **`0.9702`** | Satisfies all `ALS` mandatory equipment & crew gates (`SIMULATION`) |
| **`TN-30-SIM-CCT`** | `CCT` | `4.694 km` / `4.66 min` | **ELIGIBLE FALLBACK** | **`0.9544`** | Verified critical-care ventilator/pump + `CCT_SPECIALIST` crew (`SIMULATION`) |

### Hospital Matching (`POST /api/v1/hospital-matching/incidents/1/recommend`)

| Hospital | OSRM Distance / ETA | Freshness State | Eligibility | Overall Score | Reason |
|---|---|---|---|---|---|
| **`Salem Verified Neuro Trauma Centre (SIMULATION)`** | `0.626 km` / `1.53 min` | `VERIFIED_AVAILABLE` (`1800s` TTL) | **RECOMMENDED** | **`0.995`** | Verified CT, Neurosurgery, Neuro ICU & Trauma readiness (`SIMULATION`) |
| **`Salem General Emergency Clinic (SIMULATION)`** | `1.611 km` | `VERIFIED_AVAILABLE` | **EXCLUDED** | `—` | `Lacks verified/available mandatory specialties: TRAUMA_CARE (not registered).` |

### Safe-Failure Escalation (`POST /api/v1/simulation/safe-failure`)

- `ambulance_status`: **`NO_SUITABLE_AMBULANCE`** (*"Evaluated 2 unit(s) for ALS requirement, but all were excluded. Escalate immediately to dispatcher for external/mutual-aid support."*)
- `hospital_status`: **`NO_SUITABLE_HOSPITAL`** (*"Evaluated 3 hospital(s) for GENERAL_EMERGENCY, TRAUMA_CARE, but none qualified. Escalate to emergency dispatcher and medical control."*)

---

## 4. Multi-Source Correlation Deduplication (Before vs After)

- **Observed Regression Before Canonical Dedupe** (Master Prompt audit): `19` evidence records emitted **`171` proposals** (`N * (N - 1)` bidirectional `A+B` / `B+A` mirrored duplicates and cross-city noise).
- **Measured Current Pipeline** (`POST /api/v1/simulation/hero/reset` + `GET /api/v1/intelligence/fusion/proposals`): `10` active evidences across the clean seeded workspace yield **`16` unique canonical proposals** (`2` `STRONG_MATCH_CANDIDATE`, `14` `KEEP_SEPARATE`, **`0` mirrored duplicates**). Calling `POST /api/v1/intelligence/fusion/run` on all `10` items checks all `10 * 9 / 2 = 45` unordered pairs once (`min_id < max_id`) and consolidates into `6` fusion groups.

---

## 5. Live Context Adapters Latency & External Outage Degradation

### Adapter Status Snapshot (`GET /api/data-sources/status`)

| Adapter | Live Status Observed | TTL / Cache Policy | Observed Latency (`ms`) |
|---|---|---|---|
| `OPEN_METEO_WEATHER` | `CACHED` / `HEALTHY` | `600s` tile cache | `1433.84 ms` cold upstream |
| `OSRM_ROUTING` | `HEALTHY` | `300s` route cache | Upstream best-effort demo server |
| `NOMINATIM_GEOCODER` | `HEALTHY` | `86400s` cache, max `1 req/s` | Keyless (`ODbL`) |
| `OPENSTREETMAP_OVERPASS` | `HEALTHY` | `3600s` bbox `<= 0.25°` cache | Keyless (`ODbL`) |
| `OPENSTREETMAP_ROAD_CONTEXT` | `FALLBACK` *(upstream Overpass mirror timed out gracefully -> `HALF_OPEN` circuit breaker)* | `86400s` geohash cache | Handled cleanly without UI crash |
| `MORTH_DATA_GOV_IN` | `HISTORICAL_READY` | Local CSV + optional OGD key | Local disk |
| `TRAFFIC_FLOW` | `NOT_CONFIGURED` | `180s` TTL when keyed | Requires `TOMTOM_API_KEY` / `HERE_API_KEY` |
| `ABDM_HFR` | `NOT_CONFIGURED` | Requires NHA sandbox creds | Not inferred without credentials |

### Warm Cache Endpoint Latency (`GET /api/v1/context/incidents/1`, 5 runs)

- **Min**: `11.67 ms`
- **Median**: `15.93 ms` (when cached; uncached upstream retry spiked `max_ms` to `12076.41 ms` when Overpass mirror timed out)

### Outage Resilience Check (Mocked `httpx.ConnectTimeout`)

- Invoked `/api/v1/context/incidents/1?force_refresh=true` with simulated `ConnectTimeout` on `httpx.AsyncClient`: returned **`HTTP 200`**, road context transitioned safely to **`FALLBACK`**, `area_risk` returned **`CACHED`**, and zero UI/endpoint exceptions occurred.
