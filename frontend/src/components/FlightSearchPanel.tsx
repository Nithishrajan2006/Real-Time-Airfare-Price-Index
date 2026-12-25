import { useState } from 'react'
import { Search, Plane, Star, TrendingDown } from 'lucide-react'
import { api } from '../api/client'
import type { FlightSearchResponse } from '../types/api'

const AIRPORTS = ['DEL', 'BOM', 'BLR', 'MAA', 'CJB', 'HYD']

const AIRPORT_NAMES: Record<string, string> = {
  DEL: 'Delhi (DEL)',
  BOM: 'Mumbai (BOM)',
  BLR: 'Bengaluru (BLR)',
  MAA: 'Chennai (MAA)',
  CJB: 'Coimbatore (CJB)',
  HYD: 'Hyderabad (HYD)',
}

// Default to 14 days from today — matches the seeded booking window
function defaultDate(): string {
  const d = new Date()
  d.setDate(d.getDate() + 14)
  return d.toISOString().split('T')[0]
}

interface Props {
  onError: (msg: string) => void
}

export default function FlightSearchPanel({ onError }: Props) {
  const [origin, setOrigin] = useState('DEL')
  const [destination, setDestination] = useState('BOM')
  const [depDate, setDepDate] = useState(defaultDate())
  const [loading, setLoading] = useState(false)
  const [result, setResult] = useState<FlightSearchResponse | null>(null)

  async function handleSearch() {
    if (origin === destination) {
      onError('Origin and destination must differ.')
      return
    }
    setLoading(true)
    setResult(null)
    try {
      const data = await api.searchFlights(origin, destination, depDate)
      setResult(data)
    } catch (e) {
      onError(e instanceof Error ? e.message : 'Search failed')
    } finally {
      setLoading(false)
    }
  }

  const selectClass =
    'bg-white border border-slate-300 text-slate-900 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-orange-500 focus:border-orange-500 w-full'

  return (
    <div className="rounded-2xl bg-white border border-slate-200 p-6 shadow-sm">
      <div className="flex items-center gap-3 mb-5">
        <div className="p-2 rounded-lg bg-orange-50 border border-orange-100">
          <Plane className="w-5 h-5 text-orange-600" />
        </div>
        <h2 className="text-lg font-bold text-slate-900">Flight Price Comparison</h2>
      </div>

      {/* Controls */}
      <div className="grid grid-cols-1 sm:grid-cols-4 gap-3 mb-5">
        <div>
          <label className="text-xs text-slate-500 mb-1 block font-medium">Origin</label>
          <select value={origin} onChange={e => setOrigin(e.target.value)} className={selectClass}>
            {AIRPORTS.map(a => (
              <option key={a} value={a}>{AIRPORT_NAMES[a]}</option>
            ))}
          </select>
        </div>
        <div>
          <label className="text-xs text-slate-500 mb-1 block font-medium">Destination</label>
          <select value={destination} onChange={e => setDestination(e.target.value)} className={selectClass}>
            {AIRPORTS.map(a => (
              <option key={a} value={a}>{AIRPORT_NAMES[a]}</option>
            ))}
          </select>
        </div>
        <div>
          <label className="text-xs text-slate-500 mb-1 block font-medium">Departure Date</label>
          <input
            type="date"
            value={depDate}
            onChange={e => setDepDate(e.target.value)}
            className={selectClass}
          />
        </div>
        <div className="flex items-end">
          <button
            onClick={handleSearch}
            disabled={loading}
            className="w-full flex items-center justify-center gap-2 bg-orange-500 hover:bg-orange-600 disabled:opacity-50 disabled:cursor-not-allowed text-white font-semibold text-sm px-4 py-2 rounded-lg shadow-sm transition-colors"
          >
            {loading ? (
              <span className="w-4 h-4 border-2 border-white border-t-transparent rounded-full animate-spin" />
            ) : (
              <Search className="w-4 h-4" />
            )}
            {loading ? 'Searching…' : 'Search'}
          </button>
        </div>
      </div>

      {/* Results */}
      {result && (
        <div>
          {/* Summary strip */}
          <div className="flex flex-wrap items-center gap-5 mb-4 p-3.5 rounded-xl bg-orange-50/70 border border-orange-100">
            <div>
              <span className="text-xs text-slate-500">Route</span>
              <p className="text-sm font-bold text-slate-900">
                {result.origin} → {result.destination}
              </p>
            </div>
            <div>
              <span className="text-xs text-slate-500">Offers found</span>
              <p className="text-sm font-bold text-slate-900">{result.total_offers}</p>
            </div>
            <div>
              <span className="text-xs text-slate-500">Cheapest</span>
              <p className="text-sm font-bold text-emerald-600">
                ₹{result.cheapest_fare.toLocaleString('en-IN')}
              </p>
            </div>
            <div>
              <span className="text-xs text-slate-500">Most Expensive</span>
              <p className="text-sm font-bold text-red-600">
                ₹{result.most_expensive_fare.toLocaleString('en-IN')}
              </p>
            </div>
            <div className="flex items-center gap-1.5">
              <TrendingDown className="w-4 h-4 text-amber-600" />
              <div>
                <span className="text-xs text-slate-500">Price Spread</span>
                <p className="text-sm font-bold text-amber-600">
                  {result.price_spread_pct.toFixed(1)}%
                </p>
              </div>
            </div>
          </div>

          {/* Offers table */}
          <div className="overflow-x-auto rounded-xl border border-slate-200">
            <table className="w-full text-sm">
              <thead>
                <tr className="bg-slate-50 text-slate-500 text-xs uppercase tracking-wider border-b border-slate-200">
                  <th className="px-4 py-3 text-left font-semibold">Airline</th>
                  <th className="px-4 py-3 text-left font-semibold">Flight</th>
                  <th className="px-4 py-3 text-left font-semibold">Source</th>
                  <th className="px-4 py-3 text-center font-semibold">Stops</th>
                  <th className="px-4 py-3 text-right font-semibold">Price (INR)</th>
                </tr>
              </thead>
              <tbody>
                {result.offers.map((offer, i) => (
                  <tr
                    key={i}
                    className={`border-t border-slate-100 transition-colors ${
                      offer.is_cheapest
                        ? 'bg-emerald-50/70'
                        : 'bg-white hover:bg-orange-50/40'
                    }`}
                  >
                    <td className="px-4 py-3 font-medium text-slate-900">
                      <div className="flex items-center gap-2">
                        {offer.is_cheapest && (
                          <Star className="w-3.5 h-3.5 text-emerald-600 fill-emerald-500" />
                        )}
                        {offer.airline}
                      </div>
                    </td>
                    <td className="px-4 py-3 text-slate-600 font-mono text-xs">
                      {offer.flight_number}
                    </td>
                    <td className="px-4 py-3">
                      <span className="inline-block px-2.5 py-0.5 rounded-full text-xs font-medium bg-slate-100 text-slate-700 border border-slate-200">
                        {offer.source}
                      </span>
                    </td>
                    <td className="px-4 py-3 text-center text-slate-600">
                      {offer.stops === 0 ? (
                        <span className="text-emerald-600 font-semibold">Direct</span>
                      ) : (
                        `${offer.stops} stop`
                      )}
                    </td>
                    <td className="px-4 py-3 text-right">
                      <span
                        className={`font-bold text-base ${
                          offer.is_cheapest ? 'text-emerald-700' : 'text-slate-900'
                        }`}
                      >
                        ₹{offer.price.toLocaleString('en-IN', { maximumFractionDigits: 0 })}
                      </span>
                      {offer.is_cheapest && (
                        <span className="ml-2 text-xs font-bold text-emerald-700 bg-emerald-100 border border-emerald-200 px-2 py-0.5 rounded-full">
                          Cheapest
                        </span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {!result && !loading && (
        <div className="flex flex-col items-center justify-center py-10 text-slate-400">
          <Plane className="w-12 h-12 mb-3 opacity-35 text-orange-400" />
          <p className="text-sm">Select a route and date, then click Search</p>
        </div>
      )}
    </div>
  )
}
