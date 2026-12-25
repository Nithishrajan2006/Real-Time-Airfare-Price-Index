# ✈ India Real-Time Airfare Price Index

A full-stack analytics platform that searches **live Indian domestic flights via Google Flights (SerpApi)** across **127 verified Indian commercial airports**, persists validated one-way observations to SQLite (WAL mode), compares live fares against historical baselines for equivalent travel conditions, computes a **classic Laspeyres composite & route-level price index**, and visualises everything on a React/TypeScript dashboard.

> **College Project** — All 7 modules implemented and **196 backend tests pass** (`pytest tests/ -q`). Live flight search uses Google Flights (SerpApi) when `SERPAPI_API_KEY` is configured in root `.env`; historical index charts and analytics clearly remain labelled as stored historical / sample data until multi-day live history accumulates.

---

## Quick Start (One Command)

```powershell
# Windows PowerShell — starts everything automatically
.\start_project.ps1
```

This script:
1. Verifies the Python virtual environment
2. Seeds 30 days of historical sample data if the database is empty
3. Starts the FastAPI backend on **http://127.0.0.1:8000**
4. Starts the React dev server on **http://localhost:5173**
5. Opens the dashboard in your browser

---

## Manual Setup

### Prerequisites
- Python 3.11+ (tested on 3.14)
- Node.js 18+ and npm
- Optional: A SerpApi API key (`SERPAPI_API_KEY`) in root `.env` for live Google Flights offers

### Step 1 — Python environment

```powershell
cd D:\New-airfare-price-index
python -m venv venv
.\venv\Scripts\Activate.ps1        # Windows PowerShell
pip install -r requirements.txt
```

### Step 2 — Configure environment (`.env`)

Copy `.env.example` to `.env` in the project root and set keys locally (`.env` is gitignored — never commit secrets):

```env
DATABASE_URL=sqlite:///airfare_index.db
DEBUG=true
APP_NAME=Airfare Price Index API
ALLOWED_ORIGINS=http://localhost:3000,http://localhost:5173

# Primary live provider (Google Flights via SerpApi)
SERPAPI_API_KEY=

# Optional alternative live provider (Amadeus Flight Offers v2)
AMADEUS_API_KEY=
AMADEUS_API_SECRET=
AMADEUS_ENV=test

# Optional paused actor integration (Apify Google Flights)
APIFY_API_TOKEN=
APIFY_GOOGLE_FLIGHTS_ACTOR=insights_data~google-flights-prices-api
APIFY_TIMEOUT_SECONDS=120
APIFY_USE_PROXY=false
```

### Step 3 — Seed historical database (optional if `airfare_index.db` already exists)

```powershell
$env:PYTHONPATH = "D:\New-airfare-price-index"
python database/seed_history.py --days 30
python database/fast_seed_index.py
```

### Step 4 — Start backend & frontend

```powershell
# Terminal 1 — FastAPI backend
$env:PYTHONPATH = "D:\New-airfare-price-index"
uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000

# Terminal 2 — React / Vite frontend
cd frontend
npm install      # first time only
npm run dev
```

- **Dashboard:** http://localhost:5173
- **API:** http://127.0.0.1:8000
- **Interactive OpenAPI Docs:** http://127.0.0.1:8000/docs

### Step 5 — Run tests & frontend build

```powershell
# Backend test suite (offline/mocked — 0 paid API calls)
$env:PYTHONPATH = "D:\New-airfare-price-index"
.\venv\Scripts\python.exe -m pytest tests/ -q
# Expected: 196 passed

# Frontend typecheck + production build
cd frontend
npx tsc --noEmit
npm run build
```

---

## Architecture

```text
Browser (React/Vite :5173)  ←→  FastAPI (:8000)  ←→  SQLite (WAL mode)
                                      │
                        ┌─────────────┴──────────────┐
                        ▼                            ▼
            Provider Registry (live)      Sample Simulator (dev/history)
             • SerpApi Google Flights      • 6 basket routes + 127 airports
             • Amadeus API (optional)      • Historical index & analytics
```

### Module Map

| # | Module | Location | Status |
|---|--------|----------|--------|
| 1 | Data Collection & Airport Registry | `scraper/` | ✅ Live (SerpApi) + Sample Simulator + 127 Indian airports |
| 2 | Data Cleaning & Validation | `data_processing/` | ✅ INR enforcement, IATA/airline normalisation, exact & cross-source dedup |
| 3 | Database Storage | `database/` | ✅ SQLite (WAL mode, `busy_timeout=5000`) / PostgreSQL DDL |
| 4 | Laspeyres Index Calculation | `index_calculation/` | ✅ Classic Laspeyres + Booking-Window Index |
| 5 | REST API | `backend/` | ✅ FastAPI (13 `/api/*` endpoints, CORS allowlist, secret scrubbing) |
| 6 | Frontend Dashboard | `frontend/` | ✅ React 18 + TypeScript + Vite + Tailwind + Recharts |
| 7 | Pipeline Scheduler | `scraper/scheduler/` | ✅ Sample mode (default) + opt-in quota-capped live mode |

---

## API Reference (13 `/api/*` Endpoints)

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/api/health` | Service status, DB reachability, record counts, `data_mode`, `data_provider` |
| `GET` | `/api/airports` | All 127 verified Indian commercial airports (supports `?q=` and `?region=`) |
| `GET` | `/api/providers` | Non-secret status of registered live flight providers |
| `GET` | `/api/flights/search` | Flight search (uses live SerpApi when configured; never falls back silently on API errors) |
| `GET` | `/api/flights/live` | Strictly live-only search (returns HTTP `503`/`502`/`404`, never sample data) |
| `GET` | `/api/flights/compare` | Compares a live fare against deduplicated historical observations for matching route, stops & booking window (0 external API calls) |
| `GET` | `/api/flights/calendar` | DB-only 7-day fare calendar strip (`live_cached` / `historical_sample` / `none`, 0 external API calls) |
| `GET` | `/api/index/history` | Base-100 Laspeyres composite (`route=ALL`) & route sub-indices, separate INR `avg_fare`, and actual `base_period_date` |
| `GET` | `/api/index/booking-windows` | Secondary booking-window fare curve (`1d`–`90d`, indexed vs `14d = 100`, `data_mode="simulated"`) |
| `GET` | `/api/analytics/summary` | KPI summary, `base_period_date`, route sub-indices (`index_value`, `pct_change`, `spread_pct`), and sample-only source comparison |
| `POST` | `/api/pipeline/run` | Trigger a sample Collect → Clean → Store → Index cycle |
| `GET` | `/api/apify/status` | Reports Apify token configuration status (never exposes token) |
| `POST` | `/api/apify/collect` | Preserved optional Apify Google Flights collector (paused; no fake fallback) |

---

## Background Scheduler (Module 7)

```powershell
$env:PYTHONPATH = "D:\New-airfare-price-index"

# Default: sample mode (0 paid API calls)
.\venv\Scripts\python.exe scraper/scheduler/job.py --once
.\venv\Scripts\python.exe scraper/scheduler/job.py --interval 60

# Opt-in live collection (quota-capped; hard max 6 calls, stops on HTTP 401/403/429)
.\venv\Scripts\python.exe scraper/scheduler/job.py --once --mode live --max-live-calls 2 --routes DEL-BOM,MAA-DEL
```

---

## Database Details

- **Engine:** SQLite (`airfare_index.db`, gitignored) with `PRAGMA journal_mode=WAL`, `PRAGMA synchronous=NORMAL`, and `PRAGMA busy_timeout=5000`. PostgreSQL-compatible DDL is provided in `database/schema.sql`.
- **Tables:**
  - `fare_observations` — one row per `(flight_number, departure_date, source)`. Validated one-way single-adult live SerpApi offers are persisted with `source="Google Flights (SerpApi)"` and kept strictly separate from synthetic sample sources (`IndiGo Direct`, `Air India Direct`, `MakeMyTrip`, `Cleartrip`, `Ixigo`). Round-trip and multi-adult totals are excluded from one-way storage.
  - `daily_price_index` — daily route & composite (`ALL-ALL`) aggregates for the 6 DGCA-inspired basket routes (`booking_window_days=14`).
- **Base Period:** Uses the actual earliest stored `index_date` in `daily_price_index` (`2026-11-20` in the current seeded DB), exposed via `base_period_date` — **not** a fabricated `Base Year 2024 = 100`.
- **Snapshot at final audit:** `19,029` `fare_observations` (`18,993` historical/sample + `36` live SerpApi), `210` `daily_price_index` rows, `0` exact duplicates.

---

## Dashboard Features

- **Search Header** — Searchable 127-airport picker (7 regions), date picker, quick route chips, `Live Only` toggle, separated `Live Search API` and `DB: hist.` status pills, and `Run Pipeline` trigger.
- **Flight Results** — Live results badge (`LIVE FLIGHT DATA – Google Flights (SerpApi)`), **Live vs. Historical Fare Comparison** card (live fare, historical avg, `%` difference, verdict badge, provenance note), quota-safe DB-only **7-Day Fare Calendar Strip**, smart filters, sorting (`Price`, `Fastest`, `Departure`, `Smart`), and honest fare cards (no synthetic tax splits, no mock lock fees, missing live schedules render `—`).
- **Price Index & Analytics** — Always-visible Historical/Sample notice banner, KPI cards, interactive base-100 Laspeyres **Historical Airfare Price Index** chart (`ALL` + all 6 basket routes, `7D`/`30D`), **Booking-Window Fare Curve** (`1d`–`90d`), **Source Price Comparison** (sample sources only), and **Route Breakdown** (`avg_fare`, base-100 `Idx`, `% vs base`, `spread`).
- **Conditional Footer** — Accurately reflects live search provenance on live Flight Results and displays the actual `base_period_date = 100`.

---

## Project Structure

```text
New-airfare-price-index/
├── backend/
│   ├── config.py                    Settings loaded from root .env
│   ├── main.py                      FastAPI app (13 /api/* endpoints + CORS allowlist)
│   └── schemas.py                   Pydantic response models
├── scraper/
│   ├── airports.py                  127 verified Indian commercial airports (7 regions)
│   ├── models.py                    Pydantic AirfareRecord & CollectionSummary
│   ├── collectors/
│   │   ├── base.py                  Abstract BaseCollector
│   │   ├── aggregator_adapter.py    SerpApi Google Flights & Amadeus adapters
│   │   ├── provider_registry.py     Pluggable LiveFlightProvider registry
│   │   ├── apify_google_flights.py  Preserved optional Apify adapter (paused)
│   │   └── india_airlines.py        Calibrated parametric sample simulator
│   └── scheduler/
│       └── job.py                   Sample & quota-capped opt-in live scheduler
├── data_processing/
│   └── cleaning.py                  Cleaning, INR enforcement, exact & cross-source dedup
├── database/
│   ├── models.py                    SQLAlchemy ORM (FareObservation, DailyPriceIndex)
│   ├── db.py                        WAL-enabled engine, sessions, save helpers
│   ├── schema.sql                   PostgreSQL-compatible DDL
│   ├── seed_history.py              30-day historical sample seeder
│   └── fast_seed_index.py           Batch daily index seeder
├── index_calculation/
│   └── calculator.py                Classic Laspeyres RAPI & booking-window index
├── frontend/
│   ├── src/
│   │   ├── App.tsx                  Main layout, tabs, analytics, conditional footer
│   │   ├── api/client.ts            Typed API client
│   │   ├── components/              SearchHeaderBar, AirportPicker, FlightResultsView,
│   │   │                            FlightResultCard, FlightFiltersSidebar, IndexChart,
│   │   │                            BookingWindowChart, SourceComparison, KPICard, ToastContainer
│   │   ├── hooks/useToast.ts        Toast notification hook
│   │   ├── types/api.ts             TypeScript interfaces mirroring schemas.py
│   │   └── utils/flightSchedule.ts  Offer enrichment & smart filter parser
│   ├── package.json
│   ├── vite.config.ts               /api proxy → http://127.0.0.1:8000
│   └── tailwind.config.js
├── tests/                           196 offline mocked tests (11 files)
│   ├── test_airports_and_providers.py   10 tests
│   ├── test_api.py                      43 tests
│   ├── test_apify.py                    16 tests
│   ├── test_cleaning.py                 17 tests
│   ├── test_collectors.py               27 tests
│   ├── test_database.py                 19 tests
│   ├── test_index.py                    23 tests
│   ├── test_phase1_p0.py                 9 tests
│   ├── test_phase2_fixes.py             12 tests
│   ├── test_scheduler_and_windows.py     8 tests
│   └── test_serpapi.py                  12 tests
├── docs/
│   ├── architecture.md
│   └── methodology.md
├── start_project.ps1                One-command launcher
├── run_pipeline.py                  CLI pipeline demo
├── requirements.txt
├── .env.example
└── README.md
```

---

## Current Limitations

1. **Single-day live history:** Live SerpApi offers are persisted on search (currently 1 day collected: `36` rows), so historical index series and baseline comparisons currently use stored calibrated/sample observations until multi-day live collection runs.
2. **Non-stop historical baseline only:** Stored synthetic historical rows have `stops = 0`; 1-stop live offers honestly report `no_history` (or trigger an apples-to-apples comparison using the cheapest live non-stop offer).
3. **Round-trip / multi-adult UI not wired:** Supported in backend `/api/flights/search` and SerpApi adapter, but `SearchHeaderBar.tsx` searches one-way single-adult fares.
4. **Optional providers:** Amadeus credentials are not configured (and `AmadeusAdapter.fetch_live_offers` handles one-way single-adult only); Apify is paused due to upstream datacenter proxy restrictions.
5. **Test & bundle advisories:** `pytest` emits pre-existing deprecation warnings (`datetime.utcnow()`, FastAPI `@app.on_event`, SQLAlchemy `SingletonThreadPool`, Starlette `TestClient`); Vite warns that the JS chunk exceeds `500 kB`. No automated frontend unit tests exist yet, and `frontend/src/components/FlightSearchPanel.tsx` is unused legacy code.
6. **Legacy seeded index rows:** `daily_price_index` rows from `2026-11-20` to `2026-12-19` were seeded prior to the exact Laspeyres update; all new pipeline runs use the updated classic Laspeyres formula.

---

*India Real-Time Airfare Price Index — College Project — Academic use only*
