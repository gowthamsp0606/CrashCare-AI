"""Security helpers, authorized access checks, and basic development rate limiting."""

from __future__ import annotations

import hmac
import threading
import time
from collections import defaultdict, deque
from typing import Deque, Dict, Optional

from fastapi import Depends, Header, HTTPException, Request, status

from backend.app.config import Settings, get_settings


def is_authorized_reviewer(
    x_admin_token: Optional[str],
    settings: Optional[Settings] = None,
) -> bool:
    """Return True when X-Admin-Token matches configured ADMIN_ACCESS_TOKEN."""
    active_settings = settings or get_settings()
    configured = (active_settings.admin_access_token or "").strip()
    if not configured or not x_admin_token:
        return False
    return hmac.compare_digest(x_admin_token.strip(), configured)


def require_authorized_reviewer(
    x_admin_token: Optional[str] = Header(default=None, alias="X-Admin-Token"),
    settings: Settings = Depends(get_settings),
) -> str:
    """FastAPI dependency enforcing authorization on privileged evidence endpoints."""
    configured = (settings.admin_access_token or "").strip()
    if not configured:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Privileged access is disabled because ADMIN_ACCESS_TOKEN is not configured.",
        )
    if not x_admin_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing X-Admin-Token header for authorized access.",
        )
    if not hmac.compare_digest(x_admin_token.strip(), configured):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid X-Admin-Token credential.",
        )
    return "authorized_reviewer"


class InMemoryRateLimiter:
    """Simple per-process sliding-window rate limiter (development/single-worker scope)."""

    def __init__(self, window_seconds: int = 60) -> None:
        self.window_seconds = window_seconds
        self._hits: Dict[str, Deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str, max_requests: int) -> None:
        """Record a request hit and raise HTTP 429 if limit is exceeded."""
        if max_requests <= 0:
            return
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            bucket = self._hits[key]
            while bucket and bucket[0] < cutoff:
                bucket.popleft()
            if len(bucket) >= max_requests:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Rate limit exceeded for evidence ingestion. Please retry shortly.",
                )
            bucket.append(now)

    def reset(self) -> None:
        """Clear tracked rate-limit buckets (useful for isolated tests)."""
        with self._lock:
            self._hits.clear()


ingestion_rate_limiter = InMemoryRateLimiter(window_seconds=60)


def enforce_ingestion_rate_limit(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> None:
    """Apply basic per-client IP rate limiting to ingestion endpoints."""
    client_host = request.client.host if request.client else "unknown"
    key = f"{client_host}:{request.url.path}"
    ingestion_rate_limiter.check(key=key, max_requests=settings.rate_limit_requests_per_minute)
