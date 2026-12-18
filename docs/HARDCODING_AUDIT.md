# CrashCare AI — Hardcoding & Epistemic Hygiene Audit

This audit records every hardcoded constant or fallback left in the codebase, why it exists, and how [`scripts/check_hardcoding.py`](../scripts/check_hardcoding.py) prevents regressions in CI.

## 1. Audited & Approved Fallbacks (Non-Clinical)

| Location | Literal Value | Purpose | Why Safe |
|---|---|---|---|
| `backend/app/config.py` | Salem `11.6643, 78.1460`, Coimbatore, Chennai presets | Default configurable demo corridor centroids | Overridable via env vars and `/api/v1/geography/regions`; real incidents store their own validated coordinates. |
| `TacticalCoordinateMap.tsx` (`L217`), `OverviewView.tsx`, `HospitalMatchingView.tsx` | `11.6643 / 78.1460` fallback | Initial map viewport centroid when neither an active incident nor a region filter is loaded | Never overrides an incident's real coordinates (`selectedIncident?.latitude ?? regionMatch?.latitude ?? 11.6643`). |
| `AmbulanceAllocationView.tsx`, `LiveIncidentsView.tsx`, `SettingsView.tsx`, `SimulationCentreView.tsx` | `11.6643 / 78.1460` form defaults | Controlled input placeholders & deterministic simulation requests | Tagged `is_simulation=true` in simulation actions and editable in UI forms. |
| `data/morth_road_accidents_india.csv` | MoRTH 2022 figures (`461,312` crashes / `168,491` fatalities India; `64,105` crashes Tamil Nadu) | Official baseline road safety dataset | Cited with year and MoRTH provenance; never disguised as real-time alerts. |

## 2. Hard Prohibitions Verified Clean

- **Zero KPI fabrication**: Dashboard metrics derive from live `/api/v1/incidents`, `/api/v1/events`, `/api/v1/analytics`, `/api/v1/ambulances`, `/api/v1/hospitals`, and `/api/data-sources/status` responses; failed requests show explicit error states rather than mock numbers.
- **Zero direct browser calls to external providers**: Open-Meteo, OSRM, Overpass, and Nominatim are called exclusively through backend adapters (`backend/app/data_sources/`) with timeouts, rate limits, circuit breakers, and SQLite caching.
- **Zero clinical capability guessing**: No frontend or backend module infers trauma, CT, or ICU status from OpenStreetMap tags or facility names.
- **Zero leaked credentials**: Automated secret scanning checks backend, AI modules, frontend, scripts, and docs (`AIza...`, `sk-...`, `ghp_...`, private keys).

## 3. Automated CI Check Command

```bash
python scripts/check_hardcoding.py
```
