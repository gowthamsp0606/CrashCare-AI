# Contributing to CrashCare AI

Thank you for contributing to **CrashCare AI**.

## Core Engineering & Safety Rules

Every pull request must preserve the project's epistemic and clinical-safety invariants:

1. **No Autonomous Diagnosis or Auto-Dispatch**: AI outputs remain advisory; unmeasured patient vitals stay `UNKNOWN`, and dispatch/hospital selection requires human review (`AuditLog`).
2. **Epistemic Separation**: Keep `Confirmed`, `Witness-Reported`, `Sensor-Reported`, `AI-Inferred`, and `Conflicting` signals visibly separate.
3. **Never Infer Clinical Readiness from Names or Locations**: Hospital capabilities must come from verified registry records within their freshness TTL (`1800s` default), never guessed from OpenStreetMap tags or facility names.
4. **Honest Labeling**: Simulated fixtures carry `is_simulation=true` / `SIMULATION`; historical data cites MoRTH 2022 provenance; live external adapters expose `LIVE / CACHED / FALLBACK` provenance.
5. **No Secrets or Runtime Binaries**: Never commit `.env`, API keys, `.db` files, `.pt` model weights, or build artifacts (`node_modules`, `.next`, `.venv`).

## Local Verification Checklist

Before pushing changes, run:

```bash
# Backend unit & integration tests (offline-safe, uses TestClient/mocks)
python -m pytest -v

# Frontend static typecheck & production build
cd frontend && npm run typecheck && npm run build && cd ..

# Hardcoding & epistemic safety check
python scripts/check_hardcoding.py

# README / documentation integrity check
python scripts/check_readme.py
```

## Branch & Commit Style

- Keep commits focused and descriptive (`feat:`, `fix:`, `docs:`, `chore:`).
- Ensure GitHub Actions CI passes across backend pytest, frontend build, hardcoding check, and README verification.
