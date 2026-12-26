import type { SourceBreakdown } from '../types/api'

interface Props {
  data: SourceBreakdown[]
  dataMode?: 'live_history' | 'simulated' | 'none'
}

const SOURCE_COLORS: Record<string, string> = {
  'IndiGo Direct':            'bg-[#2563EB]',
  'Air India Direct':         'bg-[#101B3D]',
  MakeMyTrip:                 'bg-[#FF8A3D]',
  Cleartrip:                  'bg-[#22D3EE]',
  Ixigo:                      'bg-[#0EA5E9]',
  'Google Flights (SerpApi)': 'bg-emerald-600',
  'Amadeus Live API':         'bg-[#2563EB]',
  'Google Flights (Apify)':   'bg-[#0891B2]',
}

export default function SourceComparison({ data, dataMode }: Props) {
  if (!data.length) return null

  const maxPrice = Math.max(...data.map(d => d.avg_price))

  return (
    <div className="rounded-2xl bg-white border border-[#E1E8F5] p-6 shadow-sm">
      <h3 className="text-base font-bold text-[#101B3D]">Source Price Comparison</h3>
      <p className="text-xs text-slate-500 mt-0.5 mb-4">
        {dataMode === 'live_history'
          ? 'Stored live observations'
          : 'Stored historical / sample observations'}
      </p>
      <div className="space-y-3.5">
        {data.map(item => {
          const pct = (item.avg_price / maxPrice) * 100
          const colorClass = SOURCE_COLORS[item.source] ?? 'bg-slate-400'
          return (
            <div key={item.source}>
              <div className="flex items-center justify-between mb-1.5">
                <span className="text-sm text-slate-700 font-semibold">{item.source}</span>
                <div className="text-right tabular-nums">
                  <span className="text-sm font-extrabold text-[#101B3D]">
                    ₹{item.avg_price.toLocaleString('en-IN', { maximumFractionDigits: 0 })}
                  </span>
                  {item.pct_above_cheapest > 0 && (
                    <span className="ml-2 text-xs font-semibold text-red-600">
                      +{item.pct_above_cheapest.toFixed(1)}%
                    </span>
                  )}
                </div>
              </div>
              <div className="h-2.5 bg-[#F4F7FC] rounded-full overflow-hidden">
                <div
                  className={`h-full rounded-full transition-all duration-700 ${colorClass}`}
                  style={{ width: `${pct}%` }}
                />
              </div>
            </div>
          )
        })}
      </div>
    </div>
  )
}
