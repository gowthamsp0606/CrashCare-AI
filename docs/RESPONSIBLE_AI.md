# Responsible AI & Clinical Safety Charter

**CrashCare AI** is designed as an **epistemic-aware emergency coordination support tool**. Safety guardrails are enforced directly in backend rules and database schemas rather than only as UI warnings.

## 1. Non-Negotiable Safety Boundaries

| Boundary | Enforcement Mechanism | Code Reference |
|---|---|---|
| **Never Diagnose Clinically** | Injury Intelligence emits `InjuryConcernCategory` values prefixed with `POSSIBLE_*` plus `MEDICAL_SAFETY_DISCLAIMER` ("PRELIMINARY WORKFLOW SUPPORT ONLY — NOT A MEDICAL DIAGNOSIS"). Unmeasured vitals, consciousness, breathing, and entrapment default to `UNKNOWN` rather than being invented. | `ai/injury_intelligence.py` |
| **Never Auto-Dispatch or Auto-Confirm Crashes** | CCTV object/motion candidates (`POTENTIAL_ACCIDENT`), IoT crash vectors, and anonymous witness reports remain separate until correlated and approved by an authorized reviewer. Dispatch (`DISPATCH_PENDING_APPROVAL`) and hospital selection (`DESTINATION_PENDING_APPROVAL`) require explicit human confirmation logged to `AuditLog`. | `ai/accident_analysis.py`, `backend/app/routes/dispatch.py`, `backend/app/routes/hospital_matching.py` |
| **Never Infer Hospital Readiness from Names** | OpenStreetMap facilities (`Overpass`) enrich name, coordinates, and emergency tags only. Clinical capabilities (CT, neurosurgery, Neuro ICU) require explicit verified registry entries within a configurable **1800s (30-minute)** freshness window; stale or unverified hospitals cannot win a trauma allocation and trigger `NO_SUITABLE_HOSPITAL` escalation instead. | `ai/hospital_matching.py`, `backend/app/data_sources/overpass_context.py` |
| **Capability-First Override** | Patient capability/equipment/crew minimums (`BLS`, `ALS`, `CCT`) act as hard eligibility gates **before** travel-time optimization (`TN-30-SIM-BLS` is excluded even when closer than `TN-30-SIM-ALS` / `TN-30-SIM-CCT`). | `ai/ambulance_matching.py`, `ai/capability_registry.py` |
| **Visible Epistemic Provenance** | Every evidence attribute carries one of five states: `VERIFIED`, `UNVERIFIED`, `INFERRED`, `UNKNOWN`, `CONFLICTING`. External enrichment sources expose `LIVE`, `CACHED`, `FALLBACK`, `HISTORICAL_READY`, or `NOT_CONFIGURED`. Simulated entities always carry `is_simulation=true` / `SIMULATION`. | `ai/fusion_engine.py`, `backend/app/data_sources/base.py` |

## 2. Privacy & Security Guardrails

- **Zero Witness PII Exposure**: Witness contact info is redacted from unauthenticated public feeds and never transmitted externally.
- **Public Geocoder Privacy**: Nominatim receives sanitized WGS84 coordinates only — zero patient names, contact details, or clinical notes are ever sent (`nominatim_adapter.py`).
- **Authenticated Ingest & Admin Actions**: Privileged routes validate `X-Admin-Token`; external IoT webhooks support per-source API keys (`X-Ingest-Key`), optional `X-CrashCare-Signature` HMAC-SHA256 verification, and `Idempotency-Key` replay protection (`backend/app/routes/ingest.py`).
- **No Unconsented Medical Advice**: Mobile witness submission (`/witness`) accepts injury cue observations without providing automated first-aid or triage prescriptions to bystanders.

## 3. Clinical Validation Notice

CrashCare AI is a **hackathon Proof of Concept** tested on deterministic synthetic scenarios (`SIMULATION`), historical Ministry of Road Transport & Highways statistics (`MoRTH 2022`), and public geospatial APIs (`Overpass`, `OSRM`, `Nominatim`, `Open-Meteo`). Before live municipal deployment, every weighting coefficient, readiness integration, and clinical handover template must undergo formal IRB/clinical governance review, local emergency medical services (EMS) protocol validation, and authorized CAD/HL7 FHIR integration.
