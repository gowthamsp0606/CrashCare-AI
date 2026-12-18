"""Optional ABDM Health Facility Registry (HFR) adapter (strictly non-diagnostic identity enrichment)."""

from __future__ import annotations

from typing import Optional

from sqlalchemy.orm import Session

from backend.app.config import Settings, get_settings
from backend.app.data_sources.base import BaseDataSourceAdapter, NormalizedResult, utc_now


class ABDMHFRAdapter(BaseDataSourceAdapter):
    """ABDM Health Facility Registry adapter requiring approved sandbox credentials (sandbox.abdm.gov.in).

    Only enriches facility identity/address/contact when configured; never infers ICU/trauma readiness.
    """

    provider_name = "ABDM_HFR"
    display_name = "ABDM Health Facility Registry"
    attribution = "Ayushman Bharat Digital Mission (ABDM) HFR — identity metadata only"
    attribution_url = "https://sandbox.abdm.gov.in/"
    requires_key = True
    rate_limit_policy = "Requires NHA sandbox Client ID/Secret & approved bridge URL"

    def __init__(self, settings: Optional[Settings] = None) -> None:
        cfg = settings or get_settings()
        super().__init__(ttl_seconds=86400, timeout_seconds=5.0)
        self.cfg = cfg

    def check_or_lookup(self, *, db: Optional[Session] = None) -> NormalizedResult:
        now = utc_now()
        has_creds = bool(self.cfg.abdm_client_id.strip() and self.cfg.abdm_client_secret.strip())
        if not has_creds:
            self._record_state(
                db,
                endpoint_url=self.cfg.abdm_sandbox_base_url,
                status_str="NOT_CONFIGURED",
                succeeded=False,
                latency_ms=None,
                cache_age_seconds=None,
                error_msg=(
                    "ABDM_CLIENT_ID/ABDM_CLIENT_SECRET not configured. No unauthenticated public "
                    "ABDM HFR endpoint exists; OSM Overpass remains active for facility discovery."
                ),
            )
            return NormalizedResult(
                data={
                    "configured": False,
                    "facilities": [],
                    "note": "ABDM HFR requires sandbox organization credentials (sandbox.abdm.gov.in); using OSM Overpass only.",
                },
                source=self.display_name,
                provider_name=self.provider_name,
                fetched_at=now,
                ttl=self.ttl_seconds,
                status="NOT_CONFIGURED",
                attribution=self.attribution,
                attribution_url=self.attribution_url,
                method="POST /gateway/v0.5/sessions (ABDM organization OAuth2, identity-only)",
            )

        return NormalizedResult(
            data={
                "configured": True,
                "facilities": [],
                "note": "ABDM credentials present; ready for authorized facility directory identity sync.",
            },
            source=self.display_name,
            provider_name=self.provider_name,
            fetched_at=now,
            ttl=self.ttl_seconds,
            status="CACHED",
            attribution=self.attribution,
            attribution_url=self.attribution_url,
            method="ABDM Gateway HFR identity lookup (never clinical readiness)",
        )
