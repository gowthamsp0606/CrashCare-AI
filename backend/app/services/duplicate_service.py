"""Duplicate evidence detection utilities."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models.evidence import Evidence


def compute_dedup_hash(data: Dict[str, Any]) -> str:
    """Compute a deterministic SHA-256 hash over canonicalized evidence attributes."""
    canonical = json.dumps(data, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def find_duplicate_evidence(
    db: Session,
    source_type: str,
    dedup_hash: str,
    reference_time: Optional[datetime] = None,
    window_seconds: int = 300,
    source_reference: Optional[str] = None,
) -> Optional[Evidence]:
    """Locate an existing Evidence matching source_reference or dedup_hash within window."""
    normalized_source = source_type.strip().upper()

    if source_reference:
        by_ref = db.scalar(
            select(Evidence).where(
                Evidence.source_type == normalized_source,
                Evidence.source_reference == source_reference,
            )
        )
        if by_ref is not None:
            return by_ref

    candidates = db.scalars(
        select(Evidence)
        .where(
            Evidence.source_type == normalized_source,
            Evidence.dedup_hash == dedup_hash,
        )
        .order_by(Evidence.received_timestamp.desc())
    ).all()

    if not candidates:
        return None

    if window_seconds <= 0:
        return candidates[0]

    ref_utc = reference_time or datetime.now(timezone.utc)
    if ref_utc.tzinfo is None:
        ref_utc = ref_utc.replace(tzinfo=timezone.utc)
    cutoff = ref_utc - timedelta(seconds=window_seconds)

    for cand in candidates:
        cand_ts = cand.received_timestamp
        if cand_ts.tzinfo is None:
            cand_ts = cand_ts.replace(tzinfo=timezone.utc)
        if cand_ts >= cutoff:
            return cand

    return None
