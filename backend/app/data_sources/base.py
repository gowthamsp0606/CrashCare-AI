"""Unified data source adapter base class: NormalizedResult, circuit breaker, retries, and SQLite+memory cache."""

from __future__ import annotations

import logging
import threading
import time
from datetime import datetime, timezone
from typing import Any, Callable, Dict, Literal, Optional, Tuple

import httpx
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models.external_data import ExternalContextCache, ExternalDataSourceState

logger = logging.getLogger(__name__)

AdapterStatus = Literal[
    "LIVE",
    "CACHED",
    "FALLBACK",
    "STALE",
    "SIMULATION",
    "NOT_CONFIGURED",
    "ERROR",
]


def utc_now() -> datetime:
    """Return timezone-aware UTC datetime."""
    return datetime.now(timezone.utc)


def ensure_utc(dt: Optional[datetime]) -> Optional[datetime]:
    """Ensure datetime carries UTC timezone."""
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


class NormalizedResult(BaseModel):
    """Standardized normalized envelope returned by every CrashCare AI external data adapter."""

    data: Any
    source: str
    provider_name: str
    fetched_at: datetime = Field(default_factory=utc_now)
    ttl: int = 600
    status: AdapterStatus
    latency_ms: Optional[float] = None
    from_cache: bool = False
    cache_age_seconds: Optional[float] = None
    attribution: str
    attribution_url: str = ""
    method: str = ""
    error: Optional[str] = None


class CircuitBreaker:
    """Per-adapter circuit breaker opening after consecutive failures and recovering after cooldown."""

    def __init__(self, failure_threshold: int = 3, recovery_seconds: int = 90) -> None:
        self.failure_threshold = failure_threshold
        self.recovery_seconds = recovery_seconds
        self._failures = 0
        self._opened_at: Optional[float] = None
        self._lock = threading.Lock()

    def allow_request(self) -> bool:
        with self._lock:
            if self._opened_at is None:
                return True
            if (time.monotonic() - self._opened_at) >= self.recovery_seconds:
                # Transition to half-open probe
                return True
            return False

    def record_success(self) -> None:
        with self._lock:
            self._failures = 0
            self._opened_at = None

    def record_failure(self) -> None:
        with self._lock:
            self._failures += 1
            if self._failures >= self.failure_threshold and self._opened_at is None:
                self._opened_at = time.monotonic()

    def state_name(self) -> str:
        with self._lock:
            if self._opened_at is None:
                return "CLOSED"
            if (time.monotonic() - self._opened_at) >= self.recovery_seconds:
                return "HALF_OPEN"
            return "OPEN"

    def reset(self) -> None:
        with self._lock:
            self._failures = 0
            self._opened_at = None


class BaseDataSourceAdapter:
    """Abstract adapter enforcing timeout, exponential retries, circuit breaker, and two-tier TTL cache."""

    provider_name: str = "BASE_ADAPTER"
    display_name: str = "Base Adapter"
    attribution: str = "CrashCare AI"
    attribution_url: str = ""
    requires_key: bool = False
    rate_limit_policy: str = "Standard bounded usage"
    user_agent: str = "CrashCareAI/1.0 (EmergencyCoordinationPlatform; non-commercial research)"

    def __init__(
        self,
        *,
        ttl_seconds: int = 600,
        timeout_seconds: float = 4.0,
        max_retries: int = 2,
        backoff_seconds: float = 0.5,
        min_request_interval_seconds: float = 0.0,
    ) -> None:
        self.ttl_seconds = ttl_seconds
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self.backoff_seconds = backoff_seconds
        self.min_request_interval_seconds = min_request_interval_seconds
        self._breaker = CircuitBreaker()
        self._mem_cache: Dict[str, Tuple[Dict[str, Any], datetime, Optional[float]]] = {}
        self._mem_lock = threading.Lock()
        self._rate_lock = threading.Lock()
        self._last_call_monotonic: float = 0.0

    def clear_runtime_state(self) -> None:
        """Reset circuit breaker, in-memory cache, and rate timer cleanly (helpful in isolated tests)."""
        self._breaker.reset()
        with self._mem_lock:
            self._mem_cache.clear()
        with self._rate_lock:
            self._last_call_monotonic = 0.0

    def _respect_rate_limit(self) -> None:
        if self.min_request_interval_seconds <= 0:
            return
        with self._rate_lock:
            elapsed = time.monotonic() - self._last_call_monotonic
            wait = self.min_request_interval_seconds - elapsed
            if wait > 0:
                time.sleep(wait)
            self._last_call_monotonic = time.monotonic()

    def _http_get_json(
        self,
        url: str,
        *,
        params: Optional[Dict[str, Any]] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> Tuple[Any, float]:
        """Execute HTTP GET with User-Agent, timeout, and exponential backoff."""
        merged_headers = {"User-Agent": self.user_agent, **(headers or {})}
        last_exc: Optional[Exception] = None
        for attempt in range(self.max_retries + 1):
            self._respect_rate_limit()
            t0 = time.perf_counter()
            try:
                with httpx.Client(timeout=self.timeout_seconds, headers=merged_headers) as client:
                    resp = client.get(url, params=params)
                latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                if resp.status_code == 429:
                    raise httpx.HTTPStatusError(
                        "HTTP 429 Too Many Requests",
                        request=resp.request,
                        response=resp,
                    )
                resp.raise_for_status()
                return resp.json(), latency_ms
            except Exception as exc:
                last_exc = exc
                if attempt < self.max_retries:
                    time.sleep(self.backoff_seconds * (2**attempt))
        raise RuntimeError(str(last_exc) if last_exc else "External HTTP request failed")

    def _record_state(
        self,
        db: Optional[Session],
        *,
        endpoint_url: str,
        status_str: str,
        succeeded: bool,
        latency_ms: Optional[float],
        cache_age_seconds: Optional[float],
        error_msg: Optional[str],
        cached_count: int = 0,
    ) -> None:
        if db is None:
            return
        now = utc_now()
        try:
            row = db.scalar(
                select(ExternalDataSourceState).where(
                    ExternalDataSourceState.provider_name == self.provider_name
                )
            )
            meta = {
                "display_name": self.display_name,
                "latency_ms": latency_ms,
                "cache_age_seconds": cache_age_seconds,
                "circuit_state": self._breaker.state_name(),
                "rate_limit_state": f"THROTTLED ({self.min_request_interval_seconds}s)"
                if self.min_request_interval_seconds > 0
                else self.rate_limit_policy,
                "requires_key": self.requires_key,
                "attribution_url": self.attribution_url,
                "ttl_seconds": self.ttl_seconds,
            }
            if row is None:
                row = ExternalDataSourceState(
                    provider_name=self.provider_name,
                    endpoint_url=endpoint_url,
                    status=status_str,
                    attribution=self.attribution,
                    last_attempt_at=now,
                    last_success_at=now if succeeded else None,
                    last_error=error_msg,
                    cached_records_count=cached_count,
                    extra_metadata=meta,
                )
                db.add(row)
            else:
                row.endpoint_url = endpoint_url
                row.status = status_str
                row.attribution = self.attribution
                row.last_attempt_at = now
                if succeeded:
                    row.last_success_at = now
                    row.last_error = None
                else:
                    row.last_error = error_msg
                if cached_count:
                    row.cached_records_count = cached_count
                row.extra_metadata = {**(row.extra_metadata or {}), **meta}
            db.commit()
        except Exception as exc:  # pragma: no cover - defensive state logging
            logger.debug("Unable to persist ExternalDataSourceState for %s: %s", self.provider_name, exc)
            db.rollback()

    def _read_cache(
        self,
        db: Optional[Session],
        cache_key: str,
    ) -> Optional[Tuple[Dict[str, Any], datetime, Optional[float], bool]]:
        """Read (payload, fetched_at, latency_ms, is_fresh) from memory then SQLite cache."""
        now = utc_now()
        with self._mem_lock:
            mem = self._mem_cache.get(cache_key)
            if mem is not None:
                payload, ts, lat_ms = mem
                age = (now - ts).total_seconds()
                return payload, ts, lat_ms, age <= self.ttl_seconds

        if db is None:
            return None
        row = db.scalar(
            select(ExternalContextCache).where(
                ExternalContextCache.provider_name == self.provider_name,
                ExternalContextCache.cache_key == cache_key,
            )
        )
        if row is None:
            return None
        ts = ensure_utc(row.fetched_at) or now
        age = (now - ts).total_seconds()
        with self._mem_lock:
            self._mem_cache[cache_key] = (row.payload, ts, row.latency_ms)
        return row.payload, ts, row.latency_ms, age <= (row.ttl_seconds or self.ttl_seconds)

    def _write_cache(
        self,
        db: Optional[Session],
        cache_key: str,
        payload: Dict[str, Any],
        *,
        status_str: str,
        latency_ms: Optional[float],
    ) -> datetime:
        now = utc_now()
        with self._mem_lock:
            self._mem_cache[cache_key] = (payload, now, latency_ms)
        if db is None:
            return now
        try:
            row = db.scalar(
                select(ExternalContextCache).where(
                    ExternalContextCache.provider_name == self.provider_name,
                    ExternalContextCache.cache_key == cache_key,
                )
            )
            if row is None:
                row = ExternalContextCache(
                    provider_name=self.provider_name,
                    cache_key=cache_key,
                    status=status_str,
                    payload=payload,
                    attribution=self.attribution,
                    ttl_seconds=self.ttl_seconds,
                    latency_ms=latency_ms,
                    error=None,
                    fetched_at=now,
                )
                db.add(row)
            else:
                row.status = status_str
                row.payload = payload
                row.ttl_seconds = self.ttl_seconds
                row.latency_ms = latency_ms
                row.error = None
                row.fetched_at = now
            db.commit()
        except Exception as exc:  # pragma: no cover
            logger.debug("Cache persist warning (%s): %s", self.provider_name, exc)
            db.rollback()
        return now

    def execute_with_cache(
        self,
        db: Optional[Session],
        *,
        cache_key: str,
        endpoint_url: str,
        method: str,
        fetcher: Callable[[], Tuple[Dict[str, Any], Optional[float]]],
        fallback_builder: Callable[[], Dict[str, Any]],
        force_refresh: bool = False,
    ) -> NormalizedResult:
        """Fetch live with circuit breaker & retries; degrade cleanly to CACHED -> STALE -> FALLBACK."""
        now = utc_now()
        cached_hit = self._read_cache(db, cache_key)

        if not force_refresh and cached_hit is not None:
            c_payload, c_ts, c_lat, is_fresh = cached_hit
            age_s = round(max(0.0, (now - c_ts).total_seconds()), 1)
            if is_fresh:
                self._record_state(
                    db,
                    endpoint_url=endpoint_url,
                    status_str="CACHED",
                    succeeded=True,
                    latency_ms=c_lat,
                    cache_age_seconds=age_s,
                    error_msg=None,
                )
                return NormalizedResult(
                    data=c_payload,
                    source=self.display_name,
                    provider_name=self.provider_name,
                    fetched_at=c_ts,
                    ttl=self.ttl_seconds,
                    status="CACHED",
                    latency_ms=c_lat,
                    from_cache=True,
                    cache_age_seconds=age_s,
                    attribution=self.attribution,
                    attribution_url=self.attribution_url,
                    method=method,
                )

        if self._breaker.allow_request():
            try:
                live_payload, lat_ms = fetcher()
                self._breaker.record_success()
                written_ts = self._write_cache(
                    db, cache_key, live_payload, status_str="LIVE", latency_ms=lat_ms
                )
                self._record_state(
                    db,
                    endpoint_url=endpoint_url,
                    status_str="LIVE",
                    succeeded=True,
                    latency_ms=lat_ms,
                    cache_age_seconds=0.0,
                    error_msg=None,
                    cached_count=1,
                )
                return NormalizedResult(
                    data=live_payload,
                    source=self.display_name,
                    provider_name=self.provider_name,
                    fetched_at=written_ts,
                    ttl=self.ttl_seconds,
                    status="LIVE",
                    latency_ms=lat_ms,
                    from_cache=False,
                    cache_age_seconds=0.0,
                    attribution=self.attribution,
                    attribution_url=self.attribution_url,
                    method=method,
                )
            except Exception as exc:
                self._breaker.record_failure()
                err_text = str(exc)
        else:
            err_text = "Circuit breaker OPEN due to repeated upstream failures."

        # Upstream failed or circuit OPEN -> serve STALE cache before FALLBACK
        if cached_hit is not None:
            c_payload, c_ts, c_lat, _ = cached_hit
            age_s = round(max(0.0, (now - c_ts).total_seconds()), 1)
            self._record_state(
                db,
                endpoint_url=endpoint_url,
                status_str="STALE",
                succeeded=False,
                latency_ms=c_lat,
                cache_age_seconds=age_s,
                error_msg=err_text,
            )
            return NormalizedResult(
                data=c_payload,
                source=self.display_name,
                provider_name=self.provider_name,
                fetched_at=c_ts,
                ttl=self.ttl_seconds,
                status="STALE",
                latency_ms=c_lat,
                from_cache=True,
                cache_age_seconds=age_s,
                attribution=self.attribution,
                attribution_url=self.attribution_url,
                method=method,
                error=err_text,
            )

        fallback_data = fallback_builder()
        self._record_state(
            db,
            endpoint_url=endpoint_url,
            status_str="FALLBACK",
            succeeded=False,
            latency_ms=None,
            cache_age_seconds=None,
            error_msg=err_text,
        )
        return NormalizedResult(
            data=fallback_data,
            source=self.display_name,
            provider_name=self.provider_name,
            fetched_at=now,
            ttl=self.ttl_seconds,
            status="FALLBACK",
            latency_ms=None,
            from_cache=False,
            cache_age_seconds=None,
            attribution=self.attribution,
            attribution_url=self.attribution_url,
            method=method,
            error=err_text,
        )
