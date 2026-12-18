"""Reset and execute the CrashCare AI Hero Scenario (Salem NH-44)."""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request


def run_via_http(base_url: str, token: str) -> dict:
    url = f"{base_url.rstrip('/')}/api/v1/simulation/hero/reset"
    req = urllib.request.Request(
        url,
        data=b"{}",
        method="POST",
        headers={
            "Content-Type": "application/json",
            "X-Admin-Token": token,
        },
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def run_offline() -> dict:
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))

    from fastapi.testclient import TestClient
    from backend.app.config import get_settings
    from backend.app.main import app

    token = get_settings().admin_access_token or "crashcare-demo-token"
    with TestClient(app) as client:
        resp = client.post("/api/v1/simulation/hero/reset", headers={"X-Admin-Token": token})
        resp.raise_for_status()
        return resp.json()


def main() -> int:
    parser = argparse.ArgumentParser(description="Reset and run the CrashCare AI Hero Scenario.")
    parser.add_argument(
        "--url",
        default=os.getenv("CRASHCARE_API_URL", "http://127.0.0.1:8009"),
        help="Backend base URL (default: http://127.0.0.1:8009)",
    )
    parser.add_argument(
        "--token",
        default=os.getenv("ADMIN_ACCESS_TOKEN", "crashcare-demo-token"),
        help="Admin access token",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Run in-process using FastAPI TestClient instead of HTTP",
    )
    args = parser.parse_args()

    try:
        if args.offline:
            payload = run_offline()
        else:
            try:
                payload = run_via_http(args.url, args.token)
            except (urllib.error.URLError, ConnectionRefusedError):
                print(
                    f"[INFO] Live server not reachable at {args.url}; falling back to offline FastAPI TestClient...",
                    file=sys.stderr,
                )
                payload = run_offline()
    except Exception as exc:
        print(f"[FAIL] Hero scenario reset failed: {exc}", file=sys.stderr)
        return 1

    print(json.dumps(payload, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
