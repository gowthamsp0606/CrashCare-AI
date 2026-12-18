$ErrorActionPreference = "Stop"

Write-Host "[CrashCare AI] Setting up Python virtual environment and frontend dependencies..."
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\pip.exe install -r backend\requirements.txt

if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host "[CrashCare AI] Created .env from .env.example"
}

Push-Location frontend
npm ci
Pop-Location

Write-Host "[CrashCare AI] Setup complete."
Write-Host "Run backend : .\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8009"
Write-Host "Run frontend: cd frontend; npm run dev"
