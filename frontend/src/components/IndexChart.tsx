import { useState, useEffect, useMemo, useRef } from 'react'
import {
  AreaChart,
  Area,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  ReferenceLine,
} from 'recharts'
import { AlertCircle, ArrowLeftRight, TrendingUp } from 'lucide-react'
import { api } from '../api/client'
import type { AirportInfo, IndexDataPoint, IndexHistoryResponse } from '../types/api'
import AirportPicker from './AirportPicker'

type ViewMode = 'composite' | 'route'
type SourceMode = 'auto' | 'sample' | 'live'

const DAYS_OPTIONS = [
  { value: 7, label: '7D' },
  { value: 30, label: '30D' },
  { value: 90, label: '90D' },
  { value: 365, label: 'All' },
]

interface CustomTooltipProps {
  active?: boolean
  payload?: Array<{ value: number; dataKey: string }>
  label?: string
}

function CustomTooltip({ active, payload, label }: CustomTooltipProps) {
  if (!active || !payload?.length) return null
  return (
    <div className="bg-white border border-[#E1E8F5] rounded-xl px-4 py-3 shadow-lg text-sm">
      <p className="text-slate-500 mb-2 font-medium">{label}</p>
      {payload.map((p, i) => (
        <p
          key={i}
          className="font-bold tabular-nums"
          style={{ color: p.dataKey === 'index_value' ? '#2563EB' : '#0891B2' }}
        >
          {p.dataKey === 'index_value'
            ? `Index: ${p.value.toFixed(2)}`
            : `Avg Fare: ₹${p.value.toLocaleString('en-IN', { maximumFractionDigits: 0 })}`}
        </p>
      ))}
    </div>
  )
}

interface Props {
  airports?: AirportInfo[]
  onError: (msg: string) => void
  initialMode?: ViewMode
  initialOrigin?: string
  initialDestination?: string
  title?: string
  quickRoute?: { origin: string; destination: string } | null
}

export default function IndexChart({
  airports = [],
  onError,
  initialMode = 'composite',
  initialOrigin = 'MAA',
  initialDestination = 'DEL',
  title = 'Historical Airfare Price Index',
  quickRoute = null,
}: Props) {
  const [mode, setMode] = useState<ViewMode>(initialMode)
  const [origin, setOrigin] = useState(initialOrigin)
  const [destination, setDestination] = useState(initialDestination)
  const [days, setDays] = useState(30)
  const [sourceMode, setSourceMode] = useState<SourceMode>('auto')
  const [data, setData] = useState<IndexHistoryResponse | null>(null)
  const [noDataMessage, setNoDataMessage] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const onErrorRef = useRef(onError)
  onErrorRef.current = onError

  const activeRoute = mode === 'composite' ? 'ALL' : `${origin}-${destination}`
  const isComposite = mode === 'composite'

  const airportByCode = useMemo(() => {
    const map = new Map<string, AirportInfo>()
    for (const a of airports) map.set(a.code, a)
    return map
  }, [airports])

  const originInfo = airportByCode.get(origin)
  const destInfo = airportByCode.get(destination)
  const routeDisplayName =
    originInfo && destInfo
      ? `${originInfo.city} (${origin}) → ${destInfo.city} (${destination})`
      : `${origin} → ${destination}`

  useEffect(() => {
    if (!isComposite && origin === destination) {
      setData(null)
      setNoDataMessage('Origin and destination airports must be different.')
      return
    }
    let cancelled = false
    setLoading(true)
    setNoDataMessage(null)

    const effectiveSourceMode = isComposite ? 'auto' : sourceMode
    api
      .indexHistory(activeRoute, days, effectiveSourceMode)
      .then(res => {
        if (!cancelled) {
          setData(res)
          setNoDataMessage(null)
        }
      })
      .catch(e => {
        if (cancelled) return
        const msg = e instanceof Error ? e.message : 'Failed to load chart'
        setData(null)
        // Expected honest empty state for uncollected routes/modes (do not spam error toast)
        if (/no .*observations|no index data|404/i.test(msg)) {
          setNoDataMessage(msg)
        } else {
          setNoDataMessage(msg)
          onErrorRef.current(msg)
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })

    return () => {
      cancelled = true
    }
  }, [activeRoute, days, sourceMode, isComposite, origin, destination])

  const points: (IndexDataPoint & { shortDate: string })[] =
    data?.data_points.map(pt => ({
      ...pt,
      shortDate: new Date(pt.date).toLocaleDateString('en-IN', {
        month: 'short',
        day: 'numeric',
      }),
    })) ?? []

  const currentVal = data?.current_index
  const latestPoint = data?.data_points?.length
    ? data.data_points[data.data_points.length - 1]
    : null
  const trend = data?.trend_7d_pct
  const trendColor =
    trend === null || trend === undefined
      ? ''
      : trend > 0
      ? 'text-red-600'
      : 'text-emerald-600'

  const seriesBadge =
    data?.data_mode === 'live_history'
      ? { text: 'Recorded Live Fares', cls: 'bg-emerald-50 text-emerald-700 border-emerald-200' }
      : { text: 'Historical / Sample Data', cls: 'bg-[#FFF7F1] text-[#C25712] border-[#FF8A3D]/35' }

  const headerTitle = isComposite
    ? `${title} — Overall India`
    : `${title} — ${routeDisplayName}`

  const headerSubtitle = isComposite
    ? `${data?.base_period_date ? `Reference ${data.base_period_date} = 100` : 'Reference = 100'} · Overall domestic trend${data ? ` · ${seriesBadge.text}` : ''}`
    : `${data?.base_period_date ? `Reference ${data.base_period_date} = 100` : 'Reference = 100'} · ${origin} → ${destination}${data ? ` · ${seriesBadge.text}` : ''}`

  function handleSwap() {
    setOrigin(destination)
    setDestination(origin)
  }

  function applyQuickRoute(orig: string, dest: string) {
    setMode('route')
    setOrigin(orig)
    setDestination(dest)
    setSourceMode('auto')
  }

  return (
    <div className="relative z-10 rounded-2xl bg-white border border-[#E1E8F5] p-5 sm:p-6 shadow-sm space-y-5">
      {/* Header */}
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="flex items-start gap-3 min-w-0">
          <div className="p-2.5 rounded-xl bg-[#EFF6FF] border border-[#2563EB]/20 flex-shrink-0">
            <TrendingUp className="w-5 h-5 text-[#2563EB]" />
          </div>
          <div className="min-w-0">
            <h2 className="text-lg font-bold text-[#101B3D] leading-snug">{headerTitle}</h2>
            <p className="text-xs text-slate-500 mt-0.5 leading-relaxed">{headerSubtitle}</p>
          </div>
        </div>

        {/* Timeframe Selector */}
        <div className="flex rounded-xl border border-[#E1E8F5] overflow-hidden flex-shrink-0">
          {DAYS_OPTIONS.map(opt => (
            <button
              key={opt.value}
              type="button"
              onClick={() => setDays(opt.value)}
              className={`px-3 py-1.5 text-xs sm:text-sm font-semibold transition-colors ${
                days === opt.value
                  ? 'bg-[#2563EB] text-white'
                  : 'bg-white text-slate-600 hover:bg-[#EFF6FF] hover:text-[#2563EB]'
              }`}
            >
              {opt.label}
            </button>
          ))}
        </div>
      </div>

      {/* Mode Switcher + Dynamic All-Airports Origin/Destination Selector */}
      <div className="rounded-xl bg-[#F4F7FC] border border-[#E1E8F5] p-3 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="inline-flex rounded-lg bg-white p-0.5 border border-[#E1E8F5]">
            <button
              type="button"
              onClick={() => setMode('composite')}
              className={`px-3 py-1.5 rounded-md text-xs font-bold transition-colors whitespace-nowrap ${
                mode === 'composite'
                  ? 'bg-[#2563EB] text-white shadow-sm'
                  : 'text-slate-600 hover:text-[#101B3D]'
              }`}
            >
              All Routes (Composite)
            </button>
            <button
              type="button"
              onClick={() => setMode('route')}
              className={`px-3 py-1.5 rounded-md text-xs font-bold transition-colors whitespace-nowrap ${
                mode === 'route'
                  ? 'bg-[#2563EB] text-white shadow-sm'
                  : 'text-slate-600 hover:text-[#101B3D]'
              }`}
            >
              Specific Route
            </button>
          </div>

          {quickRoute && (
            <button
              type="button"
              onClick={() => applyQuickRoute(quickRoute.origin, quickRoute.destination)}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-white hover:bg-[#EFF6FF] border border-[#2563EB]/30 text-[#2563EB] text-xs font-bold transition-colors"
            >
              Analyze searched route: {quickRoute.origin} → {quickRoute.destination}
            </button>
          )}
        </div>

        {mode === 'route' && (
          <div className="flex flex-col lg:flex-row lg:items-center gap-2.5">
            <div className="flex-1 grid grid-cols-1 sm:grid-cols-[1fr_auto_1fr] gap-2 items-stretch">
              <AirportPicker
                label="Origin"
                value={origin}
                airports={airports}
                onChange={setOrigin}
              />
              <button
                type="button"
                onClick={handleSwap}
                className="self-center mx-auto w-8 h-8 rounded-full bg-white border border-[#E1E8F5] hover:border-[#2563EB] hover:text-[#2563EB] flex items-center justify-center text-slate-500 transition-colors"
                title="Swap origin and destination"
              >
                <ArrowLeftRight className="w-3.5 h-3.5" />
              </button>
              <AirportPicker
                label="Destination"
                value={destination}
                airports={airports}
                onChange={setDestination}
              />
            </div>

            {/* Live vs Historical Trend Toggle */}
            <div className="inline-flex rounded-lg bg-white p-0.5 border border-[#E1E8F5] self-start lg:self-center flex-shrink-0">
              {(
                [
                  { id: 'auto', label: 'All' },
                  { id: 'sample', label: 'Historical' },
                  { id: 'live', label: 'Live History' },
                ] as const
              ).map(opt => (
                <button
                  key={opt.id}
                  type="button"
                  onClick={() => setSourceMode(opt.id)}
                  className={`px-2.5 py-1.5 rounded-md text-[11px] font-bold transition-colors whitespace-nowrap ${
                    sourceMode === opt.id
                      ? opt.id === 'live'
                        ? 'bg-emerald-600 text-white'
                        : 'bg-[#101B3D] text-white'
                      : 'text-slate-600 hover:text-[#101B3D]'
                  }`}
                >
                  {opt.label}
                </button>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* Provenance Badge + Metrics Summary Strip */}
      {data && currentVal !== null && currentVal !== undefined && (
        <div className="space-y-2.5">
          <div className="flex flex-wrap items-center gap-2 text-[11px]">
            <span className={`px-2.5 py-0.5 rounded-full font-bold border ${seriesBadge.cls}`}>
              {seriesBadge.text}
            </span>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-3 p-3.5 rounded-xl bg-[#F4F7FC] border border-[#E1E8F5]">
            <div>
              <span className="text-[10px] font-bold uppercase tracking-wider text-slate-500">
                {isComposite ? 'Airfare Index' : 'Route Index'}
              </span>
              <p
                className={`text-xl font-extrabold tabular-nums ${
                  currentVal > 100
                    ? 'text-red-600'
                    : currentVal < 100
                    ? 'text-emerald-600'
                    : 'text-[#101B3D]'
                }`}
              >
                {currentVal.toFixed(2)}
              </p>
            </div>
            <div>
              <span className="text-[10px] font-bold uppercase tracking-wider text-slate-500">
                Avg Fare (INR)
              </span>
              <p className="text-xl font-extrabold text-[#101B3D] tabular-nums">
                {latestPoint
                  ? `₹${latestPoint.avg_fare.toLocaleString('en-IN', { maximumFractionDigits: 0 })}`
                  : '—'}
              </p>
            </div>
            <div>
              <span className="text-[10px] font-bold uppercase tracking-wider text-slate-500">
                vs Reference
              </span>
              <p
                className={`text-xl font-extrabold tabular-nums ${
                  (latestPoint?.pct_change_from_base ?? 0) > 0
                    ? 'text-red-600'
                    : (latestPoint?.pct_change_from_base ?? 0) < 0
                    ? 'text-emerald-600'
                    : 'text-[#101B3D]'
                }`}
              >
                {latestPoint
                  ? `${latestPoint.pct_change_from_base > 0 ? '+' : ''}${latestPoint.pct_change_from_base.toFixed(1)}%`
                  : '—'}
              </p>
            </div>
            <div>
              <span className="text-[10px] font-bold uppercase tracking-wider text-slate-500">
                Recent Trend
              </span>
              <p className={`text-xl font-extrabold tabular-nums ${trend !== null && trend !== undefined ? trendColor : 'text-slate-400'}`}>
                {trend !== null && trend !== undefined
                  ? `${trend > 0 ? '▲' : '▼'} ${Math.abs(trend).toFixed(2)}%`
                  : '—'}
              </p>
            </div>
            <div>
              <span className="text-[10px] font-bold uppercase tracking-wider text-slate-500">
                Reference Date
              </span>
              <p className="text-sm font-extrabold text-[#101B3D] mt-1 tabular-nums">
                {data.base_period_date ?? '—'}
              </p>
              <p className="text-[10px] text-slate-400">= {data.base_value}.0</p>
            </div>
          </div>
        </div>
      )}

      {/* Chart / Honest Empty / Insufficient Data States */}
      {loading ? (
        <div className="flex items-center justify-center h-64 text-slate-500">
          <span className="w-8 h-8 border-2 border-[#2563EB] border-t-transparent rounded-full animate-spin" />
        </div>
      ) : noDataMessage ? (
        <div className="flex flex-col items-center justify-center h-56 rounded-xl bg-[#F4F7FC] border border-dashed border-[#CBD5E1] px-6 text-center">
          <AlertCircle className="w-9 h-9 text-[#FF8A3D] mb-2.5" />
          <p className="text-sm font-bold text-[#101B3D]">
            No Historical Data Yet for {isComposite ? 'Overall Index' : `${origin} → ${destination}`}
          </p>
          <p className="text-xs text-slate-500 mt-1 max-w-md">
            Historical price trends are shown only after fare data has been collected for this route.
          </p>
        </div>
      ) : data && data.sufficient_for_trend === false ? (
        <div className="flex flex-col items-center justify-center h-56 rounded-xl bg-[#FFF7F1] border border-dashed border-[#FF8A3D]/50 px-6 text-center">
          <AlertCircle className="w-9 h-9 text-[#FF8A3D] mb-2.5" />
          <p className="text-sm font-bold text-[#101B3D]">
            Not Enough History Yet for a Trend Chart
          </p>
          <p className="text-xs text-slate-600 mt-1 max-w-lg">
            {data.data_mode === 'live_history'
              ? 'More collection dates are needed before a multi-day trend line can be plotted for this route.'
              : 'More travel dates are needed before a multi-day trend line can be plotted for this route.'}
          </p>
          {latestPoint && (
            <p className="text-xs font-bold text-[#101B3D] mt-3">
              Latest recorded average on {latestPoint.date}: ₹
              {latestPoint.avg_fare.toLocaleString('en-IN', { maximumFractionDigits: 0 })}
            </p>
          )}
        </div>
      ) : points.length === 0 ? (
        <div className="flex flex-col items-center justify-center h-56 text-slate-400">
          <TrendingUp className="w-12 h-12 mb-3 opacity-35 text-[#2563EB]/70" />
          <p className="text-sm">No data available for this selection.</p>
        </div>
      ) : (
        <ResponsiveContainer width="100%" height={280}>
          <AreaChart data={points} margin={{ top: 18, right: 16, left: 0, bottom: 0 }}>
            <defs>
              <linearGradient id="indexGrad" x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%" stopColor="#2563EB" stopOpacity={0.28} />
                <stop offset="95%" stopColor="#2563EB" stopOpacity={0.02} />
              </linearGradient>
              <linearGradient id="fareGrad" x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%" stopColor="#22D3EE" stopOpacity={0.30} />
                <stop offset="95%" stopColor="#22D3EE" stopOpacity={0.02} />
              </linearGradient>
            </defs>
            <CartesianGrid strokeDasharray="3 3" stroke="#E1E8F5" />
            <XAxis
              dataKey="shortDate"
              tick={{ fill: '#64748b', fontSize: 11 }}
              tickLine={false}
              axisLine={false}
              interval="preserveStartEnd"
            />
            <YAxis
              yAxisId="index"
              domain={[(min: number) => Math.floor(min - 3), (max: number) => Math.ceil(Math.max(max, 100) + 4)]}
              tick={{ fill: '#64748b', fontSize: 11 }}
              tickLine={false}
              axisLine={false}
              tickFormatter={v => v.toFixed(1)}
              width={48}
            />
            {!isComposite && (
              <YAxis
                yAxisId="fare"
                orientation="right"
                domain={[(min: number) => Math.floor(min * 0.96), (max: number) => Math.ceil(max * 1.06)]}
                tick={{ fill: '#64748b', fontSize: 11 }}
                tickLine={false}
                axisLine={false}
                tickFormatter={v => `₹${(v / 1000).toFixed(1)}k`}
                width={54}
              />
            )}
            <Tooltip content={<CustomTooltip />} />
            <ReferenceLine
              yAxisId="index"
              y={100}
              stroke="#94A3B8"
              strokeDasharray="4 4"
              label={{
                value: 'Base 100',
                fill: '#475569',
                fontSize: 10,
                fontWeight: 700,
                position: 'top',
                dy: -2,
              }}
            />
            <Area
              yAxisId="index"
              type="monotone"
              dataKey="index_value"
              stroke="#2563EB"
              strokeWidth={2.5}
              fill="url(#indexGrad)"
              dot={points.length <= 10 ? { r: 3.5, fill: '#2563EB' } : false}
              activeDot={{ r: 5, fill: '#2563EB', stroke: '#FFFFFF', strokeWidth: 2 }}
            />
            {!isComposite && (
              <Area
                yAxisId="fare"
                type="monotone"
                dataKey="avg_fare"
                stroke="#06B6D4"
                strokeWidth={2.25}
                fill="url(#fareGrad)"
                dot={points.length <= 10 ? { r: 3, fill: '#06B6D4' } : false}
                activeDot={{ r: 5, fill: '#06B6D4', stroke: '#FFFFFF', strokeWidth: 2 }}
              />
            )}
          </AreaChart>
        </ResponsiveContainer>
      )}
    </div>
  )
}
