"""Repeatable CrashCare AI End-to-End Hackathon Demonstration (HTTP API Client).

Scenario: Possible Head Injury After Road Accident (SIMULATION)
Executes all 14 stages strictly against live FastAPI HTTP endpoints without
inventing routes, fabricating clinical findings, or resetting the database.

Usage:
    python demo/run_hackathon_e2e_demo.py --base-url http://127.0.0.1:8009 --admin-token <token>
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import cv2
import httpx
import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SAMPLE_VIDEO_PATH = PROJECT_ROOT / "demo" / "sample_head_injury_cctv.mp4"
DEFAULT_LOG_PATH = PROJECT_ROOT / "reports" / "hackathon_e2e_demo_log.json"

BASE_LAT = 12.97165
BASE_LON = 77.59465


def ensure_sample_cctv_clip(video_path: Path) -> Path:
    """Create a synthetic road clip containing COCO bus/person objects if missing."""
    if video_path.exists() and video_path.stat().st_size > 0:
        return video_path

    bus_asset = (
        PROJECT_ROOT / ".venv" / "Lib" / "site-packages" / "ultralytics" / "assets" / "bus.jpg"
    )
    if not bus_asset.exists():
        raise FileNotFoundError(
            f"Sample video missing at {video_path} and ultralytics reference asset not found at {bus_asset}."
        )

    bus_img = cv2.imread(str(bus_asset))
    if bus_img is None:
        raise RuntimeError(f"Failed to read asset image: {bus_asset}")

    video_path.parent.mkdir(parents=True, exist_ok=True)
    h, w = 480, 640
    bg = np.full((h, w, 3), (210, 215, 220), dtype=np.uint8)
    patch = cv2.resize(bus_img, (260, 240))
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(str(video_path), fourcc, 10.0, (w, h))
    for i in range(36):
        frame = bg.copy()
        x = min(40 + i * 20, 320) if i < 15 else 320
        frame[120:360, x : x + 260] = patch
        writer.write(frame)
    writer.release()
    return video_path


class DemoRecorder:
    """HTTP helper that records exact request and response payloads per stage."""

    def __init__(self, base_url: str, admin_token: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.admin_token = admin_token
        self.client = httpx.Client(base_url=self.base_url, timeout=60.0)
        self.steps: List[Dict[str, Any]] = []

    def call(
        self,
        stage: str,
        method: str,
        path: str,
        *,
        json_body: Optional[Any] = None,
        form_data: Optional[Dict[str, Any]] = None,
        files: Optional[Any] = None,
        auth: bool = False,
    ) -> Any:
        headers: Dict[str, str] = {}
        if auth and self.admin_token:
            headers["X-Admin-Token"] = self.admin_token

        resp = self.client.request(
            method=method,
            url=path,
            json=json_body,
            data=form_data,
            files=files,
            headers=headers,
        )
        try:
            body: Any = resp.json()
        except Exception:
            body = resp.text

        logged_request: Dict[str, Any] = {
            "method": method,
            "path": path,
            "auth_header_sent": bool(auth and self.admin_token),
        }
        if json_body is not None:
            logged_request["json"] = json_body
        if form_data is not None:
            logged_request["form_data"] = form_data
        if files is not None:
            logged_request["files"] = "multipart/video upload"

        self.steps.append(
            {
                "stage": stage,
                "timestamp_utc": datetime.now(timezone.utc).isoformat(),
                "request": logged_request,
                "status_code": resp.status_code,
                "response": body,
            }
        )
        if resp.status_code >= 400:
            raise RuntimeError(
                f"[{stage}] {method} {path} failed with HTTP {resp.status_code}: {body}"
            )
        return body

    def close(self) -> None:
        self.client.close()


def ensure_simulation_ambulances(rec: DemoRecorder, admin_auth: bool = True) -> Dict[str, int]:
    """Ensure 3 clearly labelled SIMULATION ambulances exist and have fresh GPS coordinates."""
    existing = rec.call("Setup Ambulances: List Fleet", "GET", "/api/v1/ambulances")
    by_reg = {row["vehicle_registration"]: row for row in existing}

    specs = [
        {
            "vehicle_registration": "SIM-DEMO-BLS-NEAR",
            "category": "BLS",
            "latitude": 12.97220,
            "longitude": 77.59520,
            "availability": "AVAILABLE",
            "operating_region": "SIM-Central-Near",
            "is_simulation": True,
            "equipment_items": [
                {"equipment_code": "oxygen_supply", "display_name": "Medical Oxygen Supply", "is_verified": True},
                {"equipment_code": "suction_equipment", "display_name": "Portable Suction Equipment", "is_verified": True},
                {"equipment_code": "patient_transport_equipment", "display_name": "Standard Stretcher", "is_verified": True},
            ],
            "crew_members": [
                {"staff_name": "Sim EMT 01", "role_code": "EMT", "qualification_label": "Emergency Medical Technician", "is_verified": True},
            ],
        },
        {
            "vehicle_registration": "SIM-DEMO-ALS-MATCH",
            "category": "ALS",
            "latitude": 12.99600,
            "longitude": 77.61800,
            "availability": "AVAILABLE",
            "operating_region": "SIM-North-Corridor",
            "is_simulation": True,
            "equipment_items": [
                {"equipment_code": "oxygen_supply", "display_name": "Medical Oxygen Supply", "is_verified": True},
                {"equipment_code": "patient_monitor", "display_name": "Multiparameter Patient Monitor", "is_verified": True},
                {"equipment_code": "defibrillator", "display_name": "Automated/Manual Defibrillator", "is_verified": True},
                {"equipment_code": "suction_equipment", "display_name": "Portable Suction Equipment", "is_verified": True},
                {"equipment_code": "emergency_airway_equipment", "display_name": "Emergency Airway Management Kit", "is_verified": True},
                {"equipment_code": "patient_transport_equipment", "display_name": "Stretcher & Immobilization", "is_verified": True},
            ],
            "crew_members": [
                {"staff_name": "Sim Paramedic 02", "role_code": "PARAMEDIC", "qualification_label": "ALS Paramedic", "is_verified": True},
                {"staff_name": "Sim ALS Tech 02", "role_code": "ALS_TRAINED", "qualification_label": "ALS Trained Personnel", "is_verified": True},
            ],
        },
        {
            "vehicle_registration": "SIM-DEMO-CCT-ALT",
            "category": "CCT",
            "latitude": 13.01200,
            "longitude": 77.63000,
            "availability": "AVAILABLE",
            "operating_region": "SIM-Outer-Ring",
            "is_simulation": True,
            "equipment_items": [
                {"equipment_code": "oxygen_supply", "display_name": "Medical Oxygen Supply", "is_verified": True},
                {"equipment_code": "patient_monitor", "display_name": "Multiparameter Patient Monitor", "is_verified": True},
                {"equipment_code": "defibrillator", "display_name": "Automated/Manual Defibrillator", "is_verified": True},
                {"equipment_code": "suction_equipment", "display_name": "Portable Suction Equipment", "is_verified": True},
                {"equipment_code": "ventilator", "display_name": "Transport Mechanical Ventilator", "is_verified": True},
                {"equipment_code": "infusion_pump", "display_name": "Infusion / Syringe Pump", "is_verified": True},
                {"equipment_code": "emergency_airway_equipment", "display_name": "Emergency Airway Management Kit", "is_verified": True},
                {"equipment_code": "patient_transport_equipment", "display_name": "Stretcher & Immobilization", "is_verified": True},
            ],
            "crew_members": [
                {"staff_name": "Sim Paramedic 03", "role_code": "PARAMEDIC", "qualification_label": "ALS Paramedic", "is_verified": True},
                {"staff_name": "Sim CCT Doctor 03", "role_code": "CCT_SPECIALIST", "qualification_label": "Critical-Care Medical Specialist", "is_verified": True},
            ],
        },
    ]

    ids: Dict[str, int] = {}
    for spec in specs:
        reg = spec["vehicle_registration"]
        if reg in by_reg:
            amb = by_reg[reg]
            amb_id = int(amb["id"])
            # Refresh location freshness cleanly via public endpoint
            rec.call(
                f"Setup Ambulances: Refresh Location {reg}",
                "POST",
                f"/api/v1/ambulances/{amb_id}/location",
                json_body={
                    "latitude": spec["latitude"],
                    "longitude": spec["longitude"],
                    "source": "SIMULATION_GPS_REFRESH",
                },
                auth=admin_auth,
            )
            if amb["availability"] != "AVAILABLE":
                rec.call(
                    f"Setup Ambulances: Ensure Available {reg}",
                    "PATCH",
                    f"/api/v1/ambulances/{amb_id}",
                    json_body={"availability": "AVAILABLE"},
                    auth=admin_auth,
                )
            ids[reg] = amb_id
        else:
            created = rec.call(
                f"Setup Ambulances: Register {reg}",
                "POST",
                "/api/v1/ambulances",
                json_body=spec,
                auth=admin_auth,
            )
            ids[reg] = int(created["id"])
    return ids


def ensure_simulation_hospitals(rec: DemoRecorder, admin_auth: bool = True) -> Dict[str, int]:
    """Ensure 3 clearly labelled SIMULATION hospitals exist and have fresh readiness."""
    existing = rec.call("Setup Hospitals: List Registry", "GET", "/api/v1/hospitals")
    by_name = {row["name"]: row for row in existing}
    now_iso = datetime.now(timezone.utc).isoformat()

    specs = [
        {
            "name": "SIM-DEMO-HOSP-GEN General Emergency (Near)",
            "address": "100 Sim Central Ave",
            "latitude": 12.97250,
            "longitude": 77.59550,
            "hospital_type": "GENERAL_EMERGENCY",
            "ed_status": "OPEN",
            "operating_status": "OPERATIONAL",
            "data_source": "SIMULATION",
            "is_simulation": True,
            "specialties": [
                {
                    "specialty_code": "GENERAL_EMERGENCY",
                    "verification_status": "VERIFIED_AVAILABLE",
                    "availability_status": "VERIFIED_AVAILABLE",
                    "specialist_available": "VERIFIED_AVAILABLE",
                    "data_source": "SIMULATION",
                },
                {
                    "specialty_code": "TRAUMA_CARE",
                    "verification_status": "VERIFIED_AVAILABLE",
                    "availability_status": "VERIFIED_AVAILABLE",
                    "specialist_available": "VERIFIED_AVAILABLE",
                    "data_source": "SIMULATION",
                },
            ],
            "facilities": [
                {
                    "facility_code": "xray",
                    "facility_name": "X-Ray",
                    "verification_status": "VERIFIED_AVAILABLE",
                    "availability_status": "VERIFIED_AVAILABLE",
                    "data_source": "SIMULATION",
                }
            ],
            "availability": {
                "ed_readiness": "VERIFIED_AVAILABLE",
                "icu_availability": "VERIFIED_UNAVAILABLE",
                "operating_theatre_readiness": "VERIFIED_UNAVAILABLE",
                "incoming_acceptance_status": "ACCEPTING",
                "last_updated_at": now_iso,
                "source": "SIMULATION",
                "verification_state": "VERIFIED_AVAILABLE",
            },
        },
        {
            "name": "SIM-DEMO-HOSP-NEURO Neuro Trauma Centre",
            "address": "220 Sim North Neuro Corridor",
            "latitude": 12.99500,
            "longitude": 77.61500,
            "hospital_type": "NEURO_TRAUMA",
            "ed_status": "OPEN",
            "operating_status": "OPERATIONAL",
            "data_source": "SIMULATION",
            "is_simulation": True,
            "specialties": [
                {
                    "specialty_code": "GENERAL_EMERGENCY",
                    "verification_status": "VERIFIED_AVAILABLE",
                    "availability_status": "VERIFIED_AVAILABLE",
                    "specialist_available": "VERIFIED_AVAILABLE",
                    "data_source": "SIMULATION",
                },
                {
                    "specialty_code": "TRAUMA_CARE",
                    "verification_status": "VERIFIED_AVAILABLE",
                    "availability_status": "VERIFIED_AVAILABLE",
                    "specialist_available": "VERIFIED_AVAILABLE",
                    "data_source": "SIMULATION",
                },
                {
                    "specialty_code": "NEUROSURGERY",
                    "verification_status": "VERIFIED_AVAILABLE",
                    "availability_status": "VERIFIED_AVAILABLE",
                    "specialist_available": "VERIFIED_AVAILABLE",
                    "data_source": "SIMULATION",
                },
                {
                    "specialty_code": "INTENSIVE_CARE",
                    "verification_status": "VERIFIED_AVAILABLE",
                    "availability_status": "VERIFIED_AVAILABLE",
                    "specialist_available": "VERIFIED_AVAILABLE",
                    "data_source": "SIMULATION",
                },
            ],
            "facilities": [
                {
                    "facility_code": "ct_imaging",
                    "facility_name": "CT Imaging",
                    "verification_status": "VERIFIED_AVAILABLE",
                    "availability_status": "VERIFIED_AVAILABLE",
                    "data_source": "SIMULATION",
                },
                {
                    "facility_code": "neuro_icu",
                    "facility_name": "Neuro ICU",
                    "verification_status": "VERIFIED_AVAILABLE",
                    "availability_status": "VERIFIED_AVAILABLE",
                    "data_source": "SIMULATION",
                },
                {
                    "facility_code": "icu",
                    "facility_name": "ICU",
                    "verification_status": "VERIFIED_AVAILABLE",
                    "availability_status": "VERIFIED_AVAILABLE",
                    "data_source": "SIMULATION",
                },
            ],
            "availability": {
                "ed_readiness": "VERIFIED_AVAILABLE",
                "icu_availability": "VERIFIED_AVAILABLE",
                "neuro_icu_availability": "VERIFIED_AVAILABLE",
                "operating_theatre_readiness": "VERIFIED_AVAILABLE",
                "specialist_availability": "VERIFIED_AVAILABLE",
                "incoming_acceptance_status": "ACCEPTING",
                "icu_beds_available": 3,
                "last_updated_at": now_iso,
                "source": "SIMULATION",
                "verification_state": "VERIFIED_AVAILABLE",
            },
        },
        {
            "name": "SIM-DEMO-HOSP-MULTI Multispecialty Trauma",
            "address": "450 Sim Ring Road South",
            "latitude": 12.95000,
            "longitude": 77.63500,
            "hospital_type": "LEVEL_1_TRAUMA",
            "ed_status": "OPEN",
            "operating_status": "OPERATIONAL",
            "data_source": "SIMULATION",
            "is_simulation": True,
            "specialties": [
                {
                    "specialty_code": "GENERAL_EMERGENCY",
                    "verification_status": "VERIFIED_AVAILABLE",
                    "availability_status": "VERIFIED_AVAILABLE",
                    "specialist_available": "VERIFIED_AVAILABLE",
                    "data_source": "SIMULATION",
                },
                {
                    "specialty_code": "TRAUMA_CARE",
                    "verification_status": "VERIFIED_AVAILABLE",
                    "availability_status": "VERIFIED_AVAILABLE",
                    "specialist_available": "VERIFIED_AVAILABLE",
                    "data_source": "SIMULATION",
                },
                {
                    "specialty_code": "NEUROSURGERY",
                    "verification_status": "VERIFIED_AVAILABLE",
                    "availability_status": "VERIFIED_AVAILABLE",
                    "specialist_available": "VERIFIED_AVAILABLE",
                    "data_source": "SIMULATION",
                },
                {
                    "specialty_code": "EMERGENCY_SURGERY",
                    "verification_status": "VERIFIED_AVAILABLE",
                    "availability_status": "VERIFIED_AVAILABLE",
                    "specialist_available": "VERIFIED_AVAILABLE",
                    "data_source": "SIMULATION",
                },
                {
                    "specialty_code": "INTENSIVE_CARE",
                    "verification_status": "VERIFIED_AVAILABLE",
                    "availability_status": "VERIFIED_AVAILABLE",
                    "specialist_available": "VERIFIED_AVAILABLE",
                    "data_source": "SIMULATION",
                },
            ],
            "facilities": [
                {
                    "facility_code": "ct_imaging",
                    "facility_name": "CT Imaging",
                    "verification_status": "VERIFIED_AVAILABLE",
                    "availability_status": "VERIFIED_AVAILABLE",
                    "data_source": "SIMULATION",
                },
                {
                    "facility_code": "neuro_icu",
                    "facility_name": "Neuro ICU",
                    "verification_status": "VERIFIED_AVAILABLE",
                    "availability_status": "VERIFIED_AVAILABLE",
                    "data_source": "SIMULATION",
                },
                {
                    "facility_code": "icu",
                    "facility_name": "ICU",
                    "verification_status": "VERIFIED_AVAILABLE",
                    "availability_status": "VERIFIED_AVAILABLE",
                    "data_source": "SIMULATION",
                },
            ],
            "availability": {
                "ed_readiness": "VERIFIED_AVAILABLE",
                "icu_availability": "VERIFIED_AVAILABLE",
                "neuro_icu_availability": "VERIFIED_AVAILABLE",
                "operating_theatre_readiness": "VERIFIED_AVAILABLE",
                "specialist_availability": "VERIFIED_AVAILABLE",
                "incoming_acceptance_status": "ACCEPTING",
                "icu_beds_available": 4,
                "last_updated_at": now_iso,
                "source": "SIMULATION",
                "verification_state": "VERIFIED_AVAILABLE",
            },
        },
    ]

    ids: Dict[str, int] = {}
    for spec in specs:
        name = spec["name"]
        if name in by_name:
            hosp_id = int(by_name[name]["id"])
            rec.call(
                f"Setup Hospitals: Refresh Availability {name}",
                "POST",
                f"/api/v1/hospitals/{hosp_id}/availability",
                json_body=spec["availability"],
                auth=admin_auth,
            )
            ids[name] = hosp_id
        else:
            created = rec.call(
                f"Setup Hospitals: Register {name}",
                "POST",
                "/api/v1/hospitals",
                json_body=spec,
                auth=admin_auth,
            )
            ids[name] = int(created["id"])
    return ids


def run_demo(base_url: str, admin_token: str, complete_arrival: bool) -> Dict[str, Any]:
    """Execute the full repeatable 14-stage Head Injury scenario via real APIs."""
    run_id = f"DEMO-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6]}"
    now_iso = datetime.now(timezone.utc).isoformat()
    video_path = ensure_sample_cctv_clip(SAMPLE_VIDEO_PATH)
    rec = DemoRecorder(base_url=base_url, admin_token=admin_token)

    try:
        # 0. Health probe & ensure simulation ambulances/hospitals exist
        health = rec.call("0. Health Check", "GET", "/health")
        amb_ids = ensure_simulation_ambulances(rec)
        hosp_ids = ensure_simulation_hospitals(rec)

        # 1-2. CCTV video upload + YOLOv8n analysis + ingest candidate evidence
        with video_path.open("rb") as vf:
            cctv_job = rec.call(
                "2A. Upload CCTV Video for Analysis",
                "POST",
                "/api/v1/cctv/analyze",
                form_data={"sample_interval_seconds": "0.25", "confidence_threshold": "0.25"},
                files={"file": (video_path.name, vf, "video/mp4")},
            )
        job_id = cctv_job["job_id"]

        for _ in range(40):
            job_status = rec.call(
                "2B. Poll CCTV Job Status",
                "GET",
                f"/api/v1/cctv/jobs/{job_id}",
            )
            if job_status["status"] in {"COMPLETED", "FAILED"}:
                break
            time.sleep(0.5)
        if job_status["status"] != "COMPLETED":
            raise RuntimeError(f"CCTV job failed or timed out: {job_status}")

        rec.call("2C. Retrieve CCTV Detections & Candidates", "GET", f"/api/v1/cctv/jobs/{job_id}/results")
        cctv_evidences = rec.call(
            "2D. Ingest CCTV Candidate to Unified Evidence",
            "POST",
            f"/api/v1/events/cctv/jobs/{job_id}/ingest",
            json_body={
                "latitude": BASE_LAT,
                "longitude": BASE_LON,
                "location_accuracy": 12.0,
                "camera_id": f"SIM-CAM-{run_id}",
            },
        )
        cctv_ev_id = cctv_evidences[0]["evidence_id"]

        # 3. IoT collision telemetry
        iot_res = rec.call(
            "3. Ingest IoT Collision Telemetry",
            "POST",
            "/api/v1/events/iot",
            json_body={
                "device_id": f"SIM-OBU-{run_id}",
                "packet_id": f"PKT-{run_id}",
                "event_timestamp": now_iso,
                "latitude": BASE_LAT + 0.00003,
                "longitude": BASE_LON + 0.00003,
                "location_accuracy": 8.5,
                "accelerometer": {"x": -4.6, "y": 1.9, "z": 1.2},
                "gyroscope": {"x": 0.4, "y": -0.3, "z": 0.2},
                "impact_magnitude": 6.8,
                "emergency_button": True,
                "battery_level": 91.0,
                "signal_strength": -68.0,
                "scenario": "POSSIBLE_COLLISION",
                "is_simulation": True,
                "metadata": {"simulation_run_id": run_id, "label": "SIMULATION"},
            },
        )
        iot_ev_id = iot_res["evidence_id"]

        # 4A. Witness report A (unresponsive head strike)
        wit_a = rec.call(
            "4A. Ingest Witness A Report (Head Strike / Unresponsive)",
            "POST",
            "/api/v1/events/witness",
            form_data={
                "description": (
                    f"[SIMULATION {run_id}] Bus collided abruptly at junction; driver hit head on console "
                    "and appears unconscious and unresponsive."
                ),
                "event_category": "POSSIBLE_COLLISION",
                "event_time": now_iso,
                "latitude": str(BASE_LAT - 0.00002),
                "longitude": str(BASE_LON - 0.00002),
                "location_accuracy": "15.0",
                "location_description": f"SIMULATION Intersection A ({run_id})",
            },
        )
        wit_a_id = wit_a["evidence_id"]

        # 4B. Witness report B (conflicting observation: conscious/talking)
        wit_b = rec.call(
            "4B. Ingest Witness B Report (Conflicting Conscious Observation)",
            "POST",
            "/api/v1/events/witness",
            form_data={
                "description": (
                    f"[SIMULATION {run_id}] Saw same bus collision at junction; passenger appears conscious "
                    "and talking cleanly with no visible injury."
                ),
                "event_category": "POSSIBLE_COLLISION",
                "event_time": now_iso,
                "latitude": str(BASE_LAT + 0.00004),
                "longitude": str(BASE_LON + 0.00004),
                "location_accuracy": "18.0",
                "location_description": f"SIMULATION Intersection A North ({run_id})",
            },
        )
        wit_b_id = wit_b["evidence_id"]

        # 5-6. Run multi-source evidence fusion & inspect proposal explanation, conflicts, missing info
        fusion_run = rec.call(
            "5. Run Evidence Fusion Across CCTV + IoT + Witnesses",
            "POST",
            "/api/v1/intelligence/fusion/run",
            json_body={"evidence_ids": [cctv_ev_id, iot_ev_id, wit_a_id, wit_b_id]},
        )
        # Pick both the primary CCTV+IoT proposal (to approve into an Incident) and any conflict proposal for logging
        proposals = sorted(
            fusion_run["proposals"],
            key=lambda p: (
                len(p.get("conflicting_observations", [])),
                len(p["contributing_evidences"]),
                p["match_score"],
            ),
            reverse=True,
        )
        primary_proposal = next(
            (p for p in proposals if p["classification"] == "STRONG_MATCH_CANDIDATE"),
            proposals[0],
        )
        proposal_id = primary_proposal["proposal_id"]
        conflict_proposals = [p for p in proposals if p.get("conflicting_observations")]

        rec.call(
            "6A. Retrieve Proposal Explanation, Conflicts & Missing Info",
            "GET",
            f"/api/v1/intelligence/fusion/proposals/{proposal_id}",
        )
        if conflict_proposals and conflict_proposals[0]["proposal_id"] != proposal_id:
            rec.call(
                "6A-Conflict. Retrieve Conflicting Witness Proposal Explanation",
                "GET",
                f"/api/v1/intelligence/fusion/proposals/{conflict_proposals[0]['proposal_id']}",
            )
        rec.call("6B. Retrieve Fusion Replay State", "GET", "/api/v1/intelligence/fusion/replay")

        # 14 (Approval 1) -> Approve fusion proposal to create Incident (with explicit simulation flag if needed)
        approval_fusion = rec.call(
            "14A / 1. Human Approval of Fusion Proposal -> Create Simulated Incident",
            "POST",
            f"/api/v1/intelligence/fusion/proposals/{proposal_id}/approve",
            json_body={"reason": f"Dispatcher approved multi-source correlation for SIMULATION {run_id}"},
            auth=True,
        )
        incident_id = int(approval_fusion["incident_id"])

        # 7. Retrieve preliminary Injury Intelligence BEFORE clinical assessment (shows unconfirmed concern + conflicts + missing vitals)
        intel_pre = rec.call(
            "7A. Retrieve Preliminary Injury Intelligence (Pre-Assessment)",
            "GET",
            f"/api/v1/intelligence/incidents/{incident_id}",
        )
        rec.call(
            "7B. Retrieve Explainable Emergency Recommendation",
            "GET",
            f"/api/v1/intelligence/incidents/{incident_id}/recommendations",
        )

        # 8-10. Ambulance capability-first matching (nearby BLS excluded, ALS recommended)
        amb_rec = rec.call(
            "8-10. Run Capability-First Ambulance Matching",
            "POST",
            f"/api/v1/dispatch/incidents/{incident_id}/recommend",
        )
        dispatch_id = amb_rec["dispatch_id"]
        rec.call(
            "10B. Inspect Ranked & Excluded Ambulance Candidates",
            "GET",
            f"/api/v1/dispatch/incidents/{incident_id}/candidates",
        )

        # 14 (Approval 2) -> Approve dispatch of the #1 recommended capability-matched ambulance
        recommended_amb = amb_rec["recommended_ambulance"]
        if not recommended_amb:
            raise RuntimeError(f"Expected recommended ambulance, got: {amb_rec}")
        dispatch_approved = rec.call(
            "14B. Human Dispatcher Approves Recommended Capability-Matched Ambulance",
            "POST",
            f"/api/v1/dispatch/{dispatch_id}/approve",
            json_body={
                "ambulance_id": recommended_amb["ambulance_id"],
                "notes": (
                    f"Approved capability-matched {recommended_amb['vehicle_registration']} "
                    f"({recommended_amb['category']}) over closer excluded BLS unit ({run_id})."
                ),
            },
            auth=True,
        )

        # Submit authorized responder clinical assessment (confirms head injury area + unresponsive status; leaves vitals honest)
        rec.call(
            "7C / 14C. Submit Authorized Responder Clinical Assessment",
            "POST",
            f"/api/v1/intelligence/incidents/{incident_id}/assess",
            json_body={
                "patient_reference": f"SIM-PAT-{run_id}",
                "consciousness_status": "UNRESPONSIVE",
                "breathing_status": "LABORED",
                "major_visible_bleeding": "NONE",
                "suspected_injury_areas": ["Head"],
                "entrapment_status": "NOT_TRAPPED",
                "reported_symptoms": ["head impact", "unresponsive"],
                "vital_signs": {"spo2": 89, "hr": 112},
                "assessment_source": "SIM_PARAMEDIC_TEAM",
                "clinical_review_status": "CLINICAL_REVIEW_RECORDED",
                "notes": f"SIMULATION responder assessment resolving witness conflict ({run_id}).",
            },
            auth=True,
        )

        # 11-12. Hospital capability & specialty matching
        hosp_rec = rec.call(
            "11-12. Run Hospital Capability & Specialty Matching",
            "POST",
            f"/api/v1/hospital-matching/incidents/{incident_id}/recommend",
            json_body={},
        )

        # 14 (Approval 3) -> Select destination hospital, send pre-alert, record ACCEPTED response
        neuro_hosp_id = hosp_ids["SIM-DEMO-HOSP-NEURO Neuro Trauma Centre"]
        alert = rec.call(
            "14D. Dispatcher Selects Recommended Neuro Trauma Centre",
            "POST",
            f"/api/v1/hospital-matching/incidents/{incident_id}/select",
            json_body={
                "hospital_id": neuro_hosp_id,
                "reason": f"Dispatcher selected verified Neuro Trauma Centre ({run_id}).",
            },
            auth=True,
        )
        alert_id = alert["id"]

        rec.call(
            "14E. Send Hospital Pre-Alert Notification",
            "POST",
            f"/api/v1/hospital-alerts/{alert_id}/send",
            auth=True,
        )
        rec.call(
            "14F. Hospital Coordinator Responds ACCEPTED",
            "POST",
            f"/api/v1/hospital-alerts/{alert_id}/respond",
            json_body={
                "response_status": "ACCEPTED",
                "reason": f"SIMULATION Neuro ICU bay & CT ready ({run_id}).",
            },
            auth=True,
        )

        # 13. Generate emergency handover packets (Module 4 + Module 6)
        handover_m4 = rec.call(
            "13A. Retrieve Structured Incident Emergency Handover Packet",
            "GET",
            f"/api/v1/intelligence/incidents/{incident_id}/handover",
        )
        handover_m6 = rec.call(
            "13B. Retrieve Integrated Hospital Coordination Handover Packet",
            "GET",
            f"/api/v1/hospital-matching/incidents/{incident_id}/handover",
        )

        if complete_arrival:
            rec.call(
                "14G. Confirm Hospital Arrival & Release Ambulance cleanly for repeatability",
                "POST",
                f"/api/v1/hospital-matching/incidents/{incident_id}/arrival",
                json_body={"notes": f"SIMULATION arrival confirmed ({run_id}); releasing ALS unit."},
                auth=True,
            )

        return {
            "simulation_notice": "SIMULATION HACKATHON E2E DEMONSTRATION — Not real patient care or real dispatch.",
            "run_id": run_id,
            "base_url": base_url,
            "health": health,
            "ids": {
                "cctv_job_id": job_id,
                "cctv_evidence_id": cctv_ev_id,
                "iot_evidence_id": iot_ev_id,
                "witness_a_evidence_id": wit_a_id,
                "witness_b_evidence_id": wit_b_id,
                "proposal_id": proposal_id,
                "incident_id": incident_id,
                "dispatch_id": dispatch_id,
                "selected_ambulance_id": dispatch_approved.get("ambulance_id"),
                "recommended_hospital_id": neuro_hosp_id,
                "alert_id": alert_id,
                "handover_id": handover_m4["handover_id"],
            },
            "highlights": {
                "fusion_classification": primary_proposal["classification"],
                "fusion_score": primary_proposal["match_score"],
                "fusion_conflicts": [
                    c
                    for p in proposals
                    for c in p.get("conflicting_observations", [])
                ],
                "fusion_missing_info": sorted(
                    {
                        m
                        for p in proposals
                        for m in p.get("missing_information", [])
                    }
                ),
                "pre_assessment_concerns": [c["category"] for c in intel_pre["injury_concerns"]],
                "pre_assessment_urgency": intel_pre["urgency_flag"],
                "ambulance_recommended": amb_rec["recommended_ambulance"]["vehicle_registration"]
                if amb_rec.get("recommended_ambulance")
                else None,
                "ambulances_excluded": [
                    {"vehicle": e["vehicle_registration"], "reasons": e["exclusion_reasons"]}
                    for e in amb_rec.get("excluded_ambulances", [])
                ],
                "hospital_recommended": hosp_rec["recommended_hospital"]["name"]
                if hosp_rec.get("recommended_hospital")
                else None,
                "hospital_alternatives": [h["name"] for h in hosp_rec.get("alternative_hospitals", [])],
                "hospitals_excluded": [
                    {"hospital": e["name"], "reasons": e["exclusion_reasons"]}
                    for e in hosp_rec.get("excluded_hospitals", [])
                ],
                "handover_hospital": handover_m6["hospital_coordination"]["selected_hospital_name"],
            },
            "steps": rec.steps,
        }
    finally:
        rec.close()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run the repeatable CrashCare AI Head Injury E2E HTTP demonstration."
    )
    parser.add_argument(
        "--base-url",
        default=os.getenv("CRASHCARE_API_URL", "http://127.0.0.1:8009"),
        help="Running FastAPI base URL",
    )
    parser.add_argument(
        "--admin-token",
        default=os.getenv("ADMIN_ACCESS_TOKEN", ""),
        help="Authorized reviewer token for X-Admin-Token privileged endpoints",
    )
    parser.add_argument(
        "--output-log",
        type=Path,
        default=DEFAULT_LOG_PATH,
        help="Path to write full API request/response JSON transcript",
    )
    parser.add_argument(
        "--keep-dispatched",
        action="store_true",
        help="Skip final arrival confirmation so the ambulance stays active/RESERVED for UI screenshots.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if not args.admin_token:
        print(
            "[CrashCare E2E Demo] Missing --admin-token or ADMIN_ACCESS_TOKEN env var for human approval steps.",
            file=sys.stderr,
        )
        return 1

    result = run_demo(
        base_url=args.base_url,
        admin_token=args.admin_token,
        complete_arrival=not args.keep_dispatched,
    )
    args.output_log.parent.mkdir(parents=True, exist_ok=True)
    args.output_log.write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")
    print(json.dumps({"run_id": result["run_id"], "ids": result["ids"], "highlights": result["highlights"]}, indent=2))
    print(f"\nFull API request/response log written to: {args.output_log}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
