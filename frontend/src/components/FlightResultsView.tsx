import { useEffect, useMemo, useState } from 'react'
import {
  AlertTriangle,
  BarChart3,
  ChevronLeft,
  ChevronRight,
  Clock,
  MapPin,
  Plane,
  TrendingUp,
} from 'lucide-react'
import { api } from '../api/client'
import type { AnalyticsSummaryResponse, FlightSearchResponse } from '../types/api'
import {
  addDaysISO,
  enrichOffers,
  formatShortDay,
  groupEquivalentOffers,
  parseSmartFilter,
} from '../utils/flightSchedule'
import FlightFiltersSidebar, { type FilterState } from './FlightFiltersSidebar'
import FlightResultCard from './FlightResultCard'

type SortKey = 'price' | 'fastest' | 'departure' | 'smart'

export function formatLiveSourceLabel(provider?: string | null): string {
  if (!provider) return 'Live Flight Prices'
  if (/serpapi|google flights/i.test(provider)) {
    return 'Live Flight Prices · Google Flights'
  }
  const clean = provider.replace(/\s*\blive\b\s*/gi, ' ').replace(/\s{2,}/g, ' ').trim()
  return `Live Flight Prices · ${clean || provider}`
}

interface DayPrice {
  date: string
  label: string
  cheapest: number | null
  dataMode: 'live_cached' | 'historical_sample' | 'none'
  sourceLabel?: string | null
  loading: boolean
}

interface Props {
  origin: string
  originCity?: string
  destination: string
  destCity?: string
  depDate: string
  searchResult: FlightSearchResponse | null
  searchError: string | null
  liveOnly: boolean
  loading: boolean
  summary: AnalyticsSummaryResponse | null
  onSelectDate: (iso: string) => void
  onDisableLiveOnly: () => void
  onOpenAnalytics: () => void
}

const DEFAULT_FILTERS: FilterState = {
  nonStopOnly: false,
  airlines: [],
  sources: [],
  depBuckets: [],
  arrBuckets: [],
  maxPrice: null,
}

export default function FlightResultsView({
  origin,
  originCity,
  destination,
  destCity,
  depDate,
  searchResult,
  searchError,
  liveOnly,
  loading,
  summary,
  onSelectDate,
  onDisableLiveOnly,
  onOpenAnalytics,
}: Props) {
  const [sortBy, setSortBy] = useState<SortKey>('price')
  const [filters, setFilters] = useState<FilterState>(DEFAULT_FILTERS)
  const [smartText, setSmartText] = useState('')
  const [smartSummary, setSmartSummary] = useState<string | null>(null)
  const [dateWindowOffset, setDateWindowOffset] = useState(0)
  const [dayPrices, setDayPrices] = useState<DayPrice[]>([])
  const [sessionLiveFares, setSessionLiveFares] = useState<Record<string, number>>({})

  // Reset date shift and filters on route change
  useEffect(() => {
    setDateWindowOffset(0)
    setFilters(DEFAULT_FILTERS)
    setSmartSummary(null)
    setSmartText('')
  }, [origin, destination])

  // Cache live cheapest fare already fetched for the active route/date (0 extra API calls)
  useEffect(() => {
    if (
      searchResult?.data_mode === 'live' &&
      searchResult.offers.length > 0 &&
      searchResult.cheapest_fare > 0
    ) {
      const key = `${searchResult.origin}-${searchResult.destination}-${searchResult.departure_date}`
      setSessionLiveFares(prev =>
        prev[key] === searchResult.cheapest_fare
          ? prev
          : { ...prev, [key]: searchResult.cheapest_fare }
      )
    }
  }, [searchResult])

  // Build 7-day strip centered near depDate
  const stripDates = useMemo(() => {
    const startOffset = -1 + dateWindowOffset
    return Array.from({ length: 7 }, (_, i) => addDaysISO(depDate, startOffset + i))
  }, [depDate, dateWindowOffset])

  // Fetch 7-day strip from DB-only calendar endpoint (0 external SerpApi calls!)
  useEffect(() => {
    if (origin === destination || !stripDates.length) return
    let cancelled = false

    setDayPrices(
      stripDates.map(d => ({
        date: d,
        label: formatShortDay(d),
        cheapest: null,
        dataMode: 'none',
        loading: true,
      }))
    )

    api
      .fareCalendar(origin, destination, stripDates[0], stripDates.length)
      .then(res => {
        if (cancelled) return
        setDayPrices(
          res.days_data.map(item => ({
            date: item.date,
            label: formatShortDay(item.date),
            cheapest: item.cheapest_fare,
            dataMode: item.data_mode,
            sourceLabel: item.source_label,
            loading: false,
          }))
        )
      })
      .catch(() => {
        if (cancelled) return
        setDayPrices(
          stripDates.map(d => ({
            date: d,
            label: formatShortDay(d),
            cheapest: null,
            dataMode: 'none',
            loading: false,
          }))
        )
      })

    return () => {
      cancelled = true
    }
  }, [origin, destination, stripDates])

  const mergedDayPrices = useMemo(
    () =>
      dayPrices.map(dp => {
        const cachedLive = sessionLiveFares[`${origin}-${destination}-${dp.date}`]
        if (cachedLive !== undefined) {
          return {
            ...dp,
            cheapest: cachedLive,
            dataMode: 'live_cached' as const,
            sourceLabel: 'Cached live search (this session)',
            loading: false,
          }
        }
        return dp
      }),
    [dayPrices, sessionLiveFares, origin, destination]
  )

  const lowestStripFare = useMemo(() => {
    const valid = mergedDayPrices.map(d => d.cheapest).filter((v): v is number => v !== null)
    return valid.length ? Math.min(...valid) : null
  }, [mergedDayPrices])

  // Enrich raw API offers with schedules, durations, and badges
  const enrichedOffers = useMemo(
    () => enrichOffers(searchResult?.offers ?? [], searchResult?.data_mode === 'live'),
    [searchResult]
  )

  const availableAirlines = useMemo(
    () => Array.from(new Set(enrichedOffers.map(o => o.airline))).sort(),
    [enrichedOffers]
  )
  const availableSources = useMemo(
    () => Array.from(new Set(enrichedOffers.map(o => o.source))).sort(),
    [enrichedOffers]
  )
  const priceMin = useMemo(
    () => (enrichedOffers.length ? Math.min(...enrichedOffers.map(o => o.price)) : 0),
    [enrichedOffers]
  )
  const priceMax = useMemo(
    () => (enrichedOffers.length ? Math.max(...enrichedOffers.map(o => o.price)) : 0),
    [enrichedOffers]
  )
  const avgRoutePrice = useMemo(() => {
    if (!enrichedOffers.length) return 0
    return enrichedOffers.reduce((s, o) => s + o.price, 0) / enrichedOffers.length
  }, [enrichedOffers])

  function handleApplySmartFilter() {
    const parsed = parseSmartFilter(smartText)
    if (!parsed.summary) {
      setSmartSummary(null)
      return
    }
    setFilters({
      nonStopOnly: Boolean(parsed.nonStopOnly),
      airlines: parsed.airlines ?? [],
      sources: parsed.sources ?? [],
      depBuckets: parsed.depBucket ? [parsed.depBucket] : [],
      arrBuckets: [],
      maxPrice: parsed.maxPrice ?? null,
    })
    setSmartSummary(parsed.summary)
  }

  function handleResetFilters() {
    setFilters(DEFAULT_FILTERS)
    setSmartText('')
    setSmartSummary(null)
  }

  // Apply filters + sorting
  const visibleOffers = useMemo(() => {
    const filtered = enrichedOffers.filter(o => {
      if (filters.nonStopOnly && o.stops !== 0) return false
      if (filters.airlines.length && !filters.airlines.includes(o.airline)) return false
      if (filters.sources.length && !filters.sources.includes(o.source)) return false
      if (filters.depBuckets.length && !filters.depBuckets.includes(o.depBucket)) return false
      if (filters.arrBuckets.length && !filters.arrBuckets.includes(o.arrBucket)) return false
      if (filters.maxPrice !== null && o.price > filters.maxPrice) return false
      return true
    })

    return [...filtered].sort((a, b) => {
      if (sortBy === 'price') return a.price - b.price
      if (sortBy === 'fastest') return a.durationMinutes - b.durationMinutes || a.price - b.price
      if (sortBy === 'departure') return a.depMinutes - b.depMinutes || a.price - b.price
      // smart: balanced score of price & duration
      const scoreA = a.price / Math.max(priceMax, 1) + 0.35 * (a.durationMinutes / 180)
      const scoreB = b.price / Math.max(priceMax, 1) + 0.35 * (b.durationMinutes / 180)
      return scoreA - scoreB
    })
  }, [enrichedOffers, filters, sortBy, priceMax])

  // Group strictly equivalent flights (same flight_number + date + route)
  const flightGroups = useMemo(
    () => groupEquivalentOffers(visibleOffers),
    [visibleOffers]
  )

  const SORT_TABS: Array<{ id: SortKey; title: string; sub: string }> = [
    { id: 'price',     title: 'Price',     sub: 'Low to High' },
    { id: 'fastest',   title: 'Fastest',   sub: 'Shortest First' },
    { id: 'departure', title: 'Departure', sub: 'Earliest First' },
    { id: 'smart',     title: 'Smart',     sub: 'Recommended' },
  ]

  return (
    <div className="flex flex-col lg:flex-row gap-5 items-start">
      {/* ── Left Filters Sidebar ─────────────────────────────────────────── */}
      <FlightFiltersSidebar
        origin={origin}
        originCity={originCity}
        destination={destination}
        destCity={destCity}
        allOffers={enrichedOffers}
        filters={filters}
        smartText={smartText}
        smartSummary={smartSummary}
        availableAirlines={availableAirlines}
        availableSources={availableSources}
        priceMin={priceMin}
        priceMax={priceMax}
        onSmartTextChange={setSmartText}
        onApplySmartFilter={handleApplySmartFilter}
        onChange={setFilters}
        onReset={handleResetFilters}
      />

      {/* ── Right Main Results Column ────────────────────────────────────── */}
      <div className="flex-1 min-w-0 w-full space-y-4">
        {/* Top 3 aviation summary banner cards */}
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
          <button
            type="button"
            onClick={onOpenAnalytics}
            className="text-left flex items-center gap-3 rounded-2xl bg-white border border-[#E1E8F5] hover:border-[#2563EB]/40 px-4 py-3 shadow-sm hover:shadow transition-all"
          >
            <div className="w-9 h-9 rounded-xl bg-[#2563EB] flex items-center justify-center flex-shrink-0">
              <BarChart3 className="w-4 h-4 text-white" />
            </div>
            <div className="min-w-0">
              <p className="text-sm font-extrabold text-[#101B3D] leading-tight tabular-nums">
                RAPI {summary?.composite_index?.toFixed(2) ?? '—'}
                {summary?.index_trend_7d_pct != null && (
                  <span
                    className={`ml-1.5 text-xs font-bold ${
                      summary.index_trend_7d_pct > 0 ? 'text-red-600' : 'text-emerald-600'
                    }`}
                  >
                    {summary.index_trend_7d_pct > 0 ? '+' : ''}
                    {summary.index_trend_7d_pct.toFixed(2)}%
                  </span>
                )}
              </p>
              <p className="text-[11px] text-slate-500 truncate">
                Composite Index · {summary?.base_period_date ? `Base ${summary.base_period_date} = 100` : 'Base 100'} · Historical/Sample
              </p>
            </div>
          </button>

          <button
            type="button"
            onClick={onOpenAnalytics}
            className="text-left flex items-center gap-3 rounded-2xl bg-white border border-[#E1E8F5] hover:border-[#FF8A3D]/50 px-4 py-3 shadow-sm hover:shadow transition-all"
          >
            <div className="w-9 h-9 rounded-xl bg-[#FF8A3D] flex items-center justify-center flex-shrink-0">
              <MapPin className="w-4 h-4 text-white" />
            </div>
            <div className="min-w-0">
              <p className="text-sm font-extrabold text-[#101B3D] leading-tight tabular-nums">
                {summary?.cheapest_route
                  ? `₹${summary.cheapest_route.avg_fare.toLocaleString('en-IN', { maximumFractionDigits: 0 })}`
                  : '—'}
              </p>
              <p className="text-[11px] text-slate-500 truncate">
                Cheapest Route (Historical): {summary?.cheapest_route?.route.replace('-', ' → ') ?? '—'}
              </p>
            </div>
          </button>

          <button
            type="button"
            onClick={onOpenAnalytics}
            className="text-left flex items-center gap-3 rounded-2xl bg-white border border-[#E1E8F5] hover:border-[#22D3EE] px-4 py-3 shadow-sm hover:shadow transition-all"
          >
            <div className="w-9 h-9 rounded-xl bg-[#101B3D] flex items-center justify-center flex-shrink-0">
              <AlertTriangle className="w-4 h-4 text-[#22D3EE]" />
            </div>
            <div className="min-w-0">
              <p className="text-sm font-extrabold text-[#101B3D] leading-tight tabular-nums">
                {summary?.most_volatile_route
                  ? `${(summary.most_volatile_route.spread_pct ?? summary.most_volatile_route.pct_change).toFixed(1)}% spread`
                  : '—'}
              </p>
              <p className="text-[11px] text-slate-500 truncate">
                Most Volatile (Historical): {summary?.most_volatile_route?.route.replace('-', ' → ') ?? '—'}
              </p>
            </div>
          </button>
        </div>

        {/* 7-Day Date Fare Calendar Strip (DB-cached / historical — 0 extra live API calls) */}
        <div className="space-y-1">
          <div className="bg-white rounded-2xl border border-[#E1E8F5] shadow-sm flex items-stretch overflow-hidden">
            <button
              type="button"
              onClick={() => setDateWindowOffset(o => o - 1)}
              className="px-2.5 text-slate-500 hover:text-[#2563EB] hover:bg-[#EFF6FF] transition-colors border-r border-[#E1E8F5]"
              title="Previous day"
            >
              <ChevronLeft className="w-4 h-4" />
            </button>

            <div className="flex-1 grid grid-cols-7 divide-x divide-slate-100 overflow-x-auto">
              {mergedDayPrices.map(dp => {
                const isSelected = dp.date === depDate
                const isLowest =
                  lowestStripFare !== null && dp.cheapest !== null && dp.cheapest === lowestStripFare
                const tip =
                  dp.dataMode === 'live_cached'
                    ? `${dp.sourceLabel ?? 'Cached live fare'} — click to refresh`
                    : dp.dataMode === 'historical_sample'
                    ? 'Stored historical / sample fare — click to search live'
                    : 'No cached fare yet — click to search live'
                return (
                  <button
                    key={dp.date}
                    type="button"
                    title={tip}
                    onClick={() => onSelectDate(dp.date)}
                    className={`py-2.5 px-2 text-center transition-colors border-b-[3px] min-w-[78px] ${
                      isSelected
                        ? 'border-[#2563EB] bg-[#EFF6FF]'
                        : 'border-transparent hover:bg-[#F4F7FC]'
                    }`}
                  >
                    <p
                      className={`text-[11px] font-semibold whitespace-nowrap inline-flex items-center justify-center gap-1 ${
                        isSelected ? 'text-[#2563EB]' : 'text-slate-600'
                      }`}
                    >
                      {dp.label}
                      {dp.dataMode === 'live_cached' && (
                        <span
                          className="w-1.5 h-1.5 rounded-full bg-emerald-500 flex-shrink-0"
                          title="Cached live fare"
                        />
                      )}
                    </p>
                    <p
                      className={`text-xs font-extrabold mt-0.5 tabular-nums ${
                        dp.loading
                          ? 'text-slate-300'
                          : dp.cheapest === null
                          ? 'text-slate-400'
                          : isLowest
                          ? 'text-emerald-600'
                          : isSelected
                          ? 'text-[#2563EB]'
                          : 'text-[#101B3D]'
                      }`}
                    >
                      {dp.loading
                        ? '···'
                        : dp.cheapest !== null
                        ? `₹${dp.cheapest.toLocaleString('en-IN', { maximumFractionDigits: 0 })}`
                        : '—'}
                    </p>
                  </button>
                )
              })}
            </div>

            <button
              type="button"
              onClick={() => setDateWindowOffset(o => o + 1)}
              className="px-2.5 text-slate-500 hover:text-[#2563EB] hover:bg-[#EFF6FF] transition-colors border-l border-[#E1E8F5]"
              title="Next day"
            >
              <ChevronRight className="w-4 h-4" />
            </button>
          </div>
          <p className="text-[10px] text-slate-500 px-2 flex flex-wrap items-center justify-between gap-2">
            <span>
              Calendar strip shows recently searched (<span className="inline-block w-1.5 h-1.5 rounded-full bg-emerald-500 align-middle mx-0.5" />) &amp; historical fares — select any date to check live prices.
            </span>
          </p>
        </div>

        {/* Live vs. Historical Fare Comparison Card */}
        {searchResult?.data_mode === 'live' && searchResult.historical_comparison && (() => {
          const cmp = searchResult.historical_comparison
          const badgeClasses =
            cmp.verdict === 'below_average'
              ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
              : cmp.verdict === 'above_average'
              ? 'bg-red-50 text-red-700 border-red-200'
              : cmp.verdict === 'at_average'
              ? 'bg-[#FFF7F1] text-[#C25712] border-[#FF8A3D]/35'
              : 'bg-slate-100 text-slate-600 border-[#E1E8F5]'
          const pctColor =
            cmp.pct_difference == null
              ? 'text-slate-600'
              : cmp.pct_difference <= -1
              ? 'text-emerald-600'
              : cmp.pct_difference >= 1
              ? 'text-red-600'
              : 'text-[#C25712]'
          return (
            <div className="bg-white rounded-2xl border border-[#E1E8F5] shadow-sm px-4 py-3.5">
              <div className="flex flex-wrap items-center justify-between gap-2 mb-2.5">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-xs font-extrabold uppercase tracking-wider text-slate-700">
                    Live vs. Historical Fare Comparison
                  </span>
                  <span className={`px-2.5 py-0.5 rounded-full text-[11px] font-bold border ${badgeClasses}`}>
                    {cmp.verdict_label}
                  </span>
                </div>
              </div>

              {cmp.status === 'compared' && cmp.historical_avg_fare != null ? (
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 items-center">
                  <div className="rounded-xl bg-[#F4F7FC] border border-[#E1E8F5] px-3 py-2">
                    <p className="text-[10px] font-bold uppercase tracking-wider text-slate-500">
                      {cmp.stops_filter === 0
                        ? 'Live Fare (Non-stop)'
                        : cmp.stops_filter != null
                        ? `Live Fare (${cmp.stops_filter}-stop)`
                        : 'Current Live Fare'}
                    </p>
                    <p className="text-lg font-extrabold text-[#101B3D] tabular-nums">
                      ₹{(cmp.live_price ?? searchResult.cheapest_fare).toLocaleString('en-IN', { maximumFractionDigits: 0 })}
                    </p>
                  </div>
                  <div className="rounded-xl bg-[#F4F7FC] border border-[#E1E8F5] px-3 py-2">
                    <p className="text-[10px] font-bold uppercase tracking-wider text-slate-500">
                      Historical Avg ({cmp.historical_data_mode === 'live_history' ? 'Stored Live' : cmp.historical_data_mode === 'mixed' ? 'Mixed' : 'Sample / Historical'})
                    </p>
                    <p className="text-lg font-extrabold text-[#101B3D] tabular-nums">
                      ₹{cmp.historical_avg_fare.toLocaleString('en-IN', { maximumFractionDigits: 0 })}
                    </p>
                  </div>
                  <div className="rounded-xl bg-[#F4F7FC] border border-[#E1E8F5] px-3 py-2">
                    <p className="text-[10px] font-bold uppercase tracking-wider text-slate-500">
                      Difference vs Historical
                    </p>
                    <p className={`text-lg font-extrabold tabular-nums ${pctColor}`}>
                      {cmp.pct_difference != null
                        ? `${cmp.pct_difference > 0 ? '+' : ''}${cmp.pct_difference.toFixed(1)}%`
                        : '—'}
                      {cmp.price_difference != null && (
                        <span className="ml-1.5 text-xs font-semibold text-slate-500">
                          ({cmp.price_difference > 0 ? '+' : ''}₹{Math.round(cmp.price_difference).toLocaleString('en-IN')})
                        </span>
                      )}
                    </p>
                  </div>
                </div>
              ) : null}

              <p className="text-[11px] text-slate-500 mt-2">{cmp.baseline_note}</p>
            </div>
          )
        })()}

        {/* Sort By Header + Provider + Last Fetched + Count */}
        <div className="flex flex-wrap items-center justify-between gap-2 px-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-sm font-bold text-[#101B3D]">Sort by</span>
            {searchResult?.data_mode === 'live' && searchResult.offers.length > 0 ? (
              <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-emerald-50 text-emerald-700 border border-emerald-200">
                <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 animate-pulse" />
                {formatLiveSourceLabel(searchResult.data_provider)}
              </span>
            ) : searchResult?.data_mode === 'live' ? (
              <span className="px-2 py-0.5 rounded-full text-[11px] font-semibold bg-slate-100 text-slate-700 border border-[#E1E8F5]">
                {formatLiveSourceLabel(searchResult.data_provider)} · No offers
              </span>
            ) : searchResult ? (
              <span
                title={searchResult.data_provider ?? 'Sample / calibrated data — not live airline fares'}
                className="px-2 py-0.5 rounded-full text-[11px] font-semibold bg-[#FFF7F1] text-[#C25712] border border-[#FF8A3D]/35"
              >
                Sample Data · Not Live Fares
              </span>
            ) : null}
            {searchResult?.last_fetched_at && (
              <span className="inline-flex items-center gap-1 text-[11px] text-slate-500">
                <Clock className="w-3 h-3" />
                Fetched{' '}
                {new Date(
                  searchResult.last_fetched_at.endsWith('Z')
                    ? searchResult.last_fetched_at
                    : `${searchResult.last_fetched_at}Z`
                ).toLocaleString('en-IN', {
                  day: '2-digit',
                  month: 'short',
                  hour: '2-digit',
                  minute: '2-digit',
                })}
              </span>
            )}
          </div>
          <span className="text-xs font-semibold text-slate-600">
            {flightGroups.length} Flight{flightGroups.length === 1 ? '' : 's'} Available
            {visibleOffers.length > flightGroups.length && (
              <span className="ml-1.5 text-slate-500 font-medium">
                ({visibleOffers.length} offers)
              </span>
            )}
            {searchResult && (
              <span className="ml-2 text-slate-400">
                · Spread {searchResult.price_spread_pct.toFixed(1)}%
              </span>
            )}
          </span>
        </div>

        {/* 4-Tab Sort Bar */}
        <div className="bg-white rounded-2xl border border-[#E1E8F5] shadow-sm grid grid-cols-2 sm:grid-cols-4 divide-y sm:divide-y-0 sm:divide-x divide-slate-100 overflow-hidden">
          {SORT_TABS.map(tab => {
            const active = sortBy === tab.id
            return (
              <button
                key={tab.id}
                type="button"
                onClick={() => setSortBy(tab.id)}
                className={`py-3 px-4 text-center transition-colors border-b-2 ${
                  active
                    ? 'border-[#2563EB] bg-[#EFF6FF]'
                    : 'border-transparent hover:bg-[#F4F7FC]'
                }`}
              >
                <p
                  className={`text-sm font-bold ${
                    active ? 'text-[#2563EB]' : 'text-[#101B3D]'
                  }`}
                >
                  {tab.title}
                </p>
                <p
                  className={`text-[11px] font-medium ${
                    active ? 'text-[#2563EB]' : 'text-slate-500'
                  }`}
                >
                  {tab.sub}
                </p>
              </button>
            )
          })}
        </div>

        {/* Flight Result Cards (or explicit Live Unavailable notice) */}
        {loading ? (
          <div className="space-y-3">
            {[1, 2, 3].map(i => (
              <div
                key={i}
                className="h-32 rounded-2xl bg-white border border-[#E1E8F5] animate-pulse p-5"
              />
            ))}
          </div>
        ) : searchError ? (
          <div className="bg-white rounded-2xl border border-[#FF8A3D]/40 p-10 text-center">
            <AlertTriangle className="w-10 h-10 text-[#FF8A3D] mx-auto mb-3" />
            <p className="text-base font-bold text-[#101B3D]">
              {liveOnly ? 'Live Airfare Data Unavailable' : 'Could Not Load Flights'}
            </p>
            <p className="text-xs sm:text-sm text-slate-600 mt-1.5 max-w-xl mx-auto leading-relaxed">
              {searchError}
            </p>
            {liveOnly && (
              <button
                type="button"
                onClick={onDisableLiveOnly}
                className="mt-4 px-4 py-2 rounded-xl bg-[#2563EB] hover:bg-[#1D4ED8] text-white text-xs font-bold transition-colors"
              >
                View Clearly Labelled Sample Data Instead
              </button>
            )}
          </div>
        ) : flightGroups.length > 0 ? (
          <div className="space-y-3">
            {flightGroups.map(group => (
              <FlightResultCard
                key={group.key}
                group={group}
                avgRoutePrice={avgRoutePrice}
                lastFetchedAt={searchResult?.last_fetched_at}
                isLive={searchResult?.data_mode === 'live'}
                fallbackGoogleFlightsUrl={searchResult?.google_flights_url}
              />
            ))}
          </div>
        ) : (
          <div className="bg-white rounded-2xl border border-[#E1E8F5] p-12 text-center">
            <Plane className="w-10 h-10 text-[#2563EB]/60 opacity-60 mx-auto mb-3" />
            <p className="text-base font-bold text-[#101B3D]">No flights match your filters</p>
            <p className="text-xs text-slate-500 mt-1">
              Try resetting filters or picking another date above.
            </p>
            <button
              type="button"
              onClick={handleResetFilters}
              className="mt-4 px-4 py-2 rounded-xl bg-[#2563EB] hover:bg-[#1D4ED8] text-white text-xs font-bold transition-colors"
            >
              Reset Filters
            </button>
          </div>
        )}

        {/* Quick Link to Full Price Index Analytics */}
        <button
          type="button"
          onClick={onOpenAnalytics}
          className="w-full rounded-2xl bg-white border border-dashed border-[#2563EB]/35 hover:bg-[#EFF6FF] py-3.5 px-5 flex items-center justify-between text-sm transition-colors"
        >
          <span className="inline-flex items-center gap-2 font-bold text-[#101B3D]">
            <TrendingUp className="w-4 h-4 text-[#2563EB]" />
            Explore Full Airfare Price Trends &amp; Route Comparisons
          </span>
          <ChevronRight className="w-4 h-4 text-[#2563EB]" />
        </button>
      </div>
    </div>
  )
}
