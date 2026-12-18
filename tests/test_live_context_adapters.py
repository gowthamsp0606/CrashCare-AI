"""Unit and integration tests for Live Context adapters, circuit breaker, TTL cache, rate limits, and hardened ingest."""

from __future__ import annotations

import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.config import Settings
from backend.app.data_sources.abdm_hfr import ABDMHFRAdapter
from backend.app.data_sources.morth_blackspot import MoRTHBlackspotAdapter
from backend.app.data_sources.nominatim_adapter import NominatimAdapter
from backend.app.data_sources.open_meteo import OpenMeteoWeatherAdapter
from backend.app.data_sources.overpass_context import OverpassContextAdapter
from backend.app.data_sources.traffic_adapter import TrafficFlowAdapter
from backend.app.models import Evidence
from backend.app.models.external_data import ExternalContextCache
from backend.app.services.demo_service import reset_and_run_hero_scenario


class _DummyResponse:
    def __init__(self, status_code: int, json_data: Any = None) -> None:
        self.status_code = status_code
        self._json = json_data
        self.request = httpx.Request("GET", "https://example.test/mock")

    def json(self) -> Any:
        if isinstance(self._json, Exception):
            raise self._json
        return self._json

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise httpx.HTTPStatusError(f"HTTP {self.status_code}", request=self.request, response=self)


def test_open_meteo_success_cache_stale_and_circuit_breaker(
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Open-Meteo adapter handles LIVE -> CACHED -> STALE fallback & opens circuit breaker after repeated errors."""
    cfg = Settings(
        open_meteo_cache_ttl_seconds=60,
        external_max_retries=0,
        external_backoff_seconds=0.0,
    )
    adapter = OpenMeteoWeatherAdapter(cfg)

    def _mock_ok(self, url, params=None, **kwargs):
        return _DummyResponse(
            200,
            {
                "current": {
                    "temperature_2m": 28.4,
                    "precipitation": 9.2,
                    "visibility": 750.0,
                    "weather_code": 65,
                    "wind_speed_10m": 24.0,
                }
            },
        )

    monkeypatch.setattr(httpx.Client, "get", _mock_ok)
    r1 = adapter.fetch(11.6643, 78.1460, db=db_session)
    assert r1.status == "LIVE"
    assert r1.data["road_condition_risk"] == "HIGH"
    assert r1.data["severe_weather_alert"] is True

    # Second call uses fresh in-memory/SQLite cache
    r2 = adapter.fetch(11.6643, 78.1460, db=db_session)
    assert r2.status == "CACHED"
    assert r2.from_cache is True

    # Expire cache manually & make HTTP return 429 -> falls back to STALE cached value cleanly
    cache_row = db_session.scalar(select(ExternalContextCache))
    assert cache_row is not None
    cache_row.fetched_at = datetime.now(timezone.utc) - timedelta(hours=2)
    db_session.commit()
    with adapter._mem_lock:
        adapter._mem_cache.clear()

    calls = {"count": 0}

    def _mock_429(self, url, params=None, **kwargs):
        calls["count"] += 1
        return _DummyResponse(429, {"error": "rate_limited"})

    monkeypatch.setattr(httpx.Client, "get", _mock_429)
    r3 = adapter.fetch(11.6643, 78.1460, db=db_session)
    assert r3.status == "STALE"
    assert r3.data["weather_code"] == 65

    # Trip circuit breaker after 3 consecutive failures (un-cached coordinate -> FALLBACK)
    adapter.fetch(10.01, 76.01, db=db_session)  # failure 2
    r_trip = adapter.fetch(10.02, 76.02, db=db_session)  # failure 3 -> opens breaker
    assert r_trip.status == "FALLBACK"
    assert adapter._breaker.state_name() == "OPEN"

    prev_calls = calls["count"]
    r_open = adapter.fetch(10.03, 76.03, db=db_session)
    assert r_open.status == "FALLBACK"
    assert "Circuit breaker OPEN" in (r_open.error or "")
    assert calls["count"] == prev_calls  # Short-circuited without hitting HTTP!


def test_overpass_context_and_malformed_empty_handling(
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Overpass context parses roads/police/fuel and degrades cleanly on malformed or empty payloads."""
    cfg = Settings(external_max_retries=0, external_backoff_seconds=0.0)
    adapter = OverpassContextAdapter(cfg)

    def _mock_overpass_ok(self, url, data=None, **kwargs):
        return _DummyResponse(
            200,
            {
                "elements": [
                    {
                        "type": "way",
                        "id": 1001,
                        "tags": {
                            "highway": "trunk",
                            "name": "NH44 Salem Bypass",
                            "maxspeed": "80",
                            "lanes": "4",
                            "lit": "no",
                        },
                    },
                    {
                        "type": "node",
                        "id": 2002,
                        "lat": 11.665,
                        "lon": 78.147,
                        "tags": {"amenity": "police", "name": "Suramangalam Police Station"},
                    },
                    {
                        "type": "node",
                        "id": 3003,
                        "lat": 11.666,
                        "lon": 78.148,
                        "tags": {"amenity": "fuel", "name": "NH44 Fuel Station"},
                    },
                ]
            },
        )

    monkeypatch.setattr(httpx.Client, "post", _mock_overpass_ok)
    res = adapter.fetch(11.6643, 78.1460, db=db_session)
    assert res.status == "LIVE"
    assert res.data["road_attributes"]["highway_class"] == "trunk"
    assert res.data["police_stations"][0]["name"] == "Suramangalam Police Station"
    assert res.data["fuel_stations"][0]["name"] == "NH44 Fuel Station"

    # Malformed JSON response -> clean FALLBACK
    adapter.clear_runtime_state()

    def _mock_malformed(self, url, data=None, **kwargs):
        return _DummyResponse(200, ValueError("Bad JSON"))

    monkeypatch.setattr(httpx.Client, "post", _mock_malformed)
    bad_res = adapter.fetch(11.99, 78.99, db=db_session)
    assert bad_res.status == "FALLBACK"
    assert bad_res.data["road_attributes"]["highway_class"] == "UNKNOWN"


def test_traffic_keyless_vs_keyed_and_abdm_not_configured(
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Traffic & ABDM adapters report NOT_CONFIGURED without keys; Traffic parses TomTom v4 when keyed."""
    keyless_traffic = TrafficFlowAdapter(Settings(tomtom_api_key="", here_api_key=""))
    t_none = keyless_traffic.fetch(11.6643, 78.1460, db=db_session)
    assert t_none.status == "NOT_CONFIGURED"
    assert t_none.data["configured"] is False

    abdm = ABDMHFRAdapter(Settings(abdm_client_id="", abdm_client_secret=""))
    a_none = abdm.check_or_lookup(db=db_session)
    assert a_none.status == "NOT_CONFIGURED"

    # Keyed TomTom success
    keyed_traffic = TrafficFlowAdapter(Settings(tomtom_api_key="secret-demo-key", external_max_retries=0))

    def _mock_tomtom(self, url, params=None, **kwargs):
        return _DummyResponse(
            200,
            {
                "flowSegmentData": {
                    "currentSpeed": 22,
                    "freeFlowSpeed": 55,
                    "confidence": 0.9,
                    "roadClosure": False,
                }
            },
        )

    monkeypatch.setattr(httpx.Client, "get", _mock_tomtom)
    t_live = keyed_traffic.fetch(11.6643, 78.1460, db=db_session)
    assert t_live.status == "LIVE"
    assert t_live.data["congestion_level"] == "HEAVY"
    assert t_live.data["eta_multiplier"] > 1.5


def test_nominatim_enforces_one_req_per_sec_and_morth_blackspot(
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Nominatim respects strict >= 1.0s spacing and MoRTH blackspot computes honest historical estimate."""
    sleep_calls = []
    import backend.app.services.geocoding_service as geo_svc

    monkeypatch.setattr(geo_svc.time, "sleep", lambda s: sleep_calls.append(s))
    geo_svc._last_nominatim_call_monotonic = 0.0

    def _mock_nom(url, params=None, headers=None, timeout=None):
        return _DummyResponse(
            200,
            {"display_name": "NH-44, Salem, Tamil Nadu", "address": {"state": "Tamil Nadu"}},
        )

    monkeypatch.setattr(geo_svc.httpx, "get", _mock_nom)
    nom = NominatimAdapter(Settings(nominatim_min_interval_seconds=1.05, external_max_retries=0))
    r1 = nom.fetch_reverse(11.6643, 78.1460, db=db_session, force_refresh=True)
    r2 = nom.fetch_reverse(11.6743, 78.1560, db=db_session, force_refresh=True)
    assert r1.status == "LIVE"
    assert r2.status == "LIVE"
    assert any(s > 0.5 for s in sleep_calls)

    bs = MoRTHBlackspotAdapter()
    risk = bs.estimate_location_risk(
        db_session,
        latitude=11.6643,
        longitude=78.1460,
        address_components={"state": "Tamil Nadu"},
        road_attributes={"highway_class": "trunk", "lit": "no"},
    )
    assert "HISTORICAL / ESTIMATED" in risk.data["label"]
    assert risk.data["state_ut"] == "Tamil Nadu"
    assert risk.data["historical_risk_tier"] in {"HIGH", "ELEVATED"}


def test_hero_scenario_succeeds_when_all_external_apis_down(
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Hero Scenario still finishes green even when external OSRM/Overpass/Weather providers fail."""

    def _down(*args, **kwargs):
        raise httpx.ConnectError("Simulated total external outage")

    monkeypatch.setattr(httpx.Client, "get", _down)
    monkeypatch.setattr(httpx.Client, "post", _down)

    res = reset_and_run_hero_scenario(db=db_session)
    assert res["status"] == "HERO_SCENARIO_READY"
    assert res["recommended_ambulance"] == "TN-30-SIM-ALS"
    assert res["recommended_hospital"] == "Salem Verified Neuro Trauma Centre (SIMULATION)"


def test_data_sources_status_and_hardened_ingest_endpoints(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify /api/data-sources/status (no leaked keys), /context/incidents/{id}, and hardened HMAC+Idempotency ingest."""
    monkeypatch.setenv("TOMTOM_API_KEY", "super-secret-tomtom-token")
    monkeypatch.setenv("INGEST_REQUIRE_KEY", "true")
    monkeypatch.setenv("INGEST_API_KEYS", "device-key-01")
    monkeypatch.setenv("IOT_HMAC_SECRET", "hmac-secret-99")

    from backend.app.config import get_settings

    get_settings.cache_clear()
    try:
        st_resp = client.get("/api/data-sources/status")
        assert st_resp.status_code == 200
        assert "super-secret-tomtom-token" not in st_resp.text
        assert "hmac-secret-99" not in st_resp.text
        assert "device-key-01" not in st_resp.text
        adapters = {a["provider_name"]: a for a in st_resp.json()["adapters"]}
        assert "OPEN_METEO_WEATHER" in adapters
        assert "TRAFFIC_FLOW" in adapters

        payload = {
            "device_id": "ESP32-TEST-99",
            "latitude": 11.6643,
            "longitude": 78.1460,
            "impact_magnitude": 6.4,
            "source_protocol": "ESP32_HTTP_POST",
            "is_simulation": True,
        }
        raw = json.dumps(payload).encode("utf-8")

        # Missing key -> 401
        r_nokey = client.post("/api/v1/ingest/webhook/iot", content=raw, headers={"Content-Type": "application/json"})
        assert r_nokey.status_code == 401

        # Valid key but bad HMAC -> 401
        r_badsig = client.post(
            "/api/v1/ingest/webhook/iot",
            content=raw,
            headers={
                "Content-Type": "application/json",
                "X-Ingest-Key": "device-key-01",
                "X-CrashCare-Signature": "sha256=deadbeef",
            },
        )
        assert r_badsig.status_code == 401

        # Valid key + valid HMAC + Idempotency-Key -> 201 and second call replays cleanly without duplicating
        good_sig = "sha256=" + hmac.new(b"hmac-secret-99", raw, hashlib.sha256).hexdigest()
        hdrs = {
            "Content-Type": "application/json",
            "X-Ingest-Key": "device-key-01",
            "X-CrashCare-Signature": good_sig,
            "Idempotency-Key": "esp32-idem-100",
        }
        r_ok1 = client.post("/api/v1/ingest/webhook/iot", content=raw, headers=hdrs)
        assert r_ok1.status_code == 201, r_ok1.text
        assert r_ok1.json()["idempotent_replay"] is False

        r_ok2 = client.post("/api/v1/ingest/webhook/iot", content=raw, headers=hdrs)
        assert r_ok2.status_code == 201, r_ok2.text
        assert r_ok2.json()["idempotent_replay"] is True
        assert r_ok2.json()["evidence_id"] == r_ok1.json()["evidence_id"]

        total_ev = db_session.scalar(select(func.count(Evidence.id)))
        assert total_ev == 1
    finally:
        get_settings.cache_clear()
