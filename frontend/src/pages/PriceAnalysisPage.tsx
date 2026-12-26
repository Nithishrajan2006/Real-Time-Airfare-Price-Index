import { Link } from 'react-router-dom'
import {
  ArrowRight,
  BarChart3,
  Calendar,
  Info,
  MapPin,
  RefreshCw,
  TrendingDown,
  TrendingUp,
} from 'lucide-react'
import IndexChart from '../components/IndexChart'
import KPICard from '../components/KPICard'
import SourceComparison from '../components/SourceComparison'
import type {
  AirportInfo,
  AnalyticsSummaryResponse,
  FlightSearchResponse,
} from '../types/api'

interface Props {
  airports: AirportInfo[]
  summary: AnalyticsSummaryResponse | null
  lastSearchResult: FlightSearchResponse | null
  onRefresh: () => void
  onError: (msg: string) => void
}

export default function PriceAnalysisPage({
  airports,
  summary,
  lastSearchResult,
  onRefresh,
  onError,
}: Props) {
  const cmp =
    lastSearchResult?.data_mode === 'live' ? lastSearchResult.historical_comparison : null

  return (
    <div className="space-y-6">
      {/* Page Header */}
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-extrabold text-[#101B3D] tracking-tight">
            Price Analysis
          </h1>
          <p className="text-sm text-slate-500 mt-1">
            Composite Airfare Price Index, historical trends, and how current fares compare
          </p>
        </div>

        <button
          type="button"
          onClick={onRefresh}
          className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-white border border-[#E1E8F5] hover:border-[#2563EB] text-slate-700 hover:text-[#2563EB] text-xs font-bold shadow-sm transition-colors"
        >
          <RefreshCw className="w-3.5 h-3.5" />
          Refresh Data
        </button>
      </div>

      {/* Clear Historical vs Live Notice */}
      <div className="flex items-start gap-3 px-4 py-3 rounded-2xl bg-[#FFF7F1] border border-[#FF8A3D]/35 text-xs sm:text-sm text-[#7C3508]">
        <Info className="w-4 h-4 text-[#FF8A3D] flex-shrink-0 mt-0.5" />
        <p>
          {summary?.data_mode === 'live_history' ? (
            <>
              <span className="font-bold">Live Collected Data:</span> Charts and average figures
              on this page are calculated strictly from genuine stored live fare observations
              (Google Flights / SerpApi). For current bookable prices, visit{' '}
            </>
          ) : (
            <>
              <span className="font-bold">Historical / Sample Trend Data:</span> Charts and average
              figures on this page reflect historical trend data rather than live ticket quotes. For
              current bookable prices, visit{' '}
            </>
          )}
          <Link to="/flights" className="font-bold underline text-[#2563EB] hover:text-[#1D4ED8]">
            Flight Results
          </Link>
          .
        </p>
      </div>

      {/* 4 Customer-Friendly KPI Cards */}
      <section className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-5">
        <KPICard
          title="Airfare Price Index"
          value={
            summary?.composite_index != null ? summary.composite_index.toFixed(2) : '—'
          }
          subtitle={
            summary?.base_period_date
              ? `Reference ${summary.base_period_date} = 100`
              : 'Reference period = 100'
          }
          icon={<BarChart3 className="w-5 h-5 text-white" />}
          accentClass="bg-[#2563EB]"
          trend={summary?.index_trend_7d_pct ?? null}
          badgeText={
            summary?.composite_index != null
              ? summary.composite_index > 105
                ? 'Above Average'
                : summary.composite_index < 95
                ? 'Below Average'
                : 'Typical Range'
              : undefined
          }
          badgeClass={
            summary?.composite_index != null
              ? summary.composite_index > 105
                ? 'bg-red-50 text-red-700 border border-red-200'
                : summary.composite_index < 95
                ? 'bg-emerald-50 text-emerald-700 border border-emerald-200'
                : 'bg-[#FFF3EB] text-[#C25712] border border-[#FF8A3D]/35'
              : ''
          }
        />

        <KPICard
          title="7-Day Price Change"
          value={
            summary?.index_trend_7d_pct != null
              ? `${summary.index_trend_7d_pct > 0 ? '+' : ''}${summary.index_trend_7d_pct.toFixed(2)}%`
              : '—'
          }
          subtitle="Composite index movement"
          icon={
            summary?.index_trend_7d_pct != null && summary.index_trend_7d_pct > 0 ? (
              <TrendingUp className="w-5 h-5 text-white" />
            ) : (
              <TrendingDown className="w-5 h-5 text-white" />
            )
          }
          accentClass={
            summary?.index_trend_7d_pct != null && summary.index_trend_7d_pct > 0
              ? 'bg-red-600'
              : 'bg-emerald-600'
          }
        />

        <KPICard
          title="Reference Date"
          value={summary?.base_period_date ?? '—'}
          subtitle="Starting index baseline = 100"
          icon={<Calendar className="w-5 h-5 text-white" />}
          accentClass="bg-[#101B3D]"
        />

        <KPICard
          title="Cheapest Route"
          value={
            summary?.cheapest_route
              ? `₹${summary.cheapest_route.avg_fare.toLocaleString('en-IN', { maximumFractionDigits: 0 })}`
              : '—'
          }
          subtitle={
            summary?.cheapest_route
              ? `${summary.cheapest_route.route.replace('-', ' → ')} · ${
                  summary.data_mode === 'live_history' ? 'Live collected avg' : 'Historical avg'
                }`
              : 'No data yet'
          }
          icon={<MapPin className="w-5 h-5 text-white" />}
          accentClass="bg-[#FF8A3D]"
        />
      </section>

      {/* Live vs Historical Fare Comparison Panel */}
      <section className="rounded-2xl bg-white border border-[#E1E8F5] p-6 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
          <div>
            <h2 className="text-base font-bold text-[#101B3D]">
              Your Latest Live Fare vs. Historical Average
            </h2>
            <p className="text-xs text-slate-500 mt-0.5">
              See whether the flight you recently searched is cheaper or pricier than typical fares
            </p>
          </div>
          <Link
            to="/flights"
            className="inline-flex items-center gap-1 text-xs font-bold text-[#2563EB] hover:text-[#1D4ED8]"
          >
            Search a flight
            <ArrowRight className="w-3.5 h-3.5" />
          </Link>
        </div>

        {cmp && cmp.status === 'compared' && cmp.historical_avg_fare != null ? (
          <div className="space-y-3">
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <span className="font-bold text-[#101B3D]">
                {cmp.origin} → {cmp.destination} ({cmp.departure_date})
              </span>
              <span
                className={`px-2.5 py-0.5 rounded-full text-[11px] font-bold border ${
                  cmp.verdict === 'below_average'
                    ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                    : cmp.verdict === 'above_average'
                    ? 'bg-red-50 text-red-700 border-red-200'
                    : 'bg-[#FFF3EB] text-[#C25712] border-[#FF8A3D]/35'
                }`}
              >
                {cmp.verdict_label}
              </span>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div className="rounded-xl bg-[#F4F7FC] border border-[#E1E8F5] p-3.5">
                <p className="text-[10px] font-bold uppercase tracking-wider text-slate-500">
                  Live Fare ({cmp.stops_filter === 0 ? 'Non-stop' : `${cmp.stops_filter}-stop`})
                </p>
                <p className="text-xl font-extrabold text-[#101B3D] mt-0.5 tabular-nums">
                  ₹{(cmp.live_price ?? lastSearchResult!.cheapest_fare).toLocaleString('en-IN', { maximumFractionDigits: 0 })}
                </p>
              </div>
              <div className="rounded-xl bg-[#F4F7FC] border border-[#E1E8F5] p-3.5">
                <p className="text-[10px] font-bold uppercase tracking-wider text-slate-500">
                  Typical Historical Fare
                </p>
                <p className="text-xl font-extrabold text-[#101B3D] mt-0.5 tabular-nums">
                  ₹{cmp.historical_avg_fare.toLocaleString('en-IN', { maximumFractionDigits: 0 })}
                </p>
              </div>
              <div className="rounded-xl bg-[#F4F7FC] border border-[#E1E8F5] p-3.5">
                <p className="text-[10px] font-bold uppercase tracking-wider text-slate-500">
                  Difference
                </p>
                <p
                  className={`text-xl font-extrabold mt-0.5 tabular-nums ${
                    (cmp.pct_difference ?? 0) <= -1
                      ? 'text-emerald-600'
                      : (cmp.pct_difference ?? 0) >= 1
                      ? 'text-red-600'
                      : 'text-[#C25712]'
                  }`}
                >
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
            <p className="text-xs text-slate-500">{cmp.baseline_note}</p>
          </div>
        ) : cmp && cmp.status === 'no_history' ? (
          <p className="text-xs text-slate-600 rounded-xl bg-[#F4F7FC] border border-[#E1E8F5] p-4">
            Historical comparison data is not yet available for {cmp.origin} → {cmp.destination}.
          </p>
        ) : (
          <div className="rounded-xl bg-[#F4F7FC] border border-dashed border-[#CBD5E1] p-5 flex flex-wrap items-center justify-between gap-3">
            <p className="text-xs text-slate-600">
              Search any route on <strong>Flight Results</strong> to compare today&apos;s live
              fare against its historical average here.
            </p>
            <Link
              to="/flights"
              className="px-4 py-2 rounded-xl bg-[#2563EB] hover:bg-[#1D4ED8] text-white text-xs font-bold whitespace-nowrap shadow-sm transition-colors"
            >
              Search Live Flights
            </Link>
          </div>
        )}
      </section>

      {/* Main Historical Index Chart (Overall Composite OR Specific Route) */}
      <IndexChart
        airports={airports}
        onError={onError}
        initialMode="composite"
        initialOrigin={lastSearchResult?.origin ?? 'MAA'}
        initialDestination={lastSearchResult?.destination ?? 'DEL'}
        quickRoute={
          lastSearchResult
            ? { origin: lastSearchResult.origin, destination: lastSearchResult.destination }
            : null
        }
        title="Historical Airfare Price Index"
      />

      {/* Source Comparison */}
      {summary?.source_comparison?.length ? (
        <SourceComparison data={summary.source_comparison} dataMode={summary.data_mode} />
      ) : null}
    </div>
  )
}
