"""Check backend health, database status, data-source adapters, and optional frontend availability."""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request


def fetch_json(url: str, timeout: float = 5.0) -> tuple[int, dict | str]:
    req = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            try:
                return resp.status, json.loads(raw)
            except json.JSONDecodeError:
                return resp.status, raw
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", errors="replace")


def main() -> int:
    parser = argparse.ArgumentParser(description="CrashCare AI live service health check.")
    parser.add_argument("--api", default=os.getenv("CRASHCARE_API_URL", "http://127.0.0.1:8009"))
    parser.add_argument("--frontend", default=os.getenv("CRASHCARE_FRONTEND_URL", "http://127.0.0.1:3000"))
    parser.add_argument("--skip-frontend", action="store_true")
    args = parser.parse_args()

    api_base = args.api.rstrip("/")
    ok = True

    try:
        code, health = fetch_json(f"{api_base}/health")
        print(f"[API /health] HTTP {code}: {json.dumps(health)}")
        if code != 200 or not isinstance(health, dict) or health.get("database") != "connected":
            ok = False
    except Exception as exc:
        print(f"[API /health] FAILED: {exc}", file=sys.stderr)
        return 1

    try:
        code, ds = fetch_json(f"{api_base}/api/data-sources/status")
        print(f"[API /api/data-sources/status] HTTP {code}")
        if code == 200 and isinstance(ds, dict):
            for item in ds.get("sources", []):
                print(
                    f"  - {item.get('name')}: status={item.get('status')} "
                    f"configured={item.get('configured')} latency_ms={item.get('last_latency_ms')}"
                )
        else:
            ok = False
    except Exception as exc:
        print(f"[API /api/data-sources/status] FAILED: {exc}", file=sys.stderr)
        ok = False

    if not args.skip_frontend:
        try:
            with urllib.request.urlopen(args.frontend, timeout=5.0) as resp:
                print(f"[Frontend {args.frontend}] HTTP {resp.status}")
                if resp.status >= 400:
                    ok = False
        except Exception as exc:
            print(f"[Frontend {args.frontend}] UNREACHABLE: {exc}", file=sys.stderr)
            ok = False

    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
