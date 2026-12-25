import { useState } from 'react'
import { Link } from 'react-router-dom'
import {
  ArrowRight,
  ChevronDown,
  ChevronUp,
  Compass,
  Globe,
  Search,
  ShieldCheck,
  TrendingUp,
} from 'lucide-react'
import type { AnalyticsSummaryResponse } from '../types/api'

interface Props {
  summary: AnalyticsSummaryResponse | null
}

const BASKET_WEIGHTS = [
  { route: 'DEL → BOM', pair: 'New Delhi – Mumbai', weight: '22%' },
  { route: 'DEL → BLR', pair: 'New Delhi – Bengaluru', weight: '18%' },
  { route: 'BOM → BLR', pair: 'Mumbai – Bengaluru', weight: '16%' },
  { route: 'MAA → DEL', pair: 'Chennai – New Delhi', weight: '15%' },
  { route: 'BLR → HYD', pair: 'Bengaluru – Hyderabad', weight: '15%' },
  { route: 'CJB → MAA', pair: 'Coimbatore – Chennai', weight: '14%' },
]

export default function AboutPage({ summary }: Props) {
  const [showMethodology, setShowMethodology] = useState(false)

  return (
    <div className="space-y-6 max-w-4xl mx-auto">
      {/* Header */}
      <div className="space-y-1.5">
        <h1 className="text-2xl sm:text-3xl font-extrabold text-[#101B3D] tracking-tight">
          About Airfare Price Index – India
        </h1>
        <p className="text-sm sm:text-base text-slate-600">
          Helping Indian travellers compare flight deals clearly and understand how domestic fares
          move over time.
        </p>
      </div>

      {/* What this platform does */}
      <section className="rounded-2xl bg-white border border-[#E1E8F5] p-6 shadow-sm space-y-3">
        <div className="flex items-center gap-2.5">
          <div className="w-9 h-9 rounded-xl bg-[#EFF6FF] border border-[#2563EB]/20 flex items-center justify-center text-[#2563EB]">
            <Globe className="w-5 h-5" />
          </div>
          <h2 className="text-lg font-bold text-[#101B3D]">What This Platform Does</h2>
        </div>
        <p className="text-sm text-slate-600 leading-relaxed">
          Airfare Price Index – India brings together domestic flight search and easy-to-read fare
          trends in one place. Whether you are planning a trip next week or checking a popular route
          months ahead, you can compare available flight options across 127 Indian airports and
          quickly spot whether current prices are high, typical, or a good deal.
        </p>
      </section>

      {/* Customer-friendly 3-column guide */}
      <section className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <div className="rounded-2xl bg-white border border-[#E1E8F5] p-5 shadow-sm space-y-2.5">
          <div className="w-10 h-10 rounded-xl bg-[#2563EB] text-white flex items-center justify-center">
            <Search className="w-4 h-4" />
          </div>
          <h3 className="text-sm font-bold text-[#101B3D]">Compare Flight Prices</h3>
          <p className="text-xs text-slate-600 leading-relaxed">
            View departure times, duration, stops, and fares across airlines in one clean list.
            Filter by non-stop flights, time of day, airline, or budget, then click through to the
            airline or travel partner to book.
          </p>
        </div>

        <div className="rounded-2xl bg-white border border-[#E1E8F5] p-5 shadow-sm space-y-2.5">
          <div className="w-10 h-10 rounded-xl bg-[#101B3D] text-[#22D3EE] flex items-center justify-center">
            <TrendingUp className="w-4 h-4" />
          </div>
          <h3 className="text-sm font-bold text-[#101B3D]">Track Fare Trends</h3>
          <p className="text-xs text-slate-600 leading-relaxed">
            Check 7-day, 30-day, and longer price trends for overall domestic travel or any
            specific route with recorded history, and see how fares typically shift as the travel
            date approaches.
          </p>
        </div>

        <div className="rounded-2xl bg-white border border-[#E1E8F5] p-5 shadow-sm space-y-2.5">
          <div className="w-10 h-10 rounded-xl bg-[#FF8A3D] text-white flex items-center justify-center">
            <Compass className="w-4 h-4" />
          </div>
          <h3 className="text-sm font-bold text-[#101B3D]">Spot the Best Time</h3>
          <p className="text-xs text-slate-600 leading-relaxed">
            Use the Route Insights page to compare average fares across major corridors, discover
            the most affordable routes, and see how far in advance fares are usually lowest.
          </p>
        </div>
      </section>

      {/* What the Airfare Price Index means */}
      <section className="rounded-2xl bg-white border border-[#E1E8F5] p-6 shadow-sm space-y-3">
        <h2 className="text-lg font-bold text-[#101B3D]">
          What Does the Airfare Price Index Mean?
        </h2>
        <p className="text-sm text-slate-600 leading-relaxed">
          Think of the index as a simple price thermometer for Indian domestic flights, anchored at{' '}
          <strong>100</strong> for its starting reference period
          {summary?.base_period_date ? ` (${summary.base_period_date})` : ''}:
        </p>
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 pt-1">
          <div className="rounded-xl bg-emerald-50 border border-emerald-200 p-4">
            <p className="text-sm font-extrabold text-emerald-700">Below 100</p>
            <p className="text-xs text-slate-700 mt-1">
              Average fares are cheaper than the starting reference period.
            </p>
          </div>
          <div className="rounded-xl bg-[#F4F7FC] border border-[#E1E8F5] p-4">
            <p className="text-sm font-extrabold text-[#101B3D]">Around 100</p>
            <p className="text-xs text-slate-700 mt-1">
              Average fares are roughly in line with the reference period.
            </p>
          </div>
          <div className="rounded-xl bg-red-50 border border-red-200 p-4">
            <p className="text-sm font-extrabold text-red-700">Above 100</p>
            <p className="text-xs text-slate-700 mt-1">
              Average fares are higher than the starting reference period.
            </p>
          </div>
        </div>
      </section>

      {/* Where flight information comes from */}
      <section className="rounded-2xl bg-white border border-[#E1E8F5] p-6 shadow-sm space-y-4">
        <div className="flex items-center gap-2.5">
          <div className="w-9 h-9 rounded-xl bg-emerald-50 border border-emerald-200 flex items-center justify-center text-emerald-600">
            <ShieldCheck className="w-5 h-5" />
          </div>
          <h2 className="text-lg font-bold text-[#101B3D]">Where Flight Information Comes From</h2>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div className="rounded-xl bg-emerald-50/70 border border-emerald-200 p-4 space-y-1.5">
            <p className="text-sm font-bold text-emerald-800">Live Flight Offers</p>
            <p className="text-xs text-slate-700 leading-relaxed">
              When you search for a flight, current prices, schedules, and available booking links
              are fetched from <strong>Google Flights</strong>. Clicking <strong>Book Now</strong>{' '}
              takes you directly to the selected airline or travel partner website. Prices may
              change before checkout.
            </p>
          </div>
          <div className="rounded-xl bg-[#FFF7F1] border border-[#FF8A3D]/35 p-4 space-y-1.5">
            <p className="text-sm font-bold text-[#7C3508]">Historical &amp; Trend Charts</p>
            <p className="text-xs text-slate-700 leading-relaxed">
              Multi-day index charts, route comparisons, and booking-window trends use stored
              historical and sample economy fare data so you can explore long-term patterns. We
              always label live offers separately from historical or sample figures.
            </p>
          </div>
        </div>

        <div className="pt-2 flex flex-wrap gap-3">
          <Link
            to="/flights"
            className="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-xl bg-[#2563EB] hover:bg-[#1D4ED8] text-white text-xs font-bold shadow-sm transition-colors"
          >
            Search Flights
            <ArrowRight className="w-3.5 h-3.5" />
          </Link>
          <Link
            to="/price-analysis"
            className="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-xl bg-[#F4F7FC] hover:bg-[#E8EFFA] text-[#101B3D] border border-[#E1E8F5] text-xs font-bold transition-colors"
          >
            View Price Analysis
          </Link>
        </div>
      </section>

      {/* Optional collapsible section for researchers/academics */}
      <section className="rounded-2xl bg-white border border-[#E1E8F5] shadow-sm overflow-hidden">
        <button
          type="button"
          onClick={() => setShowMethodology(v => !v)}
          className="w-full px-6 py-4 flex items-center justify-between text-left hover:bg-[#F4F7FC]/70 transition-colors"
        >
          <div>
            <p className="text-sm font-bold text-[#101B3D]">
              Index Methodology &amp; Notes
            </p>
            <p className="text-xs text-slate-500 mt-0.5">
              Optional reference detailing the price index formula, route weights, and scope limits
            </p>
          </div>
          {showMethodology ? (
            <ChevronUp className="w-5 h-5 text-slate-500 flex-shrink-0" />
          ) : (
            <ChevronDown className="w-5 h-5 text-slate-500 flex-shrink-0" />
          )}
        </button>

        {showMethodology && (
          <div className="px-6 pb-6 pt-2 border-t border-[#E1E8F5] space-y-4 text-sm text-slate-600">
            <p className="leading-relaxed">
              The composite index uses the <strong>Laspeyres price index formula</strong> weighted
              by passenger-volume shares across six major domestic routes:
            </p>

            <div className="rounded-xl bg-[#101B3D] text-[#22D3EE] px-5 py-3.5 font-mono text-sm font-semibold overflow-x-auto">
              RAPI_t = ( Σ p_it × q_i0 ) / ( Σ p_i0 × q_i0 ) × 100
            </div>

            <div className="overflow-x-auto rounded-xl border border-[#E1E8F5]">
              <table className="w-full text-sm">
                <thead className="bg-[#F4F7FC] text-[11px] font-bold uppercase tracking-wider text-slate-500 border-b border-[#E1E8F5]">
                  <tr>
                    <th className="text-left px-4 py-2.5">Route</th>
                    <th className="text-left px-4 py-2.5">City Pair</th>
                    <th className="text-right px-4 py-2.5">Weight</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {BASKET_WEIGHTS.map(w => (
                    <tr key={w.route}>
                      <td className="px-4 py-2 font-bold text-[#101B3D]">{w.route}</td>
                      <td className="px-4 py-2 text-slate-600">{w.pair}</td>
                      <td className="px-4 py-2 text-right font-bold text-[#2563EB] tabular-nums">
                        {w.weight}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <ul className="text-xs text-slate-600 space-y-1.5 list-disc pl-5">
              <li>Duplicate listings for the same flight are merged before calculating averages.</li>
              <li>
                Historical trend baselines currently reflect economy, non-stop fares; routes with
                limited history display an honest notice instead of estimated trends.
              </li>
              <li>
                Live partner offers and redirect links come from Google Flights and may exclude
                optional add-ons such as meals, seats, or extra baggage.
              </li>
              <li>
                Detailed technical documentation is maintained in the project repository for
                developers and reviewers.
              </li>
            </ul>
          </div>
        )}
      </section>
    </div>
  )
}
