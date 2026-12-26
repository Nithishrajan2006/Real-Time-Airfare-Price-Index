"""
backend/schemas.py
==================
Pydantic response models for all FastAPI endpoints.
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Dict, List, Optional

from pydantic import BaseModel, Field


# ── Health ────────────────────────────────────────────────────────────────────

class DBCounts(BaseModel):
    fare_observations: int
    daily_index_rows: int


class HealthResponse(BaseModel):
    status: str
    version: str
    db_reachable: bool
    record_counts: DBCounts
    data_mode: str = "simulated"
    data_provider: str = "Calibrated Simulator (No API Key)"
    timestamp: datetime


# ── Flight Search ─────────────────────────────────────────────────────────────

class FlightOffer(BaseModel):
    airline: str
    flight_number: str
    source: str
    origin: str
    destination: str
    departure_date: date
    price: float = Field(..., description="One-way economy fare in INR")
    currency: str = "INR"
    stops: int = 0
    booking_window_days: int
    is_cheapest: bool = False
    departure_time: Optional[str] = Field(None, description="Real HH:MM departure when from live API")
    arrival_time: Optional[str] = Field(None, description="Real HH:MM arrival when from live API")
    duration_minutes: Optional[int] = Field(None, description="Real duration in minutes when from live API")
    airline_logo: Optional[str] = Field(None, description="Verified https airline logo URL from live API")
    booking_token: Optional[str] = Field(None, description="Provider token for lazy booking-options lookup")
    google_flights_url: Optional[str] = Field(None, description="Direct Google Flights URL returned by SerpApi")
    booking_url: Optional[str] = Field(None, description="Direct partner booking URL if returned by provider")


class BookingOption(BaseModel):
    provider: str
    price: float
    currency: str = "INR"
    is_airline: bool = False
    option_title: Optional[str] = None
    is_cheapest: bool = False
    price_diff_from_cheapest: float = 0.0
    booking_url: Optional[str] = None
    booking_post_data: Optional[str] = None
    booking_method: Optional[str] = Field(None, description="'POST', 'GET', or None")
    airline_logos: List[str] = Field(default_factory=list)
    baggage_prices: List[str] = Field(default_factory=list)


class BookingOptionsRequest(BaseModel):
    origin: str = Field(..., min_length=3, max_length=3)
    destination: str = Field(..., min_length=3, max_length=3)
    departure_date: date
    booking_token: str = Field(..., min_length=5)
    return_date: Optional[date] = None
    adults: int = Field(default=1, ge=1, le=9)


class BookingOptionsResponse(BaseModel):
    origin: str
    destination: str
    departure_date: date
    data_source: str = "Google Flights (SerpApi)"
    google_flights_url: Optional[str] = None
    fetched_at: datetime
    cached: bool = False
    total_options: int = 0
    has_official_airline_link: bool = False
    official_airline_provider: Optional[str] = None
    options: List[BookingOption] = Field(default_factory=list)


class HistoricalFareComparison(BaseModel):
    status: str = Field(..., description="'compared' when historical baseline exists, else 'no_history'")
    origin: str
    destination: str
    departure_date: date
    live_price: Optional[float] = None
    historical_avg_fare: Optional[float] = None
    historical_min_fare: Optional[float] = None
    historical_max_fare: Optional[float] = None
    price_difference: Optional[float] = Field(None, description="live_price - historical_avg_fare (INR)")
    pct_difference: Optional[float] = Field(None, description="Percentage difference vs historical average")
    verdict: str = Field(
        ...,
        description="'below_average', 'above_average', 'at_average', or 'no_history'",
    )
    verdict_label: str
    target_booking_window_days: int
    matched_booking_window_days: Optional[int] = None
    window_match_type: str = Field(
        ..., description="'exact', 'nearest_within_tolerance', or 'none'"
    )
    stops_filter: Optional[int] = None
    num_observations: int = 0
    historical_live_count: int = 0
    historical_sample_count: int = 0
    historical_data_mode: str = Field(
        ..., description="'live_history', 'mixed', 'sample', or 'none'"
    )
    baseline_note: str


class FareCalendarDay(BaseModel):
    date: date
    cheapest_fare: Optional[float] = None
    num_observations: int = 0
    data_mode: str = Field(
        ..., description="'live_cached', 'historical_sample', or 'none'"
    )
    source_label: Optional[str] = None


class FareCalendarResponse(BaseModel):
    origin: str
    destination: str
    start_date: date
    days: int
    days_data: List[FareCalendarDay]


class FlightSearchResponse(BaseModel):
    origin: str
    destination: str
    departure_date: date
    total_offers: int
    cheapest_fare: float
    most_expensive_fare: float
    price_spread_pct: float = Field(
        ..., description="(max-min)/min × 100 — how much prices vary across sources"
    )
    data_mode: str = "simulated"
    data_provider: str = "Calibrated Simulator (No API Key)"
    last_fetched_at: Optional[datetime] = Field(
        None, description="UTC timestamp when offers were fetched or generated"
    )
    db_observations_saved: int = Field(
        default=0, description="New validated live observations persisted to DB on this search"
    )
    db_duplicates_skipped: int = Field(
        default=0, description="Duplicate observations skipped during persistence"
    )
    historical_comparison: Optional[HistoricalFareComparison] = None
    google_flights_url: Optional[str] = Field(
        None, description="Direct Google Flights search results URL returned by SerpApi"
    )
    offers: List[FlightOffer]


# ── Verified Indian Airports ──────────────────────────────────────────────────

class AirportInfo(BaseModel):
    code: str
    city: str
    name: str
    state: str
    region: str
    category: str
    lat: float
    lon: float


class AirportsResponse(BaseModel):
    total: int
    regions: List[str]
    airports: List[AirportInfo]


# ── Index History ─────────────────────────────────────────────────────────────

class IndexDataPoint(BaseModel):
    date: date
    index_value: float
    avg_fare: float
    pct_change_from_base: float = Field(
        ..., description="(index_value - 100) — positive means more expensive than base"
    )


class IndexHistoryResponse(BaseModel):
    route: str
    days: int
    base_value: float = 100.0
    base_period_date: Optional[date] = Field(
        None, description="Actual earliest stored base-period date corresponding to index 100.0"
    )
    data_source: str = Field(
        default="daily_price_index",
        description="'daily_price_index', 'fare_observations_sample', or 'fare_observations_live'",
    )
    data_mode: str = Field(
        default="simulated",
        description="'simulated', 'live_history', or 'none'",
    )
    num_observations: int = Field(default=0, description="Observations backing the returned series")
    live_observations: int = Field(default=0, description="Stored live observations for this exact route")
    sample_observations: int = Field(default=0, description="Stored sample/historical observations for this exact route")
    sufficient_for_trend: bool = Field(
        default=True, description="True only when >= 2 distinct dates exist for charting a trend"
    )
    period_series_note: Optional[str] = None
    data_points: List[IndexDataPoint]
    current_index: Optional[float]
    trend_7d_pct: Optional[float] = Field(
        None, description="% change over last 7 available data points"
    )


class BookingWindowPoint(BaseModel):
    booking_window_days: int
    avg_fare: float
    min_fare: float
    max_fare: float
    num_observations: int
    index_vs_14d: float = Field(
        ..., description="Fare index relative to the 14-day booking window (14d = 100.0)"
    )


class BookingWindowResponse(BaseModel):
    route: str
    reference_window_days: int = 14
    data_mode: str = "simulated"
    data_provider: str = "Calibrated Sample Data (Development)"
    windows: List[BookingWindowPoint]


# ── Analytics Summary ─────────────────────────────────────────────────────────

class RouteKPI(BaseModel):
    route: str
    avg_fare: float
    index_value: float = Field(..., description="Base-100 route sub-index relative to base_period_date")
    pct_change: float = Field(..., description="Percentage change vs base_period_date fare")
    spread_pct: float = Field(default=0.0, description="Intra-day fare dispersion: (max - min) / mean * 100")
    num_observations: Optional[int] = Field(default=None, description="Deduplicated observations backing this route KPI")
    collection_dates_count: Optional[int] = Field(default=None, description="Distinct collection dates observed for this route")
    has_trend_history: Optional[bool] = Field(default=None, description="True only when >= 2 collection dates exist for this route")


class SourceBreakdown(BaseModel):
    source: str
    avg_price: float
    num_observations: int
    pct_above_cheapest: float


class AnalyticsSummaryResponse(BaseModel):
    computed_at: datetime
    data_mode: str = Field(
        default="simulated",
        description="'live_history', 'simulated', or 'none'",
    )
    base_period_date: Optional[date] = Field(
        None, description="Actual earliest stored base-period date corresponding to index 100.0"
    )
    composite_index: Optional[float]
    index_trend_7d_pct: Optional[float]
    cheapest_route: Optional[RouteKPI]
    most_expensive_route: Optional[RouteKPI]
    most_volatile_route: Optional[RouteKPI]
    route_breakdown: List[RouteKPI]
    source_comparison: List[SourceBreakdown]
    total_observations: Optional[int] = None
    total_routes: Optional[int] = None
    total_airlines: Optional[int] = None
    collection_dates_count: Optional[int] = None
    routes_with_trend_history: Optional[int] = None
    period_note: Optional[str] = None


# ── Pipeline Run ──────────────────────────────────────────────────────────────

class PipelineRunResponse(BaseModel):
    status: str
    collection_date: date
    records_collected: int
    records_cleaned: int
    duplicates_removed: int
    db_observations_inserted: int
    composite_index: Optional[float]
    index_rows_saved: int
    duration_seconds: float
    errors: int


# ── Apify Google Flights Integration ─────────────────────────────────────────

class ApifyStatusResponse(BaseModel):
    configured: bool
    actor_id: str
    timeout_seconds: int
    use_apify_proxy: bool


class ApifyCollectRequest(BaseModel):
    origin: str = Field(..., min_length=3, max_length=3, description="IATA origin code, e.g. MAA")
    destination: str = Field(..., min_length=3, max_length=3, description="IATA destination code, e.g. DEL")
    departure_date: date = Field(..., description="Departure date YYYY-MM-DD")
    return_date: Optional[date] = Field(None, description="Optional return date YYYY-MM-DD")
    adults: int = Field(default=1, ge=1, le=9)
    travel_class: str = Field(default="economy")
    max_items: int = Field(default=20, ge=1, le=100)
    use_apify_proxy: Optional[bool] = Field(
        default=None,
        description="Override APIFY_USE_PROXY for this run (datacenter proxies may fail to reach Google).",
    )
    save_to_db: bool = Field(
        default=True,
        description="Clean and persist valid INR observations into fare_observations.",
    )


class ApifyDiagnostics(BaseModel):
    run_id: Optional[str] = None
    run_status: Optional[str] = None
    status_message: Optional[str] = None
    actor_error: Optional[str] = None
    proxy_tier: Optional[str] = None
    searches_ok: int = 0
    searches_failed: int = 0
    dataset_items_count: int = 0
    skipped_non_inr: int = 0
    skipped_invalid: int = 0
    non_inr_currencies: List[str] = Field(default_factory=list)


class ApifyCollectResponse(BaseModel):
    status: str = Field(..., description="'success' only when real INR flight records were collected; otherwise 'no_data'")
    provider: str = "Google Flights (Apify)"
    origin: str
    destination: str
    departure_date: date
    return_date: Optional[date] = None
    records_converted: int
    records_cleaned: int
    duplicates_removed: int
    db_observations_inserted: int
    db_duplicates_skipped: int
    duration_seconds: float
    message: str
    diagnostics: ApifyDiagnostics
    offers: List[FlightOffer] = Field(default_factory=list)
