import { FormEvent, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import {
  ArrowLeftRight,
  ArrowRight,
  BarChart3,
  MapPin,
  Plane,
  Search,
  TrendingDown,
  TrendingUp,
} from 'lucide-react'
import AirportPicker from '../components/AirportPicker'
import type { AirportInfo, AnalyticsSummaryResponse } from '../types/api'

interface Props {
  airports: AirportInfo[]
  summary: AnalyticsSummaryResponse | null
  defaultOrigin: string
  defaultDestination: string
  defaultDate: string
  defaultAdults: number
  loading: boolean
}

const POPULAR_ROUTES: Array<{ from: string; to: string; label: string }> = [
  { from: 'DEL', to: 'BOM', label: 'Delhi → Mumbai' },
  { from: 'DEL', to: 'BLR', label: 'Delhi → Bengaluru' },
  { from: 'BOM', to: 'BLR', label: 'Mumbai → Bengaluru' },
  { from: 'MAA', to: 'DEL', label: 'Chennai → Delhi' },
  { from: 'BLR', to: 'HYD', label: 'Bengaluru → Hyderabad' },
  { from: 'CJB', to: 'MAA', label: 'Coimbatore → Chennai' },
]

export default function HomePage({
  airports,
  summary,
  defaultOrigin,
  defaultDestination,
  defaultDate,
  defaultAdults,
  loading,
}: Props) {
  const navigate = useNavigate()
  const [origin, setOrigin] = useState(defaultOrigin)
  const [destination, setDestination] = useState(defaultDestination)
  const [depDate, setDepDate] = useState(defaultDate)
  const [adults, setAdults] = useState(defaultAdults)
  const [formError, setFormError] = useState<string | null>(null)

  function handleSwap() {
    setOrigin(destination)
    setDestination(origin)
    setFormError(null)
  }

  function handleSubmit(e: FormEvent) {
    e.preventDefault()
    if (origin === destination) {
      setFormError('Origin and destination airports must differ.')
      return
    }
    if (!depDate) {
      setFormError('Please select a departure date.')
      return
    }
    setFormError(null)
    const params = new URLSearchParams({
      from: origin,
      to: destination,
      date: depDate,
      adults: String(adults),
    })
    navigate(`/flights?${params.toString()}`)
  }

  function openRoute(from: string, to: string) {
    const params = new URLSearchParams({
      from,
      to,
      date: depDate,
      adults: String(adults),
    })
    navigate(`/flights?${params.toString()}`)
  }

  const routeMap = new Map(
    (summary?.route_breakdown ?? []).map(r => [r.route, r])
  )

  return (
    <div className="space-y-6 lg:space-y-5">
      {/* Compact Hero + Flight Search Card */}
      {/* No overflow-hidden on outer <section> so AirportPicker dropdowns never clip */}
      <section className="relative z-20 rounded-2xl bg-white border border-[#E1E8F5] shadow-sm">
        <div className="relative rounded-t-2xl bg-[#101B3D] px-5 sm:px-7 py-5 lg:py-5 text-white overflow-hidden">
          {/* Right-side airplane banner image blended seamlessly into Midnight Navy */}
          <img
            src="/hero-airplane.jpg"
            alt=""
            aria-hidden="true"
            style={{
              WebkitMaskImage: 'linear-gradient(to right, transparent 0%, rgba(0,0,0,0.45) 18%, black 38%, black 100%)',
              maskImage: 'linear-gradient(to right, transparent 0%, rgba(0,0,0,0.45) 18%, black 38%, black 100%)',
            }}
            className="pointer-events-none select-none absolute inset-y-0 right-0 h-full w-full sm:w-[75%] md:w-[58%] lg:w-[44%] object-cover object-[right_54%] opacity-40 sm:opacity-70 md:opacity-95"
          />
          {/* Subtle readability overlay on left for crisp white text */}
          <div
            aria-hidden="true"
            className="pointer-events-none absolute inset-0 bg-gradient-to-r from-[#101B3D] via-[#101B3D]/80 to-[#101B3D]/20 sm:via-[#101B3D]/60 md:from-[#101B3D] md:via-[#101B3D]/35 md:to-transparent lg:from-[#101B3D] lg:via-[#101B3D]/15 lg:to-transparent"
          />

          <div className="relative z-10 lg:max-w-[68%]">
            <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] font-bold uppercase tracking-wider bg-white/10 border border-white/15 text-[#22D3EE] mb-2">
              <Plane className="w-3 h-3" />
              {airports.length ? `${airports.length} Indian Airports` : 'Indian Domestic Flights'}
            </span>

            <h1 className="text-2xl sm:text-[28px] lg:text-[30px] font-extrabold text-white tracking-tight leading-tight">
              Compare Live Indian Airfares &amp; Track Price Trends
            </h1>
            <p className="text-xs sm:text-sm text-slate-300 mt-1.5 leading-snug max-w-3xl">
              Search domestic flights across India, compare airline and travel partner deals side
              by side, and see whether today&apos;s fare is above or below recent trends.
            </p>
          </div>
        </div>

        {/* Clean Horizontal Flight Search Form (single row on desktop, 2 balanced rows on tablet, stacked on mobile) */}
        <form onSubmit={handleSubmit} className="p-4 sm:px-6 sm:py-4">
          <div className="grid grid-cols-1 lg:grid-cols-[1.3fr_auto_1.3fr_0.95fr_0.75fr_auto] gap-2.5 items-stretch">
            <div className="lg:contents grid grid-cols-1 sm:grid-cols-[1fr_auto_1fr] gap-2.5 items-stretch">
              <AirportPicker
                label="From"
                value={origin}
                airports={airports}
                onChange={code => {
                  setOrigin(code)
                  setFormError(null)
                }}
                className="min-h-[50px]"
              />

              <button
                type="button"
                onClick={handleSwap}
                className="self-center mx-auto w-9 h-9 rounded-full bg-white border border-[#E1E8F5] hover:border-[#2563EB] hover:text-[#2563EB] flex items-center justify-center text-slate-500 shadow-sm transition-colors"
                title="Swap origin and destination"
                aria-label="Swap origin and destination"
              >
                <ArrowLeftRight className="w-4 h-4" />
              </button>

              <AirportPicker
                label="To"
                value={destination}
                airports={airports}
                onChange={code => {
                  setDestination(code)
                  setFormError(null)
                }}
                className="min-h-[50px]"
              />
            </div>

            <div className="lg:contents grid grid-cols-1 sm:grid-cols-3 gap-2.5 items-stretch">
              <label className="flex flex-col justify-center bg-[#F4F7FC] hover:bg-[#EBF1FB] rounded-xl px-3.5 py-1.5 border border-transparent focus-within:border-[#2563EB] focus-within:bg-white focus-within:ring-2 focus-within:ring-[#2563EB]/15 transition-all min-h-[50px]">
                <span className="text-[10px] font-bold text-slate-500 uppercase tracking-wider leading-tight">
                  Travel Date
                </span>
                <input
                  type="date"
                  value={depDate}
                  onChange={e => {
                    setDepDate(e.target.value)
                    setFormError(null)
                  }}
                  className="bg-transparent text-sm font-bold text-[#101B3D] focus:outline-none w-full"
                />
              </label>

              <label className="flex flex-col justify-center bg-[#F4F7FC] hover:bg-[#EBF1FB] rounded-xl px-3.5 py-1.5 border border-transparent focus-within:border-[#2563EB] focus-within:bg-white focus-within:ring-2 focus-within:ring-[#2563EB]/15 transition-all min-h-[50px]">
                <span className="text-[10px] font-bold text-slate-500 uppercase tracking-wider leading-tight">
                  Travellers
                </span>
                <select
                  value={adults}
                  onChange={e => setAdults(Number(e.target.value))}
                  className="bg-transparent text-sm font-bold text-[#101B3D] focus:outline-none w-full"
                >
                  {[1, 2, 3, 4, 5, 6, 7, 8, 9].map(n => (
                    <option key={n} value={n}>
                      {n} {n === 1 ? 'Adult' : 'Adults'}
                    </option>
                  ))}
                </select>
              </label>

              <button
                type="submit"
                className="inline-flex items-center justify-center gap-2 rounded-xl bg-[#2563EB] hover:bg-[#1D4ED8] text-white font-bold text-sm px-6 py-2.5 shadow-md shadow-[#2563EB]/25 transition-all whitespace-nowrap min-h-[50px]"
              >
                <Search className="w-4 h-4" />
                Search Flights
              </button>
            </div>
          </div>

          {formError && (
            <p className="text-xs font-bold text-red-600 mt-2">{formError}</p>
          )}
        </form>
      </section>

      {/* Popular Domestic Routes (3 × 2 compact grid on desktop, 2-col tablet, 1-col mobile) */}
      <section className="space-y-2.5">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <div className="flex flex-col sm:flex-row sm:items-baseline sm:gap-2.5">
            <h2 className="text-base font-extrabold text-[#101B3D] tracking-tight">
              Popular Domestic Routes
            </h2>
            <p className="text-xs text-slate-500">
              Tap any route to check available flights for {depDate}
            </p>
          </div>
          <Link
            to="/route-insights"
            className="inline-flex items-center gap-1 text-xs font-bold text-[#2563EB] hover:text-[#1D4ED8] transition-colors whitespace-nowrap"
          >
            Compare routes
            <ArrowRight className="w-3.5 h-3.5" />
          </Link>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3 items-stretch">
          {POPULAR_ROUTES.map(r => {
            const kpi = routeMap.get(`${r.from}-${r.to}`)
            return (
              <button
                key={`${r.from}-${r.to}`}
                type="button"
                onClick={() => openRoute(r.from, r.to)}
                className="h-full text-left rounded-xl bg-white border border-[#E1E8F5] hover:border-[#2563EB] px-4 py-3 shadow-sm hover:shadow-md transition-all flex items-center justify-between gap-3 group"
              >
                <div className="min-w-0">
                  <p className="text-sm font-extrabold text-[#101B3D] leading-snug group-hover:text-[#2563EB] transition-colors">
                    {r.from} → {r.to}
                  </p>
                  <p className="text-xs text-slate-500 leading-snug truncate">{r.label}</p>
                </div>
                <div className="text-right flex-shrink-0">
                  {kpi ? (
                    <>
                      <p className="text-sm font-extrabold text-[#101B3D] leading-snug tabular-nums">
                        ₹{kpi.avg_fare.toLocaleString('en-IN', { maximumFractionDigits: 0 })}
                      </p>
                      <p className="text-[11px] font-medium text-slate-500 leading-snug">
                        Typical fare
                      </p>
                    </>
                  ) : (
                    <span className="inline-flex items-center gap-1 text-xs font-bold text-[#2563EB]">
                      Check fares
                      <ArrowRight className="w-3.5 h-3.5" />
                    </span>
                  )}
                </div>
              </button>
            )
          })}
        </div>
      </section>

      {/* Airfare Price Snapshot (1 horizontal row on desktop/tablet, stacked on mobile) */}
      <section className="space-y-2.5">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <div className="flex flex-col sm:flex-row sm:items-baseline sm:gap-2.5">
            <h2 className="text-base font-extrabold text-[#101B3D] tracking-tight">
              Airfare Price Snapshot
            </h2>
            <p className="text-xs text-slate-500">
              {summary?.data_mode === 'live_history'
                ? 'Based on genuine collected live fare observations'
                : 'Based on historical / sample route data for domestic economy flights'}
            </p>
          </div>
          <Link
            to="/price-analysis"
            className="inline-flex items-center gap-1 text-xs font-bold text-[#2563EB] hover:text-[#1D4ED8] transition-colors whitespace-nowrap"
          >
            Explore full price analysis
            <ArrowRight className="w-3.5 h-3.5" />
          </Link>
        </div>

        {loading && !summary ? (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
            {[1, 2, 3].map(i => (
              <div
                key={i}
                className="h-[74px] rounded-xl bg-white border border-[#E1E8F5] animate-pulse"
              />
            ))}
          </div>
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3 items-stretch">
            <Link
              to="/price-analysis"
              className="h-full group rounded-xl bg-white border border-[#E1E8F5] hover:border-[#2563EB]/50 px-4 py-3.5 shadow-sm hover:shadow-md transition-all flex items-center gap-3.5"
            >
              <div className="w-10 h-10 rounded-xl bg-[#2563EB] flex items-center justify-center flex-shrink-0 group-hover:scale-105 transition-transform">
                <BarChart3 className="w-5 h-5 text-white" />
              </div>
              <div className="min-w-0">
                <p className="text-[11px] font-bold text-slate-500 uppercase tracking-wider leading-tight">
                  Airfare Price Index
                </p>
                <p className="text-xl font-extrabold text-[#101B3D] leading-tight mt-0.5 flex flex-wrap items-baseline gap-x-2">
                  <span className="tabular-nums whitespace-nowrap">
                    {summary?.composite_index?.toFixed(1) ?? '—'}
                  </span>
                  {summary?.index_trend_7d_pct != null && (
                    <span
                      className={`inline-flex items-center gap-0.5 text-xs font-bold whitespace-nowrap ${
                        summary.index_trend_7d_pct > 0 ? 'text-red-600' : 'text-emerald-600'
                      }`}
                    >
                      {summary.index_trend_7d_pct > 0 ? (
                        <TrendingUp className="w-3.5 h-3.5" />
                      ) : (
                        <TrendingDown className="w-3.5 h-3.5" />
                      )}
                      {summary.index_trend_7d_pct > 0 ? '+' : ''}
                      {summary.index_trend_7d_pct.toFixed(1)}% (7d)
                    </span>
                  )}
                </p>
              </div>
            </Link>

            <Link
              to="/route-insights"
              className="h-full group rounded-xl bg-white border border-[#E1E8F5] hover:border-[#FF8A3D]/60 px-4 py-3.5 shadow-sm hover:shadow-md transition-all flex items-center gap-3.5"
            >
              <div className="w-10 h-10 rounded-xl bg-[#FF8A3D] flex items-center justify-center flex-shrink-0 group-hover:scale-105 transition-transform">
                <MapPin className="w-5 h-5 text-white" />
              </div>
              <div className="min-w-0">
                <p className="text-[11px] font-bold text-slate-500 uppercase tracking-wider leading-tight">
                  Most Affordable Route
                </p>
                <p className="text-xl font-extrabold text-[#101B3D] leading-tight mt-0.5 flex flex-wrap items-baseline gap-x-2">
                  <span className="tabular-nums whitespace-nowrap">
                    {summary?.cheapest_route
                      ? `₹${summary.cheapest_route.avg_fare.toLocaleString('en-IN', { maximumFractionDigits: 0 })}`
                      : '—'}
                  </span>
                  {summary?.cheapest_route && (
                    <span className="text-xs font-bold text-[#C25712] whitespace-nowrap">
                      {summary.cheapest_route.route.replace('-', ' → ')}
                    </span>
                  )}
                </p>
              </div>
            </Link>

            <Link
              to="/route-insights"
              className="h-full sm:col-span-2 lg:col-span-1 group rounded-xl bg-white border border-[#E1E8F5] hover:border-[#22D3EE] px-4 py-3.5 shadow-sm hover:shadow-md transition-all flex items-center gap-3.5"
            >
              <div className="w-10 h-10 rounded-xl bg-[#101B3D] flex items-center justify-center flex-shrink-0 group-hover:scale-105 transition-transform">
                <TrendingUp className="w-5 h-5 text-[#22D3EE]" />
              </div>
              <div className="min-w-0">
                <p className="text-[11px] font-bold text-slate-500 uppercase tracking-wider leading-tight">
                  Biggest Price Swing
                </p>
                <p className="text-xl font-extrabold text-[#101B3D] leading-tight mt-0.5 flex flex-wrap items-baseline gap-x-2">
                  <span className="tabular-nums whitespace-nowrap">
                    {summary?.most_volatile_route
                      ? `${(summary.most_volatile_route.spread_pct ?? summary.most_volatile_route.pct_change).toFixed(0)}% spread`
                      : '—'}
                  </span>
                  {summary?.most_volatile_route && (
                    <span className="text-xs font-bold text-[#0891B2] whitespace-nowrap">
                      {summary.most_volatile_route.route.replace('-', ' → ')}
                    </span>
                  )}
                </p>
              </div>
            </Link>
          </div>
        )}
      </section>
    </div>
  )
}
