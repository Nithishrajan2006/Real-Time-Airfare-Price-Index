"""
backend/main.py
===============
Module 5 — FastAPI REST API for the Real-Time Airfare Price Index.

Endpoints
---------
  GET  /api/health
  GET  /api/flights/search
  GET  /api/index/history
  GET  /api/analytics/summary
  POST /api/pipeline/run

Run with:
    uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000
"""
from __future__ import annotations

import time
from datetime import date, datetime, timedelta
from typing import List, Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func

from backend.config import settings
from backend.schemas import (
    AirportInfo,
    AirportsResponse,
    AnalyticsSummaryResponse,
    ApifyCollectRequest,
    ApifyCollectResponse,
    ApifyDiagnostics,
    ApifyStatusResponse,
    BookingOption,
    BookingOptionsRequest,
    BookingOptionsResponse,
    BookingWindowPoint,
    BookingWindowResponse,
    DBCounts,
    FareCalendarDay,
    FareCalendarResponse,
    FlightOffer,
    FlightSearchResponse,
    HealthResponse,
    HistoricalFareComparison,
    IndexDataPoint,
    IndexHistoryResponse,
    PipelineRunResponse,
    RouteKPI,
    SourceBreakdown,
)
from database.db import SessionLocal as _DefaultSessionLocal, db_health_check, init_db
from database.models import DailyPriceIndex, FareObservation
from index_calculation.calculator import ALL_DEST, ALL_ORIGIN, run_index_calculation

# Mutable reference — tests can replace this to inject an in-memory DB
SessionLocal = _DefaultSessionLocal

# ── App setup ─────────────────────────────────────────────────────────────────

app = FastAPI(
    title=settings.APP_NAME,
    version="0.2.0",
    description=(
        "Real-Time Airfare Price Index for India — REST API.\n\n"
        "Tracks domestic flight prices across major Indian routes, computes a "
        "Laspeyres composite price index, and exposes rich analytics."
    ),
    docs_url="/docs",
    redoc_url="/redoc",
)

_allowed_origins = [o.strip() for o in settings.ALLOWED_ORIGINS if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins or ["http://localhost:5173", "http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
)


@app.on_event("startup")
def on_startup():
    """Ensure tables exist on startup — uses whatever engine is currently bound."""
    from database.db import engine as _engine
    from database.models import Base as _Base
    _Base.metadata.create_all(bind=_engine)


# ── Helper: get a DB session ──────────────────────────────────────────────────

def _db():
    """Return a fresh session — always reads the current module-level SessionLocal."""
    return SessionLocal()


# ═══════════════════════════════════════════════════════════════════════════════
# GET /api/health
# ═══════════════════════════════════════════════════════════════════════════════

@app.get("/api/health", response_model=HealthResponse, tags=["Health"])
def get_health():
    """
    Returns service status and total record counts from the database.
    Use this to verify the backend is running and the DB is populated.
    """
    db = _db()
    try:
        obs_count = db.query(func.count(FareObservation.id)).scalar() or 0
        idx_count = db.query(func.count(DailyPriceIndex.id)).scalar() or 0
    except Exception:
        obs_count = idx_count = 0
    finally:
        db.close()

    return HealthResponse(
        status="ok",
        version="0.2.0",
        db_reachable=db_health_check(),
        record_counts=DBCounts(
            fare_observations=obs_count,
            daily_index_rows=idx_count,
        ),
        data_mode="live" if settings.live_provider != "simulated" else "simulated",
        data_provider=settings.provider_label,
        timestamp=datetime.utcnow(),
    )


# ═══════════════════════════════════════════════════════════════════════════════
# GET /api/airports & GET /api/providers
# ═══════════════════════════════════════════════════════════════════════════════

@app.get("/api/airports", response_model=AirportsResponse, tags=["Airports"])
def get_airports(
    q: Optional[str] = Query(default=None, description="Search by IATA code, city, airport name, or state"),
    region: Optional[str] = Query(default=None, description="Filter by region (North, South, East, West, Central, North-East, Islands)"),
):
    """
    Returns verified operational commercial passenger airports across India.
    """
    from scraper.airports import AIRPORT_REGIONS, search_airports

    matches = search_airports(q=q, region=region)
    return AirportsResponse(
        total=len(matches),
        regions=list(AIRPORT_REGIONS),
        airports=[AirportInfo(**a.to_dict()) for a in matches],
    )


@app.get("/api/providers", tags=["Flights"])
def get_flight_providers():
    """Lists registered authorised live flight-data providers (no secrets)."""
    from scraper.collectors.provider_registry import list_providers

    return {
        "active_mode": "live" if settings.live_provider != "simulated" else "simulated",
        "active_provider": settings.provider_label,
        "providers": list_providers(),
    }


# ═══════════════════════════════════════════════════════════════════════════════
# GET /api/flights/live & GET /api/flights/search
# ═══════════════════════════════════════════════════════════════════════════════

@app.get("/api/flights/live", response_model=FlightSearchResponse, tags=["Flights"])
def search_live_flights_only(
    origin: str = Query(..., min_length=3, max_length=3, description="IATA origin code"),
    destination: str = Query(..., min_length=3, max_length=3, description="IATA destination code"),
    departure_date: date = Query(..., description="Departure date YYYY-MM-DD"),
    return_date: Optional[date] = Query(default=None, description="Optional return date YYYY-MM-DD"),
    adults: int = Query(default=1, ge=1, le=9),
):
    """
    Strictly live-only flight search. Returns actual current flight offers from
    an authorised live provider, or HTTP 503 / 502 / 404 — NEVER sample data.
    """
    return _search_flights_impl(
        origin=origin,
        destination=destination,
        departure_date=departure_date,
        live_only=True,
        return_date=return_date,
        adults=adults,
    )


@app.get("/api/flights/search", response_model=FlightSearchResponse, tags=["Flights"])
def search_flights(
    origin: str = Query(..., min_length=3, max_length=3, description="IATA origin code, e.g. DEL"),
    destination: str = Query(..., min_length=3, max_length=3, description="IATA destination code, e.g. BOM"),
    departure_date: date = Query(..., description="Departure date YYYY-MM-DD"),
    live_only: bool = Query(default=False, description="If true, never return sample data"),
    return_date: Optional[date] = Query(default=None, description="Optional return date YYYY-MM-DD"),
    adults: int = Query(default=1, ge=1, le=9),
):
    """
    Returns side-by-side price comparisons sorted cheapest first.
    Uses an authorised live provider when configured; otherwise returns clearly
    labelled sample/development data unless `live_only=true`.
    """
    return _search_flights_impl(
        origin=origin,
        destination=destination,
        departure_date=departure_date,
        live_only=live_only,
        return_date=return_date,
        adults=adults,
    )


def _scrub_any_secret(message: str) -> str:
    text = message
    for secret in (
        settings.SERPAPI_KEY,
        settings.AMADEUS_API_KEY,
        settings.AMADEUS_API_SECRET,
        settings.APIFY_API_TOKEN,
    ):
        if secret:
            text = text.replace(secret, "[REDACTED]")
    return text


_LIVE_SOURCES = frozenset(
    {
        "Google Flights (SerpApi)",
        "Amadeus Live API",
        "Google Flights (Apify)",
    }
)


def _persist_live_offers(
    live_rows: List[dict],
    fetched_at: datetime,
    *,
    return_date: Optional[date] = None,
    adults: int = 1,
) -> tuple[int, int]:
    """
    Validate, clean, and persist one-way single-adult live flight offers into
    `fare_observations`. Round-trip or multi-adult total prices are NOT saved
    because `fare_observations.price` stores one-way economy fares per adult.
    """
    if not live_rows or return_date is not None or adults != 1:
        return 0, 0

    from data_processing.cleaning import clean_records
    from database.db import save_fare_observations
    from scraper.models import AirfareRecord

    records: List[AirfareRecord] = []
    for row in live_rows:
        try:
            records.append(
                AirfareRecord(
                    airline=row["airline"],
                    flight_number=row["flight_number"],
                    source=row["source"],
                    origin=row["origin"],
                    destination=row["destination"],
                    departure_date=row["departure_date"],
                    price=float(row["price"]),
                    currency=row.get("currency", "INR"),
                    collected_at=fetched_at,
                    stops=int(row.get("stops", 0)),
                    booking_window_days=int(row.get("booking_window_days", 0)),
                )
            )
        except Exception:
            continue

    if not records:
        return 0, 0

    try:
        cleaning_result = clean_records(records)
        if cleaning_result.cleaned_df.empty:
            return 0, 0
        db = _db()
        try:
            save_result = save_fare_observations(cleaning_result.cleaned_df, session=db)
            db.commit()
        finally:
            db.close()
        return int(save_result["inserted"]), int(save_result["skipped_duplicates"])
    except Exception:
        return 0, 0


def _compute_historical_comparison(
    origin: str,
    destination: str,
    departure_date: date,
    live_price: Optional[float],
    stops: Optional[int] = 0,
    booking_window_days: Optional[int] = None,
    window_tolerance_days: int = 3,
) -> HistoricalFareComparison:
    """
    Compare a one-way live fare against stored historical `fare_observations`
    for the same route and equivalent travel conditions (same stops and exact
    or nearest booking window within tolerance).

    Excludes `departure_date` itself so live offers just persisted for that
    date do not pollute their own historical baseline. Deduplicates cross-source
    listings on `(flight_number, departure_date)` keeping the lowest fare.
    """
    orig = origin.upper().strip()
    dest = destination.upper().strip()
    target_window = (
        int(booking_window_days)
        if booking_window_days is not None
        else max(0, (departure_date - date.today()).days)
    )

    def _no_history(note: str) -> HistoricalFareComparison:
        return HistoricalFareComparison(
            status="no_history",
            origin=orig,
            destination=dest,
            departure_date=departure_date,
            live_price=round(live_price, 2) if live_price is not None else None,
            verdict="no_history",
            verdict_label="No Historical Baseline",
            target_booking_window_days=target_window,
            window_match_type="none",
            stops_filter=stops,
            historical_data_mode="none",
            baseline_note=note,
        )

    db = _db()
    try:
        q = db.query(FareObservation).filter(
            FareObservation.origin == orig,
            FareObservation.destination == dest,
            FareObservation.is_valid == True,
            FareObservation.departure_date != departure_date,
        )
        if stops is not None:
            q = q.filter(FareObservation.stops == stops)
        rows = q.all()
    finally:
        db.close()

    if not rows:
        stops_desc = f"{stops}-stop" if stops is not None else "any-stop"
        return _no_history(
            f"No stored historical observations for {orig}→{dest} ({stops_desc}) on other dates."
        )

    exact_rows = [r for r in rows if r.booking_window_days == target_window]
    if exact_rows:
        matched_rows = exact_rows
        matched_window = target_window
        match_type = "exact"
    else:
        nearby = [
            r for r in rows if abs(r.booking_window_days - target_window) <= window_tolerance_days
        ]
        if not nearby:
            return _no_history(
                f"No stored historical observations for {orig}→{dest} within "
                f"±{window_tolerance_days}d of the {target_window}d booking window."
            )
        nearest_window = min(
            {r.booking_window_days for r in nearby},
            key=lambda w: (abs(w - target_window), w),
        )
        matched_rows = [r for r in nearby if r.booking_window_days == nearest_window]
        matched_window = nearest_window
        match_type = "nearest_within_tolerance"

    # Cross-source deduplication: lowest fare per physical (flight_number, departure_date)
    best_by_flight: dict[tuple[str, date], FareObservation] = {}
    for r in matched_rows:
        key = (r.flight_number, r.departure_date)
        existing = best_by_flight.get(key)
        if existing is None or r.price < existing.price:
            best_by_flight[key] = r

    deduped = list(best_by_flight.values())
    prices = [float(r.price) for r in deduped]
    avg_fare = round(sum(prices) / len(prices), 2)
    min_fare = round(min(prices), 2)
    max_fare = round(max(prices), 2)

    live_count = sum(1 for r in deduped if r.source in _LIVE_SOURCES)
    sample_count = len(deduped) - live_count
    if live_count > 0 and sample_count > 0:
        hist_mode = "mixed"
        mode_desc = f"{live_count} stored live + {sample_count} historical/sample"
    elif live_count > 0:
        hist_mode = "live_history"
        mode_desc = f"{live_count} stored live"
    else:
        hist_mode = "sample"
        mode_desc = f"{sample_count} stored historical/sample"

    stops_label = (
        "non-stop" if stops == 0 else (f"{stops}-stop" if stops is not None else "all stops")
    )
    window_label = (
        f"{matched_window}d window"
        if match_type == "exact"
        else f"nearest {matched_window}d window (target {target_window}d)"
    )
    note = f"Based on {len(deduped)} deduplicated flights ({mode_desc}) · {stops_label} · {window_label}."

    if live_price is None or avg_fare <= 0:
        return HistoricalFareComparison(
            status="compared",
            origin=orig,
            destination=dest,
            departure_date=departure_date,
            live_price=round(live_price, 2) if live_price is not None else None,
            historical_avg_fare=avg_fare,
            historical_min_fare=min_fare,
            historical_max_fare=max_fare,
            verdict="no_history" if live_price is None else "at_average",
            verdict_label="Baseline Loaded" if live_price is None else "In Line with Historical Average",
            target_booking_window_days=target_window,
            matched_booking_window_days=matched_window,
            window_match_type=match_type,
            stops_filter=stops,
            num_observations=len(deduped),
            historical_live_count=live_count,
            historical_sample_count=sample_count,
            historical_data_mode=hist_mode,
            baseline_note=note,
        )

    diff = round(float(live_price) - avg_fare, 2)
    pct_diff = round((diff / avg_fare) * 100, 2)
    if pct_diff <= -1.0:
        verdict = "below_average"
        verdict_label = "Below Historical Average"
    elif pct_diff >= 1.0:
        verdict = "above_average"
        verdict_label = "Above Historical Average"
    else:
        verdict = "at_average"
        verdict_label = "In Line with Historical Average"

    return HistoricalFareComparison(
        status="compared",
        origin=orig,
        destination=dest,
        departure_date=departure_date,
        live_price=round(float(live_price), 2),
        historical_avg_fare=avg_fare,
        historical_min_fare=min_fare,
        historical_max_fare=max_fare,
        price_difference=diff,
        pct_difference=pct_diff,
        verdict=verdict,
        verdict_label=verdict_label,
        target_booking_window_days=target_window,
        matched_booking_window_days=matched_window,
        window_match_type=match_type,
        stops_filter=stops,
        num_observations=len(deduped),
        historical_live_count=live_count,
        historical_sample_count=sample_count,
        historical_data_mode=hist_mode,
        baseline_note=note,
    )


def _search_flights_impl(
    origin: str,
    destination: str,
    departure_date: date,
    live_only: bool = False,
    return_date: Optional[date] = None,
    adults: int = 1,
) -> FlightSearchResponse:
    from scraper.collectors.provider_registry import fetch_live_flights

    origin = origin.upper().strip()
    destination = destination.upper().strip()

    if origin == destination:
        raise HTTPException(status_code=400, detail="Origin and destination must differ.")
    if return_date is not None and return_date < departure_date:
        raise HTTPException(status_code=400, detail="return_date must be on or after departure_date.")

    # ── Live authorised API path (via pluggable provider registry) ─────────
    from scraper.collectors.aggregator_adapter import ProviderAPIError

    try:
        live_result = fetch_live_flights(
            origin=origin,
            destination=destination,
            departure_date=departure_date,
            return_date=return_date,
            adults=adults,
        )
    except ProviderAPIError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail=_scrub_any_secret(str(exc)),
        )
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Live flight provider failed ({settings.provider_label}): {_scrub_any_secret(str(exc))}",
        )

    if live_result is not None:
        live_rows = live_result.offers
        if not live_rows:
            raise HTTPException(
                status_code=404,
                detail=(
                    f"No live flight offers returned by {live_result.provider_label} "
                    f"for {origin}→{destination} on {departure_date}."
                ),
            )
        # Persist validated one-way single-adult live offers into historical DB
        saved_count, skipped_dupes = _persist_live_offers(
            live_rows,
            live_result.fetched_at,
            return_date=return_date,
            adults=adults,
        )
        cheapest_row = live_rows[0]
        cheapest = cheapest_row["price"]
        most_expensive = live_rows[-1]["price"]
        spread = round(((most_expensive - cheapest) / cheapest) * 100, 2) if cheapest > 0 else 0.0
        comparison: Optional[HistoricalFareComparison] = None
        if return_date is None and adults == 1:
            dep_window = int(
                cheapest_row.get(
                    "booking_window_days",
                    max(0, (departure_date - date.today()).days),
                )
            )
            comparison = _compute_historical_comparison(
                origin=origin,
                destination=destination,
                departure_date=departure_date,
                live_price=cheapest,
                stops=int(cheapest_row.get("stops", 0)),
                booking_window_days=dep_window,
            )
            # If the overall cheapest offer is a connecting flight and we only
            # store non-stop historical rows, compare apples-to-apples using
            # the cheapest live non-stop offer instead of mixing stop counts.
            if comparison.status == "no_history" and int(cheapest_row.get("stops", 0)) > 0:
                nonstop_row = next((r for r in live_rows if int(r.get("stops", 0)) == 0), None)
                if nonstop_row is not None:
                    alt = _compute_historical_comparison(
                        origin=origin,
                        destination=destination,
                        departure_date=departure_date,
                        live_price=float(nonstop_row["price"]),
                        stops=0,
                        booking_window_days=int(nonstop_row.get("booking_window_days", dep_window)),
                    )
                    if alt.status == "compared":
                        alt.baseline_note = (
                            f"Compared cheapest non-stop live offer (₹{float(nonstop_row['price']):,.0f}) "
                            f"because no {int(cheapest_row.get('stops', 0))}-stop history exists. "
                            + alt.baseline_note
                        )
                        comparison = alt
        offers: List[FlightOffer] = [
            FlightOffer(**row, is_cheapest=(row["price"] == cheapest))
            for row in live_rows
        ]
        gf_url = next(
            (r.get("google_flights_url") for r in live_rows if r.get("google_flights_url")),
            None,
        )
        return FlightSearchResponse(
            origin=origin,
            destination=destination,
            departure_date=departure_date,
            total_offers=len(offers),
            cheapest_fare=cheapest,
            most_expensive_fare=most_expensive,
            price_spread_pct=spread,
            data_mode="live",
            data_provider=live_result.provider_label,
            last_fetched_at=live_result.fetched_at,
            db_observations_saved=saved_count,
            db_duplicates_skipped=skipped_dupes,
            historical_comparison=comparison,
            google_flights_url=gf_url,
            offers=offers,
        )

    if live_only:
        raise HTTPException(
            status_code=503,
            detail=(
                "Live airfare data is unavailable: no authorised live flight-data "
                "provider is currently active. Configure an authorised provider "
                "(e.g., Amadeus or SerpApi) in root `.env` to fetch current live prices."
            ),
        )

    db = _db()
    try:
        rows = (
            db.query(FareObservation)
            .filter(
                FareObservation.origin == origin,
                FareObservation.destination == destination,
                FareObservation.departure_date == departure_date,
                FareObservation.is_valid == True,
            )
            .order_by(FareObservation.price.asc())
            .all()
        )
    finally:
        db.close()

    if not rows:
        # ── On-demand collection (sample/development data) ─────────────────
        from scraper.collectors.india_airlines import (
            IndiaAirfareCollector,
            SUPPORTED_AIRPORTS,
        )
        from data_processing.cleaning import clean_records
        from database.db import save_fare_observations

        if origin not in SUPPORTED_AIRPORTS or destination not in SUPPORTED_AIRPORTS:
            raise HTTPException(
                status_code=404,
                detail=(
                    f"Airport pair {origin}→{destination} is outside the verified "
                    f"Indian airport registry ({len(SUPPORTED_AIRPORTS)} airports)."
                ),
            )

        collector = IndiaAirfareCollector(seed_offset=0)
        raw = collector.collect_for_route(origin, destination, departure_date)

        if not raw:
            raise HTTPException(
                status_code=404,
                detail=(
                    f"Could not generate sample fare data for "
                    f"{origin}→{destination} on {departure_date}."
                ),
            )

        cleaning_result = clean_records(raw)
        save_fare_observations(cleaning_result.cleaned_df)

        # Re-query now that rows exist
        db2 = _db()
        try:
            rows = (
                db2.query(FareObservation)
                .filter(
                    FareObservation.origin == origin,
                    FareObservation.destination == destination,
                    FareObservation.departure_date == departure_date,
                    FareObservation.is_valid == True,
                )
                .order_by(FareObservation.price.asc())
                .all()
            )
        finally:
            db2.close()

        if not rows:
            raise HTTPException(
                status_code=404,
                detail=f"No fare data available for {origin}→{destination} on {departure_date}.",
            )

    cheapest = rows[0].price
    most_expensive = rows[-1].price
    spread = round(((most_expensive - cheapest) / cheapest) * 100, 2) if cheapest > 0 else 0.0
    fetched_ts = max(
        (r.collected_at for r in rows if getattr(r, "collected_at", None) is not None),
        default=datetime.utcnow(),
    )

    offers: List[FlightOffer] = [
        FlightOffer(
            airline=r.airline,
            flight_number=r.flight_number,
            source=r.source,
            origin=r.origin,
            destination=r.destination,
            departure_date=r.departure_date,
            price=r.price,
            currency=r.currency,
            stops=r.stops,
            booking_window_days=r.booking_window_days,
            is_cheapest=(r.price == cheapest),
        )
        for r in rows
    ]

    return FlightSearchResponse(
        origin=origin,
        destination=destination,
        departure_date=departure_date,
        total_offers=len(offers),
        cheapest_fare=cheapest,
        most_expensive_fare=most_expensive,
        price_spread_pct=spread,
        data_mode="simulated",
        data_provider=settings.provider_label,
        last_fetched_at=fetched_ts,
        offers=offers,
    )


# ═══════════════════════════════════════════════════════════════════════════════
# POST /api/flights/booking-options (on-demand lazy fetch + 15-min cache)
# ═══════════════════════════════════════════════════════════════════════════════

_BOOKING_OPTIONS_CACHE: dict[tuple, tuple[float, BookingOptionsResponse]] = {}
_BOOKING_CACHE_TTL_SECONDS = 900.0  # 15 minutes


@app.post("/api/flights/booking-options", response_model=BookingOptionsResponse, tags=["Flights"])
def get_flight_booking_options(payload: BookingOptionsRequest):
    """
    On-demand lookup of genuine airline & OTA booking options (prices +
    official redirect booking requests) for a single selected live flight
    using SerpApi's `booking_token`.

    Results are cached in memory for 15 minutes per token to protect SerpApi
    quota. Never fabricates provider names, prices, or booking links.
    """
    from scraper.collectors.aggregator_adapter import (
        ProviderAPIError,
        SerpApiGoogleFlightsAdapter,
    )

    orig = payload.origin.upper().strip()
    dest = payload.destination.upper().strip()
    if orig == dest:
        raise HTTPException(status_code=400, detail="Origin and destination must differ.")
    if payload.return_date is not None and payload.return_date < payload.departure_date:
        raise HTTPException(status_code=400, detail="return_date must be on or after departure_date.")
    if not settings.SERPAPI_KEY:
        raise HTTPException(
            status_code=503,
            detail="SERPAPI_API_KEY is not configured. Live booking options are unavailable.",
        )

    cache_key = (
        orig,
        dest,
        payload.departure_date,
        payload.return_date,
        payload.adults,
        payload.booking_token.strip(),
    )
    now_mono = time.monotonic()
    cached = _BOOKING_OPTIONS_CACHE.get(cache_key)
    if cached and (now_mono - cached[0]) < _BOOKING_CACHE_TTL_SECONDS:
        return cached[1].model_copy(update={"cached": True})

    adapter = SerpApiGoogleFlightsAdapter(api_key=settings.SERPAPI_KEY)
    try:
        res = adapter.fetch_booking_options(
            origin=orig,
            destination=dest,
            departure_date=payload.departure_date,
            booking_token=payload.booking_token,
            return_date=payload.return_date,
            adults=payload.adults,
        )
    except ProviderAPIError as exc:
        raise HTTPException(status_code=exc.status_code, detail=_scrub_any_secret(str(exc)))
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Failed to fetch booking options: {_scrub_any_secret(str(exc))}",
        )

    options = [BookingOption(**opt) for opt in res["options"]]
    official_opt = next(
        (
            o for o in options
            if o.is_airline
            and o.booking_url
            and o.booking_url.startswith("https://")
            and o.booking_method in ("POST", "GET")
        ),
        None,
    )
    response = BookingOptionsResponse(
        origin=res["origin"],
        destination=res["destination"],
        departure_date=res["departure_date"],
        data_source=res["data_source"],
        google_flights_url=res.get("google_flights_url"),
        fetched_at=res["fetched_at"],
        cached=False,
        total_options=len(options),
        has_official_airline_link=official_opt is not None,
        official_airline_provider=official_opt.provider if official_opt else None,
        options=options,
    )
    _BOOKING_OPTIONS_CACHE[cache_key] = (now_mono, response)
    return response


# ═══════════════════════════════════════════════════════════════════════════════
# GET /api/flights/compare & GET /api/flights/calendar (0 external API calls)
# ═══════════════════════════════════════════════════════════════════════════════

@app.get("/api/flights/compare", response_model=HistoricalFareComparison, tags=["Flights"])
def compare_live_vs_historical(
    origin: str = Query(..., min_length=3, max_length=3, description="IATA origin code"),
    destination: str = Query(..., min_length=3, max_length=3, description="IATA destination code"),
    departure_date: date = Query(..., description="Departure date YYYY-MM-DD"),
    live_price: Optional[float] = Query(
        default=None, gt=0, description="Live one-way fare in INR to compare against historical baseline"
    ),
    stops: Optional[int] = Query(
        default=0, ge=0, description="Match historical observations with the same number of stops"
    ),
    booking_window_days: Optional[int] = Query(
        default=None, ge=0, description="Optional override for booking window in days"
    ),
    window_tolerance_days: int = Query(
        default=3, ge=0, le=30, description="Fallback tolerance when no exact booking-window rows exist"
    ),
):
    """
    Compares a live fare against stored historical observations for the same
    route and equivalent travel conditions (stops and booking window).

    Read-only DB query — consumes zero external API quota. Never fabricates
    historical baselines when matching records do not exist.
    """
    orig = origin.upper().strip()
    dest = destination.upper().strip()
    if orig == dest:
        raise HTTPException(status_code=400, detail="Origin and destination must differ.")

    return _compute_historical_comparison(
        origin=orig,
        destination=dest,
        departure_date=departure_date,
        live_price=live_price,
        stops=stops,
        booking_window_days=booking_window_days,
        window_tolerance_days=window_tolerance_days,
    )


@app.get("/api/flights/calendar", response_model=FareCalendarResponse, tags=["Flights"])
def get_fare_calendar(
    origin: str = Query(..., min_length=3, max_length=3, description="IATA origin code"),
    destination: str = Query(..., min_length=3, max_length=3, description="IATA destination code"),
    start_date: date = Query(..., description="First date of calendar strip YYYY-MM-DD"),
    days: int = Query(default=7, ge=1, le=14, description="Number of consecutive days"),
):
    """
    Returns cheapest cached/historical fares per day from the local database
    for the 7-day fare calendar strip.

    Makes ZERO external live API calls and NEVER generates synthetic data.
    Prefers cached live-provider observations when present for a given date.
    """
    orig = origin.upper().strip()
    dest = destination.upper().strip()
    if orig == dest:
        raise HTTPException(status_code=400, detail="Origin and destination must differ.")

    end_date = start_date + timedelta(days=days - 1)
    db = _db()
    try:
        rows = (
            db.query(FareObservation)
            .filter(
                FareObservation.origin == orig,
                FareObservation.destination == dest,
                FareObservation.departure_date >= start_date,
                FareObservation.departure_date <= end_date,
                FareObservation.is_valid == True,
            )
            .all()
        )
    finally:
        db.close()

    # Deduplicate cross-source flights per date (lowest fare per flight_number)
    by_date_flight: dict[date, dict[tuple[str, date], FareObservation]] = {}
    for r in rows:
        bucket = by_date_flight.setdefault(r.departure_date, {})
        key = (r.flight_number, r.departure_date)
        existing = bucket.get(key)
        if existing is None or r.price < existing.price:
            bucket[key] = r

    days_data: List[FareCalendarDay] = []
    for offset in range(days):
        d = start_date + timedelta(days=offset)
        deduped = list(by_date_flight.get(d, {}).values())
        if not deduped:
            days_data.append(
                FareCalendarDay(date=d, cheapest_fare=None, num_observations=0, data_mode="none")
            )
            continue
        live_rows_d = [r for r in deduped if r.source in _LIVE_SOURCES]
        if live_rows_d:
            cheapest = min(live_rows_d, key=lambda r: r.price)
            days_data.append(
                FareCalendarDay(
                    date=d,
                    cheapest_fare=round(float(cheapest.price), 2),
                    num_observations=len(live_rows_d),
                    data_mode="live_cached",
                    source_label=cheapest.source,
                )
            )
        else:
            cheapest = min(deduped, key=lambda r: r.price)
            days_data.append(
                FareCalendarDay(
                    date=d,
                    cheapest_fare=round(float(cheapest.price), 2),
                    num_observations=len(deduped),
                    data_mode="historical_sample",
                    source_label="Stored historical/sample DB",
                )
            )

    return FareCalendarResponse(
        origin=orig,
        destination=dest,
        start_date=start_date,
        days=days,
        days_data=days_data,
    )


# ═══════════════════════════════════════════════════════════════════════════════
# GET /api/index/history
# ═══════════════════════════════════════════════════════════════════════════════

@app.get("/api/index/history", response_model=IndexHistoryResponse, tags=["Index"])
def get_index_history(
    route: str = Query(
        default="ALL",
        description=(
            "'ALL' for the composite India RAPI, or ANY valid Indian airport pair like 'MAA-DEL'"
        ),
    ),
    days: int = Query(default=30, ge=1, le=365, description="Number of days window (1-365)"),
    source_mode: str = Query(
        default="auto",
        pattern="^(auto|sample|live)$",
        description="Data series filter: 'auto', 'sample' (historical/sample only), or 'live' (stored live only)",
    ),
    group_by: str = Query(
        default="collection_date",
        pattern="^(collection_date|departure_date)$",
        description="Time axis for live observation series: 'collection_date' (default, DATE(collected_at)) or 'departure_date'",
    ),
):
    """
    Returns historical Airfare Price Index values for:
    - `route=ALL`: Overall India Composite Laspeyres Index. Uses `daily_price_index`
      when populated in `auto`/`sample` mode; otherwise computes a strict live-only
      matched-route Laspeyres index grouped by `DATE(collected_at)` from genuine
      `LIVE_SOURCES` rows in `fare_observations`.
    - `route=ORIG-DEST`: Strictly that exact route's observations — never mixing
      composite data or unrelated routes. Live series default to `DATE(collected_at)`
      and flag `sufficient_for_trend=False` when fewer than 2 collection dates exist.
    """
    from index_calculation.calculator import (
        compute_live_index_series,
        get_base_period_info,
    )

    route = route.upper().strip()

    if route == "ALL":
        origin, dest = ALL_ORIGIN, ALL_DEST
    else:
        parts = route.split("-")
        if len(parts) != 2 or any(len(p) != 3 or not p.isalpha() for p in parts):
            raise HTTPException(
                status_code=400,
                detail="Route must be 'ALL' or a pair like 'DEL-BOM'.",
            )
        origin, dest = parts[0], parts[1]
        if origin == dest:
            raise HTTPException(
                status_code=400,
                detail="Origin and destination must differ.",
            )

    cutoff = date.today() - timedelta(days=days)
    is_composite = (origin == ALL_ORIGIN)

    db = _db()
    try:
        idx_rows = []
        live_obs_count = 0
        sample_obs_count = 0
        obs_rows_for_fallback = []

        if not is_composite:
            route_obs = (
                db.query(FareObservation)
                .filter(
                    FareObservation.origin == origin,
                    FareObservation.destination == dest,
                    FareObservation.is_valid == True,
                )
                .all()
            )
            live_rows_all = [r for r in route_obs if r.source in _LIVE_SOURCES]
            sample_rows_all = [r for r in route_obs if r.source not in _LIVE_SOURCES]
            live_obs_count = len(live_rows_all)
            sample_obs_count = len(sample_rows_all)

            if source_mode == "live":
                obs_rows_for_fallback = live_rows_all
            elif source_mode == "sample":
                obs_rows_for_fallback = sample_rows_all
            else:
                obs_rows_for_fallback = sample_rows_all if sample_rows_all else live_rows_all

        if (is_composite and source_mode in ("auto", "sample")) or (
            not is_composite and source_mode in ("auto", "sample")
        ):
            idx_rows = (
                db.query(DailyPriceIndex)
                .filter(
                    DailyPriceIndex.origin == origin,
                    DailyPriceIndex.destination == dest,
                    DailyPriceIndex.index_date >= cutoff,
                    DailyPriceIndex.booking_window_days == 14,
                )
                .order_by(DailyPriceIndex.index_date.asc())
                .all()
            )
    finally:
        db.close()

    # ── Path A: Composite ALL or Basket Route from daily_price_index ─────────
    if idx_rows:
        base_period_date, base_fares = get_base_period_info(booking_window=14)

        if is_composite:
            data_points = [
                IndexDataPoint(
                    date=r.index_date,
                    index_value=round(float(r.median_fare), 4),
                    avg_fare=round(float(r.mean_fare), 2),
                    pct_change_from_base=round(float(r.median_fare) - 100.0, 4),
                )
                for r in idx_rows
            ]
            num_obs = sum(int(r.num_observations) for r in idx_rows)
            note = (
                "Overall India Composite Laspeyres Index across the 6 basket routes "
                "(stored historical / sample data)."
            )
        else:
            base_fare = base_fares.get((origin, dest))
            if not base_fare or base_fare <= 0:
                base_fare = float(idx_rows[0].mean_fare) if idx_rows[0].mean_fare else 0.0
                base_period_date = idx_rows[0].index_date
            data_points = [
                IndexDataPoint(
                    date=r.index_date,
                    index_value=(
                        round((float(r.mean_fare) / base_fare) * 100.0, 4)
                        if base_fare > 0
                        else 100.0
                    ),
                    avg_fare=round(float(r.mean_fare), 2),
                    pct_change_from_base=(
                        round(((float(r.mean_fare) - base_fare) / base_fare) * 100.0, 4)
                        if base_fare > 0
                        else 0.0
                    ),
                )
                for r in idx_rows
            ]
            num_obs = sum(int(r.num_observations) for r in idx_rows)
            extra = (
                f" ({live_obs_count} stored live observations kept separate.)"
                if live_obs_count > 0
                else ""
            )
            note = (
                f"Route-specific daily index strictly for {origin}→{dest} "
                f"(stored historical / sample data; base {base_period_date} = 100).{extra}"
            )

        current_index = data_points[-1].index_value if data_points else None
        trend_7d: Optional[float] = None
        if len(data_points) >= 2:
            window = data_points[-min(7, len(data_points)):]
            first_val = window[0].index_value
            last_val = window[-1].index_value
            if first_val and first_val != 0:
                trend_7d = round(((last_val - first_val) / first_val) * 100, 4)

        return IndexHistoryResponse(
            route=route,
            days=days,
            base_value=100.0,
            base_period_date=base_period_date,
            data_source="daily_price_index",
            data_mode="simulated",
            num_observations=num_obs,
            live_observations=live_obs_count,
            sample_observations=sample_obs_count,
            sufficient_for_trend=len(data_points) >= 2,
            period_series_note=note,
            data_points=data_points,
            current_index=current_index,
            trend_7d_pct=trend_7d,
        )

    # ── Path B1: Composite ALL strict live-only fallback (no daily_price_index) ─
    if is_composite:
        if source_mode in ("auto", "live"):
            live_series = compute_live_index_series(days=days)
            if live_series["data_points"]:
                return IndexHistoryResponse(
                    route=route,
                    days=days,
                    base_value=100.0,
                    base_period_date=live_series["base_period_date"],
                    data_source=live_series["data_source"],
                    data_mode=live_series["data_mode"],
                    num_observations=live_series["num_observations"],
                    live_observations=live_series["num_observations"],
                    sample_observations=0,
                    sufficient_for_trend=live_series["sufficient_for_trend"],
                    period_series_note=live_series["period_series_note"],
                    data_points=[IndexDataPoint(**p) for p in live_series["data_points"]],
                    current_index=live_series["current_index"],
                    trend_7d_pct=live_series["trend_7d_pct"],
                )
        detail_mode = "stored live" if source_mode == "live" else "historical"
        raise HTTPException(
            status_code=404,
            detail=(
                f"No {detail_mode} observations found for route='{route}' "
                f"in the requested window."
            ),
        )

    # ── Path B2: Individual route from fare_observations ─────────────────────
    if not obs_rows_for_fallback:
        detail_mode = "stored live" if source_mode == "live" else "historical"
        raise HTTPException(
            status_code=404,
            detail=(
                f"No {detail_mode} observations found for route='{route}' "
                f"in the requested window."
            ),
        )

    # Determine strict provenance of selected series (never mix live & sample!)
    using_live = (
        source_mode == "live"
        or (source_mode == "auto" and sample_obs_count == 0 and live_obs_count > 0)
    )
    series_source = "fare_observations_live" if using_live else "fare_observations_sample"
    series_mode = "live_history" if using_live else "simulated"

    # Strict live collection-date grouping (default for live observations)
    if using_live and group_by == "collection_date":
        live_series = compute_live_index_series(origin=origin, destination=dest, days=days)
        if not live_series["data_points"]:
            raise HTTPException(
                status_code=404,
                detail=f"No valid live observations found for route='{route}'.",
            )
        return IndexHistoryResponse(
            route=route,
            days=days,
            base_value=100.0,
            base_period_date=live_series["base_period_date"],
            data_source=live_series["data_source"],
            data_mode=live_series["data_mode"],
            num_observations=live_series["num_observations"],
            live_observations=live_obs_count,
            sample_observations=sample_obs_count,
            sufficient_for_trend=live_series["sufficient_for_trend"],
            period_series_note=live_series["period_series_note"],
            data_points=[IndexDataPoint(**p) for p in live_series["data_points"]],
            current_index=live_series["current_index"],
            trend_7d_pct=live_series["trend_7d_pct"],
        )

    # Cross-source deduplication: keep lowest fare per physical (flight_number, departure_date)
    best_by_flight: dict[tuple[str, date], FareObservation] = {}
    for r in obs_rows_for_fallback:
        key = (r.flight_number, r.departure_date)
        existing = best_by_flight.get(key)
        if existing is None or r.price < existing.price:
            best_by_flight[key] = r

    deduped_obs = list(best_by_flight.values())

    # Group strictly by departure_date ascending for sample routes or explicit group_by=departure_date
    by_date: dict[date, list[float]] = {}
    for r in deduped_obs:
        by_date.setdefault(r.departure_date, []).append(float(r.price))

    all_dates_sorted = sorted(by_date.keys())
    if not all_dates_sorted:
        raise HTTPException(
            status_code=404,
            detail=f"No valid observations found for route='{route}'.",
        )

    # True base period = earliest stored date for THIS exact route (index = 100.0)
    base_period_date = all_dates_sorted[0]
    base_fares_list = by_date[base_period_date]
    base_fare = sum(base_fares_list) / len(base_fares_list)

    # Respect timeframe cap (take latest `days` span from the end of available dates if longer)
    if days < 365 and len(all_dates_sorted) > 1:
        max_date = all_dates_sorted[-1]
        span_cutoff = max_date - timedelta(days=days)
        selected_dates = [d for d in all_dates_sorted if d >= span_cutoff]
        if not selected_dates:
            selected_dates = all_dates_sorted
    else:
        selected_dates = all_dates_sorted

    data_points = []
    for d in selected_dates:
        avg_f = sum(by_date[d]) / len(by_date[d])
        idx_val = round((avg_f / base_fare) * 100.0, 4) if base_fare > 0 else 100.0
        pct_chg = round(((avg_f - base_fare) / base_fare) * 100.0, 4) if base_fare > 0 else 0.0
        data_points.append(
            IndexDataPoint(
                date=d,
                index_value=idx_val,
                avg_fare=round(avg_f, 2),
                pct_change_from_base=pct_chg,
            )
        )

    current_index = data_points[-1].index_value if data_points else None
    trend_7d = None
    if len(data_points) >= 2:
        window = data_points[-min(7, len(data_points)):]
        first_val = window[0].index_value
        last_val = window[-1].index_value
        if first_val and first_val != 0:
            trend_7d = round(((last_val - first_val) / first_val) * 100, 4)

    src_label = "stored live observations" if using_live else "stored historical / sample observations"
    note = (
        f"Route-specific series built strictly from {len(deduped_obs)} deduplicated "
        f"{src_label} for {origin}→{dest} grouped by departure date "
        f"(base {base_period_date} = 100)."
    )
    if len(data_points) < 2:
        note = (
            f"Only 1 date ({data_points[0].date}) with {len(deduped_obs)} {src_label} "
            f"is stored for {origin}→{dest}. Multi-day data is required to plot a trend."
        )

    return IndexHistoryResponse(
        route=route,
        days=days,
        base_value=100.0,
        base_period_date=base_period_date,
        data_source=series_source,
        data_mode=series_mode,
        num_observations=len(deduped_obs),
        live_observations=live_obs_count,
        sample_observations=sample_obs_count,
        sufficient_for_trend=len(data_points) >= 2,
        period_series_note=note,
        data_points=data_points,
        current_index=current_index,
        trend_7d_pct=trend_7d,
    )


@app.get("/api/index/booking-windows", response_model=BookingWindowResponse, tags=["Index"])
def get_booking_window_index(
    route: str = Query(
        default="ALL",
        description="'ALL' across all routes, or a route pair like 'DEL-BOM'",
    ),
    source_mode: str = Query(
        default="auto",
        pattern="^(auto|live|sample)$",
        description="Data filter: 'auto' (prefers sample if present else live, never mixed), 'live', or 'sample'",
    ),
):
    """
    Returns average/min/max fares and a 14-day-indexed curve across booking
    windows. Never mixes live and sample observations.
    """
    from index_calculation.calculator import compute_booking_window_summary

    route = route.upper().strip()
    if route == "ALL":
        origin, dest = None, None
    else:
        parts = route.split("-")
        if len(parts) != 2 or any(len(p) != 3 for p in parts):
            raise HTTPException(
                status_code=400,
                detail="Route must be 'ALL' or a pair like 'DEL-BOM'.",
            )
        origin, dest = parts[0], parts[1]

    effective_mode = source_mode
    if source_mode == "auto":
        db = _db()
        try:
            q_sample = db.query(func.count(FareObservation.id)).filter(
                FareObservation.is_valid == True,
                FareObservation.source.notin_(_LIVE_SOURCES),
            )
            q_live = db.query(func.count(FareObservation.id)).filter(
                FareObservation.is_valid == True,
                FareObservation.source.in_(_LIVE_SOURCES),
            )
            if origin and dest:
                q_sample = q_sample.filter(
                    FareObservation.origin == origin,
                    FareObservation.destination == dest,
                )
                q_live = q_live.filter(
                    FareObservation.origin == origin,
                    FareObservation.destination == dest,
                )
            sample_cnt = q_sample.scalar() or 0
            live_cnt = q_live.scalar() or 0
        finally:
            db.close()
        if sample_cnt == 0 and live_cnt > 0:
            effective_mode = "live"
        else:
            effective_mode = "sample"

    points = compute_booking_window_summary(
        origin=origin,
        destination=dest,
        source_mode=effective_mode,
    )
    if not points:
        detail_mode = "live booking-window" if effective_mode == "live" else "booking-window"
        raise HTTPException(
            status_code=404,
            detail=f"No {detail_mode} observations found for route='{route}'.",
        )

    is_live = effective_mode == "live"
    return BookingWindowResponse(
        route=route,
        reference_window_days=14,
        data_mode="live" if is_live else "simulated",
        data_provider=(
            "Stored Live Fare Observations"
            if is_live
            else "Stored Fare Observations (Sample / Historical)"
        ),
        windows=[BookingWindowPoint(**p) for p in points],
    )


# ═══════════════════════════════════════════════════════════════════════════════
# GET /api/analytics/summary
# ═══════════════════════════════════════════════════════════════════════════════

@app.get("/api/analytics/summary", response_model=AnalyticsSummaryResponse, tags=["Analytics"])
def get_analytics_summary(
    source_mode: str = Query(
        default="auto",
        pattern="^(auto|live|sample)$",
        description="Data filter: 'auto' (live-only when daily_price_index is empty), 'live', or 'sample'",
    ),
):
    """
    Returns KPI metrics for the dashboard:
    - Current composite RAPI index value
    - 7-day / recent index trend
    - Cheapest, most expensive, and most volatile routes
    - Per-route breakdown
    - Source price comparison

    In `live` mode (and in `auto` mode when `daily_price_index` has 0 rows),
    all KPIs are calculated strictly from `LIVE_SOURCES` rows in
    `fare_observations` — never from synthetic or fallback data.
    """
    from index_calculation.calculator import compute_live_analytics_summary

    today = date.today()
    week_ago = today - timedelta(days=7)

    use_live_only = (source_mode == "live")
    if source_mode == "auto":
        db_check = _db()
        try:
            idx_total = db_check.query(func.count(DailyPriceIndex.id)).scalar() or 0
        finally:
            db_check.close()
        if idx_total == 0:
            use_live_only = True

    if use_live_only:
        live_summary = compute_live_analytics_summary()
        return AnalyticsSummaryResponse(
            computed_at=datetime.utcnow(),
            data_mode=live_summary["data_mode"],
            base_period_date=live_summary["base_period_date"],
            composite_index=live_summary["composite_index"],
            index_trend_7d_pct=live_summary["index_trend_7d_pct"],
            cheapest_route=(
                RouteKPI(**live_summary["cheapest_route"])
                if live_summary["cheapest_route"]
                else None
            ),
            most_expensive_route=(
                RouteKPI(**live_summary["most_expensive_route"])
                if live_summary["most_expensive_route"]
                else None
            ),
            most_volatile_route=(
                RouteKPI(**live_summary["most_volatile_route"])
                if live_summary["most_volatile_route"]
                else None
            ),
            route_breakdown=[RouteKPI(**r) for r in live_summary["route_breakdown"]],
            source_comparison=[
                SourceBreakdown(**s) for s in live_summary["source_comparison"]
            ],
            total_observations=live_summary["total_observations"],
            total_routes=live_summary["total_routes"],
            total_airlines=live_summary["total_airlines"],
            collection_dates_count=live_summary["collection_dates_count"],
            routes_with_trend_history=live_summary["routes_with_trend_history"],
            period_note=live_summary["period_note"],
        )

    db = _db()
    try:
        # Latest composite index
        composite_row = (
            db.query(DailyPriceIndex)
            .filter(
                DailyPriceIndex.origin == ALL_ORIGIN,
                DailyPriceIndex.destination == ALL_DEST,
                DailyPriceIndex.booking_window_days == 14,
            )
            .order_by(DailyPriceIndex.index_date.desc())
            .first()
        )
        composite_index = composite_row.median_fare if composite_row else None

        # 7-day trend for composite
        trend_7d: Optional[float] = None
        old_composite = (
            db.query(DailyPriceIndex)
            .filter(
                DailyPriceIndex.origin == ALL_ORIGIN,
                DailyPriceIndex.destination == ALL_DEST,
                DailyPriceIndex.booking_window_days == 14,
                DailyPriceIndex.index_date <= week_ago,
            )
            .order_by(DailyPriceIndex.index_date.desc())
            .first()
        )
        if composite_index and old_composite and old_composite.median_fare:
            trend_7d = round(
                ((composite_index - old_composite.median_fare) / old_composite.median_fare) * 100,
                4,
            )

        # Per-route current stats (latest index_date per route)
        from index_calculation.calculator import ROUTE_WEIGHTS, get_base_period_info

        base_period_date, base_fares = get_base_period_info(booking_window=14)
        route_kpis: List[RouteKPI] = []
        for (origin, dest) in ROUTE_WEIGHTS:
            row = (
                db.query(DailyPriceIndex)
                .filter(
                    DailyPriceIndex.origin == origin,
                    DailyPriceIndex.destination == dest,
                    DailyPriceIndex.booking_window_days == 14,
                )
                .order_by(DailyPriceIndex.index_date.desc())
                .first()
            )
            if row:
                base_fare = base_fares.get((origin, dest), 0.0)
                if base_fare > 0:
                    route_idx = round((float(row.mean_fare) / base_fare) * 100.0, 2)
                    pct_chg = round(((float(row.mean_fare) - base_fare) / base_fare) * 100.0, 2)
                else:
                    route_idx = 100.0
                    pct_chg = 0.0
                spread_pct = (
                    round(((float(row.max_fare) - float(row.min_fare)) / float(row.mean_fare)) * 100.0, 2)
                    if row.mean_fare and row.mean_fare > 0
                    else 0.0
                )
                route_kpis.append(
                    RouteKPI(
                        route=f"{origin}-{dest}",
                        avg_fare=round(float(row.mean_fare), 2),
                        index_value=route_idx,
                        pct_change=pct_chg,
                        spread_pct=spread_pct,
                    )
                )

        # Identify extremes
        cheapest_route = min(route_kpis, key=lambda r: r.avg_fare) if route_kpis else None
        most_expensive_route = max(route_kpis, key=lambda r: r.avg_fare) if route_kpis else None
        most_volatile_route = max(route_kpis, key=lambda r: r.spread_pct) if route_kpis else None

        # Source comparison — synthetic historical sources only (do NOT mix live provider rows)
        source_rows = (
            db.query(
                FareObservation.source,
                func.avg(FareObservation.price).label("avg_price"),
                func.count(FareObservation.id).label("n"),
            )
            .filter(
                FareObservation.departure_date >= today,
                FareObservation.booking_window_days == 14,
                FareObservation.is_valid == True,
                FareObservation.source.notin_(_LIVE_SOURCES),
            )
            .group_by(FareObservation.source)
            .order_by(func.avg(FareObservation.price).asc())
            .all()
        )

        source_breakdown: List[SourceBreakdown] = []
        min_source_price = source_rows[0].avg_price if source_rows else 1.0
        for s in source_rows:
            source_breakdown.append(
                SourceBreakdown(
                    source=s.source,
                    avg_price=round(float(s.avg_price), 2),
                    num_observations=int(s.n),
                    pct_above_cheapest=round(
                        ((float(s.avg_price) - float(min_source_price)) / float(min_source_price)) * 100
                        if min_source_price
                        else 0.0,
                        2,
                    ),
                )
            )

    finally:
        db.close()

    return AnalyticsSummaryResponse(
        computed_at=datetime.utcnow(),
        data_mode="simulated" if composite_index is not None else "none",
        base_period_date=base_period_date,
        composite_index=composite_index,
        index_trend_7d_pct=trend_7d,
        cheapest_route=cheapest_route,
        most_expensive_route=most_expensive_route,
        most_volatile_route=most_volatile_route,
        route_breakdown=route_kpis,
        source_comparison=source_breakdown,
    )


# ═══════════════════════════════════════════════════════════════════════════════
# POST /api/pipeline/run
# ═══════════════════════════════════════════════════════════════════════════════

@app.post("/api/pipeline/run", response_model=PipelineRunResponse, tags=["Pipeline"])
def run_pipeline():
    """
    Triggers a full data pipeline cycle:
    1. Collect fresh simulated fare prices (all 6 routes, all booking windows)
    2. Clean and deduplicate the records
    3. Save cleaned observations to `fare_observations`
    4. Run index calculation and save to `daily_price_index`

    Returns a full summary of counts and timings.
    """
    t0 = time.perf_counter()
    errors = 0

    # Step 1: Collect
    from scraper.collectors.india_airlines import IndiaAirfareCollector
    collector = IndiaAirfareCollector()
    try:
        records, summary = collector.run()
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Collection failed: {_scrub_any_secret(str(exc))}")

    # Step 2: Clean
    from data_processing.cleaning import clean_records
    try:
        cleaning_result = clean_records(records)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Cleaning failed: {_scrub_any_secret(str(exc))}")

    # Step 3: Save observations
    from database.db import save_fare_observations
    try:
        save_result = save_fare_observations(cleaning_result.cleaned_df)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"DB save failed: {_scrub_any_secret(str(exc))}")

    # Step 4: Index calculation
    idx_result = run_index_calculation(index_date=date.today(), verbose=False)

    duration = round(time.perf_counter() - t0, 3)

    return PipelineRunResponse(
        status="success",
        collection_date=date.today(),
        records_collected=summary.records_collected,
        records_cleaned=cleaning_result.clean_count,
        duplicates_removed=(
            cleaning_result.removed_exact_duplicates
            + cleaning_result.removed_invalid_price
            + cleaning_result.removed_wrong_currency
        ),
        db_observations_inserted=save_result["inserted"],
        composite_index=idx_result.get("composite_index"),
        index_rows_saved=idx_result.get("db_rows_saved", 0),
        duration_seconds=duration,
        errors=errors + summary.errors,
    )


# ═══════════════════════════════════════════════════════════════════════════════
# Apify Google Flights Prices API Endpoints
# ═══════════════════════════════════════════════════════════════════════════════

@app.get("/api/apify/status", response_model=ApifyStatusResponse, tags=["Apify"])
def get_apify_status():
    """
    Reports whether `APIFY_API_TOKEN` is configured in `.env` and the target
    actor slug — never exposes the token itself.
    """
    return ApifyStatusResponse(
        configured=settings.apify_configured,
        actor_id=settings.APIFY_GOOGLE_FLIGHTS_ACTOR,
        timeout_seconds=settings.APIFY_TIMEOUT_SECONDS,
        use_apify_proxy=settings.APIFY_USE_PROXY,
    )


@app.post("/api/apify/collect", response_model=ApifyCollectResponse, tags=["Apify"])
def collect_via_apify(payload: ApifyCollectRequest):
    """
    Run the Apify Google Flights Prices API actor for the requested route and
    dates, clean any returned INR records through `data_processing.cleaning`,
    and optionally persist them into `fare_observations`.

    Never falls back to fake data. Returns `status="success"` ONLY when real
    flight records are returned and pass INR validation; otherwise returns
    `status="no_data"` (or an HTTP error) with full diagnostics from Apify's
    `RUN_SUMMARY`.
    """
    from data_processing.cleaning import clean_records
    from database.db import save_fare_observations
    from scraper.collectors.apify_google_flights import (
        ApifyAPIError,
        ApifyConfigError,
        ApifyGoogleFlightsCollector,
        ApifyRunError,
        validate_route_inputs,
    )

    try:
        origin, dest = validate_route_inputs(
            payload.origin,
            payload.destination,
            payload.departure_date,
            payload.return_date,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    collector = ApifyGoogleFlightsCollector(
        api_token=settings.APIFY_API_TOKEN,
        actor_id=settings.APIFY_GOOGLE_FLIGHTS_ACTOR,
        timeout_seconds=settings.APIFY_TIMEOUT_SECONDS,
        use_apify_proxy=settings.APIFY_USE_PROXY,
    )

    try:
        result = collector.fetch_route(
            origin=origin,
            destination=dest,
            departure_date=payload.departure_date,
            return_date=payload.return_date,
            adults=payload.adults,
            travel_class=payload.travel_class,
            max_items=payload.max_items,
            currency="INR",
            country="in",
            use_apify_proxy=payload.use_apify_proxy,
        )
    except ApifyConfigError as exc:
        raise HTTPException(status_code=503, detail=_scrub_any_secret(str(exc)))
    except ApifyAPIError as exc:
        status_code = exc.status_code if exc.status_code in (401, 402, 403, 404) else 502
        raise HTTPException(status_code=status_code, detail=_scrub_any_secret(str(exc)))
    except ApifyRunError as exc:
        raise HTTPException(status_code=502, detail=_scrub_any_secret(str(exc)))

    diag = ApifyDiagnostics(
        run_id=result.diagnostics.run_id,
        run_status=result.diagnostics.run_status,
        status_message=result.diagnostics.status_message,
        actor_error=result.diagnostics.actor_error,
        proxy_tier=result.diagnostics.proxy_tier,
        searches_ok=result.diagnostics.searches_ok,
        searches_failed=result.diagnostics.searches_failed,
        dataset_items_count=result.diagnostics.dataset_items_count,
        skipped_non_inr=result.diagnostics.skipped_non_inr,
        skipped_invalid=result.diagnostics.skipped_invalid,
        non_inr_currencies=result.diagnostics.non_inr_currencies,
    )

    if not result.records:
        reason = (
            diag.actor_error
            or diag.status_message
            or "Actor completed without returning valid INR flight records."
        )
        return ApifyCollectResponse(
            status="no_data",
            origin=origin,
            destination=dest,
            departure_date=payload.departure_date,
            return_date=payload.return_date,
            records_converted=0,
            records_cleaned=0,
            duplicates_removed=0,
            db_observations_inserted=0,
            db_duplicates_skipped=0,
            duration_seconds=result.duration_seconds,
            message=f"No live INR flight records collected: {reason}",
            diagnostics=diag,
            offers=[],
        )

    cleaning_result = clean_records(result.records)
    duplicates_removed = (
        cleaning_result.removed_exact_duplicates
        + cleaning_result.removed_invalid_price
        + cleaning_result.removed_wrong_currency
    )

    inserted = 0
    skipped = 0
    if payload.save_to_db and not cleaning_result.cleaned_df.empty:
        save_result = save_fare_observations(cleaning_result.cleaned_df)
        inserted = save_result["inserted"]
        skipped = save_result["skipped_duplicates"]

    cheapest = result.rich_offers[0]["price"] if result.rich_offers else None
    offers = [
        FlightOffer(**row, is_cheapest=(cheapest is not None and row["price"] == cheapest))
        for row in result.rich_offers
    ]

    return ApifyCollectResponse(
        status="success",
        origin=origin,
        destination=dest,
        departure_date=payload.departure_date,
        return_date=payload.return_date,
        records_converted=len(result.records),
        records_cleaned=cleaning_result.clean_count,
        duplicates_removed=duplicates_removed,
        db_observations_inserted=inserted,
        db_duplicates_skipped=skipped,
        duration_seconds=result.duration_seconds,
        message=(
            f"Collected {len(result.records)} live INR flights "
            f"({cleaning_result.clean_count} clean, {inserted} saved)."
        ),
        diagnostics=diag,
        offers=offers,
    )


# ── Root redirect ─────────────────────────────────────────────────────────────

@app.get("/", include_in_schema=False)
def root():
    return {
        "app": settings.APP_NAME,
        "version": "0.2.0",
        "docs": "/docs",
        "health": "/api/health",
    }
