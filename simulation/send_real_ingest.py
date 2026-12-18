"""CLI simulator sending real-format HTTPS/MQTT/ESP32/phone JSON payloads with HMAC & Idempotency-Key.

Usage examples:
  python simulation/send_real_ingest.py --mode esp32 --base-url http://127.0.0.1:8009 --live
  python simulation/send_real_ingest.py --mode phone --lat 11.6643 --lon 78.1460 --dry-run
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import uuid
from datetime import datetime, timezone

import httpx


def build_payload(mode: str, lat: float, lon: float) -> dict:
    """Build realistic ESP32, MQTT bridge, or smartphone crash telemetry packet."""
    now_iso = datetime.now(timezone.utc).isoformat()
    if mode == "esp32":
        return {
            "device_id": "ESP32-MPU6050-SALEM-01",
            "event_timestamp": now_iso,
            "latitude": lat,
            "longitude": lon,
            "location_accuracy": 7.5,
            "acc_x": 5.4,
            "acc_y": -2.9,
            "acc_z": 1.8,
            "gyro_x": 38.0,
            "gyro_y": -22.5,
            "gyro_z": 15.0,
            "impact_magnitude": 6.45,
            "emergency_button": False,
            "battery_level": 88.0,
            "signal_strength": -64.0,
            "source_protocol": "ESP32_HTTP_POST",
            "is_simulation": True,
            "metadata": {"sensor_chip": "MPU6050+NEO6M", "firmware": "1.2.0"},
        }
    return {
        "device_id": f"{mode.upper()}-CLIENT-SALEM-01",
        "event_timestamp": now_iso,
        "latitude": lat,
        "longitude": lon,
        "location_accuracy": 12.0,
        "acc_x": 4.9,
        "acc_y": 2.1,
        "acc_z": 0.9,
        "gyro_x": 20.0,
        "gyro_y": 10.0,
        "gyro_z": -14.0,
        "impact_magnitude": 5.41,
        "emergency_button": True,
        "battery_level": 76.0,
        "signal_strength": -58.0,
        "source_protocol": "MQTT_WEBHOOK_BRIDGE" if mode == "webhook" else "PHONE_PWA",
        "is_simulation": True,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Send real-format IoT payloads to CrashCare AI ingest endpoints.")
    parser.add_argument("--mode", choices=["esp32", "phone", "webhook"], default="esp32")
    parser.add_argument("--base-url", default="http://127.0.0.1:8009")
    parser.add_argument("--lat", type=float, default=11.6643)
    parser.add_argument("--lon", type=float, default=78.1460)
    parser.add_argument("--ingest-key", default="")
    parser.add_argument("--hmac-secret", default="")
    parser.add_argument("--live", action="store_true", help="Persist into /api/v1/ingest/webhook/iot (otherwise /ingest/test)")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    payload = build_payload(args.mode, args.lat, args.lon)
    raw = json.dumps(payload).encode("utf-8")
    idem_key = f"cli-{args.mode}-{uuid.uuid4().hex[:12]}"
    headers = {
        "Content-Type": "application/json",
        "Idempotency-Key": idem_key,
    }
    if args.ingest_key:
        headers["X-Ingest-Key"] = args.ingest_key
    if args.hmac_secret:
        digest = hmac.new(args.hmac_secret.encode("utf-8"), raw, hashlib.sha256).hexdigest()
        headers["X-CrashCare-Signature"] = f"sha256={digest}"

    endpoint = "/api/v1/ingest/webhook/iot" if args.live else "/api/v1/ingest/test"
    url = f"{args.base_url.rstrip('/')}{endpoint}"

    if args.dry_run:
        print("URL:", url)
        print("Headers:", json.dumps(headers, indent=2))
        print("Payload:", json.dumps(payload, indent=2))
        return

    with httpx.Client(timeout=10.0) as client:
        resp = client.post(url, content=raw, headers=headers)
        print(f"HTTP {resp.status_code}: {resp.text}")


if __name__ == "__main__":
    main()
