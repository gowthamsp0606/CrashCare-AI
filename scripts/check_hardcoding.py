"""Verify repository code hygiene: detect leaked secrets, direct public API bypasses, or clinical/safety overrides."""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

SCAN_DIRS = [
    ROOT / "backend" / "app",
    ROOT / "ai",
    ROOT / "frontend" / "src",
    ROOT / "scripts",
]

ALLOWED_EXTENSIONS = {".py", ".ts", ".tsx", ".js", ".jsx"}

SECRET_PATTERNS = [
    (re.compile(r"AIza[0-9A-Za-z\-_]{35}"), "Google API key literal"),
    (re.compile(r"\bsk-[A-Za-z0-9]{20,}\b"), "OpenAI-style secret key"),
    (re.compile(r"\bghp_[A-Za-z0-9]{20,}\b"), "GitHub personal access token"),
    (re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"), "Private key block"),
]

SAFETY_BYPASS_PATTERNS = [
    (re.compile(r"INFER_CAPABILITY_FROM_NAME\s*=\s*True"), "Capability inference from hospital name enabled"),
]

FRONTEND_EXTERNAL_API_BYPASS = [
    (re.compile(r"overpass-api\.de"), "Direct browser call to Overpass API bypassing backend adapter"),
    (re.compile(r"router\.project-osrm\.org"), "Direct browser call to OSRM bypassing backend adapter"),
    (re.compile(r"nominatim\.openstreetmap\.org"), "Direct browser call to Nominatim bypassing backend rate-limited adapter"),
    (re.compile(r"api\.open-meteo\.com"), "Direct browser call to Open-Meteo bypassing backend adapter"),
]

# Known files intentionally holding configurable Salem city fallback centroid (11.6643, 78.1460)
# after checking selectedIncident and backend region state:
APPROVED_REGION_FALLBACK_FILES = {
    "backend/app/config.py",
    "frontend/src/components/ui/TacticalCoordinateMap.tsx",
    "frontend/src/components/views/AmbulanceAllocationView.tsx",
    "frontend/src/components/views/HospitalMatchingView.tsx",
    "frontend/src/components/views/LiveIncidentsView.tsx",
    "frontend/src/components/views/OverviewView.tsx",
    "frontend/src/components/views/SettingsView.tsx",
    "frontend/src/components/views/SimulationCentreView.tsx",
    "frontend/src/components/views/WitnessReportPage.tsx",
}


def scan_file(path: Path) -> list[str]:
    issues: list[str] = []
    rel = path.relative_to(ROOT).as_posix()
    if rel == "scripts/check_hardcoding.py":
        return issues

    text = path.read_text(encoding="utf-8", errors="ignore")

    for pattern, label in SECRET_PATTERNS:
        for m in pattern.finditer(text):
            issues.append(f"{rel}: potential secret ({label}) near offset {m.start()}")

    for pattern, label in SAFETY_BYPASS_PATTERNS:
        for m in pattern.finditer(text):
            issues.append(f"{rel}: forbidden safety flag ({label})")

    if rel.startswith("frontend/src/"):
        for pattern, label in FRONTEND_EXTERNAL_API_BYPASS:
            for m in pattern.finditer(text):
                issues.append(f"{rel}: {label}")
        if rel not in APPROVED_REGION_FALLBACK_FILES and ("11.6643" in text or "78.1460" in text):
            issues.append(f"{rel}: unapproved hardcoded Salem coordinates outside region fallback registry")

    return issues


def main() -> int:
    all_issues: list[str] = []
    files_scanned = 0

    for scan_dir in SCAN_DIRS:
        if not scan_dir.exists():
            continue
        for file_path in sorted(scan_dir.rglob("*")):
            if file_path.is_file() and file_path.suffix in ALLOWED_EXTENSIONS:
                files_scanned += 1
                all_issues.extend(scan_file(file_path))

    if all_issues:
        print(f"[FAIL] Hardcoding/security audit found {len(all_issues)} issue(s):", file=sys.stderr)
        for issue in all_issues:
            print(f"  - {issue}", file=sys.stderr)
        return 1

    print(f"[PASS] Hardcoding, external-API bypass & secret hygiene check clean ({files_scanned} files scanned).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
