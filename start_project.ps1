<#
.SYNOPSIS
    Starts the FastAPI backend and React frontend for the
    India Real-Time Airfare Price Index project.

.DESCRIPTION
    1. Activates the Python virtual environment.
    2. Seeds historical data if the DB is empty.
    3. Launches the FastAPI backend in a new terminal window.
    4. Launches the React dev server (npm run dev) in another window.

.USAGE
    .\start_project.ps1

    Optional flags:
      -BackendOnly    Start only the FastAPI backend
      -FrontendOnly   Start only the React dev server
      -NoBrowser      Do not auto-open the browser
#>

param(
    [switch]$BackendOnly,
    [switch]$FrontendOnly,
    [switch]$NoBrowser
)

$Root     = $PSScriptRoot
$Venv     = Join-Path $Root "venv\Scripts\Activate.ps1"
$Python   = Join-Path $Root "venv\Scripts\python.exe"
$Frontend = Join-Path $Root "frontend"

Write-Host ""
Write-Host "==========================================" -ForegroundColor Cyan
Write-Host "  India Real-Time Airfare Price Index" -ForegroundColor Cyan
Write-Host "  Project Launcher" -ForegroundColor Cyan
Write-Host "==========================================" -ForegroundColor Cyan
Write-Host ""

# ── Verify venv ───────────────────────────────────────────────────────────────
if (-not (Test-Path $Venv)) {
    Write-Host "[ERROR] Virtual environment not found at: $Venv" -ForegroundColor Red
    Write-Host "        Run:  python -m venv venv" -ForegroundColor Yellow
    Write-Host "        Then: .\venv\Scripts\pip install -r requirements.txt" -ForegroundColor Yellow
    exit 1
}

# ── Seed DB if empty ──────────────────────────────────────────────────────────
if (-not $FrontendOnly) {
    Write-Host "[1/3] Checking database..." -ForegroundColor Blue
    $env:PYTHONPATH = $Root
    $ObsCount = & $Python -c @"
from database.db import SessionLocal, init_db
from database.models import FareObservation
from sqlalchemy import func
init_db()
db = SessionLocal()
n = db.query(func.count(FareObservation.id)).scalar() or 0
db.close()
print(n)
"@ 2>$null

    if ([int]$ObsCount -lt 100) {
        Write-Host "    DB appears empty ($ObsCount rows). Running fast seeder..." -ForegroundColor Yellow
        & $Python database/seed_history.py --days 30 2>&1 | Out-Null
        & $Python database/fast_seed_index.py 2>&1 | Out-Null
        Write-Host "    Seeding complete." -ForegroundColor Green
    } else {
        Write-Host "    DB OK ($ObsCount fare observations found)." -ForegroundColor Green
    }
}

# ── Start FastAPI backend ─────────────────────────────────────────────────────
if (-not $FrontendOnly) {
    Write-Host "[2/3] Starting FastAPI backend on http://127.0.0.1:8000 ..." -ForegroundColor Blue
    Start-Process powershell -ArgumentList @(
        "-NoExit",
        "-Command",
        "cd '$Root'; `$env:PYTHONPATH='$Root'; & '$Venv'; uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000"
    ) -WindowStyle Normal
    Start-Sleep -Seconds 2
}

# ── Start React frontend ──────────────────────────────────────────────────────
if (-not $BackendOnly) {
    Write-Host "[3/3] Starting React dev server on http://localhost:5173 ..." -ForegroundColor Blue
    Start-Process powershell -ArgumentList @(
        "-NoExit",
        "-Command",
        "cd '$Frontend'; npm run dev"
    ) -WindowStyle Normal
    Start-Sleep -Seconds 2
}

# ── Open browser ──────────────────────────────────────────────────────────────
if (-not $NoBrowser -and -not $BackendOnly) {
    Write-Host "Opening dashboard in browser..." -ForegroundColor Cyan
    Start-Sleep -Seconds 3
    Start-Process "http://localhost:5173"
}

Write-Host ""
Write-Host "===========================================" -ForegroundColor Green
Write-Host "  Services started!" -ForegroundColor Green
Write-Host ""
Write-Host "  Dashboard  : http://localhost:5173" -ForegroundColor Cyan
Write-Host "  API        : http://127.0.0.1:8000" -ForegroundColor Cyan
Write-Host "  API Docs   : http://127.0.0.1:8000/docs" -ForegroundColor Cyan
Write-Host "===========================================" -ForegroundColor Green
Write-Host ""
Write-Host "Press Ctrl+C in each terminal window to stop." -ForegroundColor DarkGray
