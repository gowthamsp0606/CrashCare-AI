# CrashCare AI — 2-Minute Demo Video Script (One-Take Screen Recording)

> **Target Runtime**: **2 minutes 00 seconds maximum** (hackathon requirement: `03 Demo video: 2 minutes maximum`).  
> **Prep**: Start backend on `127.0.0.1:8009` and frontend on `127.0.0.1:3000`. Open Command Centre in Presentation/Widescreen view, verify Data Mode = `HYBRID`, and keep a second browser tab ready on `http://127.0.0.1:3000/witness` if time allows.

---

## Timeline & Narration

| Time | Screen / Action | Exact Clicks | Spoken Script (Concise) |
|---|---|---|---|
| **0:00 – 0:15** | **Command Centre** (Salem NH-44 map + Live Context bar) | Hover map legend + Live Context chips (`Open-Meteo`, `OSRM`, `MoRTH 2022`) | *"India lost 168,491 lives on roads in 2022 — and during the Golden Hour, two broken defaults cost lives: fragmented multi-source alerts and 'nearest-first' dispatch that sends the wrong ambulance to a hospital without CT or Neuro ICU. This is CrashCare AI."* |
| **0:15 – 0:30** | **Simulation Lab → Reset & Run Hero Scenario** | Click **Simulation Lab** → **Reset & Run Hero Scenario** (returns to **Incident #1**) | *"I'll trigger our repeatable Salem NH-44 Hero Scenario right now — fusing simulated crash telemetry, CCTV context, and a witness report alongside live OpenStreetMap, OSRM, and Open-Meteo data."* |
| **0:30 – 0:50** | **Evidence Intelligence & Injury Intelligence** | Open **Evidence Intelligence** → highlight `Sensor-Reported` (`6.92g` impact) vs `Witness-Reported` (unconscious rider) + conflict/merge proposal → switch to **Injury Intelligence** | *"Notice CrashCare AI never blurs fact with AI guesses. Witness, sensor, and AI-inferred signals stay tagged separately. Injury Intelligence flags `POSSIBLE_HEAD_INJURY` with explicit clinical cues — while keeping unmeasured vitals strictly marked **`UNKNOWN`**. CrashCare AI never diagnoses."* |
| **0:50 – 1:15** | **Ambulance Coordination** | Click **Emergency Resources → Ambulances** | *"Now watch our core novelty: capability-first matching. Basic unit `TN-30-SIM-BLS` is physically closest, under a kilometer away — and CrashCare AI **excludes** it because it lacks emergency airway equipment, a patient monitor, and ALS paramedics. Instead, it routes capable ALS unit `TN-30-SIM-ALS` on real OSRM roads."* |
| **1:15 – 1:38** | **Hospital Coordination & Safe-Failure Check** | Click **Hospital Coordination** → inspect map & OSRM polyline to **Salem Verified Neuro Trauma Centre** | *"Same discipline for hospitals: we discover real mapped clinics from OpenStreetMap, but we **never** guess readiness from a hospital name. Only a facility with fresh verified CT, Neurosurgery, and Neuro ICU readiness within 30 minutes qualifies — and if readiness expires, CrashCare AI escalates `NO_SUITABLE_HOSPITAL` instead of guessing."* |
| **1:38 – 2:00** | **Emergency Handover & Audit Trail** | Click **Emergency Handover** → scroll SBAR summary → point at **Audit Trail** / `HYBRID` chip | *"Every human approval lands in a structured SBAR handover packet and immutable audit log — explicitly marking simulation records and `UNKNOWN` vitals so trauma teams get zero false certainty. Tested end-to-end across 88 automated checks on a \$0 open-data stack. Thank you."* |
