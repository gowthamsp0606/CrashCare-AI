"""Multi-source evidence ingestion and management API router."""

from __future__ import annotations

from datetime import datetime
from typing import List, Optional, Union

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Query, UploadFile, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from backend.app.config import get_settings
from backend.app.database import get_db
from backend.app.schemas.evidence import (
    CCTVEvidenceIngestRequest,
    EvidenceFullDetailRead,
    EvidenceListResponse,
    EvidencePublicRead,
    EvidenceStatusUpdateRequest,
    IoTDeviceSummary,
    IoTIngestResponse,
    IoTSensorPayload,
    IoTSimulateRequest,
    IoTSimulateResponse,
    WitnessIngestResponse,
    WitnessListResponse,
    WitnessReportAuthorizedRead,
    WitnessReportPublicRead,
)
from backend.app.services.cctv_service import ingest_cctv_job_candidates
from backend.app.services.evidence_service import (
    get_evidence_by_identifier,
    list_evidence,
    update_evidence_status,
)
from backend.app.services.iot_service import get_iot_evidence, ingest_iot_event, list_iot_devices
from backend.app.services.security import (
    enforce_ingestion_rate_limit,
    is_authorized_reviewer,
    require_authorized_reviewer,
)
from backend.app.services.witness_service import ingest_witness_report, list_witness_reports
from simulation.iot_simulator import SIMULATION_LABEL, IoTSimulator

router = APIRouter(prefix="/events", tags=["Events & Evidence"])


# ---------------------------------------------------------------------------
# IoT Ingestion & Simulation Endpoints
# ---------------------------------------------------------------------------


@router.post(
    "/iot",
    response_model=IoTIngestResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(enforce_ingestion_rate_limit)],
    summary="Ingest an IoT sensor event",
)
def submit_iot_event(
    payload: IoTSensorPayload,
    db: Session = Depends(get_db),
) -> JSONResponse:
    """Validate, deduplicate, and store an IoT telemetry event as Evidence."""
    settings = get_settings()
    evidence, is_duplicate = ingest_iot_event(db=db, payload=payload, settings=settings)

    response_model = IoTIngestResponse(
        evidence_id=evidence.evidence_id,
        db_id=evidence.id,
        device_id=evidence.device_id or payload.device_id,
        event_category=evidence.event_category,
        confidence=evidence.confidence,
        processing_status="DUPLICATE" if is_duplicate else evidence.processing_status,
        duplicate_detected=is_duplicate,
        is_simulation=evidence.is_simulation,
        message=(
            "Duplicate IoT submission detected; original evidence preserved."
            if is_duplicate
            else "IoT evidence ingested and stored as UNVERIFIED."
        ),
    )
    return JSONResponse(
        status_code=status.HTTP_200_OK if is_duplicate else status.HTTP_201_CREATED,
        content=response_model.model_dump(mode="json"),
    )


@router.post(
    "/iot/simulate",
    response_model=IoTSimulateResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Generate simulated IoT events and submit via standard IoT ingestion",
)
def simulate_iot_events(
    request: IoTSimulateRequest,
    db: Session = Depends(get_db),
) -> IoTSimulateResponse:
    """Invoke IoTSimulator and route each packet through the real IoT ingestion service."""
    settings = get_settings()
    simulator = IoTSimulator(seed=request.seed)
    packets = simulator.generate_events(
        scenario=request.scenario,
        device_count=request.device_count,
        events_per_device=request.events_per_device,
        base_latitude=request.base_latitude,
        base_longitude=request.base_longitude,
    )

    results: List[IoTIngestResponse] = []
    ingested_count = 0
    duplicate_count = 0

    for pkt in packets:
        evidence, is_duplicate = ingest_iot_event(db=db, payload=pkt, settings=settings)
        if is_duplicate:
            duplicate_count += 1
        else:
            ingested_count += 1
        results.append(
            IoTIngestResponse(
                evidence_id=evidence.evidence_id,
                db_id=evidence.id,
                device_id=evidence.device_id or pkt.device_id,
                event_category=evidence.event_category,
                confidence=evidence.confidence,
                processing_status="DUPLICATE" if is_duplicate else evidence.processing_status,
                duplicate_detected=is_duplicate,
                is_simulation=True,
                message=(
                    "Duplicate simulated IoT packet detected."
                    if is_duplicate
                    else "Simulated IoT packet ingested."
                ),
            )
        )

    return IoTSimulateResponse(
        scenario=request.scenario.value,
        simulation_label=SIMULATION_LABEL,
        seed=request.seed,
        generated_count=len(packets),
        ingested_count=ingested_count,
        duplicate_count=duplicate_count,
        results=results,
    )


@router.get(
    "/iot/devices",
    response_model=List[IoTDeviceSummary],
    summary="List known IoT devices from ingested evidence",
)
def get_iot_devices(
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> List[IoTDeviceSummary]:
    """Return aggregated summaries for IoT devices that have submitted telemetry."""
    return list_iot_devices(db=db, limit=limit, offset=offset)


@router.get(
    "/iot/{evidence_id}",
    response_model=Union[EvidenceFullDetailRead, EvidencePublicRead],
    summary="Retrieve a specific IoT evidence record",
)
def read_iot_evidence(
    evidence_id: str,
    x_admin_token: Optional[str] = Header(default=None, alias="X-Admin-Token"),
    db: Session = Depends(get_db),
) -> Union[EvidenceFullDetailRead, EvidencePublicRead]:
    """Return IoT evidence metadata publicly, or full raw telemetry when authorized."""
    record = get_iot_evidence(db=db, evidence_id=evidence_id)
    settings = get_settings()
    if is_authorized_reviewer(x_admin_token, settings):
        return EvidenceFullDetailRead.model_validate(record)
    return EvidencePublicRead.model_validate(record)


# ---------------------------------------------------------------------------
# Witness Reporting Endpoints
# ---------------------------------------------------------------------------


@router.post(
    "/witness",
    response_model=WitnessIngestResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(enforce_ingestion_rate_limit)],
    summary="Submit a human witness incident report",
)
def submit_witness_report(
    description: str = Form(...),
    event_category: str = Form(...),
    event_time: datetime = Form(...),
    latitude: Optional[float] = Form(default=None),
    longitude: Optional[float] = Form(default=None),
    location_accuracy: Optional[float] = Form(default=None),
    location_description: Optional[str] = Form(default=None),
    contact_name: Optional[str] = Form(default=None),
    contact_phone: Optional[str] = Form(default=None),
    contact_email: Optional[str] = Form(default=None),
    photo: Optional[UploadFile] = File(default=None),
    db: Session = Depends(get_db),
) -> JSONResponse:
    """Accept a witness report with optional GPS, photo upload, and protected contact details."""
    settings = get_settings()
    evidence, is_duplicate = ingest_witness_report(
        db=db,
        description=description,
        event_category=event_category,
        event_time=event_time,
        latitude=latitude,
        longitude=longitude,
        location_accuracy=location_accuracy,
        location_description=location_description,
        contact_name=contact_name,
        contact_phone=contact_phone,
        contact_email=contact_email,
        photo=photo,
        settings=settings,
    )

    payload = WitnessIngestResponse(
        evidence_id=evidence.evidence_id,
        db_id=evidence.id,
        processing_status="DUPLICATE" if is_duplicate else evidence.processing_status,
        duplicate_detected=is_duplicate,
        media_path=evidence.media_path,
        message=(
            "Duplicate witness report detected; original report preserved."
            if is_duplicate
            else "Witness report recorded as UNVERIFIED."
        ),
    )
    return JSONResponse(
        status_code=status.HTTP_200_OK if is_duplicate else status.HTTP_201_CREATED,
        content=payload.model_dump(mode="json"),
    )


@router.get(
    "/witness",
    response_model=WitnessListResponse,
    summary="List paginated witness reports (privacy-protected)",
)
def read_witness_reports(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    include_contact: bool = Query(default=False),
    x_admin_token: Optional[str] = Header(default=None, alias="X-Admin-Token"),
    db: Session = Depends(get_db),
) -> WitnessListResponse:
    """Return witness reports; private contact info requires valid authorization."""
    settings = get_settings()
    authorized = is_authorized_reviewer(x_admin_token, settings)

    if include_contact and not authorized:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Authorized reviewer credentials required to access witness contact details.",
        )

    rows, total = list_witness_reports(db=db, limit=limit, offset=offset)
    if authorized and include_contact:
        items = [WitnessReportAuthorizedRead.model_validate(row) for row in rows]
    else:
        items = [WitnessReportPublicRead.model_validate(row) for row in rows]

    return WitnessListResponse(items=items, total=total, limit=limit, offset=offset)


# ---------------------------------------------------------------------------
# CCTV Candidate -> Standardized Evidence Ingestion
# ---------------------------------------------------------------------------


@router.post(
    "/cctv/jobs/{job_id}/ingest",
    response_model=List[EvidencePublicRead],
    status_code=status.HTTP_201_CREATED,
    summary="Convert Module 2 CCTV accident candidates into standardized Evidence records",
)
def ingest_cctv_job_evidence(
    job_id: str,
    payload: Optional[CCTVEvidenceIngestRequest] = None,
    db: Session = Depends(get_db),
) -> List[EvidencePublicRead]:
    """Ingest candidates from a completed CCTV job without creating duplicate Evidence or Incidents."""
    req = payload or CCTVEvidenceIngestRequest()
    records, _skipped = ingest_cctv_job_candidates(
        db=db,
        job_id=job_id,
        latitude=req.latitude,
        longitude=req.longitude,
        location_accuracy=req.location_accuracy,
        camera_id=req.camera_id,
    )
    return [EvidencePublicRead.model_validate(item) for item in records]


# ---------------------------------------------------------------------------
# Unified Evidence Management Endpoints
# ---------------------------------------------------------------------------


@router.get(
    "",
    response_model=EvidenceListResponse,
    summary="List and filter collected evidence across all sources",
)
def list_events(
    source_type: Optional[str] = Query(default=None, description="Filter by CCTV, IOT, or WITNESS"),
    processing_status: Optional[str] = Query(default=None, description="Filter by processing status"),
    start_time: Optional[datetime] = Query(default=None, description="UTC start timestamp"),
    end_time: Optional[datetime] = Query(default=None, description="UTC end timestamp"),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> EvidenceListResponse:
    """Return paginated public-safe evidence records matching optional filters."""
    rows, total = list_evidence(
        db=db,
        source_type=source_type,
        processing_status=processing_status,
        start_time=start_time,
        end_time=end_time,
        limit=limit,
        offset=offset,
    )
    return EvidenceListResponse(
        items=[EvidencePublicRead.model_validate(row) for row in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{evidence_id}",
    response_model=Union[EvidenceFullDetailRead, EvidencePublicRead],
    summary="Get evidence details subject to access controls",
)
def get_event_detail(
    evidence_id: str,
    include_sensitive: bool = Query(default=False),
    x_admin_token: Optional[str] = Header(default=None, alias="X-Admin-Token"),
    db: Session = Depends(get_db),
) -> Union[EvidenceFullDetailRead, EvidencePublicRead]:
    """Return full raw_payload and contact_info only when authorized; otherwise public fields only."""
    record = get_evidence_by_identifier(db=db, evidence_id=evidence_id)
    settings = get_settings()
    authorized = is_authorized_reviewer(x_admin_token, settings)

    if include_sensitive and not authorized:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Authorized credentials required to access raw payloads or contact details.",
        )

    if authorized:
        return EvidenceFullDetailRead.model_validate(record)
    return EvidencePublicRead.model_validate(record)


@router.patch(
    "/{evidence_id}/status",
    response_model=EvidenceFullDetailRead,
    summary="Update evidence processing status (authorized)",
)
def patch_event_status(
    evidence_id: str,
    payload: EvidenceStatusUpdateRequest,
    actor: str = Depends(require_authorized_reviewer),
    db: Session = Depends(get_db),
) -> EvidenceFullDetailRead:
    """Update an evidence record's review status and record an AuditLog entry."""
    updated = update_evidence_status(
        db=db,
        evidence_id=evidence_id,
        new_status=payload.processing_status,
        reason=payload.reason,
        actor=actor,
    )
    return EvidenceFullDetailRead.model_validate(updated)
