// ── Health ──────────────────────────────────────────────────────────────────

export interface DBCounts {
  fare_observations: number
  daily_index_rows: number
}

export interface HealthResponse {
  status: string
  version: string
  db_reachable: boolean
  record_counts: DBCounts
  data_mode?: 'live' | 'simulated'
  data_provider?: string
  timestamp: string
}

// ── Flight Search ────────────────────────────────────────────────────────────

export interface FlightOffer {
  airline: string
  flight_number: string
  source: string
  origin: string
  destination: string
  departure_date: string
  price: number
  currency: string
  stops: number
  booking_window_days: number
  is_cheapest: boolean
  departure_time?: string | null
  arrival_time?: string | null
  duration_minutes?: number | null
  airline_logo?: string | null
  booking_token?: string | null
  google_flights_url?: string | null
  booking_url?: string | null
}

export interface BookingOption {
  provider: string
  price: number
  currency: string
  is_airline: boolean
  option_title?: string | null
  is_cheapest: boolean
  price_diff_from_cheapest: number
  booking_url?: string | null
  booking_post_data?: string | null
  booking_method?: 'POST' | 'GET' | null
  airline_logos: string[]
  baggage_prices: string[]
}

export interface BookingOptionsResponse {
  origin: string
  destination: string
  departure_date: string
  data_source: string
  google_flights_url?: string | null
  fetched_at: string
  cached: boolean
  total_options: number
  has_official_airline_link?: boolean
  official_airline_provider?: string | null
  options: BookingOption[]
}

export interface HistoricalFareComparison {
  status: 'compared' | 'no_history'
  origin: string
  destination: string
  departure_date: string
  live_price?: number | null
  historical_avg_fare?: number | null
  historical_min_fare?: number | null
  historical_max_fare?: number | null
  price_difference?: number | null
  pct_difference?: number | null
  verdict: 'below_average' | 'above_average' | 'at_average' | 'no_history'
  verdict_label: string
  target_booking_window_days: number
  matched_booking_window_days?: number | null
  window_match_type: 'exact' | 'nearest_within_tolerance' | 'none'
  stops_filter?: number | null
  num_observations: number
  historical_live_count: number
  historical_sample_count: number
  historical_data_mode: 'live_history' | 'mixed' | 'sample' | 'none'
  baseline_note: string
}

export interface FareCalendarDay {
  date: string
  cheapest_fare: number | null
  num_observations: number
  data_mode: 'live_cached' | 'historical_sample' | 'none'
  source_label?: string | null
}

export interface FareCalendarResponse {
  origin: string
  destination: string
  start_date: string
  days: number
  days_data: FareCalendarDay[]
}

export interface FlightSearchResponse {
  origin: string
  destination: string
  departure_date: string
  total_offers: number
  cheapest_fare: number
  most_expensive_fare: number
  price_spread_pct: number
  data_mode?: 'live' | 'simulated'
  data_provider?: string
  last_fetched_at?: string | null
  db_observations_saved?: number
  db_duplicates_skipped?: number
  historical_comparison?: HistoricalFareComparison | null
  google_flights_url?: string | null
  offers: FlightOffer[]
}

// ── Verified Indian Airports ────────────────────────────────────────────────

export interface AirportInfo {
  code: string
  city: string
  name: string
  state: string
  region: string
  category: string
  lat: number
  lon: number
}

export interface AirportsResponse {
  total: number
  regions: string[]
  airports: AirportInfo[]
}

// ── Index History ────────────────────────────────────────────────────────────

export interface IndexDataPoint {
  date: string
  index_value: number
  avg_fare: number
  pct_change_from_base: number
}

export interface IndexHistoryResponse {
  route: string
  days: number
  base_value: number
  base_period_date?: string | null
  data_source?: string
  data_mode?: 'simulated' | 'live_history' | 'none'
  num_observations?: number
  live_observations?: number
  sample_observations?: number
  sufficient_for_trend?: boolean
  period_series_note?: string | null
  data_points: IndexDataPoint[]
  current_index: number | null
  trend_7d_pct: number | null
}

// ── Booking-Window Index ─────────────────────────────────────────────────────

export interface BookingWindowPoint {
  booking_window_days: number
  avg_fare: number
  min_fare: number
  max_fare: number
  num_observations: number
  index_vs_14d: number
}

export interface BookingWindowResponse {
  route: string
  reference_window_days: number
  data_mode: 'live' | 'simulated'
  data_provider: string
  windows: BookingWindowPoint[]
}

// ── Analytics Summary ────────────────────────────────────────────────────────

export interface RouteKPI {
  route: string
  avg_fare: number
  index_value: number
  pct_change: number
  spread_pct?: number
  num_observations?: number | null
  collection_dates_count?: number | null
  has_trend_history?: boolean | null
}

export interface SourceBreakdown {
  source: string
  avg_price: number
  num_observations: number
  pct_above_cheapest: number
}

export interface AnalyticsSummaryResponse {
  computed_at: string
  data_mode?: 'live_history' | 'simulated' | 'none'
  base_period_date?: string | null
  composite_index: number | null
  index_trend_7d_pct: number | null
  cheapest_route: RouteKPI | null
  most_expensive_route: RouteKPI | null
  most_volatile_route: RouteKPI | null
  route_breakdown: RouteKPI[]
  source_comparison: SourceBreakdown[]
  total_observations?: number | null
  total_routes?: number | null
  total_airlines?: number | null
  collection_dates_count?: number | null
  routes_with_trend_history?: number | null
  period_note?: string | null
}

// ── Pipeline Run ─────────────────────────────────────────────────────────────

export interface PipelineRunResponse {
  status: string
  collection_date: string
  records_collected: number
  records_cleaned: number
  duplicates_removed: number
  db_observations_inserted: number
  composite_index: number | null
  index_rows_saved: number
  duration_seconds: number
  errors: number
}
