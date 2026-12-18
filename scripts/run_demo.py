"""Execute the repeatable CrashCare AI end-to-end Hero Scenario verification."""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path


def run_demo_http(base_url: str, token: str) -> dict:
    base = base_url.rstrip("/")
    headers = {"Content-Type": "application/json", "X-Admin-Token": token}

    req = urllib.request.Request(f"{base}/api/v1/simulation/hero/reset", data=b"{}", method="POST", headers=headers)
    with urllib.request.urlopen(req, timeout=30) as resp:
        hero = json.loads(resp.read().decode("utf-8"))

    inc_id = hero["hero_incident_id"]
    with urllib.request.urlopen(urllib.request.Request(f"{base}/api/v1/dispatch/incidents/{inc_id}/recommendation", headers=headers), timeout=15) as r:
        amb = json.loads(r.read().decode("utf-8"))
    with urllib.request.urlopen(urllib.request.Request(f"{base}/api/v1/hospital-matching/incidents/{inc_id}/recommendation", headers=headers), timeout=15) as r:
        hosp = json.loads(r.read().decode("utf-8"))

    return {"mode": "http", "hero": hero, "ambulance": amb, "hospital": hosp}


def run_demo_offline() -> dict:
    root = Path(__file__).resolve().parents[1]
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))

    from fastapi.testclient import TestClient
    from backend.app.config import get_settings
    from backend.app.main import app

    token = get_settings().admin_access_token or "crashcare-demo-token"
    headers = {"X-Admin-Token": token}
    with TestClient(app) as client:
        hero_resp = client.post("/api/v1/simulation/hero/reset", headers=headers)
        hero_resp.raise_for_status()
        hero = hero_resp.json()
        inc_id = hero["hero_incident_id"]
        amb = client.get(f"/api/v1/dispatch/incidents/{inc_id}/recommendation", headers=headers).json()
        hosp = client.get(f"/api/v1/hospital-matching/incidents/{inc_id}/recommendation", headers=headers).json()
        return {"mode": "offline-testclient", "hero": hero, "ambulance": amb, "hospital": hosp}


def main() -> int:
    parser = argparse.ArgumentParser(description="Run CrashCare AI end-to-end Hero Scenario demo.")
    parser.add_argument("--url", default=os.getenv("CRASHCARE_API_URL", "http://127.0.0.1:8009"))
    parser.add_argument("--token", default=os.getenv("ADMIN_ACCESS_TOKEN", "crashcare-demo-token"))
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()

    if args.offline:
        out = run_demo_offline()
    else:
        try:
            out = run_demo_http(args.url, args.token)
        except (urllib.error.URLError, ConnectionRefusedError):
            print(f"[INFO] Server unavailable at {args.url}; running offline via FastAPI TestClient.", file=sys.stderr)
            out = run_demo_offline()

    hero = out["hero"]
    print(f"=== CrashCare AI Hero Demo ({out['mode']}) ===")
    print(f"Hero Incident ID          : #{hero.get('hero_incident_id')}")
    print(f"Recommended Ambulance     : {hero.get('recommended_ambulance')}")
    print(f"Excluded Closer Unit      : {hero.get('excluded_closer_ambulance')}")
    print(f"Recommended Hospital      : {hero.get('recommended_hospital')}")
    print(f"Hospital Pre-Alert Status : {hero.get('pre_alert_status')}")
    print(f"Handover Packet ID        : {hero.get('handover_id')} ({hero.get('hospital_handover_status')})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
