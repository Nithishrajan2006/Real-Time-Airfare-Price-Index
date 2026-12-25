# System Architecture — Real-Time Airfare Price Index for India

## Overview

The system is a full-stack, modular platform that searches **live Indian domestic flights via Google Flights (SerpApi)** across **127 verified Indian commercial airports**, persists validated one-way observations into SQLite (WAL mode), compares live fares against deduplicated historical baselines for equivalent travel conditions, computes a **classic Laspeyres composite & route-level price index**, and serves analytics through FastAPI to a React/TypeScript dashboard.

```text
┌───────────────────────────────────────────────────────────────────┐
│                FRONTEND DASHBOARD (React 18 / Vite :5173)         │
│  Flight Results (Live) · Live vs Historical Card · Calendar Strip │
│  Price Index & Analytics (Historical/Sample) · 127-Airport Picker │
└───────────────────────────────┬───────────────────────────────────┘
                                │  /api/* JSON (Vite dev proxy)
                                ▼
┌───────────────────────────────────────────────────────────────────┐
│                 MODULE 5 — FASTAPI REST API (:8000)               │
│  13 /api/* endpoints · CORS allowlist · Secret scrubbing          │
│  No silent fallback to synthetic data when live API fails         │
└───────┬───────────────────────┬──────────────────────────┬────────┘
        │                       │                          │
        ▼                       ▼                          ▼
┌──────────────────┐  ┌───────────────────┐  ┌──────────────────────┐
│ MODULE 1         │  │ MODULE 2          │  │ MODULE 4             │
│ Data Collection  │─▶│ Data Cleaning     │─▶│ Index Calculation    │
│ • SerpApi (live) │  │ • INR enforcement │  │ • Classic Laspeyres  │
│ • Amadeus (opt.) │  │ • IATA/airline    │  │ • Cross-source dedup │
│ • Apify (paused) │  │ • Exact & cross-  │  │ • Actual DB base     │
│ • Simulator      │  │   source dedup    │  │ • Booking-window idx │
│ • 127 airports   │  │ • Median/avg/min  │  │ • Live/sample split  │
└──────────────────┘  └─────────┬─────────┘  └──────────┬───────────┘
                                │                       │
                                ▼                       ▼
                 ┌───────────────────────────────────────────┐
                 │         MODULE 3 — DATABASE               │
                 │  SQLite (WAL mode, busy_timeout=5000)     │
                 │  PostgreSQL-compatible DDL (schema.sql)   │
                 │  • fare_observations (live + sample tag)  │
                 │  • daily_price_index (base-100 source)    │
                 └───────────────────────────────────────────┘
                                ▲
                                │
                 ┌──────────────┴──────────────┐
                 │   MODULE 7 — SCHEDULER      │
                 │  scraper/scheduler/job.py   │
                 │  • --mode sample (default)  │
                 │  • --mode live (quota cap,  │
                 │    stops on 401/403/429)    │
                 └─────────────────────────────┘
```

## Module Responsibilities

| # | Module | Package | Key Files | Status |
|---|--------|---------|-----------|--------|
| 1 | Data Collection & Airport Registry | `scraper/` | `airports.py` (127 airports), `models.py`, `collectors/aggregator_adapter.py` (SerpApi & Amadeus), `collectors/provider_registry.py`, `collectors/india_airlines.py` (sample simulator), `collectors/apify_google_flights.py` (paused) | ✅ Complete |
| 2 | Data Cleaning & Validation | `data_processing/` | `cleaning.py` (INR check, IATA/airline normalisation, exact dedup, cross-source dedup in `route_view_df`, true `median_price`) | ✅ Complete |
| 3 | Database Storage | `database/` | `models.py`, `db.py` (SQLite WAL mode + `busy_timeout=5000`), `schema.sql` (PostgreSQL DDL), `seed_history.py`, `fast_seed_index.py` | ✅ Complete |
| 4 | Index Calculation | `index_calculation/` | `calculator.py` (classic Laspeyres `RAPI_t`, `get_base_period_info()`, `compute_booking_window_summary()`, `LIVE_SOURCES` separation) | ✅ Complete |
| 5 | REST API | `backend/` | `main.py` (13 `/api/*` endpoints, CORS allowlist, secret scrubbing), `schemas.py`, `config.py` | ✅ Complete |
| 6 | Frontend Dashboard | `frontend/` | React 18 + TypeScript + Vite + Tailwind CSS + Recharts | ✅ Complete |
| 7 | Scheduler | `scraper/scheduler/` | `job.py` (`--mode sample` default; opt-in quota-capped `--mode live` capped at max 6 calls) | ✅ Complete |

## Active REST Endpoints (13 `/api/*`)

- `GET  /api/health` — Service status, DB reachability, row counts, `data_mode`, `data_provider`
- `GET  /api/airports` — All 127 verified Indian commercial airports (`?q=`, `?region=`)
- `GET  /api/providers` — Registered live providers metadata (no secrets)
- `GET  /api/flights/search` — Uses live SerpApi when configured; persists validated one-way single-adult offers; includes inline `historical_comparison`; never falls back silently on API failure
- `GET  /api/flights/live` — Strictly live-only search (`503`/`502`/`404` if unavailable)
- `GET  /api/flights/compare` — Compares a live fare against deduplicated historical observations for equivalent route, stops & booking window (`0` external API calls)
- `GET  /api/flights/calendar` — DB-only 7-day fare calendar strip (`live_cached` / `historical_sample` / `none`, `0` external API calls)
- `GET  /api/index/history` — Base-100 Laspeyres composite (`route=ALL`) & route sub-indices, separate INR `avg_fare`, and actual `base_period_date`
- `GET  /api/index/booking-windows` — Secondary booking-window fare curve (`1d`–`90d`, `14d = 100`, `data_mode="simulated"`)
- `GET  /api/analytics/summary` — KPI summary, `base_period_date`, route sub-indices (`index_value`, `pct_change`, `spread_pct`), and sample-only source comparison
- `POST /api/pipeline/run` — Full sample Collect → Clean → Store → Index cycle
- `GET  /api/apify/status` / `POST /api/apify/collect` — Preserved optional Apify adapter (paused; no fake fallback)

> **Data Provenance Guarantee:** Live flight results from SerpApi are labelled **`LIVE FLIGHT DATA – Google Flights (SerpApi)`** and stored under `source="Google Flights (SerpApi)"`. Historical index series, booking-window curves, and source comparisons exclude live provider rows by default and are explicitly labelled as stored historical / sample data so live and synthetic observations are never mixed or misrepresented.

## Technology Stack

| Layer | Technology | Rationale |
|-------|-----------|-----------|
| Language | Python 3.11+ | Data pipeline & FastAPI backend |
| Data models | Pydantic v2 | Runtime validation & schema generation |
| Data processing | Pandas 2.x | Vectorised cleaning, deduplication & groupby |
| ORM | SQLAlchemy 2.x | Database-agnostic models & transactions |
| Dev database | SQLite (WAL mode) | Zero setup with concurrent read/write support |
| Prod database | PostgreSQL 14+ | ACID DDL provided in `database/schema.sql` |
| API framework | FastAPI | Typed REST API with OpenAPI docs |
| Live provider | SerpApi (Google Flights) | Current Indian domestic flight offers (backend-only key) |
| Frontend | React 18 + TypeScript + Vite 5 + Tailwind 3 + Recharts | Interactive search & analytics dashboard |
| Testing | pytest (196 offline mocked tests) | Zero paid API consumption during CI/tests |

## Data Flow — Step by Step

1. **Live Search & Persistence (`GET /api/flights/search`):**
   - `provider_registry.fetch_live_flights()` calls `SerpApiGoogleFlightsAdapter` (backend-only `SERPAPI_API_KEY`).
   - Duplicate entries across `best_flights` / `other_flights` are deduplicated keeping the lowest price; missing flight numbers receive deterministic `UNK-<8 hex>` IDs.
   - Validated one-way single-adult offers pass through `clean_records()` and `save_fare_observations()` (skipping exact duplicates safely). Round-trip and multi-adult searches are not persisted into one-way `fare_observations`.
   - `_compute_historical_comparison()` compares the live fare against deduplicated historical rows on other departure dates matching route, stops, and exact or nearest booking window (`±3d`). If a 1-stop cheapest offer has no 1-stop history, it transparently compares the cheapest live non-stop offer instead.
2. **Quota-Safe Calendar Strip (`GET /api/flights/calendar`):**
   - Returns 7 days from local SQLite only (`live_cached`, `historical_sample`, or `none`) — zero external API calls. The frontend also caches live fares already searched during the session.
3. **Cleaning (`data_processing/cleaning.py`):**
   - Standardises IATA codes and airline names, enforces INR currency, filters `price > 0`, removes exact duplicates `(flight_number, departure_date, source)`, and builds `route_view_df` after cross-source deduplication `(flight_number, departure_date)` with true `median_price`.
4. **Storage (`database/db.py`):**
   - SQLite file engines automatically execute `PRAGMA journal_mode=WAL`, `PRAGMA synchronous=NORMAL`, and `PRAGMA busy_timeout=5000`.
   - `save_fare_observations()` skips exact duplicates via `uq_fare_obs_flight_source`.
   - `save_daily_index()` writes true `median_price` into `DailyPriceIndex.median_fare`.
5. **Index Calculation (`index_calculation/calculator.py`):**
   - Classic Laspeyres: `RAPI_t = (Σ p_i_t × q_i_0) / (Σ p_i_0 × q_i_0) × 100` over the 6 basket routes present in both current and base fares.
   - Actual base period is the earliest stored `index_date` in `daily_price_index` (`2026-11-20` in the current DB), returned as `base_period_date`.
   - `compute_booking_window_summary()` deduplicates cross-source flights and defaults to `source_mode="sample"` so live rows never mix with synthetic historical data.
6. **Scheduled Collection (`scraper/scheduler/job.py`):**
   - Defaults to `--mode sample` (zero paid calls). Opt-in `--mode live` enforces a hard cap (`max 6` calls per run), disables continuous loops, stops immediately on HTTP `401`/`403`/`429`, and never falls back to synthetic data.

## Security Controls

- All provider credentials (`SERPAPI_API_KEY`, `AMADEUS_API_KEY`, `AMADEUS_API_SECRET`, `APIFY_API_TOKEN`) stay exclusively in root `.env` (gitignored).
- Zero secrets appear in `frontend/src` or built `frontend/dist`.
- Errors from provider adapters and API exception handlers pass through secret scrubbing (`_scrub_secret` / `_scrub_any_secret`).
- CORS uses the explicit `ALLOWED_ORIGINS` allowlist instead of wildcard `*`.

## Directory Structure

```text
New-airfare-price-index/
├── backend/
│   ├── config.py
│   ├── main.py
│   └── schemas.py
├── scraper/
│   ├── airports.py
│   ├── models.py
│   ├── collectors/
│   │   ├── base.py
│   │   ├── aggregator_adapter.py
│   │   ├── provider_registry.py
│   │   ├── apify_google_flights.py
│   │   └── india_airlines.py
│   └── scheduler/
│       └── job.py
├── data_processing/
│   └── cleaning.py
├── database/
│   ├── models.py
│   ├── db.py
│   ├── schema.sql
│   ├── seed_history.py
│   └── fast_seed_index.py
├── index_calculation/
│   └── calculator.py
├── frontend/
│   ├── src/
│   │   ├── App.tsx
│   │   ├── api/client.ts
│   │   ├── components/
│   │   ├── hooks/
│   │   ├── types/
│   │   └── utils/
│   ├── package.json
│   ├── vite.config.ts
│   └── tailwind.config.js
├── tests/                     # 11 files, 196 offline mocked tests
├── docs/
│   ├── architecture.md
│   └── methodology.md
├── start_project.ps1
├── run_pipeline.py
├── requirements.txt
├── .env.example
├── .gitignore
└── README.md
```
