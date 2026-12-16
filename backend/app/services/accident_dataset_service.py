"""Historical Indian road accident dataset service (MoRTH & data.gov.in OGD API)."""

from __future__ import annotations

import csv
import io
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.config import PROJECT_ROOT, Settings, get_settings
from backend.app.models import AccidentStatisticRecord, AuditLog, ExternalDataSourceState

logger = logging.getLogger(__name__)

DEFAULT_MORTH_CSV = PROJECT_ROOT / "data" / "morth_road_accidents_india.csv"
HISTORICAL_DISCLAIMER = (
    "Historical statistics — MoRTH (Transport Research Wing, Government of India). "
    "These are annual historical aggregate records, NOT live or real-time crash alerts."
)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _record_morth_state(
    db: Session,
    *,
    endpoint_url: str,
    status_str: str,
    succeeded: bool,
    last_error: Optional[str],
    count: int,
    extra: Optional[Dict[str, Any]] = None,
) -> None:
    now = _utc_now()
    row = db.scalar(
        select(ExternalDataSourceState).where(
            ExternalDataSourceState.provider_name == "MORTH_DATA_GOV_IN"
        )
    )
    if row is None:
        row = ExternalDataSourceState(
            provider_name="MORTH_DATA_GOV_IN",
            endpoint_url=endpoint_url,
            status=status_str,
            attribution="Ministry of Road Transport & Highways (MoRTH) / data.gov.in OGD",
            last_attempt_at=now,
            last_success_at=now if succeeded else None,
            last_error=last_error,
            cached_records_count=count,
            extra_metadata=extra or {},
        )
        db.add(row)
    else:
        row.endpoint_url = endpoint_url
        row.status = status_str
        row.last_attempt_at = now
        if succeeded:
            row.last_success_at = now
            row.last_error = None
        else:
            row.last_error = last_error
        row.cached_records_count = count
        if extra is not None:
            row.extra_metadata = extra
    db.commit()


def import_morth_rows(
    db: Session,
    rows: List[Dict[str, Any]],
    *,
    default_source: str = "MoRTH Transport Research Wing",
    default_pub_date: str = "2023-10-30",
    resource_id: Optional[str] = None,
    provenance_tag: str = "HISTORICAL_DATASET",
) -> Dict[str, int]:
    """Validate and upsert historical MoRTH accident statistics rows idempotently."""
    inserted = 0
    updated = 0
    skipped = 0

    for raw in rows:
        state_ut = str(raw.get("state_ut") or raw.get("states_uts") or raw.get("state") or "").strip()
        if not state_ut:
            skipped += 1
            continue
        district = str(raw.get("district") or "ALL_DISTRICTS").strip() or "ALL_DISTRICTS"
        try:
            year = int(raw.get("year") or 2022)
            total_accidents = int(float(raw.get("total_accidents") or raw.get("accidents") or 0))
            persons_killed = int(float(raw.get("persons_killed") or raw.get("killed") or raw.get("fatalities") or 0))
        except (TypeError, ValueError):
            skipped += 1
            continue

        if year < 1950 or year > 2100 or total_accidents < 0 or persons_killed < 0:
            skipped += 1
            continue

        raw_inj = raw.get("persons_injured") or raw.get("injured")
        persons_injured: Optional[int] = None
        if raw_inj is not None and str(raw_inj).strip() != "":
            try:
                persons_injured = max(0, int(float(raw_inj)))
            except (TypeError, ValueError):
                persons_injured = None

        raw_sev = raw.get("severity_per_100")
        severity: Optional[float] = None
        if raw_sev is not None and str(raw_sev).strip() != "":
            try:
                severity = round(float(raw_sev), 2)
            except (TypeError, ValueError):
                severity = None
        elif total_accidents > 0:
            severity = round((persons_killed / total_accidents) * 100.0, 2)

        source_name = str(raw.get("source_name") or default_source).strip()
        pub_date = str(raw.get("publication_date") or default_pub_date).strip()
        road_category = str(raw.get("road_category") or "ALL_ROADS").strip()
        primary_cause = str(raw.get("primary_cause") or "").strip() or None

        existing = db.scalar(
            select(AccidentStatisticRecord).where(
                AccidentStatisticRecord.state_ut == state_ut,
                AccidentStatisticRecord.district == district,
                AccidentStatisticRecord.year == year,
                AccidentStatisticRecord.source_name == source_name,
            )
        )
        if existing is None:
            db.add(
                AccidentStatisticRecord(
                    state_ut=state_ut,
                    district=district,
                    year=year,
                    total_accidents=total_accidents,
                    persons_killed=persons_killed,
                    persons_injured=persons_injured,
                    severity_per_100=severity,
                    road_category=road_category,
                    primary_cause=primary_cause,
                    source_name=source_name,
                    publication_date=pub_date,
                    dataset_resource_id=resource_id,
                    data_provenance=provenance_tag,
                )
            )
            inserted += 1
        else:
            existing.total_accidents = total_accidents
            existing.persons_killed = persons_killed
            existing.persons_injured = persons_injured
            existing.severity_per_100 = severity
            existing.road_category = road_category
            existing.primary_cause = primary_cause
            existing.publication_date = pub_date
            existing.dataset_resource_id = resource_id
            existing.data_provenance = provenance_tag
            existing.imported_at = _utc_now()
            updated += 1

    db.add(
        AuditLog(
            entity_type="accident_statistics",
            entity_id=None,
            action="MORTH_DATASET_IMPORTED",
            details={"inserted": inserted, "updated": updated, "skipped": skipped, "source": default_source},
        )
    )
    db.commit()
    return {"inserted": inserted, "updated": updated, "skipped": skipped}


def import_morth_csv_text(db: Session, csv_text: str, *, source_name: str = "MoRTH Custom CSV Import") -> Dict[str, int]:
    """Parse and import validated CSV historical accident rows."""
    reader = csv.DictReader(io.StringIO(csv_text))
    rows = [dict(r) for r in reader]
    if not rows:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="CSV file contains no data rows.",
        )
    res = import_morth_rows(db, rows, default_source=source_name)
    total = db.query(AccidentStatisticRecord).count()
    _record_morth_state(
        db,
        endpoint_url=str(DEFAULT_MORTH_CSV),
        status_str="HISTORICAL_READY",
        succeeded=True,
        last_error=None,
        count=total,
        extra={"api_key_configured": bool(get_settings().data_gov_in_api_key)},
    )
    return res


def ensure_baseline_morth_loaded(db: Session) -> None:
    """Load the official MoRTH 2022 India baseline CSV once if table is empty."""
    existing_count = db.query(AccidentStatisticRecord).count()
    if existing_count > 0:
        return
    if DEFAULT_MORTH_CSV.exists():
        text = DEFAULT_MORTH_CSV.read_text(encoding="utf-8")
        import_morth_csv_text(db, text, source_name="MoRTH Transport Research Wing - Road Accidents in India 2022")


def fetch_from_data_gov_in(
    db: Session,
    *,
    settings: Optional[Settings] = None,
    limit: int = 100,
) -> Dict[str, Any]:
    """Fetch official MoRTH records from data.gov.in OGD API only when API key + resource_id are configured."""
    cfg = settings or get_settings()
    if not cfg.data_gov_in_api_key.strip() or not cfg.data_gov_in_morth_resource_id.strip():
        msg = (
            "DATA_GOV_IN_API_KEY and DATA_GOV_IN_MORTH_RESOURCE_ID are required for live data.gov.in queries. "
            "Set both in .env (register at https://data.gov.in/) or import MoRTH CSV/JSON datasets directly."
        )
        total = db.query(AccidentStatisticRecord).count()
        _record_morth_state(
            db,
            endpoint_url=cfg.data_gov_in_api_base,
            status_str="API_KEY_REQUIRED",
            succeeded=False,
            last_error=msg,
            count=total,
            extra={"api_key_configured": False, "resource_id_configured": bool(cfg.data_gov_in_morth_resource_id.strip())},
        )
        return {
            "status": "CONFIGURATION_REQUIRED",
            "message": msg,
            "imported": {"inserted": 0, "updated": 0, "skipped": 0},
        }

    url = f"{cfg.data_gov_in_api_base.rstrip('/')}/{cfg.data_gov_in_morth_resource_id.strip()}"
    try:
        resp = httpx.get(
            url,
            params={
                "api-key": cfg.data_gov_in_api_key.strip(),
                "format": "json",
                "limit": limit,
            },
            headers={"User-Agent": cfg.nominatim_user_agent},
            timeout=12.0,
        )
        resp.raise_for_status()
        payload = resp.json()
        records = payload.get("records")
        if not isinstance(records, list):
            raise ValueError("data.gov.in response missing 'records' list")
        imported = import_morth_rows(
            db,
            records,
            default_source="data.gov.in OGD API (MoRTH)",
            default_pub_date=str(payload.get("updated_date") or _utc_now().date().isoformat()),
            resource_id=cfg.data_gov_in_morth_resource_id.strip(),
            provenance_tag="DATA_GOV_IN_OGD_API",
        )
        total = db.query(AccidentStatisticRecord).count()
        _record_morth_state(
            db,
            endpoint_url=url,
            status_str="HEALTHY",
            succeeded=True,
            last_error=None,
            count=total,
            extra={"api_key_configured": True, "resource_id": cfg.data_gov_in_morth_resource_id.strip()},
        )
        return {"status": "OK", "message": "Fetched from data.gov.in OGD API.", "imported": imported}
    except Exception as exc:
        err = f"{exc.__class__.__name__}: {exc}"
        total = db.query(AccidentStatisticRecord).count()
        _record_morth_state(
            db,
            endpoint_url=url,
            status_str="UNAVAILABLE",
            succeeded=False,
            last_error=err,
            count=total,
            extra={"api_key_configured": True},
        )
        return {"status": "UNAVAILABLE", "message": err, "imported": {"inserted": 0, "updated": 0, "skipped": 0}}


def query_accident_statistics(
    db: Session,
    *,
    state_ut: Optional[str] = None,
    year: Optional[int] = None,
    auto_seed_baseline: bool = True,
) -> Dict[str, Any]:
    """Return historical Indian road accident statistics with explicit provenance."""
    if auto_seed_baseline:
        ensure_baseline_morth_loaded(db)

    stmt = select(AccidentStatisticRecord)
    if state_ut:
        stmt = stmt.where(AccidentStatisticRecord.state_ut.ilike(f"%{state_ut.strip()}%"))
    if year is not None:
        stmt = stmt.where(AccidentStatisticRecord.year == year)
    stmt = stmt.order_by(AccidentStatisticRecord.year.desc(), AccidentStatisticRecord.total_accidents.desc())

    records = list(db.scalars(stmt).all())
    return {
        "data_provenance": "HISTORICAL_DATASET",
        "source_label": "Historical statistics — MoRTH",
        "disclaimer": HISTORICAL_DISCLAIMER,
        "count": len(records),
        "records": records,
    }
