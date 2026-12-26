import type {
  AirportsResponse,
  AnalyticsSummaryResponse,
  BookingOptionsResponse,
  BookingWindowResponse,
  FareCalendarResponse,
  FlightSearchResponse,
  HealthResponse,
  HistoricalFareComparison,
  IndexHistoryResponse,
  PipelineRunResponse,
} from '../types/api'

const RAW_API_BASE = (import.meta.env.VITE_API_BASE_URL ?? '').trim().replace(/\/+$/, '')
const BASE = RAW_API_BASE
  ? RAW_API_BASE.endsWith('/api')
    ? RAW_API_BASE
    : `${RAW_API_BASE}/api`
  : '/api'

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...options,
  })
  if (!res.ok) {
    const body = await res.json().catch(() => ({}))
    throw new Error(body?.detail ?? `HTTP ${res.status}`)
  }
  return res.json() as Promise<T>
}

export const api = {
  health: () => request<HealthResponse>('/health'),

  airports: (q?: string, region?: string) => {
    const params = new URLSearchParams()
    if (q) params.set('q', q)
    if (region && region !== 'ALL') params.set('region', region)
    const qs = params.toString()
    return request<AirportsResponse>(`/airports${qs ? `?${qs}` : ''}`)
  },

  searchFlights: (
    origin: string,
    destination: string,
    departureDate: string,
    liveOnly: boolean = false,
    adults: number = 1
  ) =>
    request<FlightSearchResponse>(
      `/flights/search?origin=${origin}&destination=${destination}&departure_date=${departureDate}&adults=${adults}${liveOnly ? '&live_only=true' : ''}`
    ),

  fareCalendar: (origin: string, destination: string, startDate: string, days: number = 7) =>
    request<FareCalendarResponse>(
      `/flights/calendar?origin=${origin}&destination=${destination}&start_date=${startDate}&days=${days}`
    ),

  compareFares: (
    origin: string,
    destination: string,
    departureDate: string,
    livePrice: number,
    stops?: number
  ) => {
    const params = new URLSearchParams({
      origin,
      destination,
      departure_date: departureDate,
      live_price: String(livePrice),
    })
    if (stops !== undefined) params.set('stops', String(stops))
    return request<HistoricalFareComparison>(`/flights/compare?${params.toString()}`)
  },

  bookingOptions: (payload: {
    origin: string
    destination: string
    departure_date: string
    booking_token: string
    return_date?: string | null
    adults?: number
  }) =>
    request<BookingOptionsResponse>('/flights/booking-options', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  indexHistory: (route: string, days: number, sourceMode: 'auto' | 'sample' | 'live' = 'auto') =>
    request<IndexHistoryResponse>(
      `/index/history?route=${route}&days=${days}&source_mode=${sourceMode}`
    ),

  bookingWindows: (route: string = 'ALL') =>
    request<BookingWindowResponse>(`/index/booking-windows?route=${route}`),

  analyticsSummary: () => request<AnalyticsSummaryResponse>('/analytics/summary'),

  runPipeline: () =>
    request<PipelineRunResponse>('/pipeline/run', { method: 'POST' }),
}
