#!/usr/bin/env bash
set -euo pipefail

echo "[CrashCare AI] Setting up Python virtual environment and frontend dependencies..."
python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r backend/requirements.txt

if [ ! -f .env ]; then
  cp .env.example .env
  echo "[CrashCare AI] Created .env from .env.example"
fi

pushd frontend >/dev/null
npm ci
popd >/dev/null

echo "[CrashCare AI] Setup complete."
echo "Run backend : .venv/bin/python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8009"
echo "Run frontend: cd frontend && npm run dev"
