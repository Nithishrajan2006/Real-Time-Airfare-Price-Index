import { Link } from 'react-router-dom'
import {
  AlertTriangle,
  ArrowRight,
  MapPin,
  Search,
  TrendingUp,
} from 'lucide-react'
import BookingWindowChart from '../components/BookingWindowChart'
import IndexChart from '../components/IndexChart'
import KPICard from '../components/KPICard'
import type { AirportInfo, AnalyticsSummaryResponse } from '../types/api'

interface Props {
  airports: AirportInfo[]
  summary: AnalyticsSummaryResponse | null
  defaultDate: string
  onError: (msg: string) => void
}

export default function RouteInsightsPage({ airports, summary, defaultDate, onError }: Props) {
  const routes = summary?.route_breakdown ?? []

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-extrabold text-[#101B3D] tracking-tight">
          Route Insights
        </h1>
        <p className="text-sm text-slate-500 mt-1">
          Cheapest and most volatile routes, route-wise index trends, and advance booking-window fare curves
        </p>
      </div>

      {/* Historical Data Notice */}
      <div className="flex items-start gap-3 px-4 py-3 rounded-2xl bg-[#FFF7F1] border border-[#FF8A3D]/35 text-xs sm:text-sm text-[#7C3508]">
        <AlertTriangle className="w-4 h-4 text-[#FF8A3D] flex-shrink-0 mt-0.5" />
        <p>
          {summary?.data_mode === 'live_history' ? (
            <>
              <span className="font-bold">Live Collected Route Data:</span> Route rankings,
              spreads, and booking-window trends are calculated strictly from genuine stored live
              fare observations. Routes with only one collection date are marked as insufficient
              data. Select <strong>Search Flights</strong> on any route to check current offers.
            </>
          ) : (
            <>
              <span className="font-bold">Historical / Sample Route Data:</span> Route rankings,
              spreads, and booking-window trends reflect historical data rather than live prices.
              Select <strong>Search Flights</strong> on any route to check current offers.
            </>
          )}
        </p>
      </div>

      {/* Extreme Route Highlights */}
      <section className="grid grid-cols-1 md:grid-cols-3 gap-5">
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
              : 'No data'
          }
          icon={<MapPin className="w-5 h-5 text-white" />}
          accentClass="bg-[#FF8A3D]"
        />

        <KPICard
          title="Most Expensive Route"
          value={
            summary?.most_expensive_route
              ? `₹${summary.most_expensive_route.avg_fare.toLocaleString('en-IN', { maximumFractionDigits: 0 })}`
              : '—'
          }
          subtitle={
            summary?.most_expensive_route
              ? `${summary.most_expensive_route.route.replace('-', ' → ')} · ${
                  summary.data_mode === 'live_history' ? 'Live collected avg' : 'Historical avg'
                }`
              : 'No data'
          }
          icon={<TrendingUp className="w-5 h-5 text-white" />}
          accentClass="bg-[#101B3D]"
        />

        <KPICard
          title="Biggest Price Swing"
          value={
            summary?.most_volatile_route
              ? `${(summary.most_volatile_route.spread_pct ?? summary.most_volatile_route.pct_change).toFixed(1)}% spread`
              : '—'
          }
          subtitle={
            summary?.most_volatile_route
              ? `${summary.most_volatile_route.route.replace('-', ' → ')} · Typical fare range`
              : 'No data'
          }
          icon={<AlertTriangle className="w-5 h-5 text-[#101B3D]" />}
          accentClass="bg-[#22D3EE]"
        />
      </section>

      {/* Route-Wise Trend Chart */}
      <IndexChart
        airports={airports}
        onError={onError}
        initialMode="route"
        initialOrigin="DEL"
        initialDestination="BOM"
        title="Route-Wise Price Index Trends"
      />

      {/* Booking-Window Analysis */}
      <BookingWindowChart onError={onError} />

      {/* Route Comparison Table */}
      <section className="rounded-2xl bg-white border border-[#E1E8F5] shadow-sm overflow-hidden">
        <div className="px-6 py-4 border-b border-[#E1E8F5] flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-base font-bold text-[#101B3D]">Route Price Comparison</h2>
            <p className="text-xs text-slate-500 mt-0.5">
              {summary?.data_mode === 'live_history'
                ? 'Observed domestic corridors · Live collected averages'
                : 'Key domestic corridors · Historical averages'}
              {summary?.base_period_date ? ` · Reference ${summary.base_period_date} = 100` : ''}
            </p>
          </div>
          <Link
            to="/about"
            className="inline-flex items-center gap-1 text-xs font-bold text-[#2563EB] hover:text-[#1D4ED8]"
          >
            How the index works
            <ArrowRight className="w-3.5 h-3.5" />
          </Link>
        </div>

        {routes.length === 0 ? (
          <div className="p-10 text-center text-sm text-slate-500">
            No route breakdown data available yet.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-[#F4F7FC] text-[11px] font-bold uppercase tracking-wider text-slate-500 border-b border-[#E1E8F5]">
                <tr>
                  <th className="text-left px-6 py-3">Route</th>
                  <th className="text-right px-4 py-3">Avg Fare (INR)</th>
                  <th className="text-right px-4 py-3">Route Index</th>
                  <th className="text-right px-4 py-3">vs Base</th>
                  <th className="text-right px-4 py-3">Spread</th>
                  <th className="text-right px-6 py-3">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {routes.map(r => {
                  const [from, to] = r.route.split('-')
                  const isCheapest = summary?.cheapest_route?.route === r.route
                  return (
                    <tr key={r.route} className="hover:bg-[#F4F7FC]/75 transition-colors">
                      <td className="px-6 py-3.5 font-bold text-[#101B3D] whitespace-nowrap">
                        {from} → {to}
                        {isCheapest && (
                          <span className="ml-2 px-2 py-0.5 rounded-full text-[10px] font-bold bg-[#FFF3EB] text-[#C25712] border border-[#FF8A3D]/40">
                            Cheapest
                          </span>
                        )}
                      </td>
                      <td className="px-4 py-3.5 text-right font-bold text-[#101B3D] whitespace-nowrap tabular-nums">
                        ₹{r.avg_fare.toLocaleString('en-IN', { maximumFractionDigits: 0 })}
                      </td>
                      <td className="px-4 py-3.5 text-right font-semibold text-slate-700 whitespace-nowrap tabular-nums">
                        {r.has_trend_history === false ? '—' : r.index_value.toFixed(2)}
                      </td>
                      <td
                        className={`px-4 py-3.5 text-right font-bold whitespace-nowrap tabular-nums ${
                          r.has_trend_history === false
                            ? 'text-slate-400'
                            : r.pct_change > 5
                            ? 'text-red-600'
                            : r.pct_change < -5
                            ? 'text-emerald-600'
                            : 'text-[#C25712]'
                        }`}
                      >
                        {r.has_trend_history === false
                          ? 'Insufficient data (1 day)'
                          : `${r.pct_change > 0 ? '+' : ''}${r.pct_change.toFixed(1)}%`}
                      </td>
                      <td className="px-4 py-3.5 text-right text-slate-600 font-medium whitespace-nowrap tabular-nums">
                        {r.spread_pct !== undefined ? `${r.spread_pct.toFixed(1)}%` : '—'}
                      </td>
                      <td className="px-6 py-3.5 text-right whitespace-nowrap">
                        <Link
                          to={`/flights?from=${from}&to=${to}&date=${defaultDate}&adults=1`}
                          className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-[#EFF6FF] hover:bg-[#2563EB] text-[#2563EB] hover:text-white border border-[#2563EB]/25 hover:border-[#2563EB] text-xs font-bold transition-colors"
                        >
                          <Search className="w-3 h-3" />
                          Search Flights
                        </Link>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  )
}
