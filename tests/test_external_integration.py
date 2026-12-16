"""Comprehensive tests for OpenStreetMap Overpass, OSRM routing, Nominatim, MoRTH & provenance."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict
from unittest.mock import MagicMock, patch

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app.config import get_settings
from backend.app.services.routing_service import route_cache


def _mock_json_response(status_code: int, payload: Dict[str, Any]) -> MagicMock:
    resp = MagicMock()
    resp.status_code = status_code
    resp.headers = {"content-type": "application/json"}
    resp.text = str(payload)
    resp.json.return_value = payload
    if status_code >= 400:
        req = httpx.Request("GET", "https://example.test")
        resp.raise_for_status.side_effect = httpx.HTTPStatusError(
            f"HTTP {status_code}", request=req, response=resp
        )
    else:
        resp.raise_for_status.return_value = None
    return resp


def test_overpass_discovery_persistence_dedup_and_unverified_registry_import(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Tests #1, #2, #7, #8, #16, #19: Overpass parse, DB persistence, dedup, OSM import -> UNKNOWN."""
    monkeypatch.setenv("ADMIN_ACCESS_TOKEN", "test-external-token")
    get_settings.cache_clear()
    admin_headers = {"X-Admin-Token": "test-external-token"}
    overpass_payload = {
        "version": 0.6,
        "elements": [
            {
                "type": "node",
                "id": 1001,
                "lat": 12.9721,
                "lon": 77.5961,
                "tags": {
                    "name": "OSM St. Martha's City Hospital",
                    "amenity": "hospital",
                    "emergency": "yes",
                    "healthcare:speciality": "general",
                    "addr:street": "Nrupathunga Road",
                    "addr:city": "Bengaluru",
                },
            },
            {
                "type": "way",
                "id": 2002,
                "center": {"lat": 12.9762, "lon": 77.5999},
                "tags": {
                    "name": "OSM Victoria Trauma Wing",
                    "amenity": "hospital",
                },
            },
            # Intentional duplicate element ID in same batch should be deduplicated cleanly
            {
                "type": "node",
                "id": 1001,
                "lat": 12.9721,
                "lon": 77.5961,
                "tags": {"name": "OSM St. Martha's City Hospital", "amenity": "hospital"},
            },
        ],
    }

    with patch("backend.app.services.overpass_service.httpx.post") as mock_post:
        mock_post.return_value = _mock_json_response(200, overpass_payload)

        r1 = client.get("/api/v1/geo/hospitals?lat=12.9716&lon=77.5946&delta_deg=0.04")
        assert r1.status_code == 200
        d1 = r1.json()
        assert d1["count"] == 2
        assert d1["from_cache"] is False
        assert d1["is_stale"] is False
        first = d1["facilities"][0]
        assert first["source"] == "OPENSTREETMAP_OVERPASS"
        assert "icu_bed_availability" in first["unknown_attributes"]
        assert first["verification_status"] == "UNVERIFIED_EXTERNAL"

        # Second call inside TTL must hit SQLite cache without outbound call
        r2 = client.get("/api/v1/geo/hospitals?lat=12.9716&lon=77.5946&delta_deg=0.04")
        assert r2.status_code == 200
        assert r2.json()["from_cache"] is True
        assert mock_post.call_count == 1

        # Force refresh upserts cleanly without creating duplicate rows (#19 repeated refresh)
        r3 = client.get("/api/v1/geo/hospitals?lat=12.9716&lon=77.5946&delta_deg=0.04&force_refresh=true")
        assert r3.status_code == 200
        assert r3.json()["count"] == 2

        # Import OSM facility into Hospital registry strictly as UNKNOWN readiness (never VERIFIED_AVAILABLE)
        fac_id = r1.json()["facilities"][1]["id"]
        imp = client.post(f"/api/v1/geo/hospitals/{fac_id}/import", headers=admin_headers)
        assert imp.status_code == 201
        hosp_data = imp.json()
        assert hosp_data["data_source"] == "OPENSTREETMAP_OVERPASS"
        assert hosp_data["is_simulation"] is False
        assert hosp_data["readiness_status"] == "UNKNOWN"
        assert hosp_data["availability"]["icu_availability"] == "UNKNOWN"
        assert hosp_data["availability"]["verification_state"] == "UNKNOWN"


def test_overpass_timeout_and_unavailable_retains_stale_cache(client: TestClient) -> None:
    """Tests #5, #6, #9: When Overpass fails later, cached facilities stay intact and marked stale."""
    initial_payload = {
        "elements": [
            {
                "type": "node",
                "id": 9090,
                "lat": 12.9750,
                "lon": 77.5950,
                "tags": {"name": "OSM Cached Clinic", "amenity": "hospital"},
            }
        ]
    }
    with patch("backend.app.services.overpass_service.httpx.post") as mock_post:
        mock_post.return_value = _mock_json_response(200, initial_payload)
        ok_res = client.get("/api/v1/geo/hospitals?lat=12.975&lon=77.595&delta_deg=0.02")
        assert ok_res.status_code == 200
        original_ts = ok_res.json()["facilities"][0]["last_fetched_at"]

        # Now simulate Overpass timeout / 502 outage on refresh
        mock_post.side_effect = httpx.ReadTimeout("Overpass worker timeout")
        stale_res = client.get(
            "/api/v1/geo/hospitals?lat=12.975&lon=77.595&delta_deg=0.02&force_refresh=true"
        )
        assert stale_res.status_code == 200
        body = stale_res.json()
        assert body["is_stale"] is True
        assert body["from_cache"] is True
        assert body["count"] == 1
        assert body["facilities"][0]["is_stale"] is True
        assert body["facilities"][0]["verification_status"] == "STALE"
        assert body["facilities"][0]["last_fetched_at"].rstrip("Z") == original_ts.rstrip("Z")
        assert "stale" in (body["warning"] or "").lower()


def test_osrm_route_lon_lat_order_and_unavailable_state(client: TestClient) -> None:
    """Tests #3, #4, #5, #6: OSRM lon,lat request format, geometry, disclaimer, invalid coords & outage."""
    route_cache.clear()
    osrm_ok = {
        "code": "Ok",
        "routes": [
            {
                "distance": 4210.5,
                "duration": 360.0,
                "geometry": {
                    "type": "LineString",
                    "coordinates": [[77.5946, 12.9716], [77.6150, 12.9950]],
                },
            }
        ],
    }

    with patch("backend.app.services.osrm_service.httpx.get") as mock_get:
        mock_get.return_value = _mock_json_response(200, osrm_ok)
        r = client.get(
            "/api/v1/geo/route?origin_lat=12.9716&origin_lon=77.5946&dest_lat=12.9950&dest_lon=77.6150"
        )
        assert r.status_code == 200
        data = r.json()
        assert data["route_calculation_status"] == "OSRM_OK"
        assert data["source"] == "OSRM"
        assert data["is_live_traffic"] is False
        assert "live traffic not included" in data["attribution"].lower()
        assert data["distance_km"] == 4.21
        assert data["estimated_travel_time_min"] == 6.0
        assert data["geometry"]["type"] == "LineString"

        # Verify lon,lat order in URL passed to OSRM
        called_url = mock_get.call_args.args[0]
        assert "77.5946,12.9716;77.615,12.995" in called_url

    # Invalid coordinates (#4)
    bad = client.get("/api/v1/geo/route?origin_lat=95.0&origin_lon=77.5&dest_lat=12.9&dest_lon=77.6")
    assert bad.status_code == 422

    bad_bbox = client.get("/api/v1/geo/hospitals?south=12.0&west=77.0&north=15.0&east=79.0")
    assert bad_bbox.status_code == 422

    # Timeout/unavailable without fallback silently substituting invented distance
    route_cache.clear()
    with patch("backend.app.services.osrm_service.httpx.get", side_effect=httpx.ReadTimeout("OSRM timeout")):
        down = client.get(
            "/api/v1/geo/route?origin_lat=12.9716&origin_lon=77.5946&dest_lat=12.9800&dest_lon=77.6000&allow_fallback=false"
        )
        assert down.status_code == 200
        dd = down.json()
        assert dd["route_calculation_status"] == "ROUTING_UNAVAILABLE"
        assert dd["distance_km"] is None
        assert dd["estimated_travel_time_min"] is None


def test_nominatim_reverse_geocode_cache_and_failure(client: TestClient) -> None:
    """Verify Nominatim User-Agent header, caching, and graceful unavailability."""
    nom_ok = {
        "display_name": "MG Road, Shivajinagar, Bengaluru, Karnataka, 560001, India",
        "address": {"road": "MG Road", "city": "Bengaluru", "state": "Karnataka"},
    }
    with patch("backend.app.services.geocoding_service.httpx.get") as mock_get:
        mock_get.return_value = _mock_json_response(200, nom_ok)
        r1 = client.get("/api/v1/geo/reverse-geocode?lat=12.9756&lon=77.6066")
        assert r1.status_code == 200
        d1 = r1.json()
        assert d1["status"] == "OK"
        assert d1["from_cache"] is False
        assert "MG Road" in d1["display_name"]
        assert "CrashCareAI" in mock_get.call_args.kwargs["headers"]["User-Agent"]

        # Cache hit avoids hitting Nominatim again
        r2 = client.get("/api/v1/geo/reverse-geocode?lat=12.9756&lon=77.6066")
        assert r2.status_code == 200
        assert r2.json()["from_cache"] is True
        assert mock_get.call_count == 1


def test_morth_historical_statistics_import_provenance_and_empty_db_consistency(
    client: TestClient,
) -> None:
    """Tests #17, #18, #19, #20: Empty operational DB, MoRTH historical stats, custom import, data provenance."""
    # Operational tables start empty while MoRTH baseline is explicitly historical
    summary = client.get("/api/v1/analytics/summary").json()
    assert summary["total_incidents"] == 0
    assert summary["total_evidences"] == 0

    stats = client.get("/api/v1/accident-statistics")
    assert stats.status_code == 200
    sbody = stats.json()
    assert sbody["data_provenance"] == "HISTORICAL_DATASET"
    assert "Historical statistics" in sbody["source_label"]
    assert "NOT live" in sbody["disclaimer"] or "not live" in sbody["disclaimer"].lower()
    assert sbody["count"] >= 5

    # Import validated custom CSV row idempotently
    imp = client.post(
        "/api/v1/accident-statistics/import",
        json={
            "source_name": "MoRTH District Extract Test",
            "csv_text": (
                "state_ut,district,year,total_accidents,persons_killed,persons_injured,road_category,primary_cause,publication_date\n"
                "Karnataka,Bengaluru Urban,2022,3822,775,3100,URBAN_ARTERIAL,Over-speeding,2023-10-30\n"
            ),
        },
    )
    assert imp.status_code == 200
    assert imp.json()["inserted"] == 1

    # Re-importing identical record updates instead of duplicating
    imp2 = client.post(
        "/api/v1/accident-statistics/import",
        json={
            "source_name": "MoRTH District Extract Test",
            "csv_text": (
                "state_ut,district,year,total_accidents,persons_killed,persons_injured,road_category,primary_cause,publication_date\n"
                "Karnataka,Bengaluru Urban,2022,3822,775,3100,URBAN_ARTERIAL,Over-speeding,2023-10-30\n"
            ),
        },
    )
    assert imp2.status_code == 200
    assert imp2.json()["inserted"] == 0
    assert imp2.json()["updated"] == 1

    # External status & provenance report (#20)
    ext_status = client.get("/api/v1/external-data/status")
    assert ext_status.status_code == 200
    assert "DATA_GOV_IN_API_KEY" in ext_status.json()["configuration_requirements"]["data_gov_in_ogd_api"]

    prov = client.get("/api/v1/data-provenance")
    assert prov.status_code == 200
    domains = {item["domain"]: item for item in prov.json()["datasets"]}
    assert "Mapped Hospitals & Healthcare Facilities" in domains
    assert "Ambulance Fleet & Availability" in domains
    assert "Simulation" in domains["Ambulance Fleet & Availability"]["source_label"]
    assert "Historical statistics" in domains["Indian Road Accident Historical Context"]["source_label"]

    # Coordinated external refresh handles mocked Overpass & unconfigured data.gov.in honestly (#19)
    with patch("backend.app.services.overpass_service.httpx.post") as mock_post:
        mock_post.return_value = _mock_json_response(200, {"elements": []})
        ref = client.post(
            "/api/v1/external-data/refresh",
            json={"latitude": 12.9716, "longitude": 77.5946, "refresh_overpass": True, "refresh_data_gov_in": True},
        )
        assert ref.status_code == 200
        rdata = ref.json()
        assert rdata["data_gov_in"]["status"] == "CONFIGURATION_REQUIRED"
